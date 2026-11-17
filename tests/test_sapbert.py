"""SapBERT ranking for Find AnKing cards for a PDF (sapbert.py and pdf_finder.rerank / sapbert_matches): response
parsing, the HTTP service (a local fake), error mapping, batching, caching, the no-internet behaviour, and how the
ranked matches are cut. Needs `pip install anki aqt==<Anki version>` (for the AnKing index import). Run from the
repo root."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import http.server, importlib.util, json, math, socket, sys, threading, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pkg = types.ModuleType("claude_anki_mcp"); pkg.__path__ = [ROOT]; sys.modules["claude_anki_mcp"] = pkg
spec = importlib.util.spec_from_file_location("claude_anki_mcp.pdf_finder", os.path.join(ROOT, "pdf_finder.py"))
pf = importlib.util.module_from_spec(spec); sys.modules[spec.name] = pf; spec.loader.exec_module(pf)
sb = sys.modules["claude_anki_mcp.sapbert"]
af = sys.modules["claude_anki_mcp.anking_finder"]

ok = fail = 0
def check(label, cond):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label)

def raises(exc, func, *a):
    try:
        func(*a)
    except exc as e:
        return e
    except Exception as e:  # noqa: BLE001
        print("   wrong exception:", type(e).__name__, e)
        return None
    return None

print("== parsing the service's answer")
check("flat vector", sb.cls_vector([1, 2.5]) == [1.0, 2.5])
check("per-token matrix gives the first ([CLS]) row", sb.cls_vector([[1, 2], [3, 4]]) == [1.0, 2.0])
check("batch-wrapped matrix too", sb.cls_vector([[[1, 2], [3, 4]]]) == [1.0, 2.0])
check("junk is rejected", all(isinstance(raises(ValueError, sb.cls_vector, x), ValueError)
                              for x in ([], "x", None, ["a"], [[]], {"a": 1})))
check("one vector per text", sb.parse_response([[1], [2]], 2) == [[1.0], [2.0]])
check("wrong count is rejected", isinstance(raises(ValueError, sb.parse_response, [[1]], 2), ValueError))
err = raises(ValueError, sb.parse_response, {"error": "Model is loading"}, 1)
check("an error object surfaces the service's message", err is not None and "Model is loading" in str(err))

print("== cosine similarity")
check("identical direction is 1, orthogonal 0, opposite -1",
      abs(sb.cosine([1, 2], [2, 4]) - 1) < 1e-9 and sb.cosine([1, 0], [0, 1]) == 0 and abs(sb.cosine([1, 0], [-1, 0]) + 1) < 1e-9)
check("45 degrees", abs(sb.cosine([1, 0], [1, 1]) - math.sqrt(0.5)) < 1e-9)
check("a zero vector gives 0, not an error", sb.cosine([0, 0], [1, 1]) == 0.0)

print("== the HTTP service (local fake)")
log: list[dict] = []
mode = {"status": 200, "body": None}
class Fake(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        log.append({"inputs": body["inputs"], "auth": self.headers.get("Authorization"), "options": body.get("options"),
                    "type": self.headers.get("Content-Type")})
        out = mode["body"] if mode["body"] is not None else [[[float(len(t)), 1.0]] for t in body["inputs"]]
        data = json.dumps(out).encode()
        self.send_response(mode["status"]); self.send_header("Content-Length", str(len(data))); self.end_headers()
        self.wfile.write(data)
    def log_message(self, *a): pass
server = http.server.HTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=server.serve_forever, daemon=True).start()
port = server.server_address[1]
conf = {"sapbert_url": f"http://127.0.0.1:{port}/embed", "sapbert_token": ""}
sb._config = lambda: conf
def fresh():
    sb._cache.clear(); log.clear(); mode.update(status=200, body=None)

fresh()
check("default endpoint is Hugging Face's SapBERT when none is set", (lambda c: (setattr(sb, "_config", lambda: {}),
      sb.endpoint())[1])(None) == sb.DEFAULT_URL and "SapBERT-from-PubMedBERT-fulltext" in sb.DEFAULT_URL)
sb._config = lambda: conf
check("sapbert_url overrides the endpoint", sb.endpoint() == conf["sapbert_url"])
check("it can reach the service host", sb.require_online() is None)
v = sb.embed(["abc", "de"])
check("embed returns one [CLS] vector per text, in order", v == [[3.0, 1.0], [2.0, 1.0]])
check("the request says to wait for the model, and sends JSON", log[0]["options"] == {"wait_for_model": True}
      and log[0]["type"] == "application/json")
check("no token: no Authorization header", log[0]["auth"] is None)
conf["sapbert_token"] = "hf_secret"; sb._cache.clear(); log.clear()
sb.embed(["abc"])
check("sapbert_token is sent as a Bearer token", log[0]["auth"] == "Bearer hf_secret")
conf["sapbert_token"] = ""

fresh()
texts = [f"text {i}" for i in range(sb.BATCH * 2 + 5)]
vecs = sb.embed(texts)
check("texts go out in batches of BATCH", [len(c["inputs"]) for c in log] == [sb.BATCH, sb.BATCH, 5] and len(vecs) == len(texts))
before = len(log)
sb.embed(texts)
check("texts already embedded aren't sent again", len(log) == before)
fresh()
sb.embed(["same", "same", "same"])
check("repeated texts in one call are sent once", log[0]["inputs"] == ["same"])
fresh()
sb.embed(["x" * (sb.MAX_CHARS + 500)])
check("very long text is cut before it's sent", len(log[0]["inputs"][0]) == sb.MAX_CHARS)
fresh()
steps = []
sb.embed([f"t{i}" for i in range(sb.BATCH + 1)], lambda d, t: steps.append((d, t)))
check("progress reports done/total after each batch", steps == [(sb.BATCH, sb.BATCH + 1), (sb.BATCH + 1, sb.BATCH + 1)])
fresh()
check("embedding nothing sends nothing", sb.embed([]) == [] and not log)

print("== service errors")
for code, kind in ((401, ValueError), (403, ValueError), (400, ValueError), (429, sb.OfflineError), (503, sb.OfflineError)):
    fresh(); mode.update(status=code, body={"error": "x"})
    e = raises(kind, sb.embed, ["a"])
    check(f"HTTP {code} -> {kind.__name__}", e is not None and (kind is not ValueError or not isinstance(e, sb.OfflineError)))
fresh(); mode.update(status=401, body={"error": "bad"})
check("a refused token says to set sapbert_token", "sapbert_token" in str(raises(ValueError, sb.embed, ["a"])))
fresh(); mode["body"] = [[1.0]]
check("a wrong-sized answer is an error, not silently misaligned", isinstance(raises(ValueError, sb.embed, ["a", "b"]), ValueError))
check("nothing is cached from a failed call", not sb._cache)

print("== no internet")
server.shutdown(); server.server_close()
fresh()
check("the connection check raises OfflineError", isinstance(raises(sb.OfflineError, sb.require_online), sb.OfflineError))
e = raises(sb.OfflineError, sb.embed, ["anything"])
check("embedding raises OfflineError, never a hang or a crash", isinstance(e, sb.OfflineError))
check("OfflineError is not a ValueError (the window words them differently)", not isinstance(e, ValueError))
s = socket.socket(); s.bind(("127.0.0.1", 0)); dead = s.getsockname()[1]; s.close()
conf["sapbert_url"] = f"http://127.0.0.1:{dead}/"
check("a refused connection is OfflineError", isinstance(raises(sb.OfflineError, sb.embed, ["z"]), sb.OfflineError))
conf["sapbert_url"] = "https://no-such-host.invalid/embed"
check("an unresolvable host is OfflineError", isinstance(raises(sb.OfflineError, sb.require_online), sb.OfflineError))
check("the OFFLINE message tells the user to connect", "Wi-Fi" in pf.OFFLINE.format(why="x") and "internet" in pf.OFFLINE)

print("== ranking the shortlist")
def results(*per_passage):
    return [{"systems": ["Renal"], "routing": [], "confidence": 1, "breakdown": "", "clean_text": "", "n_main": 1,
             "matches": [{"note_id": n, "score": 0.9 - i * 0.1, "system": s, "tagged": True, "structured": 0, "jaccard": 0, "text": 0}
                         for i, (n, s) in enumerate(ms)]} for ms in per_passage]
vec = {"p0": [1, 0], "p1": [0, 1], "p2": [1, 1]}
note_vec = {"n1": [1, 0.05], "n2": [0.7, 0.7], "n3": [0, 1], "n4": [-1, 0]}
lookup = {1: "n1", 2: "n2", 3: "n3", 4: "n4"}
def fake_embed(texts, progress=None):
    if progress: progress(len(texts), len(texts))
    return [[float(x) for x in {**vec, **note_vec}[t]] for t in texts]
sb.embed = fake_embed
af.load_index()   # the real AnKing index, for select()
res = results([(2, "Renal"), (1, "Renal"), (4, "Cardio")], [(3, "Renal"), (4, "Cardio")], [(9, "Renal")])
out = pf.sapbert_matches(res, ["p0", "p1", "p2"], lookup)
ids = lambda r: [m["note_id"] for m in r["matches"]]
check("matches are reordered by SapBERT similarity, not the term score", ids(out["results"][0])[0] == 1)
check("a candidate that isn't a Step 1 AnKing note (not in lookup) is dropped", 9 not in ids(out["results"][2]) and ids(out["results"][2]) == [])
check("scores are cosines", out["results"][0]["matches"][0]["score"] > 0.99 and out["results"][1]["matches"][0]["score"] == 1.0)
check("opposite meaning is ranked last and not selected", ids(out["results"][0])[-1] == 4 and 4 not in out["selection"]["per_card"][0])
check("a passage with no candidates is unmatched", 2 in out["selection"]["unmatched"])
check("a note within the margin of the best is kept too; a poor one isn't",
      out["selection"]["per_card"][0][0] == 1 and 3 not in out["selection"]["per_card"][0])
check("best_systems counts the systems of the picked notes", out["best_systems"] == [("Renal", 2)])
old = pf.SAPBERT_MIN
pf.SAPBERT_MIN = 0.999
strict = pf.sapbert_matches(res, ["p0", "p1", "p2"], lookup)
check("a higher cutoff keeps only near-identical matches", strict["selection"]["per_card"][0] == [] or
      strict["selection"]["per_card"][0] == [1])
pf.SAPBERT_MIN = old
sent = []
sb.embed = lambda texts, progress=None: (sent.append(list(texts)), fake_embed(texts, progress))[1]
pf.sapbert_matches(res, ["p0", "p1", "p2"], lookup)
check("only passages and the shortlisted AnKing notes are sent, once each",
      sent[0] == ["p0", "p1", "p2"] and sorted(sent[1]) == ["n1", "n2", "n3", "n4"])
seen = []
pf.sapbert_matches(res, ["p0", "p1", "p2"], lookup, lambda what, d, t: seen.append(what))
check("progress names what is being embedded", seen == ["passages", "AnKing notes"])
sb.embed = lambda texts, progress=None: (_ for _ in ()).throw(sb.OfflineError("down"))
check("offline during ranking raises OfflineError to the caller",
      isinstance(raises(sb.OfflineError, pf.sapbert_matches, res, ["p0", "p1", "p2"], lookup), sb.OfflineError))

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
