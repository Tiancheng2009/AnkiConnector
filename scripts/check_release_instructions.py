"""Release gate: refuse to publish a version whose downloadable instructions weren't updated for it.

    python scripts/check_release_instructions.py [--root DIR]

The release-instructions-updater agent (.claude/agents/release-instructions-updater.md) brings the release's Download
text, the README's Install section, the .mcpb README and the CHANGELOG in line with a new version, and then writes
that version to .claude/release-instructions-version. In a Claude Code session a Stop hook makes sure the agent runs
(.claude/hooks/version_bump_check.py); this is the same check for every other way a version reaches main (a bump
made by hand, or edited on GitHub). The Release workflow runs it before it publishes a new version.

    exit 0  the instructions were updated for the version in manifest.json
    exit 1  they weren't (or a file is missing/unreadable): prints a ::error:: line saying what to do"""
import argparse, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARKER = os.path.join(".claude", "release-instructions-version")


def check(root: str) -> tuple[bool, str]:
    """(ok, message) for the checkout at root."""
    try:
        with open(os.path.join(root, "manifest.json"), encoding="utf-8") as f:
            version = str(json.load(f)["human_version"]).strip()
    except (OSError, ValueError, KeyError) as e:
        return False, f"Can't read the version from manifest.json ({e})."
    try:
        with open(os.path.join(root, MARKER), encoding="utf-8") as f:
            done = f.read().strip()
    except OSError:
        done = ""
    if version == done:
        return True, f"The downloadable instructions were updated for {version}."
    return False, (f"Version {version} isn't released: its downloadable instructions were last updated for "
                   f"{done or 'no version'} ({MARKER}). Run the release-instructions-updater agent for {version} "
                   f"(it updates the release text, the README's Install section, the .mcpb README and the "
                   f"CHANGELOG, then writes {version} to {MARKER}), and merge that into main. The release is "
                   f"published then.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=ROOT, help="the checkout to check (default: this repository)")
    ok, message = check(parser.parse_args().root)
    print(message if ok else f"::error::{message}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
