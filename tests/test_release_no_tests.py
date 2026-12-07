"""The released add-on never ships tests or other development-only files (they only add bloat for users).

Covers scripts/package.py (DEV_ONLY, dev_only_files(), and build() refusing dev-only files both before zipping and in
the built .ankiaddon) and build.py (the in-Anki builder skips top-level test_*.py, *_test.py and conftest.py).

Run from the repo root: python tests/test_release_no_tests.py"""
import ast, importlib.util, os, sys, tempfile, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


spec = importlib.util.spec_from_file_location("package", os.path.join(ROOT, "scripts", "package.py"))
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)
ORIG_FILES, ORIG_DIST, ORIG_DEV = list(package.ADDON_FILES), package.DIST, package.dev_only_files


def build_expect_exit(version):
    """-> (exit message or None, list of paths build returned or None)."""
    try:
        return None, package.build(version)
    except SystemExit as e:
        return str(e.code), None


# --- dev_only_files(): what counts as development-only -----------------------------------------------------------
flagged = ["tests/test_x.py", "test_foo.py", "anking_bundle/test_y.py", "conftest.py", "scripts/package.py",
           "foo_test.py", "anking_bundle/bar_test.py", "tests/fixtures/data.json", "test/x.py", "pytest.ini",
           "build.py", "docs/install/step1.png", ".github/workflows/daily-tests.yml", ".claude/agents/x.md",
           "relay/src/index.js", "sapbert_server/app.py", "reports/r.md", "try-it/index.html",
           "tests\\test_win.py", "sub/conftest.py"]
for name in flagged:
    check(f"dev_only_files flags {name!r}", package.dev_only_files([name]) == [name], package.dev_only_files([name]))

real = list(ORIG_FILES) + ["anking_bundle/anking_match.py", "anking_bundle/cardbreakdown.py", "anking_bundle/__init__.py",
                           "head_gestures_bundle/vision_bundle.mjs", "latest.py", "contest.py", "attest.py",
                           "my_tests_helper.py", "testing.py"]
wrong = package.dev_only_files(real)
check("dev_only_files flags none of the real add-on files (ADDON_FILES and the bundles)", wrong == [], wrong)
check("dev_only_files keeps the order and only the hits",
      package.dev_only_files(["sidebar.py", "tests/a.py", "server.py", "conftest.py"]) == ["tests/a.py", "conftest.py"])
check("dev_only_files of nothing is nothing", package.dev_only_files([]) == [])
check("ADDON_FILES itself has no dev-only entries", package.dev_only_files(ORIG_FILES) == [],
      package.dev_only_files(ORIG_FILES))

# --- a real build: the .ankiaddon has every ADDON_FILES entry and nothing dev-only --------------------------------
version = package.check_version(None)
package.DIST = tempfile.mkdtemp()
try:
    err, paths = build_expect_exit(version)
    check("build() of the real file list succeeds", err is None and paths, err)
    addon = os.path.join(package.DIST, "ai_assistant_connector.ankiaddon")
    names = zipfile.ZipFile(addon).namelist() if os.path.exists(addon) else []
    check("built .ankiaddon has no dev-only entries", names and package.dev_only_files(names) == [],
          package.dev_only_files(names))
    check("built .ankiaddon has no tests/ or scripts/ entries",
          names and not any(n.startswith(("tests/", "scripts/", "test/")) for n in names))
    check("built .ankiaddon has no test_*.py / *_test.py / conftest.py",
          names and not any(os.path.basename(n).startswith("test_") or n.endswith("_test.py")
                            or os.path.basename(n) == "conftest.py" for n in names))
    missing = sorted(set(ORIG_FILES) - set(names))
    check("built .ankiaddon has every ADDON_FILES entry", names and not missing, missing)
    extra = sorted(set(names) - set(ORIG_FILES))
    check("built .ankiaddon has nothing beyond ADDON_FILES", names and not extra, extra)
    mcpb = os.path.join(package.DIST, "anki-plus.mcpb")
    mnames = zipfile.ZipFile(mcpb).namelist() if os.path.exists(mcpb) else []
    check("built .mcpb has no dev-only entries", mnames and package.dev_only_files(mnames) == [],
          package.dev_only_files(mnames))

    # --- build() refuses a test file in ADDON_FILES, before writing anything ---------------------------------------
    for bad in ("tests/test_release_no_tests.py", "test_foo.py", "conftest.py", "scripts/package.py"):
        package.DIST = tempfile.mkdtemp()
        package.ADDON_FILES = ORIG_FILES + [bad]
        err, paths = build_expect_exit(version)
        check(f"build() exits non-zero with {bad!r} in ADDON_FILES", err is not None and paths is None, err)
        check(f"... and names {bad!r} in the error", err is not None and bad in err, err)
        check(f"... and writes no .ankiaddon", not os.path.exists(os.path.join(package.DIST, "ai_assistant_connector.ankiaddon")))

    # --- the after-zip check: if a dev-only file slips past the first check, the zip is deleted --------------------
    package.ADDON_FILES = ORIG_FILES + ["tests/test_release_no_tests.py"]
    package.DIST = tempfile.mkdtemp()
    calls = []

    def first_check_misses(names):
        calls.append(1)
        return [] if len(calls) == 1 else ORIG_DEV(names)

    package.dev_only_files = first_check_misses
    err, paths = build_expect_exit(version)
    check("build() checks the built zip's contents too, and exits non-zero on a hit",
          err is not None and paths is None and "tests/test_release_no_tests.py" in err and len(calls) == 2, err)
    check("... and deletes the bad .ankiaddon",
          not os.path.exists(os.path.join(package.DIST, "ai_assistant_connector.ankiaddon")))
    check("... and doesn't go on to build the .mcpb", not os.path.exists(os.path.join(package.DIST, "anki-plus.mcpb")))
