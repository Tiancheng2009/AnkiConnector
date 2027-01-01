"""scripts/select_tests.py: a push to a branch runs only the suites relevant to what it changed, never everything.

The Daily tests workflow uses it on pushes to any branch except main (every branch with a pull request into main);
scheduled and manual runs run everything. Rule: a branch with a PR into main triggers only the relevant tests."""
import os, re, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import select_tests as st

passed = failed = 0
UNKNOWN = "brand_" + "new_module.py"   # built in pieces so no suite (this one included) names it
def check(name, ok, detail=""):
    global passed, failed
    print(("  ok   " if ok else "FAIL ") + name + ("" if ok else f"  {str(detail)[:300]}"))
    passed += bool(ok); failed += (not ok)

sidebar = st.select(["sidebar.py"])
check("a sidebar change runs the sidebar suites", {"test_sidebar", "test_sidebar_attacks", "test_real_anki"} <= set(sidebar), sidebar)
check("... and not the AnKing finder's", not any(s.startswith("test_anking") for s in sidebar), sidebar)
check("a sidebar change is far fewer than every suite", len(sidebar) <= len(st.suites()) // 2, sidebar)
check("the real-Anki driver runs the real-Anki suite", "test_real_anki" in st.select(["tests/real_anki_driver/__init__.py"]))
check("a changed test file runs itself", "test_sidebar" in st.select(["tests/test_sidebar.py"]))
deck = st.select(["deck_actions.py"])
check("a deck-list button change runs the deck suites and the sidebar suite (the sort button sends through it)",
      {"test_deck_actions", "test_real_anki_decks", "test_sidebar"} <= set(deck), deck)
paste = st.select(["sidebar_paste.js"])
check("the sidebar's page code runs the sidebar suite and the site check (which loads the same code)",
      paste != "ALL" and {"test_sidebar", "test_site_check"} <= set(paste), paste)
readme = st.select(["README.md"])
check("a README change runs the suites that check the README's words (a missed wording check fails before main)",
      readme not in ("ALL", "NONE") and {"test_install_screenshots", "test_sidebar"} <= set(readme), readme)
check("... but never everything, and not the CI suites whose test data merely names README.md",
      readme != "ALL" and not set(readme) & set(st.CI_SUITES), readme)
check("documentation nothing reads runs nothing", st.select(["docs/install/zz-unread-picture.png", "reports/zz-unread.md"]) == "NONE")
check("an agent file no suite reads runs nothing", st.select([".claude/agents/feature-test-writer.md"]) == "NONE")
check("CLAUDE.md runs the suite that checks its words", "test_playwright_compat" in st.select(["CLAUDE.md"]))
undocumented = []
st.select(["docs/install/zz-unread-picture.png"], untested=undocumented)
check("a doc nothing reads isn't listed as untested", undocumented == [], undocumented)
untested = []
check("a file nothing tests runs nothing, not everything", st.select([UNKNOWN], untested) == "NONE")
check("... and is reported as untested", untested == [UNKNOWN], untested)
wf_suites = st.select([".github/workflows/daily-tests.yml"])
check("a change to the Daily tests workflow runs only the suites that test it",
      wf_suites != "ALL" and {"test_select_tests", "test_daily_tests_must_run"} <= set(wf_suites)
      and len(wf_suites) <= 8, wf_suites)  # a handful of suites that read the workflow, never the whole tests/ folder
check("a workflow no suite tests runs nothing", st.select([".github/workflows/brand-" + "new-flow.yml"]) == "NONE")
check("a change to the selector itself runs its own suite and the pre-push hook's (which reads its output), not everything",
      st.select(["scripts/select_tests.py"]) == ["test_pre_push_hook", "test_select_tests"], st.select(["scripts/select_tests.py"]))
check("no single changed file outside the shared core runs everything",
      all(st.select([f]) != "ALL" for f in ["sidebar.py", "scripts/package.py", "relay/src/index.js",
                                             ".github/workflows/release.yml", "sapbert_server/app.py"]))
relay = st.select(["relay/src/index.js"])
check("the relay's JavaScript runs the suites that start the relay (named by its folder)",
      relay != "ALL" and {"test_remote", "test_relay_feedback"} <= set(relay) and len(relay) <= 10, relay)
check("... including the fast pieces suite for large images (relay/src/index.js and remote.py)",
      "test_remote_pieces" in relay and "test_remote_pieces" in st.select(["remote.py"]), relay)
check("... and not suites that only use the word 'relay' as a dict key", "test_diagnostics" not in relay, relay)
check("a requirements file is code, not documentation (sapbert_server/requirements.txt -> the SapBERT suites)",
      "test_sapbert" in st.select(["sapbert_server/" + "requirements.txt"]))
check("a data file runs the suites of its same-named module (sidebar_sites.json -> sidebar_sites.py)",
      "test_sidebar" in st.select(["sidebar_sites.json"]))
for f in ("head_gestures.py", "head_gestures.html", "config.json"):
    check(f"a change to {f} runs the head gestures suite", "test_head_gestures" in st.select([f]), st.select([f]))
sap = st.select(["sapbert_server/app.py"])
check("a module in a folder isn't confused with a same-named import elsewhere (`from aqt import app`)",
      "test_head_gestures" not in sap and "test_real_anki" not in sap and "test_confirm" not in sap, sap)
check("the CI self-tests don't run for an add-on change just because their test data names it",
      not set(st.CI_SUITES) & set(sidebar), sidebar)
check("a suite named only in another suite's comment isn't pulled in (test_safety's comment names test_confirm)",
      "test_safety" not in st.select(["tests/test_confirm.py"]), st.select(["tests/test_confirm.py"]))
check("a changed script runs the CI suite that tests it (wait_for_daily_tests.py -> test_daily_tests_status)",
      "test_daily_tests_status" in st.select(["scripts/wait_for_daily_tests.py"])
      and len(st.select(["scripts/wait_for_daily_tests.py"])) <= 2,
      st.select(["scripts/wait_for_daily_tests.py"]))
for f in ("scripts/package.py", "build.py"):
    check(f"a change to {f} runs the no-tests-in-the-release suite", "test_release_no_tests" in st.select([f]),
          st.select([f]))
check("a folder named as a path counts (pdf_bundle/a.js names pdf_bundle/b.js)",
      st.names_folder('x = "pdf_bundle/a.js"', "pdf_bundle/b.js"))
check("... so does os.path.join(ROOT, 'relay', ...)", st.names_folder('os.path.join(ROOT, "relay", "src")', "relay/src/index.js"))
check("... but the folder name as a plain word does not", not st.names_folder('d = {"relay": 1}', "relay/src/index.js"))
check("a quoted module name in a folder needs the folder named too ('app' alone is not sapbert_server/app.py)",
      not st.names_file('d = {"app": 1}', "sapbert_server/app.py")
      and st.names_file('d = {"app": 1}  # sapbert_server', "sapbert_server/app.py"))
finder = st.select(["anking_concept.py"])
check("a module another module imports runs the suites of the importer (anking_concept -> finder suites)",
      {"test_anking", "test_anking_revert"} <= set(finder), finder)
check("the finder's tests aren't skipped when its helper changes", "test_anking_scope" in st.select(["anking_embed.py"]))
check("a suite that builds on another suite runs when that one is chosen (test_edge builds on test_safety)",
      "test_edge" in st.select(["tests/test_safety.py"]))
# The offline matcher's evaluation script and the AnKing index run the Cram picks suite, which checks the script's
# numbers (names built in pieces so this CI suite isn't selected for them itself).
for f in ["scripts/eval_" + "anking_offline.py", "anking_bundle/" + "anking_match.py"]:
    got = st.select([f])
    check(f"{f} runs test_anking_cram", got != "ALL" and "test_anking_" + "cram" in got, got)
tools = st.select(["tools.py"])
check("a shared module (tools.py) runs the many suites that use it", len(tools) >= 20, tools)
check("a change plus a docs change is the change plus the docs' readers",
      st.select(["sidebar.py", "README.md"]) == sorted(set(sidebar) | set(readme)))
check("one untested file among known ones adds nothing", st.select(["sidebar.py", UNKNOWN]) == sidebar)
r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "select_tests.py"), "--files", UNKNOWN],
                   capture_output=True, text=True)
