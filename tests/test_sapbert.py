"""SapBERT matching: the cloud service (sapbert_server/app.py) and the add-on side (sapbert_client.py).

Runs offline with a stand-in embedder (no model download): request checks, ranking, batching, the HTTP service with
and without a key, and the add-on talking to that service. With SAPBERT_MODEL_DIR set to an exported model
(sapbert_server/export_onnx.py), it also checks that real SapBERT ranks a reworded medical fact above look-alikes.
Needs numpy. Run from the repo root."""
import hashlib
import importlib.util
import json
import os
import sys
import threading
import urllib.request

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


app = load("sapbert_app", "sapbert_server/app.py")
sc = load("sapbert_client", "sapbert_client.py")

ok = fail = 0


def check(label, cond):
    global ok, fail
    ok += bool(cond)
    fail += not cond
    print(("PASS " if cond else "FAIL ") + label)


def fake_embed(texts):
    """Bag of words hashed into 64 dims, unit length: same words -> same vector."""
    out = np.zeros((len(texts), 64), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in t.lower().split():
            out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


print("== service: requests")
try:
    app.parse({"queries": ["a"], "candidates": ["b"], "shortlist": [[1]]})
    check("an out-of-range candidate index is refused", False)
except app.BadRequest:
    check("an out-of-range candidate index is refused", True)
for bad in ([], {"queries": "a", "candidates": []}, {"queries": [1], "candidates": []},
            {"queries": ["a"], "candidates": ["b"], "shortlist": [[True]]},
            {"queries": ["a"], "candidates": ["b"], "top_k": 0},
            {"queries": ["a"] * (app.MAX_QUERIES + 1), "candidates": []}):
    try:
        app.parse(bad)
        check(f"refused: {str(bad)[:60]}", False)
    except app.BadRequest:
        check(f"refused: {str(bad)[:60]}", True)
q, c, sl, k = app.parse({"queries": ["<b>{{c1::Digoxin::drug}}</b>&nbsp;inhibits"], "candidates": ["x"]})
check("HTML and cloze markup are cleaned before embedding", q == ["Digoxin inhibits"])
check("no shortlist = compare with every candidate", sl == [[0]] and k == 5)
q, *_ = app.parse({"queries": ["67d7ea8b84af44c8b7c7824dab18e57b-ao-2 Identify the parts of the lymph node."],
                   "candidates": []})
check("image occlusion ids aren't matched as text", q == ["Identify the parts of the lymph node."])

print("== service: ranking")
body = {"queries": ["digoxin inhibits na k atpase", "lithium nephrogenic diabetes insipidus"],
        "candidates": ["lithium causes nephrogenic diabetes insipidus", "digoxin inhibits the na k atpase pump",
                       "unrelated card about the krebs cycle"],
        "shortlist": [[0, 1, 2], [2, 0]], "top_k": 2}
res = app.match(body, fake_embed)["results"]
check("each query's best candidate is the one that says the same thing", res[0][0][0] == 1 and res[1][0][0] == 0)
check("only shortlisted candidates come back, best first, top_k at most",
      [r[0] for r in res[1]] == [0, 2] and len(res[0]) == 2 and res[0][0][1] >= res[0][1][1])
calls = []
app.match({"queries": ["a"], "candidates": ["b", "c", "d"], "shortlist": [[2]]},
          lambda t: (calls.append(list(t)), fake_embed(t))[1])
check("only the candidates some query needs are embedded", calls == [["a"], ["d"]])
check("image-only cards (no text) never match, not even other image-only notes",
      app.match({"queries": ["<img src=a.png>", "x"], "candidates": ["<img src=b.png>", "x"]}, fake_embed)["results"]
      == [[], [[1, 1.0]]])
check("a card with an empty shortlist gets no matches",
      app.match({"queries": ["a"], "candidates": ["b"], "shortlist": [[]]}, fake_embed)["results"] == [[]])

print("== service: HTTP")
from http.server import ThreadingHTTPServer


def serve(key):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(fake_embed, key))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


seen_agents = []
_orig_handler = app.make_handler
def _watching_handler(embed, key, index=None, cross=None):
    H = _orig_handler(embed, key, index, cross)
    class W(H):
        def do_POST(self):
            seen_agents.append(self.headers.get("User-Agent")); super().do_POST()
    return W
