// The front of the card exactly as the user sees it in Anki's reviewer: only text and images that are actually
// drawn and visible. Run by sidebar.py in the reviewer, in its own JavaScript world (card scripts can't change this
// code). Anything a card hides (CSS classes, zero-size or transparent text, off-screen, clipped, collapsed, removed
// by a script) never reaches the AI. With the answer showing, only what is above <hr id=answer> counts.
// Returns JSON: {text, images: [src, ...]}; the text says "[image N]" where each image is.
(() => {
  const root = document.getElementById("qa") || document.body;
  const answerLine = document.getElementById("answer");
  const docW = Math.max(document.documentElement.scrollWidth, window.innerWidth);
  const docH = Math.max(document.documentElement.scrollHeight, window.innerHeight);

  const beforeAnswer = (node) =>
    !answerLine || !!(answerLine.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_PRECEDING);

  // Opacity multiplies down the tree; display/visibility/clipping can come from any ancestor.
  function elementVisible(el) {
    let opacity = 1;
    for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (s.display === "none" || s.visibility === "hidden" || s.visibility === "collapse") return false;
      if (s.contentVisibility === "hidden") return false;
      opacity *= parseFloat(s.opacity || "1");
      if (opacity < 0.3) return false;
      if (s.clipPath && s.clipPath !== "none") return false;
      if (s.clip && s.clip !== "auto") return false;
      if (s.filter && /opacity\(0|blur\((?!0)/.test(s.filter)) return false;
    }
    return true;
  }

  // Inside a closed <details>, only its <summary> is shown.
  function inClosedDetails(node) {
    for (let child = node, e = node.parentElement; e; child = e, e = e.parentElement) {
      if (e.tagName === "DETAILS" && !e.open && !(child.tagName === "SUMMARY")) return true;
    }
    return false;
  }

  // The part of a box that is really on the page: inside every element from `clipFrom` up that cuts off
  // overflow, and inside the document.
  function shownArea(rect, clipFrom) {
    let l = rect.left + scrollX, t = rect.top + scrollY, r = rect.right + scrollX, b = rect.bottom + scrollY;
    for (let e = clipFrom; e && e !== document.documentElement; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (s.overflowX !== "visible" || s.overflowY !== "visible") {
        const c = e.getBoundingClientRect();
        l = Math.max(l, c.left + scrollX); t = Math.max(t, c.top + scrollY);
        r = Math.min(r, c.right + scrollX); b = Math.min(b, c.bottom + scrollY);
      }
    }
    l = Math.max(l, 0); t = Math.max(t, 0); r = Math.min(r, docW); b = Math.min(b, docH);
    return { w: r - l, h: b - t };
  }

  function rgba(c) {
    const m = String(c).match(/[\d.]+/g) || [];
    return m.length >= 3 ? [+m[0], +m[1], +m[2], m.length > 3 ? +m[3] : 1] : [0, 0, 0, 1];
  }
  function background(el) {
    for (let e = el; e; e = e.parentElement) {
      const c = rgba(getComputedStyle(e).backgroundColor);
      if (c[3] > 0.5) return c;
    }
    return [255, 255, 255, 1];
  }
  // Text the same colour as what's behind it, or nearly transparent, can't be read.
  function readable(el) {
    const s = getComputedStyle(el);
    const fg = rgba(s.color), bg = background(el);
    if (fg[3] < 0.3) return false;
    if (parseFloat(s.fontSize) < 6) return false;
    const diff = Math.abs(fg[0] - bg[0]) + Math.abs(fg[1] - bg[1]) + Math.abs(fg[2] - bg[2]);
    return diff >= 60;
  }

  function textVisible(node) {
    const el = node.parentElement;
    if (!el || inClosedDetails(node) || !elementVisible(el) || !readable(el)) return false;
    const range = document.createRange();
    range.selectNodeContents(node);
    for (const rect of range.getClientRects()) {
      const a = shownArea(rect, el);  // the text's own element clips it too
      if (a.w >= 2 && a.h >= 4) return true;
    }
    return false;
  }

  function imageVisible(img) {
    if (inClosedDetails(img) || !elementVisible(img) || !img.complete || img.naturalWidth === 0) return false;
    const a = shownArea(img.getBoundingClientRect(), img.parentElement);
    return a.w >= 8 && a.h >= 8;
  }

  const BLOCK = /^(P|DIV|LI|TR|H[1-6]|UL|OL|TABLE|SECTION|ARTICLE|BLOCKQUOTE|PRE|HR|DL|DT|DD|FIGURE|FIGCAPTION|HEADER|FOOTER|CENTER|BR)$/;
  const SKIP = /^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT|BUTTON|INPUT|SELECT|TEXTAREA|OPTION|AUDIO|VIDEO|OBJECT|EMBED|IFRAME|SVG|CANVAS)$/;
  const parts = [], images = [];

  function walk(node) {
    if (node.nodeType === Node.TEXT_NODE) {
      if (node.data.trim() && beforeAnswer(node) && textVisible(node)) parts.push(node.data);
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    if (node === answerLine) return;
    const tag = node.tagName.toUpperCase();
    if (SKIP.test(tag)) return;
    if (tag === "IMG") {
      if (beforeAnswer(node) && imageVisible(node)) {
        images.push(node.getAttribute("src") || "");
        parts.push(` [image ${images.length}] `);
      }
      return;
    }
    if (BLOCK.test(tag)) parts.push("\n");
    for (const child of node.childNodes) walk(child);
    if (BLOCK.test(tag)) parts.push("\n");
  }
  walk(root);

  const text = parts.join("")
    .replace(/\[anki:play:[^\]]*\]|\[sound:[^\]]*\]/g, "")
    .replace(/ /g, " ")
    .split("\n").map((l) => l.replace(/[ \t\r\f\v]+/g, " ").trim()).join("\n")
    .replace(/\n{3,}/g, "\n\n").trim();
  return JSON.stringify({ text, images, frontShown: !!answerLine });
})()
