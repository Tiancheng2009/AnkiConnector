"""scripts/sapbert_local_check.py and "test locally before Cloudflare, by default": offline, no Docker.

- The script refuses-without-key check uses /match (the container's /health answers without a key on purpose).
- The script's pure helpers (container_size, judge_health, judge_match, judge_rerank, judge_anking) pass good answers
  and name the problem in bad ones; container_size reads the real sapbert_server/wrangler.toml, and the size it finds
  matches the Dockerfile's THREADS and MEMORY_LIMIT_MB (the local run and Cloudflare must see the same container).
- Deploy SapBERT (deploy-sapbert.yml) checks the image on the runner BEFORE `wrangler deploy`, and writes BUILD there.
- Deploy relay (deploy-relay.yml) runs the relay's suites against `wrangler dev` BEFORE deploying, not against the live
  relay.
- The SapBERT image check (sapbert-image-check.yml) runs on a push that changes sapbert_server/, never on main, and runs
  the script.
- Preview relay (preview-relay.yml) is manual only, tests against `wrangler dev` before `wrangler preview` creates
  anything, uses deploy-relay.yml's wrangler pin, runs the live test against the Preview's own URL with the input's
  IMAGE_MB, and always deletes the Preview it made (same name). The relay's wrangler.toml [previews] block repeats every
  Durable Object binding (Previews don't inherit them), and the create step's URL extractor reads wrangler's ndjson.
Run from the repo root: python tests/test_sapbert_local_check.py"""
import importlib.util, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("sapbert_local_check", os.path.join(ROOT, "scripts/sapbert_local_check.py"))
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    print(("  ok   " if ok else "FAIL ") + name + ("" if ok else f"  {str(detail)[:300]}"))
    passed += bool(ok); failed += (not ok)