app.make_handler = _watching_handler
srv, url = serve("s3cret")
with urllib.request.urlopen(url + "/health") as r:
    check("health check answers without a key", json.loads(r.read())["ok"] is True)
try:
    sc.post(url, "", body)
    check("no key: refused", False)
except sc.SapbertError as e:
    check("no key: refused, with a readable reason", "refused" in str(e))
try:
    sc.post(url, "wrong", body)
    check("wrong key: refused", False)
except sc.SapbertError:
    check("wrong key: refused", True)
check("right key: answered", sc.post(url, "s3cret", body)["results"] == res)
check("the add-on says who it is (Cloudflare refuses urllib's default agent, error 1010)",
      seen_agents and all(a == "AIConnector-Anki" for a in seen_agents))
try:
    sc.post(url, "s3cret", {"queries": ["a"], "candidates": [], "shortlist": [[3]]})
    check("bad request: a 400 the add-on reports", False)
except sc.SapbertError as e:
    check("bad request: a 400 the add-on reports", "(400)" in str(e))
srv.shutdown()
try:
    sc.post(url, "s3cret", body, timeout=3)
    check("service down: a message about the connection", False)
except sc.SapbertError as e:
    check("service down: a message about the connection", "internet" in str(e))

print("== add-on: shortlist -> SapBERT -> selection")
your = ["Digoxin inhibits the Na K ATPase", "Lithium causes nephrogenic DI", "a card nothing matched"]
lexical = [{"matches": [{"note_id": 11, "score": 0.5, "system": "Cardio", "tagged": True},
                        {"note_id": 12, "score": 0.4, "system": "Renal", "tagged": True},
                        {"note_id": 99, "score": 0.3, "system": "Renal", "tagged": True}]},  # 99: not in the deck
           {"matches": [{"note_id": 12, "score": 0.6, "system": "Renal", "tagged": True},
                        {"note_id": 11, "score": 0.2, "system": "Cardio", "tagged": True}]},
           {"matches": []}]
anking_text = {11: "digoxin inhibits the na k atpase pump", 12: "lithium causes nephrogenic diabetes insipidus"}
bodies = sc.build_requests(your, lexical, anking_text)
check("one request; each AnKing note sent once; notes missing from the AnKing deck left out",
      len(bodies) == 1 and bodies[0]["_ids"] == [11, 12] and bodies[0]["shortlist"] == [[0, 1], [1, 0], []])
check("the bookkeeping isn't sent", set(json.loads(sc.wire(bodies[0]))) == {"queries", "candidates", "shortlist",
                                                                              "top_k"})
sent = []
def no_index_service(b):  # a service without an AnKing index (or reranker): 409, like the real one
    if b.get("search") == "anking" or b.get("rerank"):
        raise sc.SapbertError("no index", 409)
    sent.append(b)
    return app.match(json.loads(sc.wire(b)), fake_embed)
out = sc.run(your, anking_text, no_index_service, lambda: lexical)
check("no AnKing index on the service: falls back to the shortlist", out["mode"] == "shortlist" and len(sent) == 1)
r = out["results"]
check("SapBERT's ranking replaces the lexical one", [m["note_id"] for m in r[1]["matches"]] == [12, 11])
check("each match keeps its system and lexical score",
      r[0]["matches"][0] == {**r[0]["matches"][0], "note_id": 11, "system": "Cardio", "lexical": 0.5})
check("the card with nothing to compare stays unmatched", r[2]["matches"] == [] and 2 in out["selection"]["unmatched"])
check("selection uses SapBERT scores", out["selection"]["per_card"][0][:1] == [11]
      and set(out["selection"]["note_ids"]) <= {11, 12})
many = [{"matches": [{"note_id": n, "score": sc_} for n, sc_ in [(1, 0.95), (2, 0.86), (3, 0.81), (4, 0.79)]]}]
check("every match at or above the cutoff is kept (not just the best, no 'close to the best' limit)",
      sc.select(many, 0.80)["per_card"] == [[1, 2, 3]] and sc.select(many, 0.85)["per_card"] == [[1, 2]]
      and sc.select(many)["per_card"] == [[1, 2, 3, 4]]
      and sc.select(many, 0.96)["unmatched"] == [0])
