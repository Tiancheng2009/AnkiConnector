"""scripts/select_tests.py: a push to a branch runs only the suites for what it changed, and never skips one it needs.

The Daily tests workflow uses it on pushes to any branch except main; scheduled and manual runs run everything."""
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
check("documentation alone runs nothing", st.select(["README.md", "docs/install/step1.png", "CHANGELOG.md"]) == "NONE")
check("agent files and CLAUDE.md run nothing", st.select([".claude/agents/feature-test-writer.md", "CLAUDE.md"]) == "NONE")
check("a file nothing tests runs everything", st.select([UNKNOWN]) == "ALL")
check("a workflow change runs everything", st.select([".github/workflows/daily-tests.yml"]) == "ALL")
check("a change to the selector itself runs everything", st.select(["scripts/select_tests.py"]) == "ALL")
finder = st.select(["anking_concept.py"])
check("a module another module imports runs the suites of the importer (anking_concept -> finder suites)",
      {"test_anking", "test_anking_revert"} <= set(finder), finder)
check("the finder's tests aren't skipped when its helper changes", "test_anking_scope" in st.select(["anking_embed.py"]))
check("a suite that builds on another suite runs when that one is chosen (test_edge builds on test_safety)",
      "test_edge" in st.select(["tests/test_safety.py"]))
tools = st.select(["tools.py"])
check("a shared module (tools.py) runs the many suites that use it", len(tools) >= 20, tools)
check("a change plus a docs change is still just the change", st.select(["sidebar.py", "README.md"]) == sidebar)
check("one unknown file among known ones runs everything", st.select(["sidebar.py", UNKNOWN]) == "ALL")
r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "select_tests.py"), "--files", "sidebar.py"],
                   capture_output=True, text=True)
check("the command prints suite names separated by spaces", r.returncode == 0 and "test_sidebar" in r.stdout.split(), r.stdout)
r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "select_tests.py"), "--base", "no-such-ref"],
                   capture_output=True, text=True, cwd=ROOT)
check("when the changes can't be worked out it prints ALL", r.stdout.strip() == "ALL", r.stdout + r.stderr)

wf = open(os.path.join(ROOT, ".github", "workflows", "daily-tests.yml"), encoding="utf-8").read()
check("the workflow runs on pushes to every branch except main", 'branches-ignore: ["main"]' in wf)
check("scheduled and manual runs still run everything",
      'if [ "${{ github.event_name }}" = push ]; then want=$(python scripts/select_tests.py' in wf and "want=ALL" in wf)
check("the workflow checks out the whole history to compare with main", "fetch-depth: 0" in wf)
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
