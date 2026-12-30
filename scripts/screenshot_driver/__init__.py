"""Screenshot-only Anki add-on, used by scripts/make_install_screenshots.py. Never shipped.

Opens, in real Anki with the real add-on installed, each menu and window the install steps talk about, saves a
picture of it (SHOTS_OUT/<name>.png) and where the thing to click is in it (SHOTS_OUT/shots.json). The arrows and
highlights are drawn afterwards by make_install_screenshots.py.

Nothing goes online: the "turned on" state of Connect to AI is faked (a made-up address that the script blurs), and
the Allow prompt is the add-on's real one, closed at once with Deny.

The AnKing pictures use SAMPLE data: a small made-up deck ("Cardiology lecture") and a made-up "AnKing Step Deck" that
holds one matching card for most of them. The matching service is replaced by canned scores (fake_matching), so the
window, its table, the Move to subdeck question and Revert are the add-on's real ones, working on the sample cards."""
import importlib, json, os, threading, traceback
from aqt import gui_hooks, mw
from aqt.qt import (QApplication, QCheckBox, QComboBox, QLabel, QLineEdit, QMenu, QMessageBox, QPainter, QPixmap,
                    QPushButton, QRect, QTableWidget, QTimer)

OUT = os.environ["SHOTS_OUT"]
shots: dict = {}
log = lambda *a: print("SHOTS:", *a, flush=True)


def rect_in(widget, top, rect: QRect | None = None) -> list[int]:
    """[x, y, w, h] of widget (or rect inside it), in top's coordinates."""
    rect = rect if rect is not None else widget.rect()
    p = widget.mapTo(top, rect.topLeft()) if widget is not top else rect.topLeft()
    return [p.x(), p.y(), rect.width(), rect.height()]


def save(name: str, pixmap, targets: dict, extra: dict | None = None) -> None:
    pixmap.save(os.path.join(OUT, name + ".png"))
    shots[name] = {"scale": pixmap.devicePixelRatio(), "targets": targets, **(extra or {})}
    log("saved", name)


def menu_shot(name: str, menu: QMenu, item_text: str, then) -> None:
    """The main window with one menu of the menu bar open; targets: the menu's title and the item to click."""
    bar = mw.form.menubar
    title = bar.actionGeometry(menu.menuAction())
    menu.popup(bar.mapToGlobal(title.bottomLeft()))

    def grab() -> None:
        base = mw.grab()
        menu_pix = menu.grab()
        offset = mw.mapFromGlobal(menu.pos())
        out = QPixmap(base.size())
        out.setDevicePixelRatio(base.devicePixelRatio())
        out.fill()
        p = QPainter(out)
        p.drawPixmap(0, 0, base)
        p.drawPixmap(offset, menu_pix)       # a menu is its own little window: draw it where it appears
        p.end()
        action = next(a for a in menu.actions() if a.text().replace("&", "") == item_text)
        item = menu.actionGeometry(action)
        targets = {"menu": rect_in(bar, mw, title),
                   "item": [offset.x() + item.x(), offset.y() + item.y(), item.width(), item.height()]}
        menu.hide()
        save(name, out, targets)
        QTimer.singleShot(300, then)

    QTimer.singleShot(600, grab)


def settle(dialog) -> None:
    """Give a window with wrapped text the height that text needs (offscreen, Qt sizes it once, too small)."""
    layout = dialog.layout()
    layout.activate()
    height = layout.totalHeightForWidth(dialog.width()) if layout.hasHeightForWidth() else layout.sizeHint().height()
    dialog.setFixedHeight(max(height, dialog.minimumSizeHint().height()))
    layout.activate()


def top_dialog(title: str):
    return next((w for w in QApplication.topLevelWidgets() if w.isVisible() and w.windowTitle() == title), None)


def child_button(dialog, text: str):
    return next(b for b in dialog.findChildren(QPushButton) if b.text().replace("&", "") == text)


def addon(name: str):
    return importlib.import_module("claude_anki_mcp." + name)


