"""Test a pushed branch as main will look after it is merged, not as the branch stands alone.

Used by the Daily tests workflow (and desktop-mac.yml) on a push: after checking out the pushed branch, this merges the
latest origin/main into the checkout. The merge stays local to the runner; nothing is pushed.

Why: a branch that started before a change landed on main passes its own tests, yet breaks main once merged. That is
what happened with the DeckFeatures branch: it added a fourth deck-list button, while main had meanwhile gained a README
check that every button's symbol is documented. The branch's tests passed (its copy had no such check), and main went red
the moment the pull request was merged. Merging main first runs main's checks against the branch's changes.

    python scripts/merge_main.py [--main origin/main]

  - the branch already contains main: nothing to do;
  - otherwise main is merged in (a local merge commit);
  - a merge conflict is aborted, the checkout is left as the branch was, and a warning says so: the pull request will
    show the conflict, and the branch's own tests still run.
Always exits 0 unless git itself can't be run in this folder (then 2)."""
import argparse, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IDENTITY = ["-c", "user.name=Daily tests", "-c", "user.email=daily-tests@localhost"]


def git(*args, cwd=ROOT, check=False):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=check)


def merge_main(main="origin/main", cwd=ROOT):
    """Returns 'up-to-date', 'merged', 'conflict' or 'no-main'."""
    if git("rev-parse", "--verify", "--quiet", main + "^{commit}", cwd=cwd).returncode != 0:
        return "no-main"
    if git("merge-base", "--is-ancestor", main, "HEAD", cwd=cwd).returncode == 0:
        return "up-to-date"
    r = git(*IDENTITY, "merge", "--no-edit", "--no-ff", "-m", f"Test merge of {main} (not pushed)", main, cwd=cwd)
    if r.returncode == 0:
        return "merged"
    git("merge", "--abort", cwd=cwd)
    return "conflict"


MESSAGES = {
    "up-to-date": "The branch already contains {main}: testing it as it is.",
    "merged": "Merged {main} into this checkout (not pushed): the tests see main as it will be after this branch merges.",
    "conflict": "::warning::This branch conflicts with {main}, so it is tested on its own. Merge {main} into it (and "
                "resolve the conflict) so its tests also cover what main has gained since it started.",
    "no-main": "::warning::{main} isn't in this checkout (fetch-depth: 0 is needed), so the branch is tested on its own.",
}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--main", default="origin/main")
    a = ap.parse_args(argv)
    if git("rev-parse", "--git-dir").returncode != 0:
        print("::error::Not a git checkout.", file=sys.stderr)
        return 2
    print(MESSAGES[merge_main(a.main)].format(main=a.main))
    return 0


if __name__ == "__main__":
    sys.exit(main())
