// Finds the message box on the ChatGPT, Claude or Gemini page and puts text into it. Shared by the add-on's AI
// sidebar (sidebar.py, run in Qt WebEngine) and the daily site check (scripts/watch_sidebar_sites.py, run in
// Playwright), so both test exactly the same code. Defines window.__aic; every function returns JSON text.
//
// Only submit() sends anything; the sidebar normally sends by pressing Enter in the box like a person would.
(() => {
  if (window.__aic && window.__aic.v === 1) return;

  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width >= 40 && r.height >= 10 && s.visibility !== "hidden" && s.display !== "none";
  };
  const editable = (el) =>
    !!el && !el.disabled && !el.readOnly &&
    (el.isContentEditable || el.tagName === "TEXTAREA");

  // The first visible, editable element matched by the site's selectors (or inside one of them).
  function bySelectors(selectors) {
    for (const sel of selectors || []) {
      let found;
      try { found = document.querySelectorAll(sel); } catch (e) { continue; }
      for (const el of found) {
        const target = editable(el) ? el : el.querySelector('[contenteditable="true"], textarea');
        if (target && editable(target) && visible(target)) return target;
      }
    }
    return null;
  }

  // When the site changed and no selector matches: the most likely message box on the page.
  const HINT = /message|prompt|ask|chat|reply|talk|enter|type/i;
  function guess() {
    let best = null, bestScore = -1;
    for (const el of document.querySelectorAll('[contenteditable="true"], textarea')) {
      if (!editable(el) || !visible(el)) continue;
      if (el.closest('nav, aside, [role="dialog"][aria-modal="true"], [role="search"]')) continue;
      const r = el.getBoundingClientRect();
      const label = [el.getAttribute("aria-label"), el.getAttribute("placeholder"),
                     el.getAttribute("data-placeholder"), el.id, el.className].join(" ");
      let score = Math.min(r.width, 1200) / 10;
      if (HINT.test(label)) score += 100;
      if (r.top > window.innerHeight * 0.35) score += 40;   // chat boxes sit low on the page
      if (score > bestScore) { best = el; bestScore = score; }
    }
    return best;
  }

  // Never anywhere near a sign-in form: on a page with a password box this script does nothing at all.
  const signInPage = () => !!document.querySelector('input[type="password" i], input[autocomplete~="current-password" i]');

  function find(selectors) {
    if (signInPage()) return null;
    const el = bySelectors(selectors);
    if (el) return { el, guessed: false };
    const g = guess();
    return g ? { el: g, guessed: true } : null;
  }

  const valueOf = (el) => (el.tagName === "TEXTAREA" ? el.value : el.innerText) || "";
  const norm = (s) => String(s || "").replace(/\s+/g, " ").trim();

  function caretToEnd(el) {
    el.focus();
    if (el.tagName === "TEXTAREA") { el.setSelectionRange(el.value.length, el.value.length); return; }
    const range = document.createRange();
    range.selectNodeContents(el);
    range.collapse(false);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
  }

  // A selector that picks out this element, preferring stable attributes over class names.
  function suggest(el) {
    const tag = el.tagName.toLowerCase();
    const q = (v) => JSON.stringify(v);
    const tries = [];
    if (el.id && !/\d{3,}|[:]/.test(el.id)) tries.push("#" + CSS.escape(el.id));
    for (const a of ["data-testid", "data-test-id", "aria-label", "name", "placeholder", "data-placeholder"]) {
      const v = el.getAttribute(a);
      if (v && v.length < 80) tries.push(`${tag}[${a}=${q(v)}]`);
    }
    const stable = [...el.classList].filter((c) => /^[a-zA-Z][\w-]{2,}$/.test(c) && !/\d{2,}|__|^css-|^sc-/.test(c));
    if (el.isContentEditable) {
      if (stable.length) tries.push(`${tag}.${stable.slice(0, 2).map((c) => CSS.escape(c)).join(".")}[contenteditable="true"]`);
      tries.push(`${tag}[contenteditable="true"]`);
    } else if (stable.length) {
      tries.push(`${tag}.${stable.slice(0, 2).map((c) => CSS.escape(c)).join(".")}`);
    }
    for (const sel of tries) {
      try { if (bySelectors([sel]) === el) return sel; } catch (e) { /* invalid selector */ }
    }
    return null;
  }

  function describe(el) {
    const r = el.getBoundingClientRect();
    return {
      tag: el.tagName.toLowerCase(), id: el.id || "", classes: String(el.className || "").slice(0, 120),
      testid: el.getAttribute("data-testid") || "", label: el.getAttribute("aria-label") || "",
      placeholder: el.getAttribute("placeholder") || el.getAttribute("data-placeholder") || "",
      box: [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)],
      suggested: suggest(el),
    };
  }

  const out = (v) => JSON.stringify(v);

  window.__aic = {
    v: 1,
    // Focus the message box with the caret at the end. {found, guessed, box}
    focus(selectors) {
      const f = find(selectors);
      if (!f) return out({ found: false, signIn: signInPage() });
      caretToEnd(f.el);
      return out({ found: true, guessed: f.guessed, box: describe(f.el) });
    },
    // Whether the message box now holds this text (ignoring spacing). {found, contains, length}
    contains(selectors, text) {
      const f = find(selectors);
      if (!f) return out({ found: false, contains: false });
      const have = norm(valueOf(f.el));
      return out({ found: true, contains: have.includes(norm(text)), length: have.length });
    },
    // Fallback when a real paste didn't land: a paste event the page handles itself, then typing it in.
    insertText(selectors, text) {
      const f = find(selectors);
      if (!f) return out({ found: false, contains: false });
      caretToEnd(f.el);
      const ok = () => norm(valueOf(f.el)).includes(norm(text));
      let how = "";
      try {
        const dt = new DataTransfer();
        dt.setData("text/plain", text);
        f.el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
        if (ok()) how = "paste-event";
      } catch (e) { /* older engines */ }
      if (!how) {
        if (f.el.tagName === "TEXTAREA") {
          const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
          setter.call(f.el, f.el.value + text);
          f.el.dispatchEvent(new Event("input", { bubbles: true }));
        } else {
          document.execCommand("insertText", false, text);
        }
        if (ok()) how = "typed";
      }
      return out({ found: true, contains: !!how, how });
    },
    // Click the site's send button, if one is showing and enabled. {clicked}
    submit(selectors) {
      if (signInPage()) return out({ clicked: false });
      for (const sel of selectors || []) {
        let found;
        try { found = document.querySelectorAll(sel); } catch (e) { continue; }
        for (const b of found) {
          if (visible(b) && !b.disabled && b.getAttribute("aria-disabled") !== "true") {
            b.click();
            return out({ clicked: true });
          }
        }
      }
      return out({ clicked: false });
    },
    // How many attached files the page shows (for checking that an image paste worked).
    attachments(selectors) {
      const seen = new Set();
      for (const sel of selectors || []) {
        try { document.querySelectorAll(sel).forEach((el) => seen.add(el)); } catch (e) { /* invalid */ }
      }
      return out({ count: seen.size });
    },
    // Every visible text box on the page, for the site check's report when the site has changed.
    candidates() {
      const all = [...document.querySelectorAll('[contenteditable="true"], textarea')]
        .filter((el) => editable(el) && visible(el)).map(describe);
      const g = guess();
      return out({ candidates: all, guess: g ? describe(g) : null });
    },
  };
})();
