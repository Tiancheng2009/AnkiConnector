"""The release's instructions PDF: built from the same text as the release notes, linked from them, and attached.

Run from the repo root (needs `pip install reportlab`)."""
import importlib.util, os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


spec = importlib.util.spec_from_file_location("package", os.path.join(ROOT, "scripts", "package.py"))
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)

md = package.instructions_markdown("9.9.9")
check("instructions have the install steps", "ai_assistant_connector.ankiaddon" in md and "Connect to AI" in md)
check("full guide covers every feature part", all(h in md for h in ("### AI sidebar: Explain", "### Head gestures", "### Deck list buttons", "### Filter an AnKing subdeck by your lectures", "### What your AI can do with your cards", "### Safety and settings", "### The AIConnector menu at a glance")))
check("instructions have the Claude and ChatGPT steps", "for Claude:" in md and "for ChatGPT:" in md)
check("instructions leave out the safety section", "Is it safe" not in md)
check("instructions carry the version in the title", md.startswith("## AI Assistant Connector 9.9.9: instructions"))
check("instructions have the AnKing steps", "Match your deck with AnKing" in md and "Revert last AnKing subdeck move" in md)
check("the release text has no What's new or safety section", "What's new" not in package.release_notes("9.9.9") and "Is it safe" not in package.release_notes("9.9.9"))
check("instructions leave out what's new", "What's new" not in md and "{changes}" not in md)
check("instructions don't mention the PDF itself", "instructions PDF" not in md and "this PDF" not in md and "AI-Assistant-Connector-" not in md)

out = os.path.join(tempfile.mkdtemp(), "i.pdf")
package.render_styled_pdf(md, out, callouts=False)
data = open(out, "rb").read()
check("render_pdf writes a PDF", data.startswith(b"%PDF-") and len(data) > 2000, f"{len(data)} bytes")

try:
    from pypdf import PdfReader
    reader = PdfReader(out)
    text = "".join(p.extract_text() for p in reader.pages)
    n_pics = len(reader.pages) and sum(len(list(p.images)) for p in reader.pages)
    check("PDF has the install pictures", n_pics >= len(package.PICTURE.findall(md)) > 0, f"{n_pics} images")
    check("PDF text has the steps", "Connect to AI" in text and "Allow" in text and "Is it safe" not in text)
    flat = " ".join(text.split())
    check("PDF numbering continues after a picture", re.search(r"\b7\.? +Anki asks", flat) is not None)
    check("PDF has no unsupported symbols", "\u2318" not in text and "\u25a0" not in text)
    check("PDF has no leftover markup", "**" not in text and "<details>" not in text and "<summary>" not in text)
except ImportError:
    print("SKIP reading the PDF text (pip install pypdf to check it)")

# the escaping: markup characters in the text must not break the PDF builder
package.render_pdf("## A & B <c>\n\n1. one **bold** `x < y`\n   wrapped line\n2. two\n\n- bullet\n", out)
check("odd characters render", open(out, "rb").read().startswith(b"%PDF-"))

# the whole script, as the release workflow runs it
version = package.check_version(None)
notes = os.path.join(tempfile.mkdtemp(), "notes.md")
run = subprocess.run([sys.executable, os.path.join(package.ROOT, "scripts", "package.py"), "--release-notes", notes, "--pdf"],
                     capture_output=True, text=True, cwd=ROOT)
pdf = os.path.join(package.DIST, package.PDF_NAME)
check("package.py --pdf builds the PDF", run.returncode == 0 and os.path.exists(pdf) and package.PDF_NAME in run.stdout,
      (run.stdout + run.stderr)[-400:])
notes_text = open(notes, encoding="utf-8").read() if os.path.exists(notes) else ""
check("release notes link the PDF with --pdf", package.PDF_NAME in notes_text)
run = subprocess.run([sys.executable, os.path.join(package.ROOT, "scripts", "package.py"), "--release-notes", notes],
                     capture_output=True, text=True, cwd=ROOT)
check("without --pdf the notes don't mention it", run.returncode == 0 and package.PDF_NAME not in open(notes, encoding="utf-8").read())

wf = open(os.path.join(ROOT, ".github", "workflows", "release.yml"), encoding="utf-8").read()
check("release workflow builds with --pdf", re.search(r"package\.py .*--pdf", wf) is not None)
check("release workflow uploads the PDF", f"dist/{package.PDF_NAME}" in wf)
check("release workflow installs reportlab", "reportlab" in wf)

