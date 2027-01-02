"""The front of the card being studied, ready for the AI sidebar's "Explain" button.

What the card shows is read from Anki's reviewer itself by card_visible.js, so only text and images the user can
actually see are sent; anything a card hides with styling or scripts never reaches the AI. This module turns that
into the message (resolve, message): each image the card shows becomes "[image 1]", "[image 2]"... in the text and
its file is pasted too, but only a file that really is in the collection's media folder. No Qt, so it can be tested
on its own.
"""

from __future__ import annotations

import os
import re
from urllib.parse import unquote

_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".avif", ".tif", ".tiff"}
MAX_IMAGES = 10
# Put before the card when only its answer side could be read (the back doesn't repeat the front, and the front
# wasn't on screen while the add-on could see it).
ANSWER_SIDE_NOTE = "(This is the card with its answer showing.)"
# Comes before the card in the message, after the instructions.
CARD_LABEL = "The card I'm reviewing:"


def _local_file(src: str, media_dir: str) -> str | None:
    """The media file an <img src> points to, only if it really is inside the media folder."""
    if re.match(r"^[a-z][a-z0-9+.-]*:", src, re.I):  # http:, data:, file: ...
        return None
    name = unquote(src.split("?", 1)[0].split("#", 1)[0])
    base = os.path.realpath(media_dir)
    path = os.path.realpath(os.path.join(base, name))
    if os.path.commonpath([base, path]) != base or not os.path.isfile(path):
        return None
    return path if os.path.splitext(path)[1].lower() in _IMAGE_EXT else None


def resolve(text: str, srcs: list[str], media_dir: str) -> tuple[str, list[str]]:
    """(text, image files) from what card_visible.js read. Images that aren't media files (web images, missing
    files) are left out and all shown the same way, so the text never tells which files exist."""
    files: list[str] = []
    for n, src in enumerate(srcs[:50], 1):
        path = _local_file(str(src), media_dir)
        if path and len(files) < MAX_IMAGES:
            files.append(path)
            text = text.replace(f"[image {n}]", f"[image #{len(files)}]", 1)
        else:
            text = text.replace(f"[image {n}]", "[image]", 1)
    return re.sub(r"\[image #(\d+)\]", r"[image \1]", text), files


def message(prompt: str, text: str, image_count: int, context: str = "") -> str:
    """What goes into the chat box: the user's instructions, a note about the card (e.g. that it's histology), then
    the front of the card."""
    body = text or ("(The front of this card is only the attached image.)" if image_count else "(The front is empty.)")
    if text and image_count:
        body += "\n\n" + ("(Image 1 is attached.)" if image_count == 1
                           else f"(Images 1 to {image_count} are attached, in that order.)")
    parts = [p for p in (prompt.strip(), context.strip()) if p]
    parts.append((CARD_LABEL + "\n" if parts else "") + body)
    return "\n\n".join(parts)


_HISTOLOGY = re.compile(r"histo|micrograph|microanatomy", re.I)


def context_note(deck: str, tags: list[str]) -> str:
    """A note for the AI when the card's deck or tags say it's histology, so it doesn't have to guess."""
    return "This card is from my histology studies." if _HISTOLOGY.search(" ".join([deck, *tags])) else ""
