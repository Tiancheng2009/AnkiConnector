"""Test the SapBERT matching image on this computer before it goes anywhere near Cloudflare.

The default way to try a change to sapbert_server/: build the same image `wrangler deploy` would build, run it in Docker
with the container's size from wrangler.toml (vcpu, memory_mib) and a throwaway key, and check what the Deploy SapBERT
workflow would otherwise only find out on Cloudflare, where every second the container is awake is billed:

- without the key /match refuses (401); /health answers, reports this build, the reranker (MedCPT) and no more model
  threads than usable CPUs, and stays under 80% of the container's memory
- real SapBERT ranks a reworded medical fact first (shortlist mode); MedCPT scores the true pair highest (rerank)
- with index/anking_index.npz in the image: the whole-AnKing search answers with AnKing note ids
- the busy check answers ({"status": true})

The Deploy SapBERT workflow runs this first and only deploys an image that passes; the SapBERT image check workflow runs
it on every push that changes sapbert_server/. Needs Docker. Run from the repo root:

    python scripts/sapbert_local_check.py               # build the image, then check it
    python scripts/sapbert_local_check.py --no-build    # check an image already built (--image, default sapbert-local)
    python scripts/sapbert_local_check.py --keep        # leave the container running afterwards (prints how to stop it)

Exit status 0 = every check passed."""
from __future__ import annotations

import argparse, json, os, re, secrets, socket, subprocess, sys, time, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "sapbert_server")

# The same facts as tests/test_sapbert.py's real-model check: the reworded one must come first.
QUERY = "Digoxin increases cardiac contractility by inhibiting the Na+/K+ ATPase"
CANDIDATES = ["Cardiac glycosides like digoxin block the sodium-potassium pump, raising intracellular calcium",
              "Digoxin toxicity presents with blurry yellow vision and hyperkalemia",
              "Furosemide inhibits the Na-K-2Cl cotransporter in the thick ascending limb",
              "Ouabain is a plant toxin"]


def container_size(wrangler_toml: str) -> tuple[int, int]:
    """(vcpu, memory_mib) of the SapbertContainer in wrangler.toml, so the local run gets the size Cloudflare gives it."""
    m = re.search(r"instance_type\s*=\s*\{([^}]*)\}", wrangler_toml)
    if not m:
        raise ValueError("wrangler.toml has no instance_type for the container")
    fields = dict(re.findall(r"(\w+)\s*=\s*(\d+)", m.group(1)))
    return int(fields["vcpu"]), int(fields["memory_mib"])


def judge_health(h: dict, build: str, memory_mib: int) -> list[str]:
    """Problems with a /health answer (empty = fine)."""
    problems = []
    if not h.get("ok"):
        problems.append("/health is not ok")
    if build and h.get("build") != build:
        problems.append(f"/health reports build {h.get('build')!r}, not this one ({build!r})")
    if not str(h.get("reranker", "")).startswith("MedCPT"):
        problems.append("no reranker (MedCPT): check the image build")
    cpus = h.get("cpus") or {}
    if not cpus or cpus.get("threads", 99) > cpus.get("usable", 0):
        problems.append(f"the models run on more threads than usable CPUs ({cpus}): set THREADS in the Dockerfile "
                        "to wrangler.toml's vcpu")
    peak = (h.get("memory_mb") or {}).get("peak", 0)
    if memory_mib and peak >= 0.8 * memory_mib:
        problems.append(f"uses {peak} MB of the container's {memory_mib} MB (80% or more)")
    return problems


def judge_match(res: dict) -> list[str]:
    try:
        first = res["results"][0][0][0]
    except (KeyError, IndexError, TypeError):
        return [f"/match answered {json.dumps(res)[:200]}"]
    return [] if first == 0 else [f"real SapBERT ranked candidate {first} first, not the reworded fact: {res['results'][0]}"]


def judge_rerank(res: dict) -> list[str]:
    try:
        scores = {i: s for i, s in res["results"][0]}
    except (KeyError, IndexError, TypeError, ValueError):
        return [f"rerank answered {json.dumps(res)[:200]}"]
    return [] if scores and max(scores, key=scores.get) == 0 else [f"MedCPT didn't score the true pair highest: {scores}"]


def judge_anking(res: dict) -> list[str]:
    try:
        nid, score = res["results"][0][0]
    except (KeyError, IndexError, TypeError, ValueError):
        return [f"whole-AnKing search answered {json.dumps(res)[:200]}"]
    return [] if isinstance(nid, int) and nid > 10**9 and 0 < score <= 1.0001 else [f"odd AnKing match {nid}, {score}"]