check("whole-AnKing search asks for enough matches per card to keep many", sc.SEARCH_K >= sc.KEEP and sc.TOP_K >= sc.KEEP)
check("no request at all when no card has a shortlist",
      sc.run(["x"], {}, lambda b: (_ for _ in ()).throw(sc.SapbertError("x", 409)) if b.get("search") else 1 / 0,
             lambda: [{"matches": []}])["results"][0]["matches"] == [])
try:
    sc.run(["x"], {}, lambda b: (_ for _ in ()).throw(sc.SapbertError("refused", 401)), lambda: 1 / 0)
    check("other errors are reported, not hidden by the fallback", False)
except sc.SapbertError as e:
    check("other errors are reported, not hidden by the fallback", e.status == 401)

print("== whole-AnKing search (stored AnKing vectors)")
ak_ids = [11, 12, 13, 99]
ak_texts = ["digoxin inhibits the na k atpase pump", "lithium causes nephrogenic diabetes insipidus",
            "krebs cycle happens in mitochondria", "lithium causes nephrogenic diabetes insipidus in adults"]
index = app.AnkingIndex(np.array(ak_ids), fake_embed(ak_texts).astype(np.float16), "test index")
srv2 = ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(fake_embed, "", index))
threading.Thread(target=srv2.serve_forever, daemon=True).start()
url2 = f"http://127.0.0.1:{srv2.server_address[1]}"
with urllib.request.urlopen(url2 + "/health") as r:
    check("health says how many AnKing notes it holds", json.loads(r.read())["anking_notes"] == 4)
calls = []
emb = lambda t: (calls.append(list(t)), fake_embed(t))[1]  # noqa: E731
calls.clear()
res = app.match({"queries": ["lithium nephrogenic diabetes insipidus"], "search": "anking", "top_k": 2}, emb, index)
check("whole-AnKing: an image-only card gets no matches",
      app.match({"queries": ["<img src=a.png>"], "search": "anking"}, fake_embed, index)["results"] == [[]])
check("only the user's cards are embedded; AnKing comes from the stored vectors",
      calls == [["lithium nephrogenic diabetes insipidus"]])
check("compares with every AnKing note and returns note ids, best first",
      [r[0] for r in res["results"][0]] in ([12, 99], [99, 12]) and res["index"] == "test index")
try:
    app.match({"queries": ["a"], "search": "anking"}, fake_embed, None)
    check("a server without an index says so", False)
except app.NoIndex:
    check("a server without an index says so", True)
try:
    srv3, url3 = serve("")
    sc.post(url3, "", {"queries": ["a"], "search": "anking", "top_k": 3})
    check("... as HTTP 409, which the add-on recognises", False)
except sc.SapbertError as e:
    check("... as HTTP 409, which the add-on recognises", e.status == 409)
shortlist_used = []
out = sc.run(your, anking_text, lambda b: sc.post(url2, "", b), lambda: shortlist_used.append(1) or lexical,
             {11: "Cardio", 12: "Renal"})
r = out["results"]
check("whole-AnKing mode is used when the service has an index (no keyword shortlist needed)",
      out["mode"] == "all" and not shortlist_used)
check("AnKing notes missing from the user's AnKing deck are dropped (99 isn't there)",
      all(m["note_id"] != 99 for x in r for m in x["matches"]) and r[1]["matches"][0]["note_id"] == 12)
check("systems come from the bundled index", r[0]["matches"][0]["system"] == "Cardio")
check("big decks go in batches", len(sc.search_requests(["x"] * (sc.MAX_QUERIES + 1))) == 2)
srv2.shutdown()
try:
    sc.apply(lexical, bodies, [{"results": [[[7, 0.9]], [], []]}])
    check("an answer naming a candidate that wasn't sent is refused", False)
except sc.SapbertError:
    check("an answer naming a candidate that wasn't sent is refused", True)

old = sc.MAX_QUERIES
sc.MAX_QUERIES = 2
big = sc.build_requests(your, lexical, anking_text)
sc.MAX_QUERIES = old
check("big decks go in batches under the service's limits",
      [b["_cards"] for b in big] == [[0, 1], [2]] and big[1]["candidates"] == [])
s = sc.summary(your, r, out["selection"], anking_text, lambda t, n: t[:n], limit=2)
check("summary: per-card best notes, paged", len(s["items"]) == 2 and s["next_offset"] == 2
      and s["items"][0]["best_anking"][0]["note_id"] == 11)