# ------------------------------------------------------------------------------------------------ the shots
def step_tools_menu(next_step):
    menu_shot("1-tools-addons", mw.form.menuTools, "Add-ons", next_step)


def step_addons_dialog(next_step):
    from aqt.addons import AddonsDialog
    dialog = AddonsDialog(mw.addonManager)
    dialog.resize(640, 380)
    dialog.form.addonList.clear()     # as before installing: no add-ons listed (and not this screenshot helper)

    def grab() -> None:
        save("2-install-from-file", dialog.grab(),
             {"button": rect_in(child_button(dialog, "Install from file..."), dialog)})
        dialog.reject()
        QTimer.singleShot(300, next_step)

    QTimer.singleShot(800, grab)


def step_aiconnector_menu(next_step):
    menu_shot("3-aiconnector-menu", mw.form.menuAIConnector, "Connect to AI...", next_step)


def step_connect_off(next_step):
    def grab() -> None:
        dialog = top_dialog("AIConnector: Connect to AI")
        settle(dialog)
        save("4-turn-on", dialog.grab(), {"switch": rect_in(dialog.findChildren(QCheckBox)[0], dialog)})
        dialog.reject()
        QTimer.singleShot(300, next_step)

    QTimer.singleShot(800, grab)     # set before opening: the window waits until it is closed (exec)
    addon("setup").show_connect_window()


def fake_turned_on() -> None:
    """Connect to AI as it looks once turned on, without going online. The address is made up (and blurred)."""
    setup, remote = addon("setup"), addon("remote")
    remote.load_state = lambda: {"base": "https://relay.example.com/u/0000000000000000000000000000"}
    remote.connected_apps = lambda: []
    setup.remote_on = lambda: True
    setup.status = lambda: ("online", "Connected. ChatGPT and Claude can reach your Anki while it's open.")
    setup.update_menu()


def step_connect_on(next_step):
    fake_turned_on()

    def grab() -> None:
        dialog = top_dialog("AIConnector: Connect to AI")
        settle(dialog)
        address = next(e for e in dialog.findChildren(QLineEdit) if e.isReadOnly())
        save("5-copy-address", dialog.grab(), {"copy": rect_in(child_button(dialog, "Copy"), dialog)},
             {"blur": [rect_in(address, dialog)]})
        dialog.reject()
        QTimer.singleShot(300, next_step)

    QTimer.singleShot(1000, grab)
    addon("setup").show_connect_window()


def step_allow(name: str, host: str, shot: str):
    def run(next_step):
        setup = addon("setup")
        threading.Thread(target=setup.ask_approval, args=(name, host, True), daemon=True).start()

        def grab() -> None:
            box = setup._open_prompt.get("box")
            save(shot, box.grab(), {"allow": rect_in(child_button(box, "Allow"), box)})
            box.reject()
            QTimer.singleShot(300, next_step)

        QTimer.singleShot(800, grab)
    run.__name__ = f"step_allow_{name}"
    return run


def step_status_menu(next_step):
    menu_shot("8-connection-status", mw.form.menuAIConnector, "Connection Status", next_step)


# ------------------------------------------------------------------------------------------------ AnKing (sample data)
SAMPLE_DECK = "Cardiology lecture"
SAMPLE_ANKING_DECK = "AnKing Step Deck"
# (a card of "your" deck, the made-up AnKing card that matches it, the made-up score, its system). The last card of
# "your" deck has no match, so the pictures show a "No close match" row too. One cloze per AnKing card, so the numbers
# in the Move to subdeck question (5 cards for 5 matched notes) are easy to follow.
SAMPLE = [
    ("{{c1::Digoxin}} inhibits the Na+/K+ ATPase pump",
     "{{c1::Digoxin}} directly inhibits the Na+/K+ ATPase in cardiac myocytes", 0.96, "Cardio"),
    ("The {{c1::SA node}} is the heart's natural pacemaker",
     "The {{c1::sinoatrial (SA) node}} sets the heart rate", 0.93, "Cardio"),
    ("{{c1::Furosemide}} blocks the Na-K-2Cl cotransporter in the thick ascending limb",
     "{{c1::Loop diuretics}} (e.g. furosemide) inhibit the NKCC2 cotransporter", 0.89, "Renal"),
    ("{{c1::Spironolactone}} blocks aldosterone receptors",
     "{{c1::Spironolactone}} is a competitive aldosterone receptor antagonist", 0.86, "Renal"),
    ("A {{c1::mid-systolic click}} is heard in mitral valve prolapse",
     "Mitral valve prolapse: {{c1::midsystolic click}} followed by a late systolic murmur", 0.82, "Cardio"),
    ("Office hours for this lecture are on {{c1::Tuesdays}}", None, 0.0, ""),
]
sample_matches: dict = {}     # a card of "your" deck -> (its AnKing note id, score, system)


