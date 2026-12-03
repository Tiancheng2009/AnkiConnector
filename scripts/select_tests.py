"""Pick the test suites a push needs, from the files it changed.

Used by the Daily tests workflow on a push to a branch: it runs only the suites that exercise what the branch changed
(compared with main), not all of tests/. Scheduled and manual runs still run everything.

How a suite is matched to a changed file: no list to keep up to date. A suite is selected when its own source names the
changed file: `import sidebar`, `from sidebar import`, "sidebar.py", a quoted "sidebar" or "sapbert_server/app.py".
So a new suite or a new module is picked up as soon as one names the other.

Fail-safe: when a changed file is not a test, not documentation, and no suite names it (a workflow, a script nothing
tests, a file this script can't place), or the changes can't be worked out at all, it prints ALL, which runs everything.
A change to the workflow, to this script or to tests/test_daily_tests_must_run.py also prints ALL.

    python scripts/select_tests.py [--base origin/main] [--files a.py b.py]
prints `ALL`, or the suite names (without .py) separated by spaces, or `NONE` when only documentation changed."""
import argparse, ast, glob, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALWAYS_ALL = (".github/", "scripts/select_tests.py", "tests/test_daily_tests_must_run.py", "tests/test_select_tests.py")
DOCS = (".md", ".txt", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".pdf", ".apkg")
DOC_DIRS = ("docs/", "reports/", "try-it/", ".claude/", "assets/")


def suites():
    return {os.path.basename(p)[:-3]: open(p, encoding="utf-8", errors="ignore").read()
            for p in sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py")))}


def names_file(source, path):
    """True when a suite's source names this file (by path, file name, or module name for a .py file)."""
    base = os.path.basename(path)
    if base == "__init__.py":  # a package is named by its folder (the add-on's own root is claude_anki_mcp)
        pkg = os.path.basename(os.path.dirname(path)) or "claude_anki_mcp"
        return bool(re.search(r"(?<![\w])" + re.escape(pkg) + r"(?![\w])", source))
    if path in source or re.search(r"(?<![\w.])" + re.escape(base) + r"(?![\w])", source):
        return True
    if base.endswith(".py"):
        mod = base[:-3]
        parent = os.path.dirname(path).replace("/", ".")
        dotted = (parent + "." if parent else "") + mod
        # `import sidebar`, `from sidebar import ...`, import_module("claude_anki_mcp.sidebar") and a quoted "sidebar".
        return bool(re.search(r"(?m)^\s*(import|from)\s+" + re.escape(dotted) + r"\b", source) or
                    re.search(r"claude_anki_mcp\." + re.escape(mod) + r"(?![\w])", source) or
                    re.search(r"""["']""" + re.escape(mod) + r"""["']""", source))
    return False


def repo_modules():
    """Every .py file of the add-on outside tests/ (repo-relative paths), skipping caches and other trees."""
    out = []
    for dirpath, dirs, files in os.walk(ROOT):
        rel = os.path.relpath(dirpath, ROOT).replace("\\", "/")
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules", "dist", ".github", "tests", "docs")]
        out += [(rel + "/" if rel != "." else "") + f for f in files if f.endswith(".py")]
    return out


def affected(path, modules):
    """The file itself plus every module that imports it, directly or through others: those modules run its code, so a
    suite that loads any of them is affected by a change to it."""
    by_base = {}
    for m in modules:
        by_base.setdefault(os.path.basename(m)[:-3], set()).add(m)
        if os.path.basename(m) == "__init__.py":
            by_base.setdefault(os.path.basename(os.path.dirname(m)) or "claude_anki_mcp", set()).add(m)
    packages = {os.path.basename(os.path.dirname(m)) for m in modules
                if os.path.basename(m) == "__init__.py" and os.path.dirname(m)}
    importers = {}  # module -> the modules that import it
    for m in modules:
        try:
            tree = ast.parse(open(os.path.join(ROOT, m), encoding="utf-8", errors="ignore").read())
        except SyntaxError:
            continue
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {part for a in node.names for part in a.name.split(".")}
            elif isinstance(node, ast.ImportFrom):
                names |= {part for part in (node.module or "").split(".") if part} | {a.name for a in node.names}
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                v = node.value
                # import_module("claude_anki_mcp.anking_finder"), f"{__package__}.anking_bundle.anking_match" (the
                # constant part is ".anking_bundle.anking_match") or the name of one of the add-on's own folders.
                if re.fullmatch(r"(claude_anki_mcp)?(\.\w+)+", v):
                    names |= set(p for p in v.split(".") if p and p != "claude_anki_mcp")
                elif v in packages:
                    names.add(v)
        for n in names:
            for target in by_base.get(n, ()):
                if target != m:
                    importers.setdefault(target, set()).add(m)
    seen, todo = {path}, [path]
    while todo:
        for importer in importers.get(todo.pop(), ()):
            if importer not in seen:
                seen.add(importer); todo.append(importer)
    return seen


def with_parents(every, chosen):
    """A suite that runs another suite's source (test_edge runs test_safety's setup) needs that suite's code too, so
    when a suite is chosen, so is every suite that builds on it."""
    chosen = set(chosen)
    while True:
        more = {name for name, source in every.items() if name not in chosen and
                any(re.search(r"(?<![\w.])" + re.escape(c) + r"\.py", source) for c in chosen if c != name)}
        if not more:
            return chosen
        chosen |= more


def select(changed):
    """-> "ALL", "NONE" or a sorted list of suite names."""
    every = suites()
    modules = repo_modules()
    chosen = set()
    for path in changed:
        path = path.strip().replace("\\", "/")
        if not path:
            continue
        if path.startswith(ALWAYS_ALL):
            return "ALL"
        if re.fullmatch(r"tests/test_[\w]+\.py", path):
            chosen.add(os.path.basename(path)[:-3])
            continue
        if path.startswith("tests/real_anki_driver/"):
            chosen.add("test_real_anki")
            continue
        if path.startswith(DOC_DIRS) or path.endswith(DOCS) or path in ("LICENSE", "LICENSE-AGPL", "CHANGELOG.md"):
            continue
        files = affected(path, modules) if path.endswith(".py") else {path}
        if "__init__.py" in files:
            # The add-on's root __init__.py only runs inside Anki (the other suites load its modules one by one), so
            # a change to anything it imports is checked by the one suite that runs real Anki.
            files.discard("__init__.py")
            if "test_real_anki" in every:
                chosen.add("test_real_anki")
            if not files and path == "__init__.py":
                continue
        hits = {name for name, source in every.items() if any(names_file(source, f) for f in files)}
        if not hits:
            return "ALL"  # nothing tests it, or we can't tell: run everything rather than skip something
        chosen |= hits
    return sorted(with_parents(every, chosen)) if chosen else "NONE"


def changed_files(base):
    """Files this branch changes compared with where it left `base`; None when that can't be worked out."""
    try:
        mb = subprocess.run(["git", "merge-base", base, "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
                            ).stdout.strip()
        out = subprocess.run(["git", "diff", "--name-only", mb, "HEAD"], cwd=ROOT, capture_output=True, text=True,
                             check=True).stdout
        return out.splitlines()
    except (subprocess.CalledProcessError, OSError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--files", nargs="*")
    args = ap.parse_args()
    files = args.files if args.files is not None else changed_files(args.base)
    if files is None:
        print("ALL")
        return
    result = select(files)
    print(result if isinstance(result, str) else " ".join(result))


if __name__ == "__main__":
    main()