print("== reranker (MedCPT cross-encoder) on the service")
def fake_cross(pairs):
    """Stand-in cross-encoder: shared words, scaled like MedCPT's logits."""
    return np.array([len(set(a.lower().split()) & set(b.lower().split())) * 3.0 - 4 for a, b in pairs],
                    dtype=np.float32)
rr_body = {"rerank": "medcpt", "queries": ["lithium nephrogenic diabetes insipidus", "<img src=x.png>"],
           "candidates": ["krebs cycle", "lithium causes nephrogenic diabetes insipidus"], "shortlist": [[0, 1], [1]]}
got = app.match(rr_body, fake_embed, None, fake_cross)
check("rerank: one score per shortlisted pair, in shortlist order",
      [j for j, _ in got["results"][0]] == [0, 1] and got["results"][0][1][1] > got["results"][0][0][1])
check("rerank: an image-only card gets no scores", got["results"][1] == [])
for bad in ({**rr_body, "shortlist": None}, {**rr_body, "rerank": "other"}, {**rr_body, "shortlist": [[5], []]}):
    try:
        app.match({k: v for k, v in bad.items() if v is not None}, fake_embed, None, fake_cross)
        check(f"rerank: refuses {sorted(bad)}", False)
    except app.BadRequest:
        check("rerank: refuses a request without a shortlist, another model, or a bad index", True)
old_max = app.MAX_PAIRS
app.MAX_PAIRS = 1
try:
    app.match(rr_body, fake_embed, None, fake_cross)
    check("rerank: too many pairs in one request is refused", False)
except app.BadRequest:
    check("rerank: too many pairs in one request is refused", True)
app.MAX_PAIRS = old_max
try:
    app.match(rr_body, fake_embed, None, None)
    check("a server without the reranker says so", False)
except app.NoReranker:
    check("a server without the reranker says so", True)
srv4 = ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(fake_embed, "", None, fake_cross))
threading.Thread(target=srv4.serve_forever, daemon=True).start()
url4 = f"http://127.0.0.1:{srv4.server_address[1]}"
with urllib.request.urlopen(url4 + "/health") as r:
    check("health names the reranker", json.loads(r.read())["reranker"] == app.RERANK_MODEL)
check("rerank over HTTP", sc.post(url4, "", rr_body)["results"] == got["results"])
srv4.shutdown()
srv5 = ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(fake_embed, "", None))
threading.Thread(target=srv5.serve_forever, daemon=True).start()
url5 = f"http://127.0.0.1:{srv5.server_address[1]}"
with urllib.request.urlopen(url5 + "/health") as r:
    check("health: no reranker = empty name", json.loads(r.read())["reranker"] == "")
try:
    sc.post(url5, "", rr_body)
    check("no reranker: HTTP 409, which the add-on recognises", False)
except sc.SapbertError as e:
    check("no reranker: HTTP 409, which the add-on recognises", e.status == 409)
srv5.shutdown()
check("the reranker model is built into the service image",
      "--medcpt" in open(os.path.join(ROOT, "sapbert_server", "Dockerfile")).read())

print("== add-on: match chance")
def m_(nid, cos, med=None):
    d = {"note_id": nid, "score": cos, "lexical": None, "system": "S", "tagged": False}
    if med is not None:
        d["medcpt"] = med
    return d
mc = sc.match_chance([{"matches": [m_(1, 0.80, 12.0), m_(2, 0.80, -6.0), m_(3, 0.79, 11.0)]}], True)[0]["matches"]
chance = {m["note_id"]: m["score"] for m in mc}
check("the cross-encoder separates two AnKing cards SapBERT scores the same (one kept, one not)",
      mc[0]["note_id"] == 1 and chance[2] < sc.MIN_SCORE < chance[1])
check("the SapBERT cosine and MedCPT score stay on each match", mc[0]["sapbert"] == 0.80 and mc[0]["medcpt"] == 12.0)
check("matches come back best match chance first", [m["score"] for m in mc] == sorted([m["score"] for m in mc], reverse=True))
five = [{"matches": [m_(n, 0.86 - n * 0.005, 12.0 - n * 0.2) for n in range(1, 6)]}]
check("no 'top 3' limit: a card with five strong matches keeps all five",
      sc.select(sc.match_chance(five, True))["per_card"] == [[1, 2, 3, 4, 5]])
low = [{"matches": [m_(1, 0.66, 13.0), m_(2, 0.64, -6.0)]}]
check("a reworded true match below SapBERT 0.70 is kept when the cross-encoder agrees",
      sc.select(sc.match_chance(low, True))["per_card"] == [[1]])