finally:
    package.ADDON_FILES, package.DIST, package.dev_only_files = ORIG_FILES, ORIG_DIST, ORIG_DEV

# --- build.py (the in-Anki builder) skips top-level test files -------------------------------------------------------
# build.py imports aqt and needs a running Anki, so its build_ankiaddon() is lifted out and run on a fake add-on folder.
src = open(os.path.join(ROOT, "build.py"), encoding="utf-8").read()
tree = ast.parse(src)
func = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "build_ankiaddon"), None)
skip = next((n for n in tree.body if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "SKIP" for t in n.targets)),
            None)
check("build.py has build_ankiaddon() and SKIP", func is not None and skip is not None)
if func is not None and skip is not None:
    func_src = ast.get_source_segment(src, func)
    check("build.py's filter mentions test_ / _test.py / conftest.py",
          '"test_"' in func_src and '"_test.py"' in func_src and '"conftest.py"' in func_src)
    addon_dir, out_dir = tempfile.mkdtemp(), tempfile.mkdtemp()
    top = ["__init__.py", "sidebar.py", "anking_finder.py", "config.json", "test_foo.py", "foo_test.py", "conftest.py",
           "build.py", "latest.py", "contest.py", "x.bak"]
    for name in top:
        open(os.path.join(addon_dir, name), "w").write("# fake\n")
    for d, files in (("anking_bundle", ["anking_match.py", "__init__.py"]), ("head_gestures_bundle", ["vision_bundle.mjs"])):
        os.makedirs(os.path.join(addon_dir, d))
        for name in files:
            open(os.path.join(addon_dir, d, name), "w").write("// fake\n")
    os.makedirs(os.path.join(addon_dir, "tests"))
    open(os.path.join(addon_dir, "tests", "test_a.py"), "w").write("# fake\n")
    env = {"os": os, "zipfile": zipfile, "ADDON": addon_dir, "OUT": out_dir}
    exec(compile(ast.Module(body=[skip, func], type_ignores=[]), "build.py", "exec"), env)
    built = env["build_ankiaddon"]()
    got = set(zipfile.ZipFile(built).namelist())
    for name in ("test_foo.py", "foo_test.py", "conftest.py", "build.py", "x.bak"):
        check(f"build.py leaves out {name}", name not in got, sorted(got))
    check("build.py leaves out the tests/ folder", not any(n.startswith("tests/") for n in got), sorted(got))
    for name in ("__init__.py", "sidebar.py", "anking_finder.py", "config.json", "latest.py", "contest.py",
                 "anking_bundle/anking_match.py", "head_gestures_bundle/vision_bundle.mjs"):
        check(f"build.py keeps {name}", name in got, sorted(got))

sys.exit(1 if fails else 0)