def call(url: str, key: str | None, body: dict | None = None, timeout: float = 180) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"content-type": "application/json",
                                          **({"authorization": f"Bearer {key}"} if key else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--image", default="sapbert-local")
    ap.add_argument("--no-build", action="store_true")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()

    vcpu, memory_mib = container_size(open(os.path.join(SERVER, "wrangler.toml"), encoding="utf-8").read())
    build = open(os.path.join(SERVER, "BUILD"), encoding="utf-8").read().strip() if os.path.exists(
        os.path.join(SERVER, "BUILD")) else ""
    has_index = os.path.exists(os.path.join(SERVER, "index", "anking_index.npz"))
    print(f"Container size from wrangler.toml: {vcpu} vCPU, {memory_mib} MiB; AnKing index: "
          f"{'yes' if has_index else 'no (shortlist and rerank only)'}; build: {build or '(none)'}", flush=True)

    if not args.no_build:
        print(f"Building {args.image} (the first build downloads SapBERT and MedCPT; later ones reuse Docker's cache)",
              flush=True)
        subprocess.run(["docker", "build", "-t", args.image, SERVER], check=True)

    key, port, name = secrets.token_hex(16), free_port(), f"sapbert-check-{secrets.token_hex(3)}"
    subprocess.run(["docker", "run", "-d", "--rm", "--name", name, "-p", f"127.0.0.1:{port}:8080",
                    f"--cpus={vcpu}", f"--memory={memory_mib}m", "-e", f"SAPBERT_KEY={key}", args.image],
                   check=True, stdout=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    problems: list[str] = []

    def check(label: str, found: list[str]) -> None:
        print(("PASS " if not found else "FAIL ") + label + "".join(f"\n     {p}" for p in found), flush=True)
        problems.extend(found)

    try:
        health = None
        for _ in range(90):
            try:
                status, health = call(url + "/health", key, timeout=5)
                if status == 200:
                    break
            except (urllib.error.URLError, OSError, ValueError):
                pass
            time.sleep(2)
        else:
            logs = subprocess.run(["docker", "logs", "--tail", "40", name], capture_output=True, text=True)
            check("the container starts", [f"no /health answer within 3 minutes\n{logs.stdout}{logs.stderr}"])
            return 1
        print("health:", json.dumps(health), flush=True)
        # /match, not /health: the container's /health is open on purpose (the Worker in front checks the key first).
        check("without the key it refuses to match", [] if call(url + "/match", None, {"queries": ["x"], "candidates":
              ["y"]})[0] == 401 else ["matched without the key"])
        check("/health: build, reranker, threads, memory", judge_health(health, build, memory_mib))
        if has_index:
            check("/health: the AnKing index is in the image", [] if health.get("anking_notes", 0) > 20000 else
                  [f"anking_notes = {health.get('anking_notes')}"])
        check("real SapBERT ranks the reworded fact first",
              judge_match(call(url + "/match", key, {"queries": [QUERY], "candidates": CANDIDATES, "top_k": 4})[1]))
        check("MedCPT scores the true pair highest",
              judge_rerank(call(url + "/match", key, {"rerank": "medcpt", "queries": [QUERY], "candidates": CANDIDATES,
                                                      "shortlist": [[0, 1, 2, 3]]})[1]))
        if has_index:
            check("whole-AnKing search answers with AnKing note ids",
                  judge_anking(call(url + "/match", key, {"queries": [QUERY], "search": "anking", "top_k": 3})[1]))
        status, st = call(url + "/match", key, {"status": True, "job": "local-check"})
        check("the busy check answers", [] if status == 200 and isinstance(st.get("busy"), bool) else
              [f"{status} {json.dumps(st)[:200]}"])
        status, health = call(url + "/health", key)
        check("memory after the checks stays under 80%", judge_health(health, build, memory_mib)[-1:] if
              any("MB of the container" in p for p in judge_health(health, build, memory_mib)) else [])
    finally:
        if args.keep:
            print(f"\nStill running at {url} (key {key}). Stop it with: docker stop {name}")
        else:
            subprocess.run(["docker", "stop", name], capture_output=True)

    print(f"\n{'All checks passed' if not problems else f'{len(problems)} problem(s)'}: "
          f"{'safe to deploy' if not problems else 'fix these before deploying'}.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
