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
            os.makedirs(os.path.dirname(os.path.join(d, name)), exist_ok=True)   # "scripts/package.py=..."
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
# Keeping your notes unsuspended (clicking Your card, green): demanded only where anking_finder.py has KEEP_NOTE.
SUSP = "anking_finder.py=def revert_move(): pass\nNEW_CUTOFF = 0.70\ndef plan_suspend(): pass"
ALL_SUSP = ALL + " test_anking_revert test_anking_defaults test_anking_suspend"
out = run([SUSP, "anking_concept.py"], ALL_SUSP)
check("finder without keeping notes unsuspended: test_anking_keep isn't demanded", "status=0" in out and "test_anking_keep" not in out)
out = run([SUSP + "\nKEEP_NOTE = 'your green notes'", "anking_concept.py"], ALL_SUSP)
check("finder with it: test_anking_keep must run",
      "status=1" in out and "test_anking_keep.py did not run" in out)
out = run([SUSP + "\nKEEP_NOTE = 'your green notes'", "anking_concept.py"], ALL_SUSP + " test_anking_keep")
check("... and when it ran: ok", "status=0" in out)
out = run([SUSP + "\nKEEP_COLUMN = 'Keep unsuspended'", "anking_concept.py"], ALL_SUSP)
check("the old Keep unsuspended column (KEEP_COLUMN, removed) no longer demands it", "status=0" in out)
# Shared AnKing notes selected by clicking (purple on every row): demanded only where anking_finder.py has PICK_PURPLE.
out = run([SUSP, "anking_concept.py"], ALL_SUSP)
check("finder without click selection: test_anking_shared isn't demanded", "test_anking_shared" not in out)
out = run([SUSP + "\nPICK_PURPLE = (186, 104, 200)", "anking_concept.py"], ALL_SUSP)
check("finder with it: test_anking_shared must run", "status=1" in out and "test_anking_shared.py did not run" in out)
out = run([SUSP + "\nPICK_PURPLE = (186, 104, 200)", "anking_concept.py"], ALL_SUSP + " test_anking_shared")
check("... and when it ran: ok", "status=0" in out)
out = run([SUSP + "\nbest_score = {}", "anking_concept.py"], ALL_SUSP)
check("the old shared-tick code (best_score, removed) no longer demands it", "test_anking_shared" not in out)
check("the must-run loop names no symbol the finder removed (Lock / Keep / Move columns, ticked_*, best_score)",
      not re.search(r":(KEEP_COLUMN|LOCK_\w*|MOVE_COLUMN|LOCKED_\w*|ticked_by_default|ticked_selection|best_score)\b", loop))
# Cram picks (one surest AnKing match per card): demanded only where anking_finder.py has cram_picks.
out = run([SUSP, "anking_concept.py"], ALL_SUSP)
check("finder without Cram picks: test_anking_cram isn't demanded", "status=0" in out and "test_anking_cram" not in out)
out = run([SUSP + "\ndef cram_picks(found, movable): pass", "anking_concept.py"], ALL_SUSP)
check("finder with Cram picks: test_anking_cram must run",
      "status=1" in out and "test_anking_cram.py did not run" in out)
out = run([SUSP + "\ndef cram_picks(found, movable): pass", "anking_concept.py"], ALL_SUSP + " test_anking_cram")
check("... and when it ran: ok", "status=0" in out)
# Never suspending an AnKing card: demanded only where anking_finder.py has anking_card_ids.
out = run([SUSP, "anking_concept.py"], ALL_SUSP)
check("finder without the AnKing-card guard: test_anking_never_suspend_anking isn't demanded",
      "status=0" in out and "test_anking_never_suspend_anking" not in out)
out = run([SUSP + "\ndef anking_card_ids(col, cids, anking=None): pass", "anking_concept.py"], ALL_SUSP)
check("finder with it: test_anking_never_suspend_anking must run",
      "status=1" in out and "test_anking_never_suspend_anking.py did not run" in out)