def make_sample_decks() -> None:
    """The made-up decks, in this screenshot profile's collection only."""
    col = mw.col
    cloze = col.models.by_name("Cloze")
    mine, anking = col.decks.id(SAMPLE_DECK), col.decks.id(SAMPLE_ANKING_DECK)
    for mine_text, anking_text, score, system in SAMPLE:
        note = col.new_note(cloze)
        note["Text"] = mine_text
        col.add_note(note, mine)
        if anking_text:
            match = col.new_note(cloze)
            match["Text"] = anking_text
            col.add_note(match, anking)
            sample_matches[mine_text] = (match.id, score, system)


def fake_matching(texts, lookup, service=None, progress=None, min_score=None, tags=None):
    """Stands in for the matching service (anking_finder.sapbert_matches): the same answer shape, with the sample
    scores. Everything after it (the table, the cutoffs, the Move to subdeck question) is the add-on's own code."""
    results = []
    for text in texts:
        key = next((k for k in sample_matches if k == text or k in text), None)
        matches = []
        if key:
            note_id, score, system = sample_matches[key]
            matches = [{"note_id": note_id, "score": score, "system": system}]
        results.append({"matches": matches})
    found = {"results": results, "concept_scores": {}, "concept_dropped": 0, "concept_unmatched": [],
             "engine": "sapbert", "seconds": 1.0}
    return addon("anking_finder").reselect(found, min_score)


def step_anking_menu(next_step):
    menu_shot("anking-1-menu", mw.form.menuAIConnector, "Find matching AnKing cards...", next_step)