def read(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


# --- container_size -----------------------------------------------------------------------------------------------
toml = read("sapbert_server/wrangler.toml")
vcpu, mem = lc.container_size(toml)
check("container_size reads the real wrangler.toml", isinstance(vcpu, int) and isinstance(mem, int) and vcpu >= 1
      and mem >= 1024, (vcpu, mem))
docker = read("sapbert_server/Dockerfile")
threads = re.search(r"\bTHREADS=(\d+)", docker)
limit = re.search(r"\bMEMORY_LIMIT_MB=(\d+)", docker)
check("Dockerfile THREADS = wrangler.toml vcpu", threads and int(threads.group(1)) == vcpu,
      (threads and threads.group(1), vcpu))
check("Dockerfile MEMORY_LIMIT_MB = wrangler.toml memory_mib", limit and int(limit.group(1)) == mem,
      (limit and limit.group(1), mem))
omp = re.search(r"\bOMP_NUM_THREADS=(\d+)", docker)
check("Dockerfile OMP_NUM_THREADS = vcpu too", omp is None or int(omp.group(1)) == vcpu, omp and omp.group(1))
check("container_size: any field order and spacing",
      lc.container_size('instance_type = {memory_mib=6144,  disk_mb = 4000, vcpu=2}') == (2, 6144))
try:
    lc.container_size('instance_type = "standard-1"')
    check("container_size: a named instance type (no vcpu/memory) is an error, not a guess", False)
except ValueError:
    check("container_size: a named instance type (no vcpu/memory) is an error, not a guess", True)
try:
    lc.container_size("")
    check("container_size: no instance_type is an error", False)
except ValueError:
    check("container_size: no instance_type is an error", True)
try:
    lc.container_size("instance_type = { vcpu = 1, disk_mb = 4000 }")
    check("container_size: missing memory_mib is an error", False)
except (KeyError, ValueError):
    check("container_size: missing memory_mib is an error", True)

# --- judge_health ---------------------------------------------------------------------------------------------------
GOOD = {"ok": True, "build": "abc123", "reranker": "MedCPT-Cross-Encoder", "cpus": {"threads": 1, "usable": 1},
        "memory_mb": {"peak": 700}}
check("judge_health: a good /health has no problems", lc.judge_health(GOOD, "abc123", 3072) == [],
      lc.judge_health(GOOD, "abc123", 3072))
check("judge_health: no build to compare (local run without BUILD) is fine", lc.judge_health(GOOD, "", 3072) == [])
check("judge_health: no memory size given skips the memory check",
      lc.judge_health({**GOOD, "memory_mb": {"peak": 10**6}}, "abc123", 0) == [])


def one(h, needle, build="abc123", mem=3072):
    p = lc.judge_health(h, build, mem)
    return len(p) == 1 and needle in p[0], p


for label, h, needle, kw in [
        ("not ok", {**GOOD, "ok": False}, "not ok", {}),
        ("another build answers", {**GOOD, "build": "old"}, "build", {}),
        ("no reranker", {**GOOD, "reranker": None}, "MedCPT", {}),
        ("reranker missing entirely", {k: v for k, v in GOOD.items() if k != "reranker"}, "MedCPT", {}),
        ("a different reranker", {**GOOD, "reranker": "bge"}, "MedCPT", {}),
        ("more threads than usable CPUs", {**GOOD, "cpus": {"threads": 4, "usable": 1}}, "THREADS", {}),
        ("no cpus report", {**GOOD, "cpus": {}}, "THREADS", {}),
        ("memory at 80%", {**GOOD, "memory_mb": {"peak": int(0.8 * 3072) + 1}}, "80%", {}),
        ("memory exactly 80%", {**GOOD, "memory_mb": {"peak": 0.8 * 3072}}, "80%", {}),
]:
    ok, p = one(h, needle, **kw)
    check(f"judge_health: {label} is the one problem", ok, p)
check("judge_health: just under 80% is fine", lc.judge_health({**GOOD, "memory_mb": {"peak": 2457}}, "abc123", 3072) == [])
check("judge_health: an empty answer lists every problem", len(lc.judge_health({}, "abc123", 3072)) >= 4,
      lc.judge_health({}, "abc123", 3072))

# --- judge_match / judge_rerank / judge_anking ----------------------------------------------------------------------
check("judge_match: reworded fact (0) first is fine", lc.judge_match({"results": [[[0, 0.9], [1, 0.5]]]}) == [])
check("judge_match: another candidate first is a problem",
      len(lc.judge_match({"results": [[[2, 0.9], [0, 0.8]]]})) == 1)
for bad in ({}, {"results": []}, {"results": [[]]}, {"error": "unauthorized"}, {"results": None}):
    p = lc.judge_match(bad)
    check(f"judge_match: malformed answer {bad} is a problem, not a crash", len(p) == 1 and "/match answered" in p[0], p)

check("judge_rerank: true pair (0) highest is fine",
      lc.judge_rerank({"results": [[[1, 0.2], [0, 0.97], [2, 0.1]]]}) == [])
check("judge_rerank: another pair highest is a problem",
      len(lc.judge_rerank({"results": [[[0, 0.2], [3, 0.9]]]})) == 1)
check("judge_rerank: no scores is a problem", len(lc.judge_rerank({"results": [[]]})) == 1)
for bad in ({}, {"results": [[1, 2, 3]]}, {"results": "x"}):
    p = lc.judge_rerank(bad)
    check(f"judge_rerank: malformed answer {bad} is a problem, not a crash", len(p) == 1, p)

check("judge_anking: an AnKing note id with a cosine score is fine",
      lc.judge_anking({"results": [[[1530000000123, 0.83]]]}) == [])
check("judge_anking: score 1.0 (float rounding) is fine", lc.judge_anking({"results": [[[1530000000123, 1.0]]]}) == [])
for label, res in [("a small id (an index, not a note id)", {"results": [[[3, 0.8]]]}),
                   ("a string id", {"results": [[["1530000000123", 0.8]]]}),
                   ("score 0", {"results": [[[1530000000123, 0.0]]]}),
                   ("score above 1", {"results": [[[1530000000123, 1.5]]]}),
                   ("no results", {"results": [[]]}), ("an error", {"error": "no index"}),
                   ("not a pair", {"results": [[[1530000000123]]]})]:
    p = lc.judge_anking(res)
    check(f"judge_anking: {label} is a problem", len(p) == 1, p)

# --- the script's own checks match the service ----------------------------------------------------------------------
src = read("scripts/sapbert_local_check.py")
check("the local run gets wrangler.toml's size (--cpus / --memory)", "--cpus=" in src and "--memory=" in src)
check("the refusal check POSTs /match without the key (the container's /health is open on purpose)",
      re.search(r'call\(url \+ "/match", None, \{', src) and "== 401" in src
      and not re.search(r'call\(url \+ "/health", None', src))
check("the local run uses a fresh random key", "SAPBERT_KEY=" in src and "secrets.token_hex" in src)
check("the local run is reachable only from this computer (127.0.0.1)", "127.0.0.1:{port}:8080" in src)
check("the check query and candidates: the reworded fact is candidate 0",
      "digoxin" in lc.CANDIDATES[0].lower() and "pump" in lc.CANDIDATES[0] and len(lc.CANDIDATES) >= 3)

# --- workflows: local first -----------------------------------------------------------------------------------------


def steps(rel):
    """The workflow's steps as text blocks, in order (no YAML library on the stock runner)."""
    text = read(rel)
    body = text[text.index("    steps:"):]
    return [b for b in re.split(r"(?m)^(?=      - )", body)[1:]]


def first(blocks, pattern):
    return next((i for i, b in enumerate(blocks) if re.search(pattern, b)), None)


sap = steps(".github/workflows/deploy-sapbert.yml")
local = first(sap, r"python scripts/sapbert_local_check\.py")
deploy = first(sap, r"wrangler@[\d.]+ deploy\b")
check("deploy-sapbert.yml: has the local check step and the deploy step", local is not None and deploy is not None,
      (local, deploy))
check("deploy-sapbert.yml: the local check comes before `wrangler deploy`",
      local is not None and deploy is not None and local < deploy, (local, deploy))
check("deploy-sapbert.yml: no container work (retire / deploy) before the local check",
      local is not None and first(sap, r"wrangler@[\d.]+ (deploy|containers)") > local)
check("deploy-sapbert.yml: the local check step writes BUILD into sapbert_server/ (stamped into the image)",
      local is not None and re.search(r"GITHUB_SHA\"?\s*>\s*sapbert_server/BUILD", sap[local]))
check("deploy-sapbert.yml: the local check isn't allowed to fail quietly",
      local is not None and "continue-on-error" not in sap[local] and "|| true" not in sap[local])
check("deploy-sapbert.yml: the index is fetched before the local check (so the whole-AnKing search is checked)",
      local is not None and (first(sap, r"anking_index\.npz") or 99) < local)

rel = steps(".github/workflows/deploy-relay.yml")
# The first step running the relay suite without RELAY_URL (the live run after the deploy sets RELAY_URL).
r_local = next((i for i, b in enumerate(rel) if re.search(r"python tests/test_remote\b", b) and "RELAY_URL" not in b),
               None)
r_sap = first(rel, r"python tests/test_sapbert_relay\b")
r_deploy = first(rel, r"wrangler@[\d.]+ deploy\b")
check("deploy-relay.yml: runs the relay suites locally and deploys",
      None not in (r_local, r_sap, r_deploy), (r_local, r_sap, r_deploy))
check("deploy-relay.yml: the local relay suite runs before the deploy",
      None not in (r_local, r_deploy) and r_local < r_deploy, (r_local, r_deploy))
check("deploy-relay.yml: the local SapBERT-relay suite runs before the deploy",
      None not in (r_sap, r_deploy) and r_sap < r_deploy, (r_sap, r_deploy))
check("deploy-relay.yml: the local tests run against wrangler dev, not a live relay (no RELAY_URL there)",
      r_local is not None and "RELAY_URL" not in rel[r_local])
py = first(rel, r"actions/setup-python")
check("deploy-relay.yml: Python is set up before the local tests", None not in (py, r_local) and py < r_local)
check("deploy-relay.yml: the local tests' packages are installed in that step",
      r_local is not None and all(p in rel[r_local] for p in ("anki==", "requests", "numpy")))
live = next((i for i, b in enumerate(rel) if re.search(r"RELAY_URL=\S+ python tests/test_remote\b", b)), None)
check("deploy-relay.yml: the live end-to-end test still runs after the deploy",
      None not in (live, r_deploy) and live > r_deploy, (live, r_deploy))

img = read(".github/workflows/sapbert-image-check.yml")
on = img[img.index("\non:"):img.index("\njobs:")]
check("sapbert-image-check.yml: runs on a push that changes sapbert_server/", re.search(r"push:", on)
      and '"sapbert_server/**"' in on)
check("sapbert-image-check.yml: ... or the script, or itself",
      '"scripts/sapbert_local_check.py"' in on and '".github/workflows/sapbert-image-check.yml"' in on)
check("sapbert-image-check.yml: never on main (Deploy SapBERT checks main)",
      re.search(r'branches-ignore:\s*\[\s*"main"\s*\]', on) and not re.search(r"(?m)^\s*branches:", on))
check("sapbert-image-check.yml: can be run on demand", "workflow_dispatch" in on)
check("sapbert-image-check.yml: needs no Cloudflare secret", "secrets." not in img and not re.search(r"wrangler@|npx[^\n]*wrangler|CLOUDFLARE_", img))
ic = steps(".github/workflows/sapbert-image-check.yml")
run = first(ic, r"python scripts/sapbert_local_check\.py")
check("sapbert-image-check.yml: runs the script", run is not None)
check("sapbert-image-check.yml: puts the index in and writes BUILD before the script",
      run is not None and (first(ic, r"cp index-data/anking_index\.npz") or 99) < run
      and re.search(r"GITHUB_SHA\"?\s*>\s*sapbert_server/BUILD", ic[run]))

# --- Preview relay: manual only, local first, always cleaned up ---------------------------------------------------
import subprocess, tempfile, tomllib

PREVIEW = ".github/workflows/preview-relay.yml"
pv_text = read(PREVIEW)
pv_on = pv_text[pv_text.index("\non:"):pv_text.index("\npermissions:" if "\npermissions:" in pv_text else "\njobs:")]
check("preview-relay.yml: started by hand only (workflow_dispatch)", "workflow_dispatch:" in pv_on)
check("preview-relay.yml: never on push, pull_request, schedule or another workflow (each run costs requests)",
      not re.search(r"(?m)^\s*(push|pull_request|pull_request_target|schedule|workflow_run|workflow_call|"
                    r"repository_dispatch)\s*:", pv_text), pv_on)
check("preview-relay.yml: has an image_mb input defaulting to 23",
      re.search(r"image_mb:[\s\S]*?default:\s*\"?23\"?", pv_on))

pv = steps(PREVIEW)
p_local = next((i for i, b in enumerate(pv) if re.search(r"python tests/test_remote\b", b) and "RELAY_URL" not in b),
               None)
p_create = first(pv, r"wrangler@[\d.]+ preview (?!delete)")
p_live = next((i for i, b in enumerate(pv) if re.search(r"RELAY_URL=\S+ python tests/test_remote\b", b)), None)
p_delete = first(pv, r"wrangler@[\d.]+ preview delete\b")
check("preview-relay.yml: has the local test, create, live test and delete steps",
      None not in (p_local, p_create, p_live, p_delete), (p_local, p_create, p_live, p_delete))
check("preview-relay.yml: the local test (no RELAY_URL: wrangler dev) runs before the Preview is created",
      None not in (p_local, p_create) and p_local < p_create, (p_local, p_create))
check("preview-relay.yml: nothing touches Cloudflare (any wrangler call) before the local test",
      p_local is not None and first(pv, r"wrangler@") > p_local)
check("preview-relay.yml: the local test isn't allowed to fail quietly",
      p_local is not None and "continue-on-error" not in pv[p_local] and "|| true" not in pv[p_local])
check("preview-relay.yml: no `wrangler deploy` anywhere (a Preview never touches production)",
      not re.search(r"wrangler@[\d.]+ deploy\b|wrangler deploy\b", pv_text))
py = first(pv, r"actions/setup-python")
check("preview-relay.yml: Python is set up before the local test", None not in (py, p_local) and py < p_local)
check("preview-relay.yml: the local test's packages are installed in that step",
      p_local is not None and all(p in pv[p_local] for p in ("anki==", "requests")))

pins = set(re.findall(r"wrangler@([\d.]+)", pv_text))
deploy_pins = set(re.findall(r"wrangler@([\d.]+)", read(".github/workflows/deploy-relay.yml")))
check("preview-relay.yml: one wrangler pin, the same as deploy-relay.yml's",
      len(pins) == 1 and pins == deploy_pins, (pins, deploy_pins))

name_env = re.search(r"PREVIEW_NAME:[ \t]*(.+?)[ \t]*$", pv_text, re.M)
check("preview-relay.yml: the Preview's name is unique per run (test-run-<run_id>)",
      name_env and name_env.group(1) == "test-run-${{ github.run_id }}", name_env and name_env.group(1))
check("preview-relay.yml: create and delete use the same name",
      None not in (p_create, p_delete) and '--name "$PREVIEW_NAME"' in pv[p_create]
      and '--name "$PREVIEW_NAME"' in pv[p_delete])
check("preview-relay.yml: the delete step runs whenever create ran, even after a failure",
      p_delete is not None and re.search(r"if:\s*always\(\)\s*&&\s*steps\.create\.outcome\s*!=\s*'skipped'",
                                         pv[p_delete]), p_delete is not None and pv[p_delete][:200])
check("preview-relay.yml: the delete step is the last step and doesn't ask for confirmation",
      p_delete == len(pv) - 1 and "--skip-confirmation" in (pv[p_delete] if p_delete is not None else ""))
check("preview-relay.yml: the create step has id: create (the delete step's condition needs it)",
      p_create is not None and re.search(r"(?m)^\s*id:\s*create\s*$", pv[p_create]))
check("preview-relay.yml: create and delete have the Cloudflare secrets",
      None not in (p_create, p_delete) and all("secrets.CLOUDFLARE_API_TOKEN" in pv[i] and
                                                  "secrets.CLOUDFLARE_ACCOUNT_ID" in pv[i] for i in (p_create, p_delete)))
check("preview-relay.yml: create and delete run in the relay folder (where its wrangler.toml is)",
      None not in (p_create, p_delete) and all(re.search(r"working-directory:\s*relay\s*$", pv[i], re.M)
                                                  for i in (p_create, p_delete)))

check("preview-relay.yml: the live test runs after the Preview is created and before it is deleted",
      None not in (p_create, p_live, p_delete) and p_create < p_live < p_delete, (p_create, p_live, p_delete))
check("preview-relay.yml: the live test uses the Preview's URL (from the create step), not a fixed address",
      p_live is not None and 'RELAY_URL="$PREVIEW_URL"' in pv[p_live]
      and p_create is not None and "PREVIEW_URL=$url" in pv[p_create] and "GITHUB_ENV" in pv[p_create])
check("preview-relay.yml: the live test's image size comes from the image_mb input",
      p_live is not None and re.search(r"IMAGE_MB:\s*\$\{\{\s*inputs\.image_mb\s*\}\}", pv[p_live]))
check("preview-relay.yml: no production relay address anywhere",
      not re.search(r"https://aiconnector-relay\.[\w.-]*workers\.dev", pv_text))
wait = first(pv, r'curl -fsS "\$PREVIEW_URL/')
check("preview-relay.yml: waits for the Preview to answer before the live test",
      None not in (wait, p_create, p_live) and p_create < wait < p_live, (p_create, wait, p_live))

# The inline URL extractor in the create step, run on sample wrangler output.
m = re.search(r"python3 -c '\n([\s\S]*?)\n\s*' \"\$RUNNER_TEMP/preview\.ndjson\"", pv[p_create] if p_create is not None else "")
check("preview-relay.yml: the create step's URL extractor is found", m)
if m:
    import textwrap
    code = textwrap.dedent(m.group(1))

    def extract(lines):
        with tempfile.NamedTemporaryFile("w", suffix=".ndjson", delete=False) as f:
            f.write("".join(l + "\n" for l in lines))
        try:
            r = subprocess.run([sys.executable, "-c", code, f.name], capture_output=True, text=True, timeout=30)
            return r.returncode, r.stdout.strip().splitlines()[-1:] or [""]
        finally:
            os.unlink(f.name)

    import json as _json
    url = "https://test-run-123-aiconnector-relay.example.workers.dev"
    rc, out = extract([_json.dumps({"type": "wrangler-session", "version": 1}),
                       _json.dumps({"type": "preview", "preview_urls": [url + "/"], "worker_name": "aiconnector-relay"})])
    check("URL extractor: reads preview_urls from a \"preview\" line, trailing / removed", rc == 0 and out == [url],
          (rc, out))
    rc, out = extract([_json.dumps({"type": "preview", "preview_urls": url})])
    check("URL extractor: a single URL string works too", rc == 0 and out == [url], (rc, out))
    rc, out = extract([_json.dumps({"type": "deploy", "deployment_urls": ["https://prod.example"]})])
    check("URL extractor: ignores a non-preview line (never picks a production URL)", rc == 0 and out == [""],
          (rc, out))
    rc, out = extract([_json.dumps({"type": "preview", "preview_urls": []})])
    check("URL extractor: no URL prints nothing (the step then fails)", rc == 0 and out == [""], (rc, out))
    check("preview-relay.yml: an empty URL fails the create step",
          re.search(r'if \[ -z "\$url" \][\s\S]*?exit 1', pv[p_create]))

# The relay's wrangler.toml: the Preview gets every Durable Object binding production has. (Named without its folder
# path, so a change to the relay's JavaScript does not select this suite; the file name alone selects it.)
RELAY_TOML = os.path.join("relay", "wrangler.toml")
with open(os.path.join(ROOT, RELAY_TOML), "rb") as f:
    wt = tomllib.load(f)
prod_do = {(b["name"], b["class_name"]) for b in wt.get("durable_objects", {}).get("bindings", [])}
prev = wt.get("previews", {})
prev_do = {(b["name"], b["class_name"]) for b in prev.get("durable_objects", {}).get("bindings", [])}
check("relay wrangler.toml: has Durable Object bindings (MAILBOX, LIMITS, FEEDBACK)",
      {"MAILBOX", "LIMITS", "FEEDBACK"} <= {n for n, _ in prod_do}, prod_do)
check("relay wrangler.toml: [previews] repeats every top-level Durable Object binding (same name and class)",
      prod_do and prod_do <= prev_do, (prod_do, prev_do))
check("relay wrangler.toml: [previews] keeps request logs off like production",
      prev.get("observability", {}).get("enabled") is False
      and wt.get("observability", {}).get("enabled") is False, prev.get("observability"))
check("relay wrangler.toml: [previews] sets no secrets or production routes",
      not any(k in prev for k in ("routes", "route", "secrets")), list(prev))

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