# the quick start: short, no pictures, clickable contents
qs = package.quick_start_markdown("9.9.9")
qs_out = os.path.join(tempfile.mkdtemp(), "q.pdf")
package.render_styled_pdf(qs, qs_out)
full_out = os.path.join(tempfile.mkdtemp(), "f.pdf")
package.render_styled_pdf(md, full_out, callouts=False)
check("quick start covers the high-yield features", all(w in qs for w in ("Explain", "Ctrl+Shift+K", "Filter AnKing subdeck by lectures", "Head gestures", "Deck shortcuts", "Find matching AnKing cards", "Connection Status", "Edit > Undo")))
check("quick start uses the styled layout in the real build", "render_styled_pdf(quick_start_markdown" in open(os.path.join(ROOT, "scripts", "package.py"), encoding="utf-8").read())
check("quick start marks internet needs with the wifi symbol, not words", "[wifi]" in qs and "needs internet" not in qs.lower().replace("[wifi] means you need internet", ""))
check("no feature is labelled optional", "optional" not in qs.lower() and "optional" not in package.release_notes("9.9.9").lower())
check("both guides say to sign in to the sidebar AI before Explain", "sign in" in qs.lower() and "Sign in first" in md)
check("quick start has no pictures", not package.PICTURE.findall(qs))
check("quick start leaves out the safety section", "Is it safe" not in qs)
check("both PDFs are named in the notes line", package.PDF_NAME in package.PDF_LINE and package.QS_PDF_NAME in package.PDF_LINE)
check("full guide doesn't call itself a PDF", "instructions PDF" not in md and "this PDF" not in md and "AI-Assistant-Connector-" not in md)
try:
    from pypdf import PdfReader
    for label, path, maxp in (("quick start", qs_out, 2), ("full guide", full_out, 40)):
        r = PdfReader(path)
        check(f"{label} is short enough", len(r.pages) <= maxp, f"{len(r.pages)} pages")
        check(f"{label} has bookmarks", len(r.outline) > 0)
        links = [a for p in r.pages for a in (p.get("/Annots") or []) if "/Dest" in a.get_object() or "/A" in a.get_object()]
        check(f"{label} has clickable contents links", len(links) >= 4, f"{len(links)} links")
except ImportError:
    print("SKIP reading the quick start (pip install pypdf)")
check("release workflow attaches both PDFs", package.QS_PDF_NAME in wf or "dist/*.pdf" in wf)
check("release refresh pins pictures to the commit", "--pictures-ref" in wf)

# every feature is in the full guide: each menu item, and each assistant tool belongs to a described group
def _src(name):
    return open(os.path.join(ROOT, name), encoding="utf-8").read()

menu_items = ["Connect to AI...", "Connection Status", "Find matching AnKing cards...", "Revert last AnKing subdeck move...",
              "Filter AnKing subdeck by lectures...", "Head gestures", "Head gesture settings...", "AI sidebar settings...",
              "Show AI sidebar", "Explain in AI sidebar", "Move card to AnKing Step Deck", "Always use this chat for Explain", "Sign out of AI sidebar...", "Use ChatGPT", "Use Claude", "Use Gemini"]
for item in menu_items:
    check(f"full guide names the menu item {item!r}", item in md or item in package.FEATURES, "")
# every QAction label in the code is one of those (a new menu item must be added to the guide and to this list)
labels = set()
for f in ("setup.py", "sidebar.py", "head_gestures.py"):
    labels |= set(re.findall(r'QAction\("([^"{]+)"', _src(f)))
labels |= {"Use ChatGPT", "Use Claude", "Use Gemini"}
known = set(menu_items) | {"\U0001f916 AI sidebar settings..."}
missing = {l for l in labels if l not in known and l.replace("\U0001f916 ", "") not in known}
check("every menu item in the code is in the guide's list", not missing, str(sorted(missing)))

GROUPS = {  # tool -> the words in the guide that describe it
    "run_python": "Run code", "sql_query": "Find and read", "sql_execute": "edit the database", "create_backup": "make a backup",
    "undo": "undo its last change", "collection_info": "collection info", "search_notes": "search notes", "search_cards": "search notes",
    "count": "count them", "get_notes": "read their fields", "get_cards": "card details", "review_history": "review history",
    "find_duplicates": "find duplicates", "add_notes": "add notes", "update_notes": "update their fields", "delete_notes": "delete notes",
    "find_replace": "find and replace", "change_note_type": "convert notes", "cards_move": "move cards", "cards_suspend": "suspend",
    "cards_bury": "bury", "cards_flag": "flag", "cards_set_due": "due date", "cards_forget": "reset them to new",
    "cards_reposition": "new-card queue", "cards_edit": "edit them", "get_due_cards": "cards due", "answer_card": "answer them",
    "study_stats": "study stats", "list_decks": "list your decks", "create_deck": "create, rename and delete decks",
    "rename_deck": "create, rename and delete decks", "delete_decks": "create, rename and delete decks",
    "get_deck_options": "deck options", "update_deck_options": "deck options", "set_deck_preset": "presets", "filtered_deck": "filtered decks",
    "filtered_deck_action": "filtered decks", "list_note_types": "list, read, create", "get_note_type": "list, read, create",
    "create_note_type": "list, read, create", "update_note_type": "list, read, create", "note_type_fields": "their fields",
    "delete_note_type": "delete note types", "list_tags": "tags", "add_tags": "add, remove and rename tags",
    "remove_tags": "add, remove and rename tags", "rename_tag": "add, remove and rename tags", "clear_unused_tags": "clear unused ones",
    "list_media": "media files", "store_media": "media files", "get_media": "media files", "delete_media": "media files",
    "check_media": "missing or unused", "grammar_check_cards": "grammar check", "grammar_fix_words": "grammar check",
    "gui_browse": "Browse window", "gui_edit_note": "editor on a note", "gui_add_cards": "Add window", "gui_show": "Open Anki screens",
    "gui_current_card": "card you are reviewing", "gui_show_answer": "show the answer", "gui_answer": "rate a card", "sync": "sync",
}
tool_names = re.findall(r'^@tool\(\s*"([a-z_]+)"', _src("tools.py"), re.M)
unmapped = [t for t in tool_names if t not in GROUPS]
check("every assistant tool is mapped to a description in the guide", not unmapped, f"add to the guide and GROUPS: {unmapped}")
low = md.lower()
gone = sorted({v for t, v in GROUPS.items() if t in tool_names and v.lower() not in low})
check("the guide's text describes every tool group", not gone, str(gone))

sys.exit(1 if fails else 0)
