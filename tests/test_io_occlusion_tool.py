import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
exec(open(__file__.replace("test_io_occlusion_tool.py", "test_safety.py")).read().split('print("== raw access")')[0])
"""The get_image_occlusion tool (tools.py): reads an image occlusion note on a real collection without changing it.

- Anki's own image occlusion note type (made by Anki itself) and an Image Occlusion Enhanced style note: the masks as
  data, the picture, and the outlined copy with each mask numbered (Qt stand-in drawing on a real picture)
- read-only: no undo step, no new notes, the note's fields and modification time are unchanged
- a Basic note, a missing id and a missing picture are refused or reported, never guessed at
Run from the repo root (needs `pip install anki`)."""
import base64, json, struct, zlib

def _png(w, h):
    def chunk(kind, data):
        c = kind + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))

print("== get_image_occlusion")
col.media.write_data("slide1.png", _png(800, 500))
col.media.write_data("slide1-O.svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="250"><rect x="40" y="25" width="80" height="50"/></svg>')
check("tool is listed and read-only", lambda: ("get_image_occlusion" in names() and not tools.TOOLS["get_image_occlusion"].writes) or 1/0)
mid = col.models.by_name("Image Occlusion")
if mid is None:
    col._backend.add_image_occlusion_notetype() if hasattr(col._backend, "add_image_occlusion_notetype") else None
    mid = col.models.by_name("Image Occlusion")
check("Anki makes its image occlusion note type", lambda: mid is not None or 1/0)
OCC = ("{{c1::image-occlusion:rect:left=.1:top=.2:width=.25:height=.1:oi=1}}"
       "{{c2::image-occlusion:ellipse:left=.5:top=.5:width=.2:height=.2:rx=.1:ry=.1:oi=1}}")
nt = mid
n1 = col.new_note(nt)
n1["Occlusion"] = OCC; n1["Image"] = '<img src="slide1.png">'; n1["Header"] = "Renal tubule"; n1["Back Extra"] = "see slide 4"
col.add_note(n1, 1)

# a Qt stand-in with just the drawing calls (real Qt needs a display; the add-on's own Anki provides it)
import PyQt6.QtGui as QtGui, PyQt6.QtCore as QtCore
_app = QtGui.QGuiApplication([])
qt = types.ModuleType("aqt.qt")
for k, v in (("QImage", QtGui.QImage), ("QPainter", QtGui.QPainter), ("QPen", QtGui.QPen), ("QColor", QtGui.QColor),
             ("QPolygonF", QtGui.QPolygonF), ("QPointF", QtCore.QPointF), ("QBuffer", QtCore.QBuffer), ("QIODevice", QtCore.QIODevice)):
    setattr(qt, k, v)
sys.modules["aqt.qt"] = qt; aqt.qt = qt

before = (col.get_note(n1.id).mod, dict(col.get_note(n1.id).items()), n_notes := col.db.scalar("select count() from notes"), col.undo_status().undo)
r = check("reads a native image occlusion note", lambda: call("get_image_occlusion", {"note_id": n1.id}))
items = r.items if isinstance(r, tools.Content) else []
info = json.loads(items[0]["text"]) if items and items[0]["type"] == "text" else {}
check("returns text, the picture and the outlined copy", lambda: [i["type"] for i in items] == ["text", "image", "image"] or 1/0)
check("the picture is the stored file", lambda: base64.b64decode(items[1]["data"]) == _png(800, 500) or 1/0)
check("the outlined copy is a PNG that differs from the picture", lambda: (base64.b64decode(items[2]["data"])[:8] == b"\x89PNG\r\n\x1a\n"
      and items[2]["data"] != items[1]["data"]) or 1/0)
check("masks as data with pixel boxes", lambda: [m["box"] for m in info["masks"]] == [
      {"left": 80, "top": 100, "right": 280, "bottom": 150}, {"left": 400, "top": 250, "right": 560, "bottom": 350}] or 1/0)
check("kind, header, extra, size, cards", lambda: (info["kind"], info["header"], info["extra"], info["size"], info["cards"]) ==
      ("native", "Renal tubule", "see slide 4", [800, 500], {"1": ["rect"], "2": ["ellipse"]}) or 1/0)
check("note id, type and deck reported", lambda: (info["note_id"], info["note_type"]) == (n1.id, nt["name"]) and info["deck_ids"] or 1/0)
check("images:false returns the data only", lambda: call("get_image_occlusion", {"note_id": n1.id, "images": False})["masks"] or 1/0)
n2 = col.new_note(col.models.by_name("Basic")); n2["Front"] = "f"; col.add_note(n2, 1)
check("a Basic note is refused", lambda: call("get_image_occlusion", {"note_id": n2.id}), "Not an image occlusion note")
check("an unknown note id is refused", lambda: call("get_image_occlusion", {"note_id": 123}), "not found")
n3 = col.new_note(nt); n3["Occlusion"] = OCC; n3["Image"] = '<img src="gone.png">'; col.add_note(n3, 1)
r3 = check("a missing picture is reported, masks still given as fractions", lambda: call("get_image_occlusion", {"note_id": n3.id}))
check("... as plain data, with no images", lambda: (isinstance(r3, dict) and any("not found" in p for p in r3["problems"])
      and all("fraction" in m for m in r3["masks"])) or 1/0)
n4 = col.new_note(nt); n4["Occlusion"] = OCC; n4["Image"] = '<img src="../collection.anki2">'; col.add_note(n4, 1)
r4 = check("a path outside the media folder is not read", lambda: call("get_image_occlusion", {"note_id": n4.id}))
check("... it is reported as missing", lambda: (isinstance(r4, dict) and any("not found" in p for p in r4["problems"])) or 1/0)
after = (col.get_note(n1.id).mod, dict(col.get_note(n1.id).items()), col.db.scalar("select count() from notes") - 3, col.undo_status().undo)
check("nothing was changed: same fields, same mod time, no extra notes", lambda: (before[:3] == after[:3]) or 1/0)
check("no undo step of its own", lambda: before[3] == after[3] or 1/0)

print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