check("the command lists untested files on stderr, keeping stdout to suite names",
      r.stdout.strip() == "NONE" and UNKNOWN in r.stderr, r.stdout + r.stderr)
r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "select_tests.py"), "--files", "sidebar.py"],
                   capture_output=True, text=True)
check("the command prints suite names separated by spaces", r.returncode == 0 and "test_sidebar" in r.stdout.split(), r.stdout)
r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "select_tests.py"), "--base", "no-such-ref"],
                   capture_output=True, text=True, cwd=ROOT)
check("when the changes can't be worked out it prints ALL", r.stdout.strip() == "ALL", r.stdout + r.stderr)

# Testing the SapBERT image locally before Cloudflare: its script, workflows and the container's size files run its
# suite (names built in pieces so this CI suite isn't selected for them itself).
LOCAL = "test_sapbert_" + "local_check"
for f in ["scripts/sapbert_" + "local_check.py", ".github/workflows/sapbert-" + "image-check.yml",
          ".github/workflows/deploy-" + "sapbert.yml", ".github/workflows/deploy-" + "relay.yml",
          "sapbert_server/" + "wrangler.toml", "sapbert_server/" + "Dockerfile"]:
    got = st.select([f])
    check(f"{f} runs the local image check's suite", got != "ALL" and LOCAL in got, got)