hub = [{"matches": [m_(7, 0.80, 8.0)]}, {"matches": [m_(7, 0.80, 2.0)]}]
h = sc.match_chance(hub, True)
check("an AnKing note fitting two cards scores higher with the card it is closest to (mutual best match)",
      h[0]["matches"][0]["score"] > h[1]["matches"][0]["score"])
deep = [{"matches": [m_(n, 0.9 - n * 0.001) for n in range(30)]}]
check("only each card's top RERANK_DEPTH matches get a match chance", len(sc.match_chance(deep, False)[0]["matches"]) == sc.RERANK_DEPTH)
check("without the reranker, a SapBERT-only match chance (0-1) is used",
      0 < sc.match_chance([{"matches": [m_(1, 0.85)]}], False)[0]["matches"][0]["score"] < 1)
check("a pair the cross-encoder couldn't read counts as not the same fact",
      sc.match_chance([{"matches": [m_(1, 0.85, 12.0), m_(2, 0.85)]}], True)[0]["matches"][1]["score"] < 0.1)

print("== add-on: search -> rerank -> match chance")
your2 = ["lithium causes nephrogenic diabetes insipidus", "digoxin inhibits the na k atpase"]
index2 = app.AnkingIndex(np.array(ak_ids), fake_embed(ak_texts).astype(np.float16), "test index")
ak_text2 = dict(zip(ak_ids, ak_texts))
sent2 = []
def full_service(b):
    sent2.append(b)
    return app.match(json.loads(sc.wire(b)), fake_embed, index2, fake_cross)
seen_progress = []
out2 = sc.run(your2, ak_text2, full_service, lambda: 1 / 0, progress=lambda d, t: seen_progress.append((d, t)))
rr = [b for b in sent2 if b.get("rerank")]
check("one search request, then one rerank request with the AnKing text of each card's top matches",
      len(sent2) == 2 and len(rr) == 1 and set(rr[0]["candidates"]) <= set(ak_texts) and rr[0]["top_k"] == sc.RERANK_DEPTH)
check("the bookkeeping isn't sent with rerank requests either", not any(k.startswith("_") for k in json.loads(sc.wire(rr[0]))))
check("reranked results carry the MedCPT score and a match chance", out2["reranked"] and out2["rerank_note"] == ""
      and all("medcpt" in m and 0 <= m["score"] <= 1 for x in out2["results"] for m in x["matches"]))
check("the best match chance for the lithium card is a lithium note", out2["results"][0]["matches"][0]["note_id"] in (12, 99))
check("progress counts every request and ends at the total", seen_progress[-1][0] == seen_progress[-1][1] == 2)
def old_service(b):  # deployed before the reranker: 409 for rerank
    if b.get("rerank"):
        raise sc.SapbertError("no reranker", 409)
    return app.match(json.loads(sc.wire(b)), fake_embed, index2)
out3 = sc.run(your2, ak_text2, old_service, lambda: 1 / 0)
check("a service without the reranker: SapBERT-only match chance, and the window is told why",
      not out3["reranked"] and "MedCPT" in out3["rerank_note"] and out3["results"][0]["matches"]
      and all("medcpt" not in m for x in out3["results"] for m in x["matches"]))
def flaky_rerank(b):
    if b.get("rerank"):
        raise sc.SapbertError("Couldn't reach the SapBERT service (timed out).")
    return app.match(json.loads(sc.wire(b)), fake_embed, index2)
out4 = sc.run(your2, ak_text2, flaky_rerank, lambda: 1 / 0)
check("a failed rerank doesn't lose the search: SapBERT-only match chance", not out4["reranked"] and "timed out" in out4["rerank_note"])
check("rerank batches stay small enough for one vCPU", sc.RERANK_QUERIES * sc.RERANK_DEPTH <= app.MAX_PAIRS
      and len(sc.rerank_requests(["x"] * (sc.RERANK_QUERIES + 1), [{"matches": [m_(11, 0.9)]}] * (sc.RERANK_QUERIES + 1),
                                 {11: "t"})) == 2)

