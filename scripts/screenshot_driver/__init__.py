"""Screenshot-only Anki add-on, used by scripts/make_install_screenshots.py. Never shipped.

Opens, in real Anki with the real add-on installed, each menu and window the install steps talk about, saves a
picture of it (SHOTS_OUT/<name>.png) and where the thing to click is in it (SHOTS_OUT/shots.json). The arrows and
highlights are drawn afterwards by make_install_screenshots.py.

Nothing goes online: the "turned on" state of Connect to AI is faked (a made-up address that the script blurs), and
the Allow prompt is the add-on's real one, closed at once with Deny."""
import importlib, json, os, threading, traceback
from aqt import gui_hooks, mw
from aqt.qt import QApplication, QCheckBox, QLineEdit, QMenu, QPainter, QPixmap, QPushButton, QRect, QTimer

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


STEPS = [step_tools_menu, step_addons_dialog, step_aiconnector_menu, step_connect_off, step_connect_on,
         step_allow("Claude", "claude.ai", "6-allow-claude"), step_allow("ChatGPT", "chatgpt.com", "7-allow-chatgpt"),
         step_status_menu]


def finish() -> None:
    json.dump(shots, open(os.path.join(OUT, "shots.json"), "w"), indent=1)
    log("done")
    QTimer.singleShot(300, mw.close)


def start() -> None:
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