out = run([SUSP + "\ndef anking_card_ids(col, cids, anking=None): pass", "anking_concept.py"],
          ALL_SUSP + " test_anking_never_suspend_anking")
check("... and when it ran: ok", "status=0" in out)
# Suspending only the notes you clicked: demanded only where the move passes selected=state["picked"].
CLICKED = SUSP + '\nmatched = matched_after_move(col, plan, anking, deck, picks, selected=state["picked"])'
out = run([SUSP + "\ndef matched_after_move(col, plan, anking, deck, picks): pass", "anking_concept.py"], ALL_SUSP)
check("finder that still counts every match (main): test_anking_clicked_only isn't demanded",
      "status=0" in out and "test_anking_clicked_only" not in out)
out = run([CLICKED, "anking_concept.py"], ALL_SUSP)
check("finder counting only your clicks: test_anking_clicked_only must run",
      "status=1" in out and "test_anking_clicked_only.py did not run" in out)
out = run([CLICKED, "anking_concept.py"], ALL_SUSP + " test_anking_clicked_only")
check("... and when it ran: ok", "status=0" in out)
# The Subdeck column (the match's subdeck, last 3 levels): demanded only where anking_finder.py has subdeck_names.
out = run([SUSP, "anking_concept.py"], ALL_SUSP)
check("finder without the Subdeck column: test_anking_subdeck_column isn't demanded",
      "status=0" in out and "test_anking_subdeck_column" not in out)
out = run([SUSP + "\ndef subdeck_names(col, anking, note_ids): pass", "anking_concept.py"], ALL_SUSP)
check("finder with the Subdeck column: test_anking_subdeck_column must run",
      "status=1" in out and "test_anking_subdeck_column.py did not run" in out)
out = run([SUSP + "\ndef subdeck_names(col, anking, note_ids): pass", "anking_concept.py"],
          ALL_SUSP + " test_anking_subdeck_column")
check("... and when it ran: ok", "status=0" in out)
# Cancelling changes nothing (a failed move is rolled back): demanded only where anking_finder.py has _roll_back.
out = run([SUSP, "anking_concept.py"], ALL_SUSP)
check("finder without the move roll-back: test_anking_cancel isn't demanded", "status=0" in out and "test_anking_cancel" not in out)
out = run([SUSP + "\ndef _roll_back(col, pos, before): pass", "anking_concept.py"], ALL_SUSP)
check("finder with it: test_anking_cancel must run", "status=1" in out and "test_anking_cancel.py did not run" in out)
out = run([SUSP + "\ndef _roll_back(col, pos, before): pass", "anking_concept.py"], ALL_SUSP + " test_anking_cancel")
check("... and when it ran: ok", "status=0" in out)
# The SapBERT service split (two containers): demanded where sapbert_server/app.py has usable_cpus.
out = run(["sapbert_server/app.py=def match(): pass"], "")
check("SapBERT service without the container split: its suite isn't demanded",
      "status=0" in out and "test_sapbert_split" not in out)
out = run(["sapbert_server/app.py=def usable_cpus(): return 1"], "")
check("SapBERT service with the split: test_sapbert_split must run", "status=1" in out and "test_sapbert_split" in out)
out = run(["sapbert_server/app.py=def usable_cpus(): return 1"], "test_sapbert_split")
check("... and when it ran: ok", "status=0" in out)
# The "cloud is busy" check: demanded where the service has BUSY_SHARE or the add-on has SapbertBusy.
out = run(["sapbert_server/app.py=def usable_cpus(): return 1", "sapbert_client.py=class SapbertError: pass"],
          "test_sapbert_split")
check("SapBERT service and client without the busy check: test_sapbert_busy isn't demanded",
      "status=0" in out and "test_sapbert_busy" not in out)
out = run(["sapbert_server/app.py=def usable_cpus(): return 1\nBUSY_SHARE = 0.8"], "test_sapbert_split")
check("service with the busy check (BUSY_SHARE): test_sapbert_busy must run",
      "status=1" in out and "test_sapbert_busy.py did not run" in out)