print("== add-on: tag search (AnKing notes the whole-AnKing search missed)")
# A made-up AnKing: 400 notes, every one under the deck root, 40 per branch AKROOT::Bk, 10 per leaf AKROOT::Bk::Lj. Each note
# has its own rare word wN and shares common words. Nothing here depends on what AnKing calls its tags.
AKROOT = "#AK_Step1_v12"
syn_text = {n: f"common words here w{n} branch{n // 40}" for n in range(400)}
syn_tags = {n: [f"{AKROOT}::B{n // 40}::L{n // 10}"] for n in range(400)}
check("a tag and every tag above it are groups", sc.tag_paths("A::B::C") == ["A", "A::B", "A::B::C"])
groups = sc._note_groups(syn_tags, {})
check("a tag on (nearly) every note is too broad to say anything", AKROOT not in groups or len(groups[AKROOT]) <= sc.TAG_GROUP_MAX)
# The deck's cards: their search hits all sit in branch B3 (notes 120-159), except card 4, whose search found nothing.
deck_cards = [f"card about w{n}" for n in (121, 131, 141, 151)] + ["card about w125 and w399"]
first = [{"matches": [{"note_id": n, "score": 0.8}, {"note_id": n + 1, "score": 0.7}]} for n in (121, 131, 141, 151)]
first.append({"matches": []})
deck_g, card_g = sc.relevant_groups(first, groups, 400)
check("the deck's tags: the branch its matches share (not a leaf only one card hit, not the root)",
      f"{AKROOT}::B3" in deck_g and f"{AKROOT}::B3::L12" not in deck_g and AKROOT not in deck_g)
check("a card's own tags: the leaf its best hits share", f"{AKROOT}::B3::L12" in card_g[0])
cands = sc.tag_candidates(deck_cards, first, syn_tags, syn_text)
check("a card the search found nothing for gets the note under the deck's tags that shares its rare word",
      cands[4][:1] == [125])
check("... but not a note sharing a rare word outside the deck's tags", 399 not in cands[4])
check("notes a card already has aren't searched again", not {121, 122} & set(cands[0]))
check("common words (on more than TAG_WORD_SHARE of AnKing) pull nothing in",
      sc.tag_candidates(["common words here"], [{"matches": []}] + first[:4], syn_tags, syn_text)[0] == [])
sys_only = sc.tag_candidates(deck_cards, first, {}, syn_text, {n: f"S{n // 100}" for n in range(400)})
check("without tags, the deck's AnKing systems are used the same way", 125 in sys_only[4] and 399 not in sys_only[4])
many_text = {n: f"common words here w{n} branch{n // 40}" for n in range(160)}
many_tags = {n: [f"{AKROOT}::B{n // 40}::L{n // 10}"] for n in range(160)}
check("tag candidates are capped per card", len(sc.tag_candidates(
      [" ".join(f"w{n}" for n in range(120, 160))], [{"matches": []}] + first[:4], many_tags, many_text)[0])
      == sc.TAG_CANDIDATES)
# Through the service: the index there holds none of the notes (another AnKing version), so only the tag search finds any.
syn_index = app.AnkingIndex(np.array([9999]), fake_embed(["unrelated text"]).astype(np.float16), "other version")
sent_t = []
def syn_service(b):
    sent_t.append(b)
    if b.get("search"):  # the deck's first hits, as the search would give them on the user's own deck
        return {"results": [[[n, 0.8], [n + 1, 0.7]] for n in (121, 131, 141, 151)][:len(b["queries"])]
                + [[] for _ in b["queries"][4:]]}
    return app.match(json.loads(sc.wire(b)), fake_embed, syn_index, fake_cross)
prog = []
tag_run = sc.run(deck_cards, syn_text, syn_service, lambda: 1 / 0, progress=lambda d, t: prog.append((d, t)),
                 anking_tags=syn_tags)
ms4 = {m["note_id"]: m for m in tag_run["results"][4]["matches"]}
check("tag-found notes are scored by SapBERT, read by the cross-encoder and get a match chance",
      125 in ms4 and ms4[125]["found_by"] == "tags" and "medcpt" in ms4[125] and 0 <= ms4[125]["score"] <= 1)
tb = [b for b in sent_t if not b.get("search") and not b.get("rerank")]
check("tag requests carry only cards with candidates and only those notes' text, no bookkeeping",
      tb and all(set(b["candidates"]) <= set(syn_text.values()) for b in tb)
      and not any(k.startswith("_") for b in tb for k in json.loads(sc.wire(b))))
