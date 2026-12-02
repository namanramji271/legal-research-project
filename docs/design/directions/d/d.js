/* Direction D: renderers that replace the shared ones for this direction only, so A, B and C
   stay untouched. Loaded after ../shared/lb.js. Data: window.LB_DATA (real, from the backend). */
(function () {
  "use strict";
  var D = window.LB_DATA;
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  var root = document.documentElement;

  function el(tag, attrs, children) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "class") n.className = attrs[k];
      else if (k === "text") n.textContent = attrs[k];
      else if (k === "html") n.innerHTML = attrs[k];
      else n.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { if (c != null) n.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return n;
  }
  function $$(sel, r) { return Array.prototype.slice.call((r || document).querySelectorAll(sel)); }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function splitCase(name) { var m = String(name).match(/^(.*?)\s*(\[\d{4}\].*)$/); return m ? { title: m[1], cite: m[2] } : { title: name, cite: "" }; }
  function titleCase(s) {
    return String(s).toLowerCase().replace(/(^|[\s(.&@-])([a-z])/g, function (m, a, b) { return a + b.toUpperCase(); })
      .replace(/\bVersus\b/g, "v.");
  }
  var ICON = {
    grip: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M9 7l-5 5 5 5M15 7l5 5-5 5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    chevron: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M6 9l6 6 6-6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "Client summary": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M7 3.5h7l4 4V20a.5.5 0 0 1-.5.5h-10.5a.5.5 0 0 1-.5-.5V4a.5.5 0 0 1 .5-.5Z" stroke-linejoin="round"/><path d="M9.5 11.5h5M9.5 15h5" stroke-linecap="round"/></svg>',
    "Add to case file": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3.5 7V18a1.5 1.5 0 0 0 1.5 1.5h14a1.5 1.5 0 0 0 1.5-1.5V9a1.5 1.5 0 0 0-1.5-1.5h-7L10 5H5A1.5 1.5 0 0 0 3.5 6.5Z" stroke-linejoin="round"/><path d="M12 11v5M9.5 13.5h5" stroke-linecap="round"/></svg>',
    Compare: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="3.5" y="4.5" width="7" height="15" rx="1"/><rect x="13.5" y="4.5" width="7" height="15" rx="1"/></svg>',
  };

  /* ---------- light mode only for now (dark tokens stay, unpolished; ?theme=dark still previews them) ---------- */
  function forceLight() {
    if (!/[?&]theme=dark/.test(location.search)) root.setAttribute("data-theme", "light");
  }

  /* ---------- landing: "Try a section number" (no login) ----------
     Same rows the app's /mapping/all serves (shared/data.js mapping_rows, 18 CSV rows + 2 confirmed extras).
     Each code is looked up on its own: IPC n and BNS n can be different offences (a collision). */
  function renderSectionBox(container) {
    var rows = D.mapping_rows;
    var base = function (s) { return String(s).toUpperCase().replace(/\(\d+\)$/, ""); };
    var covered = "IPC 299–304A, 96–106, 34 and 149";
    var id = "secbox-" + Math.random().toString(36).slice(2, 7);
    var input = el("input", { id: id, class: "d-secbox-input", type: "text", inputmode: "text", autocomplete: "off", spellcheck: "false",
      maxlength: "8", placeholder: "103", "aria-describedby": id + "-hint" });
    var form = el("form", { class: "d-secbox-form", role: "search", "aria-label": "Look up a section number in both codes" }, [
      el("label", { for: id, class: "d-secbox-label", text: "Section number" }), input,
    ]);
    form.addEventListener("submit", function (e) { e.preventDefault(); });
    var hint = el("p", { id: id + "-hint", class: "d-secbox-hint", text: "Try 103, 302 or 304A. Covers " + covered + "." });
    var out = el("div", { class: "d-secbox-out", "aria-live": "polite", "aria-atomic": "true" });
    var examples = el("p", { class: "d-secbox-examples" }, [el("span", { text: "Examples:" })]);
    ["103", "302", "105", "34"].forEach(function (n) {
      var b = el("button", { type: "button", class: "d-secbox-ex", text: n });
      b.addEventListener("click", function () { input.value = n; show(); input.focus(); });
      examples.appendChild(b);
    });
    container.appendChild(form);
    container.appendChild(hint);
    container.appendChild(examples);
    container.appendChild(out);

    function chipNode(code, num) {
      return el("span", { class: "lb-chip lb-chip-" + code.toLowerCase() }, [el("span", { class: "lb-chip-code", text: code }), el("span", { class: "lb-chip-num", text: num })]);
    }
    function line(code, row) {
      var own = code === "IPC" ? row.ipc_section : row.bns_section;
      var other = code === "IPC" ? row.bns_section : row.ipc_section;
      var otherCode = code === "IPC" ? "BNS" : "IPC";
      return el("div", { class: "d-secbox-row d-secbox-" + code.toLowerCase() }, [
        el("dt", {}, [chipNode(code, own)]),
        el("dd", {}, [
          el("span", { class: "d-secbox-title", text: row.section_title }),
          el("a", { class: "d-secbox-link", href: "app.html?view=mapping", "aria-label": code + " " + own + " is " + otherCode + " " + other + ": open in IPC ↔ BNS" }, [
            chipNode(code, own), el("span", { class: "lb-badge-arrow", "aria-hidden": "true", text: "→" }), chipNode(otherCode, other),
          ]),
        ]),
      ]);
    }
    function show() {
      var q = input.value.trim().toUpperCase().replace(/^(IPC|BNS|SECTION|SEC\.?|S\.)\s*/, "");
      out.textContent = "";
      if (!q) return;
      if (!/^\d{1,3}[A-Z]?(\(\d+\))?$/.test(q)) {
        out.appendChild(el("p", { class: "lb-status lb-status-notice", text: "Type a section number such as 103 or 304A." }));
        return;
      }
      var ipc = rows.filter(function (r) { return base(r.ipc_section) === base(q); })[0];
      var bns = rows.filter(function (r) { return base(r.bns_section) === base(q); })[0];
      if (!ipc && !bns) {
        out.appendChild(el("p", { class: "lb-status lb-status-notice" }, [el("strong", { text: "Not in this tool. " }),
          "Section " + q + " is not among the " + rows.length + " sections this tool maps (" + covered + ")."]));
        return;
      }
      var collision = ipc && bns && ipc !== bns;
      if (collision) {
        out.appendChild(el("p", { class: "d-secbox-collision" }, [
          el("span", { class: "d-secbox-mark", "aria-hidden": "true", text: "!" }),
          el("strong", { text: "Collision: section " + base(q) + " means different things in the two codes." }),
        ]));
      }
      var dl = el("dl", { class: "d-secbox-list" });
      if (ipc) dl.appendChild(line("IPC", ipc));
      else dl.appendChild(el("div", { class: "d-secbox-row is-none" }, [el("dt", {}, [chipNode("IPC", q)]), el("dd", { text: "Not among the IPC sections this tool maps." })]));
      if (bns) dl.appendChild(line("BNS", bns));
      else dl.appendChild(el("div", { class: "d-secbox-row is-none" }, [el("dt", {}, [chipNode("BNS", q)]), el("dd", { text: "Not among the BNS sections this tool maps." })]));
      out.appendChild(dl);
    }
    input.addEventListener("input", show);
    input.value = "103";
    show();
  }

  /* ---------- translation before/after: stacked fixed panes, clip-path reveal, handle-only drag ---------- */
  function renderTS(container) {
    var t = D.translation_slider, tr = t.translations[0];
    function pane(list, side) {
      var key = side === "off" ? "103" : tr.ipc;
      var hits = list.filter(function (r) { return (r.ipc_sections || []).indexOf(key) >= 0; }).length;
      var ol = el("ol", { class: "d-ts-list" });
      list.forEach(function (r) {
        var c = splitCase(r.case_name);
        var meta = el("span", { class: "d-ts-meta" }, [el("span", { text: String(r.year) }), el("span", { text: "· IPC" })]);
        (r.ipc_sections || []).forEach(function (s) { meta.appendChild(el("span", { class: "d-ts-sec" + (s === key ? " is-key" : ""), text: s })); });
        ol.appendChild(el("li", { class: "d-ts-item" }, [el("span", { class: "d-ts-name", text: titleCase(c.title), title: titleCase(c.title) }), meta]));
      });
      var tag = side === "off" ? "Translation off" : "Translation on";
      var head = side === "off" ? "Searched “" + t.query + "” as written" : "Searched as “" + t.retrieval_query_on + "”";
      var sub = side === "off"
        ? hits + " of " + list.length + " results list IPC 103, private defence of property: the number matched its IPC meaning."
        : hits + " of " + list.length + " results list IPC " + tr.ipc + ", murder: the section BNS " + tr.bns + " replaced.";
      return el("div", { class: "d-ts-pane d-ts-" + side, role: "group", "aria-label": tag + ". " + head + ". " + sub }, [
        el("p", { class: "d-ts-tag", text: tag }), el("p", { class: "d-ts-head", text: head }), el("p", { class: "d-ts-sub", text: sub }), ol,
      ]);
    }
    var stage = el("div", { class: "d-ts-stage" }, [pane(t.off, "off"), pane(t.on, "on")]);
    var divider = el("div", { class: "d-ts-divider", role: "slider", tabindex: "0", "aria-orientation": "horizontal",
      "aria-label": "Divider between translation off (left) and translation on (right)", "aria-valuemin": "0", "aria-valuemax": "100" },
      [el("span", { class: "d-ts-grip", html: ICON.grip })]);
    stage.appendChild(divider);
    container.appendChild(stage);
    container.appendChild(el("p", { class: "d-ts-note", text:
      "Drag the round handle, or focus it and use the arrow keys. Real top-5 results from this collection (BM25 + stopwords). " + tr.note + "." }));

    var value = 50, pending = null, raf = 0;
    function paint() {
      raf = 0;
      if (pending == null) return;
      value = pending; pending = null;
      stage.style.setProperty("--split", value + "%");
      divider.setAttribute("aria-valuenow", String(Math.round(value)));
      divider.setAttribute("aria-valuetext", Math.round(value) + "% translation off, " + Math.round(100 - value) + "% translation on");
    }
    function set(v, now) {
      pending = Math.max(0, Math.min(100, v));
      if (now) { paint(); return; }
      if (!raf) raf = requestAnimationFrame(paint);
    }
    set(50, true);

    var dragging = false, rect = null;
    divider.addEventListener("pointerdown", function (e) {
      if (e.button !== 0 && e.pointerType === "mouse") return;
      e.preventDefault();
      dragging = true; rect = stage.getBoundingClientRect();
      divider.setPointerCapture(e.pointerId);
      stage.classList.add("is-dragging");
    });
    divider.addEventListener("pointermove", function (e) {
      if (!dragging) return;
      set(((e.clientX - rect.left) / rect.width) * 100);
    });
    function end(e) {
      if (!dragging) return;
      dragging = false;
      stage.classList.remove("is-dragging");
      if (divider.hasPointerCapture && divider.hasPointerCapture(e.pointerId)) divider.releasePointerCapture(e.pointerId);
    }
    divider.addEventListener("pointerup", end);
    divider.addEventListener("pointercancel", end);
    divider.addEventListener("lostpointercapture", function () { dragging = false; stage.classList.remove("is-dragging"); });
    divider.addEventListener("keydown", function (e) {
      var step = e.shiftKey ? 10 : 2, v = pending != null ? pending : value;
      if (e.key === "ArrowLeft" || e.key === "ArrowDown") v -= step;
      else if (e.key === "ArrowRight" || e.key === "ArrowUp") v += step;
      else if (e.key === "PageDown") v -= 10;
      else if (e.key === "PageUp") v += 10;
      else if (e.key === "Home") v = 0;
      else if (e.key === "End") v = 100;
      else return;
      e.preventDefault();
      set(v);
    });
  }

  /* ---------- lens: IPC 304 text, BNS 105 wording inside a tighter ring with a centre dot ---------- */
  function renderLens(container) {
    var d = D.detail_304, ops = d.diff;
    function layer(side) {
      var p = el("p", { class: "lb-statute" });
      ops.forEach(function (o, i) {
        if (i > 0) p.appendChild(document.createTextNode(" "));
        var shown = o.op === "equal" || (side === "ipc" ? o.op === "removed" : o.op === "added");
        var span = el("span", { class: o.op === "equal" ? "" : "lb-lens-" + o.op, text: o.text });
        if (!shown) { span.classList.add("is-ghost"); span.setAttribute("aria-hidden", "true"); }
        p.appendChild(span);
      });
      return p;
    }
    var ipc = el("div", { class: "d-lens-layer d-lens-ipc" }, [layer("ipc")]);
    var bns = el("div", { class: "d-lens-layer d-lens-bns", "aria-hidden": "true" }, [layer("bns")]);
    var stage = el("div", { class: "d-lens-stage" }, [ipc, bns, el("span", { class: "d-lens-ring", "aria-hidden": "true" }), el("span", { class: "d-lens-dot", "aria-hidden": "true" })]);
    var toggle = el("button", { type: "button", class: "d-toggle", "aria-pressed": "false", text: "Show BNS " + d.mapping.bns_section + " wording" });
    container.appendChild(stage);
    container.appendChild(el("div", { class: "d-lens-foot" }, [
      toggle,
      el("p", { class: "d-lens-key", "aria-hidden": "true" }, [
        el("span", {}, [el("i", { class: "k-rem", text: "life]," }), "words only in IPC " + d.mapping.ipc_section]),
        el("span", {}, [el("i", { class: "k-add" }), "where BNS " + d.mapping.bns_section + " adds words"]),
      ]),
    ]));
    var R = 62; /* was 92: the ring now sits closer to the pointer while still reading a phrase */
    stage.style.setProperty("--lr", R + "px");
    var raf = 0, px = 0, py = 0;
    function move(e) {
      var r = stage.getBoundingClientRect();
      px = e.clientX - r.left; py = e.clientY - r.top;
      if (!raf) raf = requestAnimationFrame(function () { raf = 0; stage.style.setProperty("--lx", px + "px"); stage.style.setProperty("--ly", py + "px"); });
      stage.classList.add("is-active");
    }
    stage.addEventListener("pointermove", move);
    stage.addEventListener("pointerdown", move);
    stage.addEventListener("pointerleave", function () { stage.classList.remove("is-active"); });
    toggle.addEventListener("click", function () {
      var full = !stage.classList.contains("is-full");
      stage.classList.toggle("is-full", full);
      toggle.setAttribute("aria-pressed", full ? "true" : "false");
      toggle.textContent = full ? "Show IPC " + d.mapping.ipc_section + " wording" : "Show BNS " + d.mapping.bns_section + " wording";
      bns.setAttribute("aria-hidden", full ? "false" : "true");
      ipc.setAttribute("aria-hidden", full ? "true" : "false");
    });
  }

  /* ---------- answer with Show full answer / Show less ---------- */
  function md(text) {
    var out = [], list = null;
    text.split("\n").forEach(function (line) {
      var l = line.trim();
      if (!l) { list = null; return; }
      var inline = esc(l).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, '<cite class="lb-cite-ok">$1</cite>').replace(/\*(.+?)\*/g, "<em>$1</em>");
      var h = l.match(/^#{1,6}\s+(.*)$/);
      if (h) { list = null; out.push("<h4>" + inline.replace(/^#{1,6}\s+/, "") + "</h4>"); return; }
      if (/^[*-]\s+/.test(l)) { if (!list) { list = []; out.push(list); } list.push("<li>" + inline.replace(/^[*-]\s+/, "") + "</li>"); return; }
      list = null; out.push("<p>" + inline + "</p>");
    });
    return out.map(function (b) { return Array.isArray(b) ? "<ul>" + b.join("") + "</ul>" : b; }).join("");
  }
  function renderAnswer(container) {
    var q = D.qa_examples[container.getAttribute("data-qa") || "B1"];
    var keep = parseInt(container.getAttribute("data-blocks") || "4", 10);
    var body = el("div", { id: "answer-body-" + q.id, html: md(q.answer) });
    container.appendChild(body);
    var kids = Array.prototype.slice.call(body.children);
    /* never end the short version on a heading with nothing under it */
    while (keep > 1 && kids[keep - 1] && kids[keep - 1].tagName === "H4") keep--;
    var extra = kids.slice(keep);
    if (!extra.length) return;
    var btn = el("button", { type: "button", class: "d-more", "aria-expanded": "false", "aria-controls": body.id });
    var label = el("span");
    btn.appendChild(label);
    btn.insertAdjacentHTML("beforeend", ICON.chevron);
    container.appendChild(btn);
    function set(open) {
      extra.forEach(function (n) { n.hidden = !open; });
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      label.textContent = open ? "Show less" : "Show full answer";
    }
    set(false);
    btn.addEventListener("click", function () {
      var open = btn.getAttribute("aria-expanded") !== "true";
      if (open) { set(true); extra[0].setAttribute("tabindex", "-1"); return; }
      /* collapsing: keep the button where the reader's eye is, so the page doesn't jump to the sources */
      var before = btn.getBoundingClientRect().top;
      set(false);
      var after = btn.getBoundingClientRect().top;
      window.scrollBy({ top: after - before, behavior: "instant" });
      if (container.getBoundingClientRect().top < 0) container.scrollIntoView({ block: "start", behavior: reduced.matches ? "auto" : "smooth" });
    });
  }

  /* ---------- result actions: add the icons (labels stay from the shared renderer) ---------- */
  function decorateActions() {
    $$(".lb-act").forEach(function (b) {
      var text = b.textContent.trim();
      if (!ICON[text] || b.querySelector("svg")) return;
      b.textContent = "";
      b.insertAdjacentHTML("beforeend", ICON[text]);
      b.appendChild(el("span", { text: text }));
    });
  }

  /* ---------- feature cards: very small tilt (max ~1.5deg), off for reduced motion ---------- */
  function initTilt() {
    if (reduced.matches) return;
    $$("[data-d-tilt]").forEach(function (card) {
      card.addEventListener("pointermove", function (e) {
        if (e.pointerType !== "mouse") return;
        var r = card.getBoundingClientRect();
        var x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
        card.style.setProperty("--rx", (-y * 1.4).toFixed(2) + "deg");
        card.style.setProperty("--ry", (x * 1.8).toFixed(2) + "deg");
      });
      card.addEventListener("pointerleave", function () { card.style.removeProperty("--rx"); card.style.removeProperty("--ry"); });
    });
  }

  /* ---------- "Method notes" links: real links to the (future) How it works page ---------- */
  function initMethodLinks() {
    $$(".lb-pop-more").forEach(function (a) {
      if (a.getAttribute("href") === "#") a.setAttribute("href", "#how-it-works");
    });
  }

  var RENDER = { ts: renderTS, lens: renderLens, answer: renderAnswer, secbox: renderSectionBox };
  document.addEventListener("DOMContentLoaded", function () {
    forceLight();
    $$("[data-d]").forEach(function (n) { var f = RENDER[n.getAttribute("data-d")]; if (f) f(n); });
    decorateActions();
    initTilt();
    initMethodLinks();
  });
})();