out = run(["sapbert_client.py=class SapbertBusy(SapbertError): pass"], "")
check("add-on with SapbertBusy: test_sapbert_busy must run", "status=1" in out and "test_sapbert_busy.py did not run" in out)
out = run(["sapbert_server/app.py=def usable_cpus(): return 1\nBUSY_SHARE = 0.8",
           "sapbert_client.py=class SapbertBusy(SapbertError): pass"], "test_sapbert_split test_sapbert_busy")
check("... and when it ran: ok", "status=0" in out)
# The lecture-PDF reader (read on the user's computer): both its suites, demanded where anking_pdf.py exists.
out = run(["anking_finder.py", "anking_concept.py", "anking_scope.py"], ALL + " test_anking_scope")
check("branch without anking_pdf.py: the PDF reader's suites aren't demanded",
      "status=0" in out and "test_anking_pdf" not in out)
out = run(["anking_finder.py", "anking_concept.py", "anking_scope.py", "anking_pdf.py"], ALL + " test_anking_scope")
check("branch with anking_pdf.py: test_anking_pdf and test_anking_pdf_e2e must run",
      "status=1" in out and "test_anking_pdf.py did not run" in out and "test_anking_pdf_e2e.py did not run" in out)
out = run(["anking_finder.py", "anking_concept.py", "anking_scope.py", "anking_pdf.py"],
          ALL + " test_anking_scope test_anking_pdf")
check("... the end-to-end one can't be skipped on its own", "status=1" in out and "test_anking_pdf_e2e.py did not run" in out
      and "test_anking_pdf.py did not run" not in out)
out = run(["anking_finder.py", "anking_concept.py", "anking_scope.py", "anking_pdf.py"],
          ALL + " test_anking_scope test_anking_pdf test_anking_pdf_e2e")
check("... and when both ran: ok", "status=0" in out)
# Testing the SapBERT image locally before Cloudflare: demanded where the local check script exists. (Its file name is
# built in pieces so a change to that script doesn't select this suite too.)
LOCAL_CHECK = "scripts/sapbert_" + "local_check.py"
out = run(["sapbert_server/app.py=def match(): pass"], "")
check("branch without the local image check: test_sapbert_local_check isn't demanded",
      "status=0" in out and "test_sapbert_local_check" not in out)
out = run([LOCAL_CHECK + "=def judge_health(): pass"], "")
check("branch with the local check script: test_sapbert_local_check must run",
      "status=1" in out and "test_sapbert_local_check.py did not run" in out)
out = run([LOCAL_CHECK + "=def judge_health(): pass"], "test_sapbert_local_check")
check("... and when it ran: ok", "status=0" in out)
# The path-filtered workflows' gate (skip a workflow when a branch push only merged main in): demanded where its
# script exists. (Name built in pieces, as above.)
GATE = "scripts/changed_" + "vs_main.py"
out = run(["scripts/package.py=def build(): pass"], "")
check("branch without the workflow gate script: test_changed_vs_main isn't demanded",
      "status=0" in out and "test_changed_vs_main" not in out)
out = run([GATE + "=def decide(): pass"], "")
check("branch with the workflow gate script: test_changed_vs_main must run",
      "status=1" in out and "test_changed_vs_main.py did not run" in out)
out = run([GATE + "=def decide(): pass"], "test_changed_vs_main")
check("... and when it ran: ok", "status=0" in out)
# The macOS judge (GitHub having no Mac runner is only a warning): demanded where its script exists.
MAC = "scripts/mac_" + "desktop.py"
out = run(["scripts/package.py=def build(): pass"], "")
check("branch without the macOS judge: test_mac_desktop isn't demanded", "status=0" in out and "test_mac_desktop" not in out)
out = run([MAC + "=def verdict(job): pass"], "")
check("branch with the macOS judge: test_mac_desktop must run",
      "status=1" in out and "test_mac_desktop.py did not run" in out)
