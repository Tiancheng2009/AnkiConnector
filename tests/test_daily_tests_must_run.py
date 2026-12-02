"""The Daily tests "must run" check only demands a suite where the branch has the code the suite tests.

Run 54 (scheduled, 2026-11-17) failed for beta-dev with "test_anking_concept.py did not run": the workflow
demanded the suite on a branch that didn't have anking_concept.py yet. Tests travel with their feature."""
import os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
wf = open(os.path.join(ROOT, ".github/workflows/daily-tests.yml")).read()
m = re.search(r'(          for pair in .*?\n          done\n)', wf, re.S)
passed = failed = 0

def check(name, ok):
    global passed, failed
    print(("  ok   " if ok else "FAIL ") + name)
    passed += ok; failed += (not ok)

check("workflow has a per-module must-run loop", bool(m))
loop = "\n".join(l[10:] for l in m.group(1).splitlines()) if m else ""

def run(files, ran):
    with tempfile.TemporaryDirectory() as d:
        for f in files:
            name, _, body = f.partition("=")   # "anking_finder.py=NEW_CUTOFF ..." writes that text into the file
            with open(os.path.join(d, name), "w") as fh:
                fh.write(body)
        script = f'status=0\nran=" {ran}"\n{loop}\necho status=$status'
        out = subprocess.run(["bash", "-c", script], cwd=d, capture_output=True, text=True).stdout
        return out

out = run(["anking_finder.py"], "test_anking test_anking_isolation")
check("branch without anking_concept.py isn't failed for lacking its suite", "status=0" in out)
out = run(["anking_finder.py", "anking_concept.py"], "test_anking test_anking_isolation")
check("branch with anking_concept.py must run its suite", "status=1" in out and "test_anking_concept" in out)
out = run(["anking_finder.py", "anking_concept.py"], "test_anking test_anking_isolation test_anking_concept")
check("everything ran: ok", "status=0" in out)
out = run([], "")
check("branch without the finder: nothing demanded", "status=0" in out)
ALL = "test_anking test_anking_isolation test_anking_concept"
out = run(["anking_finder.py", "anking_concept.py"], ALL)
check("finder without the revert / default-mode features: their suites aren't demanded", "status=0" in out)
out = run(["anking_finder.py=def revert_move(): pass\nNEW_CUTOFF = 0.70", "anking_concept.py"], ALL)
check("finder with them: both suites must run",
      "status=1" in out and "test_anking_revert" in out and "test_anking_defaults" in out)
out = run(["anking_finder.py=def revert_move(): pass\nNEW_CUTOFF = 0.70", "anking_concept.py"],
          ALL + " test_anking_revert test_anking_defaults")
check("finder with them, and both ran: ok", "status=0" in out)
out = run(["anking_finder.py=NEW_CUTOFF_OLD = 1", "anking_concept.py"], ALL)
check("a symbol is matched as a whole word only", "status=0" in out)
out = run(["anking_finder.py=def revert_move(): pass\nNEW_CUTOFF = 0.70\ndef plan_suspend(): pass", "anking_concept.py"],
          ALL + " test_anking_revert test_anking_defaults")
check("finder with suspend / unsuspend: its suite must run", "status=1" in out and "test_anking_suspend" in out)
out = run(["anking_finder.py=def revert_move(): pass\nNEW_CUTOFF = 0.70\ndef plan_suspend(): pass", "anking_concept.py"],
          ALL + " test_anking_revert test_anking_defaults test_anking_suspend")
check("... and when it ran: ok", "status=0" in out)
# The daily notes limit for cloud SapBERT (anki_account in the finder, note_hash in the client): its suites must run
# where the branch has it, and aren't demanded where it doesn't.
out = run(["anking_finder.py", "anking_concept.py", "sapbert_client.py=def post(): pass"], ALL)
check("finder / client without the daily notes limit: its suites aren't demanded", "status=0" in out)
out = run(["anking_finder.py=def anki_account(): pass", "anking_concept.py", "sapbert_client.py=def note_hash(): pass"],
          ALL)
check("with the daily notes limit: the window and relay suites must run",
      "status=1" in out and "test_anking_sapbert" in out and "test_sapbert_relay" in out)
out = run(["anking_finder.py=def anki_account(): pass", "anking_concept.py", "sapbert_client.py=def note_hash(): pass"],
          ALL + " test_anking_sapbert test_sapbert_relay")
check("... and when both ran: ok", "status=0" in out)
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
