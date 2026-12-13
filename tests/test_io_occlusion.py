"""Image occlusion notes read as data (io_occlusion.py): the first half of converting IO cards to text cards.

- Anki's own image occlusion: the `Occlusion` field's clozes (rect, ellipse, polygon, text; escaped colons; fractions
  of the image), grouped by card number, turned into pixel boxes on the real picture size
- the picture's size read from PNG, JPEG, GIF and WebP bytes without any image library
- Image Occlusion Enhanced notes: the masks read from the SVG, scaled to the picture
- notes that aren't IO notes, missing media and unreadable masks are reported, never guessed at
No Anki needed. Run from the repo root."""
import os, struct, sys, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import io_occlusion as io

failures = []


def check(name, cond):
    ok = bool(cond)
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        failures.append(name)


def png(w, h):
    def chunk(kind, data):
        c = kind + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


print("== parsing the Occlusion field")
OCC = ("{{c1::image-occlusion:rect:left=.2325:top=.3261:width=.202:height=.0975:oi=1}}"
       "{{c2::image-occlusion:ellipse:left=.5:top=.5:width=.2:height=.1:rx=.1:ry=.05:oi=1}}"
       "{{c2::image-occlusion:polygon:points=0.1,0.1 0.3,0.1 0.2,0.3:oi=1}}"
       "{{c3::image-occlusion:text:text=\\:lol\\::left=.4:top=.4:fs=20:oi=1}}")
ms = io.parse_occlusion(OCC)
check("four masks, in order", [m["shape"] for m in ms] == ["rect", "ellipse", "polygon", "text"])
check("rect numbers", ms[0]["left"] == 0.2325 and ms[0]["height"] == 0.0975 and ms[0]["cloze"] == 1)
check("ellipse radii", ms[1]["rx"] == 0.1 and ms[1]["ry"] == 0.05)
check("polygon points", ms[2]["points"] == [[0.1, 0.1], [0.3, 0.1], [0.2, 0.3]])
check("escaped colon in text shape", ms[3]["text"] == ":lol:")
check("grouped by card number", {k: len(v) for k, v in io.group_by_cloze(ms).items()} == {1: 1, 2: 2, 3: 1})
check("unknown shape skipped", io.parse_occlusion("{{c1::image-occlusion:star:left=.1:top=.1}}") == [])
check("rect without size skipped", io.parse_occlusion("{{c1::image-occlusion:rect:left=.1:top=.1}}") == [])
check("polygon with two points skipped", io.parse_occlusion("{{c1::image-occlusion:polygon:points=0,0 1,1}}") == [])
check("plain cloze is not a mask", io.parse_occlusion("{{c1::hello}}") == [])
check("empty and None fields", io.parse_occlusion("") == [] and io.parse_occlusion(None) == [])

print("== pixel boxes")
b = io.to_pixels(ms[0], 800, 500)
check("fractions become pixels", b == {"left": 186, "top": 163, "right": 348, "bottom": 212})
check("a mask past the edge is clamped", io.to_pixels({"shape": "rect", "left": .9, "top": .9, "width": .5, "height": .5}, 100, 100)
      == {"left": 90, "top": 90, "right": 100, "bottom": 100})
check("numbers over 1 are taken as pixels", io.to_pixels({"shape": "rect", "left": 10, "top": 20, "width": 30, "height": 40}, 800, 500)
      == {"left": 10, "top": 20, "right": 40, "bottom": 60})
check("polygon box is its extent", io.to_pixels(ms[2], 100, 100) == {"left": 10, "top": 10, "right": 30, "bottom": 30})

