"""The relay's store of AnKing finder feedback (relay/src/index.js, Feedback), run for real with `wrangler dev`: the
limit on stored batches, collecting and deleting them, and a store from before the relay kept a count of them.

Runs a copy of relay/src/index.js with a small limit, so it can be filled. Needs Node. Run from the repo root."""
import concurrent.futures, os, re, shutil, signal, socket, subprocess, sys, tempfile, time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
http = requests.Session(); http.trust_env = False
ADMIN = {"Authorization": "Bearer test-admin-key"}
LIMIT, PAGE = 12, 5
ok = fail = 0
def check(label, cond, info=""):
    global ok, fail
    ok += bool(cond); fail += not cond
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"   {info}"))

source = open(os.path.join(ROOT, "relay", "src", "index.js"), encoding="utf-8").read()
def relay(store, **constants):
    """Start a copy of the relay with these constants changed, keeping its data in store. Returns (process, url)."""
    folder = tempfile.mkdtemp(); os.makedirs(os.path.join(folder, "src"))
    shutil.copy(os.path.join(ROOT, "relay", "wrangler.toml"), folder)
    code = source
    for name, value in constants.items():
        code, n = re.subn(rf"(?m)^const {name} = [^;]+;", f"const {name} = {value};", code)
        assert n == 1, f"relay/src/index.js has no constant {name}"
    with open(os.path.join(folder, "src", "index.js"), "w", encoding="utf-8") as f:
        f.write(code)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    proc = subprocess.Popen(["npx", "--yes", "wrangler@4.157.0", "dev", "--port", str(port), "--ip", "127.0.0.1",
                             "--persist-to", store, "--var", "FEEDBACK_ADMIN_KEY:test-admin-key"], cwd=folder,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                            env={**os.environ, "WRANGLER_SEND_METRICS": "false"})
    running.append(proc)
    url = f"http://127.0.0.1:{port}"
    for _ in range(240):
        try:
            if http.get(url + "/", timeout=2).ok: return proc, url
        except requests.RequestException: time.sleep(0.5)
    raise SystemExit("the relay didn't start (is Node installed?)")

def stop(proc):
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)   # npx and the wrangler and workerd it started
        proc.wait(timeout=30)

def register(url):
    me = http.post(url + "/api/register", timeout=20).json()
    return lambda text: requests.post(f"{url}/u/{me['id']}/agent/anking-feedback", data=text, timeout=20,
                                      headers={"Authorization": f"Bearer {me['secret']}"},
                                      proxies={"http": None, "https": None}).status_code
def collect(url):
    return http.get(url + "/api/feedback", headers=ADMIN, timeout=20).json()["batches"]
def ack(url, keys):
    return http.post(url + "/api/feedback/ack", headers=ADMIN, json={"keys": keys}, timeout=20).status_code

running, store = [], tempfile.mkdtemp()
try:
    print("== a store from before the count was kept")
    # The same relay, but keeping its count under another name: the next one finds batches and no count.
    proc, url = relay(store, FEEDBACK_COUNT_KEY='"unseen"', FEEDBACK_PAGE=PAGE)
    send = register(url)
    check("batches are stored", [send(f"old {i}\n") for i in range(LIMIT - 1)] == [201] * (LIMIT - 1))
    stop(proc)
    proc, url = relay(store, FEEDBACK_MAX_BATCHES=LIMIT, FEEDBACK_PAGE=PAGE)
    send = register(url)
    check("they are counted, over several pages: one more fits, the next is refused",
          (got := [send("new 1\n"), send("new 2\n"), send("new 3\n")]) == [201, 503, 503], got)

    print("== collecting makes room")
    page = collect(url)
    check("one page comes back, oldest first", [b["body"] for b in page] == [f"old {i}\n" for i in range(PAGE)], page)
    keys = [b["key"] for b in page]
    check("the batches are acknowledged", ack(url, keys[:2]) == 200)
    check("acknowledging them again, or keys that never existed, doesn't count twice",
          ack(url, keys[:2] + ["b:nothing", "count"]) == 200)
    check("there is room for exactly the two collected", (got := [send("a\n"), send("b\n"), send("c\n")]) == [201, 201, 503], got)

    print("== many at once")
    check("three more collected", ack(url, keys[2:]) == 200)
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        got = sorted(pool.map(send, [f"at once {i}\n" for i in range(8)]))
    check("uploads at the same moment fill it to the limit, never past it", got == [201] * 3 + [503] * 5, got)

    seen = []
    while page := collect(url):
        seen += [b["body"] for b in page]
        ack(url, [b["key"] for b in page])
        if len(seen) > 2 * LIMIT: break
    check("the Sunday job collects every batch once", len(seen) == len(set(seen)) == LIMIT and "new 1\n" in seen, seen)
    check("... and the emptied store takes new ones", send("after\n") == 201 and [b["body"] for b in collect(url)] == ["after\n"])
    check("nobody else can read them", http.get(url + "/api/feedback", timeout=20).status_code == 404)
finally:
    for p in running: stop(p)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
