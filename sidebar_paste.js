// SPDX-License-Identifier: AGPL-3.0-only
// Copyright (c) 2026 Tiancheng Zheng. Based on Anki Terminator by Shige (https://github.com/shigeyukey/Anki-Terminator-).
// Licensed under the GNU Affero General Public License v3; see LICENSE-AGPL. The rest of the add-on is MIT (LICENSE).
// Finds the message box on the ChatGPT, Claude or Gemini page and puts text into it. Shared by the add-on's AI
// sidebar (sidebar.py, run in Qt WebEngine) and the daily site check (scripts/watch_sidebar_sites.py, run in
// Playwright), so both test exactly the same code. Defines window.__aic; every function returns JSON text.
//
// Only submit() sends anything; the sidebar normally sends by pressing Enter in the box like a person would.
(() => {
  if (window.__aic && window.__aic.v === 4) return;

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


  // The model menu (Claude's deck sort picks a model before sending). A model button is only one whose text names a
  // model family, so no other button on the page is ever pressed.
  const MODEL_WORD = /\b(opus|sonnet|haiku|fable)\b/i;
  const wordIn = (want, text) => new RegExp("\\b" + want.replace(/[^\w ]/g, "") + "\\b", "i").test(text || "");
  const shown = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 &&
    getComputedStyle(el).visibility !== "hidden" && getComputedStyle(el).display !== "none"; };
  function modelButton(selectors) {
    const ok = (b) => b && shown(b) && MODEL_WORD.test(b.textContent || b.getAttribute("aria-label") || "")
      && !b.closest("nav, aside, [role=\"menu\"], [role=\"listbox\"]");
    for (const sel of selectors || []) {
      let found;
      try { found = document.querySelectorAll(sel); } catch (e) { continue; }
      for (const b of found) if (ok(b)) return b;
    }
    for (const b of document.querySelectorAll('button[aria-haspopup], [role="combobox"]')) if (ok(b)) return b;
    return null;
  }
  // A press the way a mouse makes one: menus open on pointerdown (Radix) or on click (most others).
  function press(el) {
    const at = el.getBoundingClientRect();
    const o = { bubbles: true, cancelable: true, composed: true, button: 0, buttons: 1, pointerType: "mouse",
                pointerId: 1, isPrimary: true, clientX: at.left + at.width / 2, clientY: at.top + at.height / 2 };
    for (const t of ["pointerover", "pointerenter", "pointermove"]) el.dispatchEvent(new PointerEvent(t, o));
    el.dispatchEvent(new PointerEvent("pointerdown", o));
    el.dispatchEvent(new MouseEvent("mousedown", o));
    el.dispatchEvent(new PointerEvent("pointerup", { ...o, buttons: 0 }));
    el.dispatchEvent(new MouseEvent("mouseup", { ...o, buttons: 0 }));
    el.dispatchEvent(new MouseEvent("click", { ...o, buttons: 0 }));
  }
  const MORE = /^\s*(more|other) models\b/i;
  function menuItems(selectors) {
    const seen = [];
    for (const sel of selectors || []) {
      let found;
      try { found = document.querySelectorAll(sel); } catch (e) { continue; }
      for (const el of found) if (!seen.includes(el) && shown(el)) seen.push(el);
    }
    return seen;
  }
  const off = (el) => el.getAttribute("aria-disabled") === "true" || el.hasAttribute("data-disabled") || el.disabled;

  const out = (v) => JSON.stringify(v);

  window.__aic = {
    v: 4,
    // Focus the message box with the caret at the end. {found, guessed, box, length (text already in it)}
    focus(selectors) {
      const f = find(selectors);
      if (!f) return out({ found: false, signIn: signInPage() });
      caretToEnd(f.el);
      return out({ found: true, guessed: f.guessed, box: describe(f.el), length: norm(valueOf(f.el)).length });
    },
    // Whether the message box really has the keyboard focus, in this (top) frame, right now. A paste or key
    // press goes wherever the focus is, so the add-on checks this before each one. {focused}
    focused(selectors) {
      const f = find(selectors);
      const a = document.activeElement;
      return out({ focused: !!f && document.hasFocus() && !!a && (a === f.el || f.el.contains(a)) });
    },
    // Whether the message box is the page's focused element, whether or not the window has the keyboard (the deck
    // list's button sends with the panel closed, so the window never has it). Key presses sent to the page go to
    // this element. {active}
    holds(selectors) {
      const f = find(selectors);
      const a = document.activeElement;
      return out({ active: !!f && !!a && (a === f.el || f.el.contains(a)) });
    },
    // While the add-on pastes, frames on the page (other sites' content) can't take the focus: they are made
    // inert, and so is any frame added meanwhile. guard(false) undoes exactly what guard(true) did.
    guard(on) {
      const mark = (fr) => { if (!fr.inert) { fr.inert = true; fr.setAttribute("data-aic-inert", ""); } };
      if (on) {
        document.querySelectorAll("iframe, frame, object, embed").forEach(mark);
        if (!window.__aicObserver) {
          window.__aicObserver = new MutationObserver((records) => {
            for (const r of records) for (const n of r.addedNodes) {
              if (n.nodeType !== 1) continue;
              if (/^(IFRAME|FRAME|OBJECT|EMBED)$/.test(n.tagName)) mark(n);
              n.querySelectorAll && n.querySelectorAll("iframe, frame, object, embed").forEach(mark);
            }
          });
          window.__aicObserver.observe(document.documentElement, { childList: true, subtree: true });
        }
      } else {
        if (window.__aicObserver) { window.__aicObserver.disconnect(); window.__aicObserver = null; }
        document.querySelectorAll("[data-aic-inert]").forEach((fr) => { fr.inert = false; fr.removeAttribute("data-aic-inert"); });
      }
      return out({ ok: true });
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
    // Click the site's send button, if one is showing and enabled. Only a button in the message box's own form
    // (or the few elements around it) counts, never one that shares, copies, links or deletes, whatever the
    // selectors say. {clicked}
    submit(selectors, inputSelectors) {
      if (signInPage()) return out({ clicked: false });
      const f = find(inputSelectors);
      if (!f) return out({ clicked: false });
      let area = f.el.closest("form");
      if (!area) { area = f.el; for (let i = 0; i < 4 && area.parentElement; i++) area = area.parentElement; }
      const NOT_SEND = /share|link|copy|delete|remove|feedback|report|public|export|download|upload|attach/i;
      for (const sel of selectors || []) {
        let found;
        try { found = area.querySelectorAll(sel); } catch (e) { continue; }
        for (const b of found) {
          const label = [b.getAttribute("aria-label"), b.getAttribute("data-testid"), b.getAttribute("title"),
                         b.textContent].join(" ");
          if (NOT_SEND.test(label) || b.tagName !== "BUTTON") continue;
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
    // The model the chat page is set to: {found, label}. Only Claude's deck sort uses the model functions.
    model(buttonSelectors) {
      const b = modelButton(buttonSelectors);
      return out({ found: !!b, label: b ? norm(b.textContent || b.getAttribute("aria-label")) : "" });
    },
    // Press the model button to open its menu. {pressed}
    openModels(buttonSelectors) {
      if (signInPage()) return out({ pressed: false });
      const b = modelButton(buttonSelectors);
      if (b) press(b);
      return out({ pressed: !!b });
    },
    // In the open model menu: press the first enabled option whose text has the word `want` ("Sonnet"), or, if none
    // shows, the "More models" entry once (more: true) so the next call sees its options. Never anything else.
    // {chosen, more, label, items}
    chooseModel(optionSelectors, want, moreTried) {
      if (signInPage()) return out({ chosen: false, more: false, items: 0 });
      const items = menuItems(optionSelectors);
      const pick = items.find((el) => !off(el) && !MORE.test(el.textContent) && wordIn(want, el.textContent));
      if (pick) { press(pick); return out({ chosen: true, more: false, label: norm(pick.textContent), items: items.length }); }
      const more = moreTried ? null : items.find((el) => !off(el) && MORE.test(el.textContent));
      if (more) {
        press(more);
        more.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true, cancelable: true }));
        return out({ chosen: false, more: true, items: items.length });
      }
      return out({ chosen: false, more: false, items: items.length });
    },
    // Close an open menu without choosing anything (Escape, as a person would).
    closeMenu() {
      const t = document.activeElement || document.body;
      t.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", keyCode: 27, bubbles: true, cancelable: true }));
      return out({ ok: true });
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
