"""The front of the card being studied, as plain text plus its image files, for the AI sidebar's "Send card" button.

Works on the rendered question HTML (card.question()), so templates, cloze deletions ("[...]") and
conditional fields come out the way the user sees them. Styles, scripts, sound tags, hidden hints and type-in
boxes are left out. Each local image becomes "[image 1]", "[image 2]"... in the text, and its file is returned so
it can be pasted into the chat too. No Qt, so it can be tested on its own.
"""

from __future__ import annotations

import os
import re
from html.parser import HTMLParser
from urllib.parse import unquote

_SKIP = {"style", "script", "head", "title", "template", "audio", "video", "object", "noscript", "button", "input",
         "select", "textarea", "svg", "canvas"}
_BLOCK = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "section", "article",
          "blockquote", "pre", "hr", "dl", "dt", "dd", "figure", "figcaption", "header", "footer", "center"}
_VOID = {"br", "img", "hr", "input", "meta", "link", "source", "wbr", "area", "base", "col", "embed", "track"}
_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".avif", ".tif", ".tiff"}
_PLAY = re.compile(r"\[anki:play:[^\]]*\]|\[sound:[^\]]*\]")


def _hidden(tag: str, attrs: dict[str, str]) -> bool:
    style = re.sub(r"\s", "", attrs.get("style", "").lower())
    if "display:none" in style or "visibility:hidden" in style or "hidden" in attrs:
        return True
    classes = attrs.get("class", "").split()
    return tag == "a" and "hint" in classes  # the "Show Hint" link; the hint itself is display:none


class _Front(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.images: list[str] = []
        self.stack: list[tuple[str, bool]] = []  # (tag, left out)

    def _out(self) -> bool:
        return any(skip for _, skip in self.stack)

    def handle_starttag(self, tag: str, attrs_list: list) -> None:
        attrs = {k: (v or "") for k, v in attrs_list}
        if tag in _BLOCK or tag == "br":
            self.parts.append("\n")
        if tag == "img" and not self._out() and not _hidden(tag, attrs):
            src = attrs.get("src", "").strip()
            if src:
                self.images.append(src)
                self.parts.append(f" [image {len(self.images)}] ")
        if tag not in _VOID:
            self.stack.append((tag, tag in _SKIP or _hidden(tag, attrs)))

    def handle_startendtag(self, tag: str, attrs_list: list) -> None:
        self.handle_starttag(tag, attrs_list)
        if tag not in _VOID and self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        if tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._out():
            self.parts.append(data)


def _tidy(text: str) -> str:
    text = _PLAY.sub("", text).replace("\xa0", " ")
    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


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


def extract(question_html: str, media_dir: str) -> tuple[str, list[str]]:
    """(text, image file paths) for the front of a card. Web images are named by address in the text instead."""
    parser = _Front()
    parser.feed(question_html)
    parser.close()
    text = _tidy("".join(parser.parts))
    files: list[str] = []
    for n, src in enumerate(parser.images, 1):
        path = _local_file(src, media_dir)
        if path:
            files.append(path)
        else:
            shown = src if re.match(r"^https?://", src, re.I) else "an image that couldn't be attached"
            text = text.replace(f"[image {n}]", f"[image: {shown}]", 1)
    # Renumber so the text matches the files that will actually be pasted.
    counter = iter(range(1, len(files) + 1))
    text = re.sub(r"\[image \d+\]", lambda _m: f"[image {next(counter)}]", text)
    return text, files


def message(prompt: str, text: str, image_count: int) -> str:
    """What goes into the chat box: the user's prompt, then the front of the card."""
    body = text or ("(The front of this card is only the attached image.)" if image_count else "(The front is empty.)")
    prompt = prompt.strip()
    return f"{prompt}\n\n{body}" if prompt else body
