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
def _watching_handler(embed, key, index=None):
    H = _orig_handler(embed, key, index)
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
def no_index_service(b):  # a service without an AnKing index: 409 for whole-AnKing search, like the real one
    if b.get("search") == "anking":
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
      sc.select(many)["per_card"] == [[1, 2, 3]] and sc.select(many, 0.85)["per_card"] == [[1, 2]]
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

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