print("== picture size and file name")
check("png size", io.image_size(png(37, 21)) == (37, 21))
check("gif size", io.image_size(b"GIF89a" + struct.pack("<HH", 64, 48) + b"\0" * 10) == (64, 48))
jpeg = b"\xff\xd8\xff\xe0" + struct.pack(">H", 16) + b"JFIF\0" + b"\0" * 9 + b"\xff\xc0" + struct.pack(">HBHH", 17, 8, 300, 400) + b"\0" * 10
check("jpeg size", io.image_size(jpeg) == (400, 300))
check("webp VP8X size", io.image_size(b"RIFF\0\0\0\0WEBPVP8X" + b"\0" * 8 + (99).to_bytes(3, "little") + (49).to_bytes(3, "little")) == (100, 50))
check("garbage has no size", io.image_size(b"hello") is None and io.image_size(b"") is None)
check("file name from img tag", io.image_filename('<img src="slide 3.png">') == "slide 3.png")
check("file name with single quotes and extra attributes", io.image_filename("<img class=x src='a&amp;b.jpg' alt=''>") == "a&b.jpg")
check("no picture", io.image_filename("text only") is None)

print("== a whole native note")
note = {"Occlusion": OCC, "Image": '<img src="lecture.png">', "Header": "Nephron", "Back Extra": "extra", "Comments": ""}
r = io.read_note(note, {"lecture.png": png(800, 500)})
check("kind and image", r["kind"] == "native" and r["image"] == "lecture.png" and r["size"] == [800, 500])
check("header and extra carried", r["header"] == "Nephron" and r["extra"] == "extra")
check("every mask has a pixel box and a fraction", all("box" in m and "fraction" in m for m in r["masks"]) and len(r["masks"]) == 4)
check("cards listed", r["cards"] == {"1": ["rect"], "2": ["ellipse", "polygon"], "3": ["text"]})
check("no problems", r["problems"] == [])
check("field names are matched ignoring case", io.note_kind({k.lower(): v for k, v in note.items()}) == "native")
r = io.read_note(note, {})
check("missing picture is reported, fractions still given", any("not found" in p for p in r["problems"]) and r["size"] is None
      and all("fraction" in m for m in r["masks"]))
r = io.read_note({**note, "Occlusion": "{{c1::image-occlusion:rect:left=5:top=5:width=5:height=5}}"}, {})
check("without a size, pixel-stored masks are left out, not guessed", r["masks"] == [])
r = io.read_note({**note, "Image": "no picture"}, {})
check("no picture in the field is reported", any("no picture" in p for p in r["problems"]))

print("== Image Occlusion Enhanced")
svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200"><g>'
       '<rect x="40" y="20" width="80" height="40" fill="#FFEBA2"/>'
       '<ellipse cx="200" cy="100" rx="20" ry="10"/>'
       '<polygon points="300,150 340,150 320,190"/></g></svg>')
ioe = {"Header": "H", "Image": '<img src="pic.png">', "Original Mask": '<img src="pic-O.svg">', "Question Mask": '<img src="pic-Q.svg">',
       "Footer": "", "Remarks": "rem"}
check("kind", io.note_kind(ioe) == "enhanced")
r = io.read_note(ioe, {"pic.png": png(800, 400), "pic-O.svg": svg})
check("three masks, one card each", [m["shape"] for m in r["masks"]] == ["rect", "ellipse", "polygon"]
      and [m["cloze"] for m in r["masks"]] == [1, 2, 3])
check("SVG pixels scaled to the picture (twice as wide)", r["masks"][0]["box"] == {"left": 80, "top": 40, "right": 240, "bottom": 120})
check("ellipse box from centre and radii", r["masks"][1]["box"] == {"left": 360, "top": 180, "right": 440, "bottom": 220})
check("remarks carried as extra", r["extra"] == "rem")
r = io.read_note(ioe, {"pic.png": png(800, 400)})
check("missing mask file is reported", r["masks"] == [] and any("mask file" in p for p in r["problems"]))
check("broken SVG gives no masks", io.parse_ioe_svg("<svg") == [] and io.parse_ioe_svg("nope") == [])

print("== not IO notes")
for name, fields in [("a Basic note", {"Front": "a", "Back": "b"}),
                     ("a Cloze note", {"Text": "{{c1::x}}", "Back Extra": ""}),
                     ("an Occlusion field with no masks in it", {"Occlusion": "plain", "Image": "x"})]:
    try:
        io.read_note(fields)
        check(name + " refused", False)
    except ValueError:
        check(name + " refused", True)

print()
if failures:
    print(f"{len(failures)} FAILED: {failures}")
    sys.exit(1)
print("all passed")
