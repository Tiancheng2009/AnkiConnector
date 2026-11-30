"""Stop hook: before a Claude session in this repo stops, check whether the add-on's version changed without the
downloadable instructions being updated for it, and if so, have Claude run the release-instructions-updater agent.

"Updated for it" means .claude/release-instructions-version (written by that agent) holds the version that
manifest.json's human_version says. Asks once per stop (stop_hook_active stops a loop)."""
import json
import os
import sys

root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
try:
    event = json.load(sys.stdin)
except ValueError:
    event = {}
if event.get("stop_hook_active"):
    sys.exit(0)
try:
    with open(os.path.join(root, "manifest.json"), encoding="utf-8") as f:
        version = json.load(f)["human_version"]
except (OSError, ValueError, KeyError):
    sys.exit(0)
try:
    with open(os.path.join(root, ".claude", "release-instructions-version"), encoding="utf-8") as f:
        done = f.read().strip()
except OSError:
    done = ""
if version != done:
    print(json.dumps({"decision": "block", "reason": (
        f"The add-on's version is now {version}, but the downloadable instructions were last updated for "
        f"{done or 'no version'} (.claude/release-instructions-version). Run the release-instructions-updater agent "
        f"now to update them for {version}, then report what it changed. Follow CLAUDE.md for where to push.")}))