def step_anking_window(next_step):
    """Open the real Find matching AnKing cards window on the sample decks and walk through it: pick the deck, Find
    matches, the results, Move to subdeck, its question, Yes. The window waits until it is closed (exec), so every
    later action is a timer set before it opens."""
    anking = addon("anking_finder")
    make_sample_decks()
    anking.sapbert_matches = fake_matching
    title = "AIConnector: Find matching AnKing cards"

    def fail(message: str) -> None:
        shots.setdefault("errors", []).append(f"step_anking_window: {message}")
        log("error in step_anking_window:", message)
        dialog = top_dialog(title)
        if dialog is not None:
            dialog.reject()
        QTimer.singleShot(300, next_step)

    def poll(condition, then, what: str, tries: int = 100) -> None:
        def tick(left: int = tries) -> None:
            try:
                done = condition()
            except Exception:  # noqa: BLE001 - the window may not exist yet
                done = False
            if done:
                then()
            elif left <= 0:
                fail(f"timed out waiting for {what}")
            else:
                QTimer.singleShot(200, lambda: tick(left - 1))
        tick()

    def begin() -> None:
        dialog = top_dialog(title)
        if dialog is None:
            return fail("the window didn't open")
        dialog.resize(940, 640)
        find = child_button(dialog, "Find matches")
        poll(find.isEnabled, lambda: pick_deck(dialog, find), "Find matches to turn on (needs numpy for the index)")

    def pick_deck(dialog, find) -> None:
        deck = dialog.findChildren(QComboBox)[0]
        deck.setCurrentText(SAMPLE_DECK)

        def grab() -> None:
            count = next(l for l in dialog.findChildren(QLabel) if " notes (" in l.text())
            save("anking-2-window", dialog.grab(), {"deck": rect_in(deck, dialog), "count": rect_in(count, dialog),
                                                    "find": rect_in(find, dialog)})
            find.click()
            move = child_button(dialog, "Move to subdeck")
            poll(lambda: move.isEnabled() and dialog.findChildren(QTableWidget)[0].rowCount() > 0,
                 lambda: QTimer.singleShot(600, lambda: results(dialog, move)), "the results")

        QTimer.singleShot(600, grab)

    def results(dialog, move) -> None:
        table = dialog.findChildren(QTableWidget)[0]
        labels = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]
        score = next(i for i, t in enumerate(labels) if t in ("Score", "Match chance"))
        row = table.rowViewportPosition(0)
        height = table.rowHeight(0)
        view = table.viewport()
        first_two = QRect(table.columnViewportPosition(0), row,
                          table.columnWidth(0) + table.columnWidth(1), height)
        score_cell = QRect(table.columnViewportPosition(score), row, table.columnWidth(score), height)
        pixmap = dialog.grab()
        save("anking-3-results", pixmap, {"match": rect_in(view, dialog, first_two),
                                          "score": rect_in(view, dialog, score_cell)})
        for r in range(3):               # nothing starts selected: click a few matches so Move to subdeck has work
            table.cellClicked.emit(r, 1)
        picked = QRect(table.columnViewportPosition(1), row, table.columnWidth(1),
                       table.rowViewportPosition(2) + table.rowHeight(2) - row)
        save("anking-4-move", dialog.grab(), {"pick": rect_in(view, dialog, picked), "move": rect_in(move, dialog)})
        QTimer.singleShot(800, lambda: question(dialog))
        move.click()                     # blocks until the question is answered
        QTimer.singleShot(1200, lambda: finish(dialog))

    def question(dialog) -> None:
        box = QApplication.activeModalWidget()
        if not isinstance(box, QMessageBox):
            return fail("no question came up after Move to subdeck")
        box.setMinimumWidth(560)         # offscreen, Qt wraps this question into a narrow, tall box; a normal window isn't
        settle(box)
        yes, no = child_button(box, "Yes"), child_button(box, "No")
        save("anking-5-confirm", box.grab(), {"yes": rect_in(yes, box), "no": rect_in(no, box)})
        yes.click()

    def finish(dialog) -> None:
        dialog.reject()
        QTimer.singleShot(300, next_step)

    QTimer.singleShot(1000, begin)
    anking.show_window()


def step_anking_revert(next_step):
    """After the move, Revert is clickable (before it, it says "nothing to revert yet")."""
    menu_shot("anking-6-revert", mw.form.menuAIConnector, "Revert last AnKing subdeck move...", next_step)


STEPS = [step_tools_menu, step_addons_dialog, step_aiconnector_menu, step_connect_off, step_connect_on,
         step_allow("Claude", "claude.ai", "6-allow-claude"), step_allow("ChatGPT", "chatgpt.com", "7-allow-chatgpt"),
         step_status_menu, step_anking_menu, step_anking_window, step_anking_revert]


def finish() -> None:
    json.dump(shots, open(os.path.join(OUT, "shots.json"), "w"), indent=1)
    log("done")
    QTimer.singleShot(300, mw.close)


def start() -> None:
    # Pictures show the menu as it is for someone who is online: Find matching AnKing cards is clickable (without this
    # the offline machine that makes the pictures would show it greyed out as "(needs internet)").
    setup = addon("setup")
    setup._can_reach = lambda address: True
    setup.check_online()
    mw.resize(int(os.environ.get("SHOTS_WIDTH", "820")), int(os.environ.get("SHOTS_HEIGHT", "520")))
    steps = list(STEPS)

    def next_step() -> None:
        if not steps:
            finish()
            return
        step = steps.pop(0)
        try:
            step(next_step)
        except Exception:
            shots.setdefault("errors", []).append(f"{step.__name__}: {traceback.format_exc()}")
            log("error in", step.__name__, traceback.format_exc())
            QTimer.singleShot(100, next_step)

    QTimer.singleShot(500, next_step)


gui_hooks.profile_did_open.append(lambda: QTimer.singleShot(1500, start))