check("progress counts the tag requests too", prog[-1][0] == prog[-1][1] == 1 + len(tb) + 1)
check("without AnKing tags, nothing extra is asked", (sent_t.clear(), sc.run(deck_cards, syn_text, syn_service,
      lambda: 1 / 0))[1]["tag_found"] == 0 and not [b for b in sent_t if not b.get("search") and not b.get("rerank")])
low_tag = [{"matches": [{"note_id": n, "score": 0.9 - n * 0.01} for n in range(12)]}]
merged = sc.apply_tags(low_tag, [{"_cards": [0], "_ids": [77, 78, 79, 80]}],
                       [{"results": [[[0, 0.2], [1, 0.3], [2, 0.1], [3, 0.05]]]}])[0]["matches"]
check("the best TAG_SLOTS tag-found notes are moved into the cross-encoder's top RERANK_DEPTH even when SapBERT ranks "
      "them low", {m["note_id"] for m in merged[:sc.RERANK_DEPTH]} >= {77, 78, 79}
      and merged[sc.RERANK_DEPTH:][0]["note_id"] != 80 and len(merged) == 16)
def tag_fails(b):
    if not b.get("search") and not b.get("rerank"):
        raise sc.SapbertError("Couldn't reach the SapBERT service (timed out).")
    return syn_service(b)
kept = sc.run(deck_cards, syn_text, tag_fails, lambda: 1 / 0, anking_tags=syn_tags)
check("a failed tag search keeps the search results and says why",
      "timed out" in kept["tag_note"] and all(not m.get("found_by") for r in kept["results"] for m in r["matches"])
      and any(r["matches"] for r in kept["results"]))

print("== release")
import re as _re
_files = _re.search(r"ADDON_FILES = \[(.*?)\]", open(os.path.join(ROOT, "scripts", "package.py")).read(), _re.S).group(1)
check("the release build includes sapbert_client.py (tools.py imports it)", '"sapbert_client.py"' in _files)
check("the server (Cloudflare only) stays out of the add-on", "sapbert_server" not in _files)

model_dir = os.environ.get("SAPBERT_MODEL_DIR")
if model_dir:
    print("== real SapBERT")
    embed = app.Embedder(model_dir)
    query = "Digoxin increases cardiac contractility by inhibiting the Na+/K+ ATPase"
    cands = ["Cardiac glycosides like digoxin block the sodium-potassium pump, raising intracellular calcium",
             "Digoxin toxicity presents with blurry yellow vision and hyperkalemia",
             "Furosemide inhibits the Na-K-2Cl cotransporter in the thick ascending limb",
             "Ouabain is a plant toxin"]
    res = app.match({"queries": [query], "candidates": cands, "top_k": 4}, embed)["results"][0]
    print("   ", res)
    check("real SapBERT: the reworded fact ranks first", res[0][0] == 0)
    vec = embed(["myocardial infarction", "heart attack", "kidney stone"])
    check("real SapBERT: synonyms are closer than unrelated terms",
          float(vec[0] @ vec[1]) > float(vec[0] @ vec[2]))
else:
    print("(set SAPBERT_MODEL_DIR to also test the real model)")

print("== an answer that doesn't fit its request is refused, whichever step asked")
one = [{"matches": [{"note_id": 77, "score": 0.5}]}]
req = {"_cards": [0], "_ids": [77]}
steps = {"shortlist": lambda r: sc.apply(one, [req], [r]), "rerank": lambda r: sc.apply_rerank(one, [req], [r]),
         "tags": lambda r: sc.apply_tags(one, [req], [r]), "search": lambda r: sc.apply_search(1, [req], [r], {77: "x"}, {})}
for step, run_step in steps.items():
    bad = [None, {}, {"results": []}, {"results": [[], []]}]
    if step != "search":   # its rows hold note ids, not candidate indices
        bad += [{"results": [[[1, 0.9]]]}, {"results": [[[-1, 0.9]]]}, {"results": [[["0", 0.9]]]}]
    refused = 0
    for answer in bad:
        try:
            run_step(answer)
        except sc.SapbertError as e:
            refused += "doesn't fit the request" in str(e)
    check(f"{step}: refused ({refused} of {len(bad)})", refused == len(bad))
check("... and one that fits is used", sc.apply_rerank(one, [req], [{"results": [[[0, 1.5]]]}])[0]["matches"][0]["medcpt"] == 1.5)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
