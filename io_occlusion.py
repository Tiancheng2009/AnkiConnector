"""Image occlusion notes, read as data: where each mask is, which cards hide it, and which image it sits on.

This is the first half of turning image occlusion (IO) cards into text cards without anyone typing: the exact position
of every hidden region is stored in the note, so it never has to be guessed from pixels. The second half (reading what
is under each mask and writing the text card) is done by the AI app through the `get_image_occlusion` tool in tools.py.

Two note types are read:

- Anki's own image occlusion (23.10+): the `Occlusion` field holds one cloze per mask, e.g.
  `{{c1::image-occlusion:rect:left=.2325:top=.3261:width=.202:height=.0975:oi=1}}` (shapes rect, ellipse, polygon and
  text; positions are fractions of the image, `\\:` and `\\\\` escape a colon and a backslash inside a value). The
  `Image` field holds the unmasked picture: masks are drawn over it only when a card is shown.
- The older Image Occlusion Enhanced add-on: the `Original Mask` field points to an SVG file with the masks in pixels
  (rect, ellipse, polygon) over the same size as the picture in `Image`.

Pure Python, no Anki or Qt imports, so it is tested without Anki (tests/test_io_occlusion.py)."""
from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET
from typing import Any

SHAPES = ("rect", "ellipse", "polygon", "text")
_CLOZE = re.compile(r"\{\{c(\d+)::image-occlusion:(.*?)\}\}", re.S)
_SRC = re.compile(r"""<img\b[^>]*?\bsrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", re.I)


def split_unescaped(text: str) -> list[str]:
    """Split on colons that aren't escaped with a backslash, keeping the escapes for unescape()."""
    parts, cur, i = [], "", 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            cur += text[i:i + 2]
            i += 2
            continue
        if ch == ":":
            parts.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    parts.append(cur)
    return parts


def unescape(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text, flags=re.S)


def _number(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def parse_occlusion(field: str) -> list[dict]:
    """The masks in an `Occlusion` field, in the order they appear. Each is {"cloze": 1, "shape": "rect", ...} with
    the numbers Anki stored (left, top, width, height, rx, ry as floats), "points" as [[x, y], ...] for a polygon,
    "text" for a text shape, and "oi" (the cloze's ordinal within the note) when present. Entries that aren't a known
    shape or have no usable position are skipped, never guessed at."""
    out = []
    for m in _CLOZE.finditer(field or ""):
        parts = split_unescaped(m.group(2))
        shape = parts[0]
        if shape not in SHAPES:
            continue
        values: dict[str, str] = {}
        for p in parts[1:]:
            if "=" in p:
                k, _, v = p.partition("=")
                values[k] = unescape(v)
        mask: dict[str, Any] = {"cloze": int(m.group(1)), "shape": shape}
        for k in ("left", "top", "width", "height", "rx", "ry", "angle", "fs"):
            if k in values and (n := _number(values[k])) is not None:
                mask[k] = n
        if "oi" in values:
            mask["oi"] = values["oi"]
        if shape == "polygon":
            pts = []
            for pair in values.get("points", "").split():
                xy = pair.split(",")
                if len(xy) == 2 and None not in (_number(xy[0]), _number(xy[1])):
                    pts.append([float(xy[0]), float(xy[1])])
            if len(pts) < 3:
                continue
            mask["points"] = pts
        elif shape == "text":
            mask["text"] = values.get("text", "")
            if "left" not in mask or "top" not in mask:
                continue
        elif not all(k in mask for k in ("left", "top", "width", "height")):
            continue
        out.append(mask)
    return out


def box(mask: dict) -> tuple[float, float, float, float] | None:
    """(left, top, right, bottom) of a mask in the units Anki stored it in, or None when it has no extent."""
    if mask["shape"] == "polygon":
        xs = [p[0] for p in mask["points"]]
        ys = [p[1] for p in mask["points"]]
        return min(xs), min(ys), max(xs), max(ys)
    if mask["shape"] == "text":
        return mask["left"], mask["top"], mask["left"], mask["top"]
    return mask["left"], mask["top"], mask["left"] + mask["width"], mask["top"] + mask["height"]


def to_pixels(mask: dict, width: int, height: int) -> dict:
    """The mask's box as whole pixels on an image of this size: {"left", "top", "right", "bottom"} clamped to the
    image. Positions up to 1.0 are fractions of the image (what Anki stores); a bigger number means the note holds
    pixels already, and is used as is."""
    b = box(mask)
    if b is None:
        raise ValueError("mask has no position")
    given = [c for pt in mask["points"] for c in pt] if mask["shape"] == "polygon" else [
        mask[k] for k in ("left", "top", "width", "height") if k in mask]
    fractions = max(given) <= 1.0001  # judged on what was stored, so a fraction mask running past the edge stays one
    sx, sy = (width, height) if fractions else (1, 1)
    l, t, r, bt = b[0] * sx, b[1] * sy, b[2] * sx, b[3] * sy
    clamp = lambda v, hi: max(0, min(int(round(v)), hi))
    return {"left": clamp(l, width), "top": clamp(t, height), "right": clamp(r, width), "bottom": clamp(bt, height)}


def group_by_cloze(masks: list[dict]) -> dict[int, list[dict]]:
    """Masks by card number: c1's masks are hidden on card 1, and so on. Several masks can share a number (hidden
    together), and one mask alone on a number is the usual "hide one, guess one"."""
    groups: dict[int, list[dict]] = {}
    for m in masks:
        groups.setdefault(m["cloze"], []).append(m)
    return dict(sorted(groups.items()))


def image_filename(field: str) -> str | None:
    """The media file named by the first <img> in a field, or None. HTML entities for & are undone."""
    m = _SRC.search(field or "")
    if not m:
        return None
    name = next(g for g in m.groups() if g is not None)
    return name.replace("&amp;", "&") or None


def image_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) of a PNG, JPEG, GIF or WebP from its first bytes, or None when it isn't one of those."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", data[16:24])
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return struct.unpack("<HH", data[6:10])
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            kind = data[12:16]
            if kind == b"VP8X":
                return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
            if kind == b"VP8L":
                bits = int.from_bytes(data[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if kind == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                length = struct.unpack(">H", data[i + 2:i + 4])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                i += 2 + length
    except struct.error:
        return None
    return None


def parse_ioe_svg(svg: str) -> list[dict]:
    """The masks in an Image Occlusion Enhanced SVG (its "Original Mask" file), as the same dicts parse_occlusion
    makes but with positions in pixels and "cloze" counting the masks from 1, one card each (the add-on's default).
    Returns [] when the file isn't an SVG with shapes. The SVG's own width/height (or viewBox) is returned as the
    first value of "size" on every mask so the caller can turn pixels into fractions."""
    try:
        root = ET.fromstring(svg)
    except ET.ParseError:
        return []
    size = None
    vb = root.get("viewBox")
    if vb:
        nums = [_number(x) for x in re.split(r"[ ,]+", vb.strip())]
        if len(nums) == 4 and None not in nums and nums[2] > 0 and nums[3] > 0:
            size = (nums[2], nums[3])
    if size is None:
        w, h = _number(re.sub(r"[a-z%]+$", "", root.get("width", ""))), _number(re.sub(r"[a-z%]+$", "", root.get("height", "")))
        if w and h:
            size = (w, h)
    masks: list[dict] = []
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        g = lambda k: _number(el.get(k, ""))
        mask: dict[str, Any] | None = None
        if tag == "rect" and None not in (g("x"), g("y"), g("width"), g("height")) and g("width") and g("height"):
            mask = {"shape": "rect", "left": g("x"), "top": g("y"), "width": g("width"), "height": g("height")}
        elif tag == "ellipse" and None not in (g("cx"), g("cy"), g("rx"), g("ry")):
            mask = {"shape": "ellipse", "left": g("cx") - g("rx"), "top": g("cy") - g("ry"),
                    "width": 2 * g("rx"), "height": 2 * g("ry"), "rx": g("rx"), "ry": g("ry")}
        elif tag == "polygon":
            pts = []
            for pair in re.split(r"\s+", (el.get("points") or "").strip()):
                xy = pair.split(",")
                if len(xy) == 2 and None not in (_number(xy[0]), _number(xy[1])):
                    pts.append([float(xy[0]), float(xy[1])])
            if len(pts) >= 3:
                mask = {"shape": "polygon", "points": pts}
        if mask is not None:
            mask["cloze"] = len(masks) + 1
            if size:
                mask["size"] = list(size)
            masks.append(mask)
    return masks


def note_kind(fields: dict[str, str]) -> str | None:
    """"native" (Anki's image occlusion), "enhanced" (Image Occlusion Enhanced) or None, from the field names and
    contents. Field names are compared ignoring case."""
    names = {k.casefold(): k for k in fields}
    if "occlusion" in names and "image" in names and "image-occlusion:" in (fields[names["occlusion"]] or ""):
        return "native"
    if "image" in names and ("original mask" in names or "question mask" in names):
        return "enhanced"
    return None


def read_note(fields: dict[str, str], media: dict[str, bytes | str] | None = None) -> dict:
    """Everything the converter needs from one IO note's fields: {"kind", "image", "size", "header", "extra",
    "masks": [{"cloze", "shape", "box": {pixels}, "fraction": {left, top, right, bottom}, ...}], "problems": [..]}.
    `media` maps file names to their bytes (or text for the SVG), so this stays free of Anki; a file missing from it
    is reported in "problems" and its masks are left out rather than guessed. Raises ValueError for a note that isn't
    an image occlusion note."""
    media = media or {}
    kind = note_kind(fields)
    if kind is None:
        raise ValueError("Not an image occlusion note.")
    by = {k.casefold(): v for k, v in fields.items()}
    problems: list[str] = []
    image = image_filename(by.get("image", ""))
    size = None
    if image is None:
        problems.append("The Image field has no picture.")
    elif image not in media:
        problems.append(f"Picture {image} was not found in the media folder.")
    else:
        data = media[image]
        size = image_size(data) if isinstance(data, (bytes, bytearray)) else None
        if size is None:
            problems.append(f"Couldn't read the size of {image}.")
    masks: list[dict] = []
    if kind == "native":
        raw = parse_occlusion(by["occlusion"])
        if not raw:
            problems.append("No masks found in the Occlusion field.")
    else:
        svg_name = image_filename(by.get("original mask", "") or by.get("question mask", ""))
        svg = media.get(svg_name) if svg_name else None
        if isinstance(svg, (bytes, bytearray)):
            svg = svg.decode("utf-8", "replace")
        raw = parse_ioe_svg(svg) if isinstance(svg, str) else []
        if not raw:
            problems.append("Couldn't read the masks from the add-on's mask file.")
    for m in raw:
        row = {k: v for k, v in m.items() if k != "size"}
        if size is None:
            # No picture size: keep only masks already stored as fractions.
            b = box(m)
            given = [c for pt in m["points"] for c in pt] if m["shape"] == "polygon" else [
                m[k] for k in ("left", "top", "width", "height") if k in m]
            if b is None or max(given) > 1.0001:
                continue
            row["fraction"] = dict(zip(("left", "top", "right", "bottom"), (round(v, 4) for v in b)))
            masks.append(row)
            continue
        w, h = size
        if m.get("size"):  # pixels of the add-on's SVG: scale to the picture
            sw, sh = m["size"]
            b = box(m)
            scaled = dict(m)
            fx, fy = w / sw, h / sh
            for k in ("left", "width", "rx"):
                if k in scaled:
                    scaled[k] *= fx
            for k in ("top", "height", "ry"):
                if k in scaled:
                    scaled[k] *= fy
            if "points" in scaled:
                scaled["points"] = [[x * fx, y * fy] for x, y in scaled["points"]]
            m = scaled
        px = to_pixels(m, w, h)
        row["box"] = px
        row["fraction"] = {"left": round(px["left"] / w, 4), "top": round(px["top"] / h, 4),
                           "right": round(px["right"] / w, 4), "bottom": round(px["bottom"] / h, 4)}
        masks.append(row)
    return {"kind": kind, "image": image, "size": list(size) if size else None,
            "header": by.get("header", ""), "extra": by.get("back extra", "") or by.get("remarks", ""),
            "masks": masks, "cards": {str(k): [m["shape"] for m in v] for k, v in group_by_cloze(masks).items()},
            "problems": problems}