out = run([MAC + "=def verdict(job): pass"], "test_mac_desktop")
check("... and when it ran: ok", "status=0" in out)
# Testing a push merged with main: demanded where its script exists.
MERGE = "scripts/merge_" + "main.py"
out = run(["scripts/package.py=def build(): pass"], "")
check("branch without the merge-main script: test_merge_main isn't demanded", "status=0" in out and "test_merge_main" not in out)
out = run([MERGE + "=def merge_main(): pass"], "")
check("branch with the merge-main script: test_merge_main must run",
      "status=1" in out and "test_merge_main.py did not run" in out)
out = run([MERGE + "=def merge_main(): pass"], "test_merge_main")
check("... and when it ran: ok", "status=0" in out)
out = run(["scripts/package.py=def build(): pass"], "")
check("package.py without the dev-only guard: test_release_no_tests isn't demanded", "status=0" in out)
out = run(["scripts/package.py=def dev_only_files(names): pass"], "")
check("package.py with the dev-only guard: test_release_no_tests must run",
      "status=1" in out and "test_release_no_tests" in out)
out = run(["scripts/package.py=def dev_only_files(names): pass"], "test_release_no_tests")
check("... and when it ran: ok", "status=0" in out)
out = run(["sidebar.py=def send_card(): pass"], "")
check("sidebar without the More-menu / fitted Explain button: its suites aren't demanded", "status=0" in out)
out = run(["sidebar.py=def _more_menu_item(reviewer, menu): pass"], "test_sidebar")
check("sidebar with them: test_sidebar and test_real_anki must run",
      "status=1" in out and "test_real_anki" in out)
out = run(["sidebar.py=def _more_menu_item(reviewer, menu): pass"], "test_sidebar test_real_anki")
check("... and when both ran: ok", "status=0" in out)
# Deck list buttons under a real mouse (they vanished before they could be clicked): demanded only where
# deck_actions.py has SWITCH_DELAY (the fix), so a branch with the older buttons isn't failed for lacking the suite.
out = run(["deck_actions.py=HIDE_DELAY = 150"], "")
check("deck buttons without the reachability fix: test_deck_hover isn't demanded", "status=0" in out)
out = run(["deck_actions.py=var SWITCH_DELAY = 350;"], "")
check("deck buttons with it: test_deck_hover must run", "status=1" in out and "test_deck_hover.py did not run" in out)
out = run(["deck_actions.py=var SWITCH_DELAY = 350;"], "test_deck_hover")
check("... and when it ran: ok", "status=0" in out)
# To Step Deck (the card into the AnKing Step Deck): its sidebar suite and the attacks suite (a card's script
# pressing it) are demanded only where sidebar.py has the feature.
out = run(["sidebar.py=def send_card(): pass"], "")
check("sidebar without To Step Deck: test_sidebar_attacks isn't demanded", "status=0" in out
      and "test_sidebar_attacks" not in out)
STEP = "sidebar.py=STEP_PYCMD = 'aiconnector:step_deck'\ndef move_to_step_deck(): pass"
out = run([STEP], "")
check("sidebar with To Step Deck: test_sidebar and test_sidebar_attacks must run",
      "status=1" in out and "test_sidebar.py did not run" in out and "test_sidebar_attacks.py did not run" in out)
out = run([STEP], "test_sidebar")
check("... the attacks suite too", "status=1" in out and "test_sidebar_attacks.py did not run" in out)
out = run([STEP], "test_sidebar test_sidebar_attacks")
check("... and when both ran: ok", "status=0" in out)
out = run(["sidebar.py=STEP_PYCMD_OLD = 1\ndef move_to_step_deck_old(): pass"], "")
check("To Step Deck's symbols are matched as whole words only", "status=0" in out)
# The deck list's sort button (send the deck to the AI, panel closed): its suites are demanded only where the code has it.
out = run(["sidebar.py=def send_card(): pass", "deck_actions.py=COPY = 'copy'"], "")
check("without the deck sort button: test_deck_actions isn't demanded", "status=0" in out
      and "test_deck_actions" not in out)