check("a change to the local check script runs only its suite",
      st.select(["scripts/sapbert_" + "local_check.py"]) == [LOCAL], st.select(["scripts/sapbert_" + "local_check.py"]))
check("the service's Python alone doesn't run it (the image is checked by the image-check workflow)",
      LOCAL not in st.select(["sapbert_server/app.py"]))

wf = open(os.path.join(ROOT, ".github", "workflows", "daily-tests.yml"), encoding="utf-8").read()
check("the workflow runs on pushes to every branch except main and the cleanup lock (empty commits)",
      'branches-ignore: ["main", "codeCleaner-running"]' in wf)
check("scheduled and manual runs still run everything; pushes ask the selector",
      "want=ALL" in wf and "want=$(python scripts/select_tests.py --base origin/main)" in wf)
check("the suites are worked out once, in a select job the others use",
      "  select:" in wf and wf.count("needs.select.outputs.suites") >= 3 and wf.count("scripts/select_tests.py --base") == 1)
check("a push that needs no suite skips pre-flight and the test job",
      wf.count("needs.select.outputs.suites != 'NONE'") >= 2)
check("macOS/Windows start only when a deck suite is needed", "needs.select.outputs.desktop == 'true'" in wf)
check("... and the desktop trigger lists both deck suites and ALL",
      all('*" %s "*' % n in wf for n in ("ALL", "test_deck_actions", "test_real_anki_decks")))
check("the workflow checks out the whole history to compare with main", "fetch-depth: 0" in wf)
# The feature-test-writer agent runs the suites the daily run will pick, and treats user-facing text as tested.
agent = " ".join(open(os.path.join(ROOT, ".claude", "agents", "feature-test-writer.md"), encoding="utf-8").read().split())
check("the feature-test-writer agent runs every suite select_tests.py picks for the branch before it reports",
      "run each suite that `python scripts/select_tests.py --files <those files>` prints" in agent
      and "git diff --name-only origin/main...HEAD" in agent)
check("... and doesn't skip README, release text or UI strings as \"just docs\"",
      "Ignore pure comments/docs" not in agent and "user-facing text is not \"just docs\"" in agent
      and "the old wording of every sentence you changed or removed" in agent)
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