SORT = ["sidebar.py=def send_quietly(text, done): pass", "deck_actions.py=AI_QUERY = PREFIX + 'ai'"]
out = run(SORT, "")
check("with it: test_sidebar and test_deck_actions must run", "status=1" in out
      and "test_sidebar.py did not run" in out and "test_deck_actions.py did not run" in out)
out = run(SORT, "test_sidebar test_deck_actions")
check("... and when both ran: ok", "status=0" in out)
# Choosing Claude asks to sign in right away: test_sidebar is demanded only where sidebar.py has SIGN_IN_RIGHT_AWAY.
out = run(["sidebar.py=def choose_ai(key): pass"], "")
check("sidebar without the sign-in-right-away prompt: test_sidebar isn't demanded for it", "status=0" in out)
out = run(['sidebar.py=SIGN_IN_RIGHT_AWAY = ("claude",)'], "")
check("sidebar with it: test_sidebar must run", "status=1" in out and "test_sidebar.py did not run" in out)
out = run(['sidebar.py=SIGN_IN_RIGHT_AWAY = ("claude",)'], "test_sidebar")
check("... and when it ran: ok", "status=0" in out)
out = run(['sidebar.py=SIGN_IN_RIGHT_AWAY_OLD = ()'], "")
check("its symbol is matched as a whole word only", "status=0" in out)
# Large images in pieces (remote.py <-> relay): test_remote_pieces is demanded only where remote.py has _assemble.
out = run(["remote.py=def handle_request(state, item): pass"], "")
check("remote.py without pieces: test_remote_pieces isn't demanded", "status=0" in out and "test_remote_pieces" not in out)
out = run(["remote.py=def _assemble(assembling, item): pass"], "")
check("remote.py with _assemble: test_remote_pieces must run",
      "status=1" in out and "test_remote_pieces.py did not run" in out)
out = run(["remote.py=def _assemble(assembling, item): pass"], "test_remote_pieces")
check("... and when it ran: ok", "status=0" in out)
# Claude's pre-push test hook: test_pre_push_hook is demanded only where the hook exists (a branch without it, like main
# before the hook arrives, isn't failed). Name built in pieces, as above.
PUSH_HOOK = ".claude/hooks/pre_push_" + "tests.py"
out = run(["scripts/package.py=def build(): pass"], "")
check("branch without the pre-push hook: test_pre_push_hook isn't demanded",
      "status=0" in out and "test_pre_push_hook" not in out)
out = run([PUSH_HOOK + "=def main(): pass"], "")
check("branch with the pre-push hook: test_pre_push_hook must run",
      "status=1" in out and "test_pre_push_hook.py did not run" in out)
out = run([PUSH_HOOK + "=def main(): pass"], "test_pre_push_hook")
check("... and when it ran: ok", "status=0" in out)
# Run 47687683062 (push to claude/weird-workflows-daily, 2026-12-06): the desktop jobs passed their suites, then failed
# uploading screenshots, because an artifact name can't contain "/" and the branch name went into it unchanged.
up = re.search(r'- name: Keep the screenshots\n.*?name: ([^\n]+)', wf, re.S)
check("the screenshot artifact's name doesn't come straight from the branch name",
      bool(up) and "matrix.ref" not in up.group(1))
step = re.search(r'id: shots\n.*?run: (.*?)\n', wf, re.S)
if step:
    cmd = step.group(1).replace("${{ matrix.os }}", "macos-latest")
    for ref, want in (("claude/weird-workflows-daily", "deck-shots-macos-latest-claude-weird-workflows-daily"),
                      ("AISideBar", "deck-shots-macos-latest-AISideBar")):
        with tempfile.NamedTemporaryFile("r", suffix=".out") as o:
            subprocess.run(["bash", "-c", cmd], env=dict(os.environ, REF=ref, GITHUB_OUTPUT=o.name), check=True)
            got = open(o.name).read().strip()
        check(f"screenshot artifact for {ref}: {got}", got == "name=" + want and "/" not in got)
else:
    check("the workflow names the screenshot artifact in a step with id: shots", False)
print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
