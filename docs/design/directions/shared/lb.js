/* LexBridge design previews: shared behaviour and real-data renderers.
   Data: window.LB_DATA (data.js, extracted read-only from the backend) and
   window.LB_QA_SUMMARY (copy of backend/eval/results/qa_check_v2_summary.json).
   Every number shown is computed from those files or quoted from the recorded evaluation. */
(function () {
  "use strict";

  /* The product name lives in ONE constant (mirrors the planned frontend/src/brand.js). */
  var APP_NAME = "LexBridge";

  /* Recorded evaluation numbers (frontend DashboardPage EVAL_STATS, corpus v2, December 2026). Do not change. */
  var EVIDENCE = {
    ndcg: { bm25: 0.858, bge: 0.708, questions: 9, p: "0.22" },
    kappa: { value: "0.82", results: 81, annotators: 2 },
    consistency: { off: 4, on: 24, total: 30 },
    corpus: { judgments: 481, chunks: "5,156" },
  };

  var D = window.LB_DATA;
  var QA = window.LB_QA_SUMMARY;
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)");

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === "class") node.className = attrs[k];
        else if (k === "text") node.textContent = attrs[k];
        else if (k === "html") node.innerHTML = attrs[k];
        else node.setAttribute(k, attrs[k]);
      });
    }
    (children || []).forEach(function (c) {
      if (c == null) return;
      node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    });
    return node;
  }
  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  /* Case names arrive as "TITLE [2008] 7 S.C.R. 905": split the citation off for display. */
  function splitCase(name) {
    var m = String(name).match(/^(.*?)\s*(\[\d{4}\].*)$/);
    return m ? { title: m[1], cite: m[2] } : { title: name, cite: "" };
  }
  function titleCase(s) {
    return String(s).toLowerCase().replace(/(^|[\s(.&@-])([a-z])/g, function (m, a, b) { return a + b.toUpperCase(); })
      .replace(/\bVersus\b/g, "v.").replace(/\bOrs\b/g, "Ors").replace(/\bAnr\b/g, "Anr");
  }

  /* ---------- brand + theme ---------- */
  function initBrand() {
    $$("[data-brand]").forEach(function (n) { n.textContent = APP_NAME; });
    var page = document.body.getAttribute("data-page-title");
    document.title = page ? APP_NAME + " · " + page : APP_NAME;
  }
  function initTheme() {
    var root = document.documentElement;
    var stored = null;
    try { stored = localStorage.getItem("lb-theme"); } catch (e) { /* file:// may block storage */ }
    var param = (location.search.match(/[?&]theme=(light|dark)/) || [])[1];
    var initial = param || stored || (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    function apply(theme) {
      root.setAttribute("data-theme", theme);
      $$("[data-theme-toggle]").forEach(function (b) {
        b.setAttribute("aria-pressed", theme === "dark" ? "true" : "false");
        var label = b.querySelector("[data-theme-label]");
        if (label) label.textContent = theme === "dark" ? "Dark" : "Light";
      });
    }
    apply(initial);
    $$("[data-theme-toggle]").forEach(function (b) {
      b.addEventListener("click", function () {
        var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
        apply(next);
        try { localStorage.setItem("lb-theme", next); } catch (e) { /* ignore */ }
      });
    });
  }

  /* ---------- popovers (non-modal, keyboard accessible) ---------- */
  var openPop = null;
  function closePop(returnFocus) {
    if (!openPop) return;
    var p = openPop;
    openPop = null;
    p.panel.hidden = true;
    p.trigger.setAttribute("aria-expanded", "false");
    if (returnFocus) p.trigger.focus();
  }
  function initPopovers() {
    $$("[data-pop]").forEach(function (trigger) {
      var panel = document.getElementById(trigger.getAttribute("data-pop"));
      if (!panel) return;
      trigger.setAttribute("aria-expanded", "false");
      trigger.setAttribute("aria-controls", panel.id);
      panel.hidden = true;
      panel.setAttribute("role", "dialog");
      panel.setAttribute("aria-modal", "false");
      var heading = panel.querySelector("h2, h3, h4");
      if (heading) {
        if (!heading.id) heading.id = panel.id + "-title";
        panel.setAttribute("aria-labelledby", heading.id);
        heading.setAttribute("tabindex", "-1");
      }
      trigger.addEventListener("click", function (e) {
        e.stopPropagation();
        if (openPop && openPop.panel === panel) { closePop(false); return; }
        closePop(false);
        panel.hidden = false;
        trigger.setAttribute("aria-expanded", "true");
        openPop = { panel: panel, trigger: trigger };
        place(trigger, panel);
        (heading || panel).focus({ preventScroll: true });
        panel.dispatchEvent(new CustomEvent("lb:open"));
      });
      var close = panel.querySelector("[data-pop-close]");
      if (close) close.addEventListener("click", function () { closePop(true); });
      panel.addEventListener("click", function (e) { e.stopPropagation(); });
    });
    document.addEventListener("click", function () { closePop(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && openPop) closePop(true); });
    window.addEventListener("resize", function () { if (openPop) place(openPop.trigger, openPop.panel); });
  }
  function place(trigger, panel) {
    if (window.innerWidth < 640) { panel.classList.add("is-sheet"); panel.style.left = panel.style.top = ""; return; }
    panel.classList.remove("is-sheet");
    var host = panel.offsetParent || document.body;
    var hr = host.getBoundingClientRect();
    var tr = trigger.getBoundingClientRect();
    var w = panel.offsetWidth;
    var left = tr.left - hr.left;
    if (tr.left + w > window.innerWidth - 16) left = Math.max(8, tr.right - hr.left - w);
    var top = tr.bottom - hr.top + 8;
    var below = window.innerHeight - tr.bottom;
    if (below < panel.offsetHeight + 24 && tr.top > panel.offsetHeight + 24) top = tr.top - hr.top - panel.offsetHeight - 8;
    panel.style.left = left + "px";
    panel.style.top = top + "px";
  }
  /* Run a visual once per open (or immediately when the container is not inside a popover). */
  function onShow(container, run) {
    var pop = container.closest("[role=dialog], .lb-pop");
    if (pop) pop.addEventListener("lb:open", function () { run(); });
    else run();
  }

  /* ---------- match meter ---------- */
  var STRENGTH = { "Strong match": 3, "Moderate match": 2, "Weak match": 1 };
  function matchMeter(label) {
    var n = STRENGTH[label] || 0;
    var word = (label || "").replace(" match", "");
    var m = el("span", { class: "lb-meter", "data-level": String(n) });
    var steps = el("span", { class: "lb-meter-steps", "aria-hidden": "true" });
    for (var i = 1; i <= 3; i++) steps.appendChild(el("span", { class: "lb-meter-step" + (i <= n ? " is-on" : "") }));
    m.appendChild(steps);
    m.appendChild(el("span", { class: "lb-meter-word", text: word }));
    m.setAttribute("title", "Strength relative to the best match for this query");
    return m;
  }

  /* ---------- section chips / badges ---------- */
  function chip(code, num) {
    return el("span", { class: "lb-chip lb-chip-" + code.toLowerCase() }, [
      el("span", { class: "lb-chip-code", text: code }), el("span", { class: "lb-chip-num", text: num }),
    ]);
  }
  function badges(equivalents) {
    var ul = el("ul", { class: "lb-badges", "aria-label": "BNS equivalents of the IPC sections cited" });
    (equivalents || []).forEach(function (e) {
      var li = el("li", { class: "lb-badge" + (e.changed ? " is-changed" : "") });
      if (e.bns) {
        li.appendChild(chip("IPC", e.ipc));
        li.appendChild(el("span", { class: "lb-badge-arrow", "aria-hidden": "true", text: "→" }));
        li.appendChild(chip("BNS", e.bns));
        if (e.changed) li.appendChild(el("span", { class: "lb-badge-flag", text: "changed", title: e.note || "" }));
        li.setAttribute("aria-label", "IPC " + e.ipc + " is BNS " + e.bns + (e.changed ? ", changed" : ""));
      } else {
        li.appendChild(chip("IPC", e.ipc));
        li.appendChild(el("span", { class: "lb-badge-none", text: "no BNS mapping in this tool" }));
      }
      ul.appendChild(li);
    });
    return ul;
  }

  /* ---------- highlighted snippet ---------- */
  function snippet(text, terms) {
    var p = el("p", { class: "lb-snippet" });
    var words = (terms || []).filter(Boolean).map(function (t) { return t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); });
    if (!words.length) { p.textContent = text; return p; }
    var re = new RegExp("\\b(" + words.join("|") + ")\\b", "gi");
    p.innerHTML = esc(text).replace(re, '<mark class="lb-term">$1</mark>');
    return p;
  }

  /* ---------- result card (variant: "card" | "row" | "margin") ---------- */
  function resultCard(r, variant) {
    var c = splitCase(r.case_name);
    var li = el("li", { class: "lb-result lb-result-" + (variant || "card") });
    var head = el("div", { class: "lb-result-head" }, [
      el("h3", { class: "lb-result-title", text: titleCase(c.title) }),
      matchMeter(r.relevance_label),
    ]);
    li.appendChild(head);
    li.appendChild(el("p", { class: "lb-result-meta" }, [
      el("span", { class: "lb-result-court", text: r.court || "Supreme Court of India" }),
      el("span", { class: "lb-result-year", text: String(r.year || "") }),
      c.cite ? el("span", { class: "lb-result-cite", text: c.cite }) : null,
    ]));
    li.appendChild(badges(r.bns_equivalents));
    li.appendChild(snippet((r.snippet || "").trim().replace(/[.…\s]*$/, "") + " …", r.matched_terms));
    if (r.matched_terms && r.matched_terms.length) {
      li.appendChild(el("p", { class: "lb-matched" }, [
        el("span", { class: "lb-matched-label", text: "Matched on " }),
        el("span", { class: "lb-matched-terms", text: r.matched_terms.join(" · ") }),
      ]));
    }
    li.appendChild(el("div", { class: "lb-result-actions" }, [
      el("button", { type: "button", class: "lb-act", text: "Client summary" }),
      el("button", { type: "button", class: "lb-act", text: "Add to case file" }),
      el("button", { type: "button", class: "lb-act", text: "Compare" }),
    ]));
    return li;
  }
  function renderResults(container) {
    var variant = container.getAttribute("data-variant") || "card";
    var n = parseInt(container.getAttribute("data-count") || "3", 10);
    D.search_demo.results.slice(0, n).forEach(function (r) { container.appendChild(resultCard(r, variant)); });
  }

  /* ---------- nDCG bars ---------- */
  function renderBars(container) {
    var rows = [
      { name: "BM25 + stopwords", note: "in use", v: EVIDENCE.ndcg.bm25 },
      { name: "BGE-M3", note: "AI embeddings", v: EVIDENCE.ndcg.bge },
    ];
    var fig = el("figure", { class: "lb-bars" });
    rows.forEach(function (r, i) {
      fig.appendChild(el("div", { class: "lb-bar-row" + (i === 0 ? " is-chosen" : "") }, [
        el("span", { class: "lb-bar-name" }, [r.name, el("small", { text: r.note })]),
        el("span", { class: "lb-bar-track", "aria-hidden": "true" }, [el("span", { class: "lb-bar-fill", style: "--v:" + r.v })]),
        el("span", { class: "lb-bar-value", text: r.v.toFixed(3) }),
      ]));
    });
    fig.appendChild(el("div", { class: "lb-bar-scale", "aria-hidden": "true" }, [el("span", { text: "0" }), el("span", { text: "0.5" }), el("span", { text: "1.0" })]));
    fig.appendChild(el("figcaption", { class: "lb-sr", text: "nDCG@5: BM25 plus stopwords 0.858, BGE-M3 0.708, on a scale from 0 to 1." }));
    container.appendChild(fig);
    onShow(container, function () {
      fig.classList.remove("is-run");
      void fig.offsetWidth;
      fig.classList.add("is-run");
    });
  }

  /* ---------- 30 consistency dots ---------- */
  function renderDots(container) {
    var total = EVIDENCE.consistency.total, off = EVIDENCE.consistency.off, on = EVIDENCE.consistency.on;
    var id = "dots-" + Math.random().toString(36).slice(2, 7);
    var seg = el("div", { class: "lb-seg", role: "group", "aria-label": "BNS to IPC translation" }, [
      el("button", { type: "button", class: "lb-seg-btn", "data-v": "off", "aria-pressed": "true", text: "Translation off" }),
      el("button", { type: "button", class: "lb-seg-btn", "data-v": "on", "aria-pressed": "false", text: "Translation on" }),
    ]);
    var grid = el("div", { class: "lb-dots", "aria-hidden": "true" });
    for (var i = 0; i < total; i++) grid.appendChild(el("span", { class: "lb-dot", style: "--i:" + Math.max(0, i - off) }));
    var count = el("p", { class: "lb-dots-count", id: id, "aria-live": "polite" });
    container.appendChild(seg);
    container.appendChild(grid);
    container.appendChild(count);
    function set(state) {
      var n = state === "on" ? on : off;
      $$(".lb-dot", grid).forEach(function (d, i) { d.classList.toggle("is-on", i < n); });
      grid.setAttribute("data-state", state);
      count.innerHTML = "<strong>" + n + " of " + total + "</strong> questions returned the same top 5 judgments for BNS and IPC wording" +
        (state === "on" ? " with translation." : " without translation.");
      $$(".lb-seg-btn", seg).forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-v") === state ? "true" : "false"); });
    }
    $$(".lb-seg-btn", seg).forEach(function (b) { b.addEventListener("click", function () { set(b.getAttribute("data-v")); }); });
    set("off");
    onShow(container, function () {
      set("off");
      setTimeout(function () { set("on"); }, reduced.matches ? 0 : 350);
    });
  }

  /* ---------- 20 QA squares (from the committed summary) ---------- */
  var CAT_LABEL = { in_scope: "In scope", bns: "BNS wording", out_of_scope: "Out of scope", trap: "Trap" };
  function renderSquares(container) {
    var groups = {};
    QA.questions.forEach(function (q) { (groups[q.category] = groups[q.category] || []).push(q); });
    var wrap = el("div", { class: "lb-squares" });
    ["in_scope", "bns", "out_of_scope", "trap"].forEach(function (cat) {
      var g = groups[cat] || [];
      var ul = el("ul", { class: "lb-sq-group", "aria-label": CAT_LABEL[cat] + ": " + g.length + " questions" });
      g.forEach(function (q, i) {
        var outcome = q.passed_strict ? "passed the strict rules" : "declined correctly, but quoted a retrieved case";
        var cls = "lb-sq" + (q.passed_strict ? " is-pass" : " is-partial") + (cat === "trap" ? " is-trap" : "");
        ul.appendChild(el("li", { class: cls, tabindex: "0", style: "--i:" + i, title: q.id + ": " + outcome,
          "aria-label": q.id + ", " + CAT_LABEL[cat] + ", " + outcome + ", " + q.unverified_citations + " unverified citations" }));
      });
      wrap.appendChild(el("div", { class: "lb-sq-col" }, [ul, el("span", { class: "lb-sq-label", text: CAT_LABEL[cat] + " " + g.length })]));
    });
    container.appendChild(wrap);
    var s = QA.summary;
    var fabricated = QA.questions.reduce(function (a, q) { return a + q.unverified_citations; }, 0);
    var trapPass = QA.questions.filter(function (q) { return q.category === "trap" && q.passed_strict; }).length;
    container.appendChild(el("p", { class: "lb-sq-key" }, [
      el("span", { class: "lb-sq lb-sq-key-pass", "aria-hidden": "true" }), " passed strict rules  ",
      el("span", { class: "lb-sq is-partial lb-sq-key-partial", "aria-hidden": "true" }), " declined correctly, quoted a retrieved case  ",
      el("span", { class: "lb-sq is-pass is-trap lb-sq-key-trap", "aria-hidden": "true" }), " trap question",
    ]));
    container.appendChild(el("p", { class: "lb-sq-numbers", html:
      "<strong>" + fabricated + " fabricated citations</strong> in " + s.completed + " test questions. " +
      s.passed_strict + "/" + s.completed + " passed the strict rules, including " + trapPass + "/3 trap questions." }));
    onShow(container, function () { wrap.classList.remove("is-run"); void wrap.offsetWidth; wrap.classList.add("is-run"); });
  }

  /* ---------- translation before/after slider ---------- */
  function renderTranslationSlider(container) {
    var t = D.translation_slider;
    var tr = t.translations[0];
    function pane(list, side) {
      var key = side === "off" ? "103" : tr.ipc;
      var hits = list.filter(function (r) { return (r.ipc_sections || []).indexOf(key) >= 0; }).length;
      var head = side === "off"
        ? "Translation off: searched “" + t.query + "” as written"
        : "Translation on: searched as “" + t.retrieval_query_on + "”";
      var sub = side === "off"
        ? hits + " of " + list.length + " results list IPC 103 (private defence of property): the number “103” matched its IPC meaning"
        : hits + " of " + list.length + " results list IPC " + tr.ipc + " (murder), the section BNS " + tr.bns + " replaced";
      var ol = el("ol", { class: "lb-ts-list" });
      list.forEach(function (r) {
        var c = splitCase(r.case_name);
        var secs = el("span", { class: "lb-ts-secs" });
        (r.ipc_sections || []).forEach(function (s) {
          secs.appendChild(el("span", { class: "lb-ts-sec" + (s === key ? " is-key" : ""), text: s }));
        });
        ol.appendChild(el("li", { class: "lb-ts-item" }, [
          el("span", { class: "lb-ts-name", text: titleCase(c.title) }),
          el("span", { class: "lb-ts-meta" }, [el("span", { class: "lb-ts-year", text: String(r.year) }), el("span", { class: "lb-ts-ipc", text: "IPC" }), secs]),
        ]));
      });
      return el("div", { class: "lb-ts-pane lb-ts-" + side, "aria-label": head }, [
        el("p", { class: "lb-ts-head", text: head }), el("p", { class: "lb-ts-sub", text: sub }), ol,
      ]);
    }
    var stage = el("div", { class: "lb-ts-stage" }, [pane(t.off, "off"), pane(t.on, "on")]);
    var handle = el("div", { class: "lb-ts-handle", "aria-hidden": "true" }, [el("span", { class: "lb-ts-grip" })]);
    stage.appendChild(handle);
    var range = el("input", { type: "range", min: "0", max: "100", value: "50", class: "lb-ts-range",
      "aria-label": "Compare results: drag left to show translation on, right to show translation off" });
    container.appendChild(stage);
    container.appendChild(range);
    container.appendChild(el("p", { class: "lb-ts-note", text:
      "Real top-5 results from this collection (BM25 + stopwords). " + tr.note + "." }));
    function set(v) {
      stage.style.setProperty("--split", Math.max(4, Math.min(96, v)) + "%");
      range.value = v;
    }
    set(50);
    range.addEventListener("input", function () { set(range.value); });
    var dragging = false;
    function fromEvent(e) {
      var r = stage.getBoundingClientRect();
      set(Math.round(Math.max(0, Math.min(100, ((e.clientX - r.left) / r.width) * 100))));
    }
    stage.addEventListener("pointerdown", function (e) { dragging = true; stage.setPointerCapture(e.pointerId); fromEvent(e); });
    stage.addEventListener("pointermove", function (e) { if (dragging) fromEvent(e); });
    stage.addEventListener("pointerup", function () { dragging = false; });
  }

  /* ---------- law-change slider: IPC 304 -> BNS 105 ---------- */
  function renderLawChange(container) {
    var d = D.detail_304;
    var ops = d.diff;
    var head = el("div", { class: "lb-lc-head" }, [
      el("span", { class: "lb-lc-side lb-lc-ipc" }, [chip("IPC", d.mapping.ipc_section), el("span", { text: " Indian Penal Code, 1860" })]),
      el("span", { class: "lb-lc-side lb-lc-bns" }, [chip("BNS", d.mapping.bns_section), el("span", { text: " Bharatiya Nyaya Sanhita, 2023" })]),
    ]);
    var text = el("p", { class: "lb-lc-text lb-statute" });
    var changeIdx = 0, changes = ops.filter(function (o) { return o.op !== "equal"; }).length;
    ops.forEach(function (o, i) {
      if (i > 0) text.appendChild(document.createTextNode(" "));
      if (o.op === "equal") { text.appendChild(el("span", { text: o.text })); return; }
      var pos = changeIdx++ / Math.max(1, changes - 1);
      text.appendChild(el(o.op === "removed" ? "del" : "ins", { class: "lb-lc-" + o.op, style: "--pos:" + pos.toFixed(3), text: o.text }));
    });
    var range = el("input", { type: "range", min: "0", max: "100", value: "0", class: "lb-lc-range",
      "aria-label": "Move from the IPC 304 text to the BNS 105 text" });
    var status = el("p", { class: "lb-lc-status", "aria-live": "polite" });
    container.appendChild(head);
    container.appendChild(range);
    container.appendChild(text);
    container.appendChild(status);
    container.appendChild(el("p", { class: "lb-lc-summary" }, [el("strong", { text: "What changed: " }), d.summary.summary]));
    container.appendChild(el("p", { class: "lb-lc-source", text:
      "Official texts from India Code, shown as stored (square brackets mark amendments in the IPC text). " +
      d.diff_stats.removed + " words only in IPC, " + d.diff_stats.added + " only in BNS." }));
    function set(v) {
      var t = v / 100;
      container.style.setProperty("--t", t);
      $$("del, ins", text).forEach(function (n) {
        var flipped = parseFloat(n.style.getPropertyValue("--pos")) < t || t === 1;
        n.classList.toggle("is-flipped", flipped);
      });
      status.textContent = t === 0 ? "Showing IPC 304 as written; words BNS 105 adds are hidden."
        : t === 1 ? "Showing BNS 105 as written; added words highlighted." : "Moving from IPC 304 to BNS 105.";
      text.setAttribute("data-end", t === 0 ? "ipc" : t === 1 ? "bns" : "mid");
    }
    range.addEventListener("input", function () { set(parseInt(range.value, 10)); });
    set(0);
  }

  /* ---------- citation checker on/off (real QA check v2 answers) ---------- */
  function renderChecker(container) {
    var trap = D.qa_examples.T1, ok = D.qa_examples.B1;
    var tabs = el("div", { class: "lb-seg", role: "group", "aria-label": "Citation check" }, [
      el("button", { type: "button", class: "lb-seg-btn", "data-v": "off", "aria-pressed": "false", text: "Check off" }),
      el("button", { type: "button", class: "lb-seg-btn", "data-v": "on", "aria-pressed": "true", text: "Check on" }),
    ]);
    function excerpt(q, maxLen) {
      var a = q.answer.split("\n").filter(function (l) { return l.trim() && !/^#/.test(l); }).join(" ");
      return a.length > maxLen ? a.slice(0, a.lastIndexOf(" ", maxLen)) + " …" : a;
    }
    function marked(text, items, cls, label) {
      var html = esc(text).replace(/`/g, "").replace(/\*/g, "");
      items.forEach(function (s) {
        var safe = esc(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        html = html.replace(new RegExp(safe, "g"), '<span class="' + cls + '" data-label="' + esc(label) + '">' + esc(s) + "</span>");
      });
      return html;
    }
    function block(q, kind) {
      var cites = kind === "trap" ? q.echoed_from_question.map(function (e) { return e.citation; }) : q.sources_used;
      var text = excerpt(q, kind === "trap" ? 400 : 330);
      var on = el("div", { class: "lb-ck-on" });
      var off = el("div", { class: "lb-ck-off" });
      off.appendChild(el("p", { class: "lb-ck-answer", html: esc(text).replace(/[`*]/g, "") }));
      if (kind === "trap") {
        on.appendChild(el("p", { class: "lb-status lb-status-caution" }, [el("strong", { text: "Declined, outside the collection." }),
          " The case named in the question is not in the 481 judgments."]));
        on.appendChild(el("p", { class: "lb-ck-answer", html: marked(text, cites, "lb-cite-flag", "From your question, not in the 481 judgments") }));
        on.appendChild(el("ul", { class: "lb-ck-list" }, cites.map(function (c) {
          return el("li", { class: "lb-ck-flagged" }, [el("span", { class: "lb-ck-icon", "aria-hidden": "true", text: "!" }), c, el("small", { text: "from your question, not found in the 481 judgments" })]);
        })));
      } else {
        on.appendChild(el("p", { class: "lb-status lb-status-ok" }, [el("strong", { text: "Citations checked." }),
          " Every case cited is among the " + q.sources_used.length + " judgments the answer was written from."]));
        on.appendChild(el("p", { class: "lb-ck-answer", html: marked(text, cites, "lb-cite-ok", "In the retrieved judgments") }));
      }
      return el("figure", { class: "lb-ck-case lb-ck-" + kind }, [
        el("figcaption", { class: "lb-ck-q" }, [el("span", { class: "lb-ck-qid", text: q.id }), " ", q.question]), off, on,
      ]);
    }
    container.appendChild(tabs);
    container.appendChild(el("div", { class: "lb-ck-cases" }, [block(trap, "trap"), block(ok, "ok")]));
    container.appendChild(el("p", { class: "lb-ck-note", text:
      "Demonstrates the citation checker on two real answers from the QA check v2 (" + D.qa_meta.model + "). " +
      "The case in T1 was invented by the test question to tempt a fabrication; the system declined." }));
    function set(v) {
      container.setAttribute("data-check", v);
      $$(".lb-seg-btn", tabs).forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-v") === v ? "true" : "false"); });
    }
    $$(".lb-seg-btn", tabs).forEach(function (b) { b.addEventListener("click", function () { set(b.getAttribute("data-v")); }); });
    set("on");
  }

  /* ---------- year chart: judgments listing an IPC section, by decision year ---------- */
  function renderYears(container) {
    var sec = container.getAttribute("data-section") || "302";
    var counts = D.year_counts[sec];
    var years = Object.keys(counts).map(Number);
    var y0 = Math.min.apply(null, years), y1 = Math.max.apply(null, years);
    var max = Math.max.apply(null, years.map(function (y) { return counts[y]; }));
    var total = years.reduce(function (a, y) { return a + counts[y]; }, 0);
    var W = 300, H = 56, bw = W / (y1 - y0 + 1);
    var bars = "";
    for (var y = y0; y <= y1; y++) {
      var v = counts[y] || 0;
      if (!v) continue;
      var h = Math.max(1.5, (v / max) * (H - 4));
      bars += '<rect x="' + ((y - y0) * bw).toFixed(2) + '" y="' + (H - h).toFixed(2) + '" width="' + Math.max(1, bw - 1).toFixed(2) + '" height="' + h.toFixed(2) + '"><title>' + y + ": " + v + "</title></rect>";
    }
    var peakYear = years.reduce(function (a, y) { return counts[y] > counts[a] ? y : a; }, years[0]);
    container.innerHTML =
      '<p class="lb-yr-head"><strong>' + total + " of " + D.corpus_size + "</strong> judgments list IPC " + sec + "</p>" +
      '<svg class="lb-yr" viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Judgments listing IPC ' + sec + " per decision year, " + y0 + " to " + y1 + ", most in " + peakYear + " (" + counts[peakYear] + ')">' + bars + "</svg>" +
      '<p class="lb-yr-axis"><span>' + y0 + "</span><span>most: " + peakYear + " (" + counts[peakYear] + ")</span><span>" + y1 + "</span></p>";
  }

  /* ---------- tracing paper: IPC page, BNS sheet slides over, numbers re-map ---------- */
  function renderTracing(container) {
    var rows = D.mapping_rows.filter(function (r) { return /^(299|300|301|302|303|304|304A)$/.test(r.ipc_section); });
    var d = D.detail_302;
    var nums = el("ol", { class: "lb-tp-nums", "aria-label": "Homicide sections: IPC numbers and their BNS numbers" });
    rows.forEach(function (r, i) {
      nums.appendChild(el("li", { class: "lb-tp-num" + (r.ipc_section === "302" ? " is-focus" : ""), style: "--i:" + i, "data-pos": ((i + 0.5) / rows.length).toFixed(3) }, [
        el("span", { class: "lb-tp-ipc", text: r.ipc_section }),
        el("span", { class: "lb-tp-bns", text: r.bns_section }),
        el("span", { class: "lb-sr", text: ": IPC " + r.ipc_section + " is BNS " + r.bns_section + ", " + r.section_title }),
      ]));
    });
    var giant = container.getAttribute("data-variant") === "giant";
    var ipcPage, bnsSheet;
    if (giant) {
      /* The number is the hero: IPC 302 under, BNS 103(1) on the sheet, each with its real title and text. */
      ipcPage = el("div", { class: "lb-tp-page" }, [
        el("p", { class: "lb-tp-code", text: "Indian Penal Code, 1860 · section" }),
        el("p", { class: "lb-tp-giant", text: d.ipc_text.section }),
        el("p", { class: "lb-tp-body lb-statute", text: d.ipc_text.title + ". " + d.ipc_text.text }),
      ]);
      bnsSheet = el("div", { class: "lb-tp-sheet", "aria-hidden": "true" }, [
        el("p", { class: "lb-tp-code", text: "Bharatiya Nyaya Sanhita, 2023 · section" }),
        el("p", { class: "lb-tp-giant", text: d.bns_text.section }),
        el("p", { class: "lb-tp-body lb-statute", text: d.bns_text.title + ". " + d.bns_text.text }),
      ]);
    } else {
      ipcPage = el("div", { class: "lb-tp-page" }, [
        el("p", { class: "lb-tp-code", text: "The Indian Penal Code, 1860" }),
        el("p", { class: "lb-tp-sec" }, [el("span", { class: "lb-tp-secnum", text: d.ipc_text.section + "." }), " " + d.ipc_text.title + ". "]),
        el("p", { class: "lb-tp-body lb-statute", text: d.ipc_text.text }),
      ]);
      bnsSheet = el("div", { class: "lb-tp-sheet", "aria-hidden": "true" }, [
        el("p", { class: "lb-tp-code", text: "The Bharatiya Nyaya Sanhita, 2023" }),
        el("p", { class: "lb-tp-sec" }, [el("span", { class: "lb-tp-secnum", text: d.bns_text.section.replace(/\(1\)$/, "") + "." }), " " + d.bns_text.title + ". "]),
        el("p", { class: "lb-tp-body lb-statute", text: d.bns_text.text }),
      ]);
    }
    var stage = el("div", { class: "lb-tp-stage" }, [ipcPage, bnsSheet]);
    var range = el("input", { type: "range", min: "0", max: "100", value: "0", class: "lb-tp-range",
      "aria-label": "Slide the BNS sheet over the IPC page" });
    var live = el("p", { class: "lb-sr", "aria-live": "polite" });
    container.appendChild(nums);
    container.appendChild(stage);
    container.appendChild(range);
    container.appendChild(live);
    function set(v) {
      var t = v / 100;
      container.style.setProperty("--cover", t);
      range.value = v;
      $$(".lb-tp-num", nums).forEach(function (n) { n.classList.toggle("is-mapped", parseFloat(n.getAttribute("data-pos")) < t); });
      live.textContent = t >= 0.99 ? "BNS sheet in place: section 302 of the IPC is section 103(1) of the BNS." : "";
    }
    set(0);
    range.addEventListener("input", function () { set(parseInt(range.value, 10)); });
    var dragging = false, hovering = false;
    function fromEvent(e) {
      var r = container.getBoundingClientRect();
      set(Math.round(Math.max(0, Math.min(100, ((e.clientX - r.left) / r.width) * 115))));
    }
    stage.addEventListener("pointerdown", function (e) { dragging = true; stage.setPointerCapture(e.pointerId); fromEvent(e); });
    stage.addEventListener("pointermove", function (e) { if (dragging || (hovering && e.pointerType === "mouse")) fromEvent(e); });
    stage.addEventListener("pointerup", function () { dragging = false; });
    stage.addEventListener("pointerenter", function () { hovering = true; });
    /* Play once on load to show the idea; reduced motion shows the mapped end state. */
    if (reduced.matches) { set(100); return; }
    var start = null;
    function step(ts) {
      if (hovering || dragging) return;
      if (!start) start = ts;
      var p = Math.min(1, (ts - start) / 1600);
      set(Math.round((1 - Math.pow(1 - p, 3)) * 100));
      if (p < 1) requestAnimationFrame(step);
    }
    setTimeout(function () { requestAnimationFrame(step); }, 700);
  }

  /* ---------- lens: IPC 304 text, BNS 105 wording inside a circle ---------- */
  function renderLens(container) {
    var ops = D.detail_304.diff;
    function layer(side) {
      var p = el("p", { class: "lb-lens-text lb-statute" });
      ops.forEach(function (o, i) {
        if (i > 0) p.appendChild(document.createTextNode(" "));
        var shown = o.op === "equal" || (side === "ipc" ? o.op === "removed" : o.op === "added");
        var span = el("span", { class: o.op === "equal" ? "" : "lb-lens-" + o.op, text: o.text });
        if (!shown) span.classList.add("is-ghost");
        p.appendChild(span);
      });
      return p;
    }
    var ipc = el("div", { class: "lb-lens-ipc" }, [layer("ipc")]);
    var bns = el("div", { class: "lb-lens-bns", "aria-hidden": "true" }, [layer("bns")]);
    var stage = el("div", { class: "lb-lens-stage" }, [ipc, bns, el("span", { class: "lb-lens-ring", "aria-hidden": "true" })]);
    var toggle = el("button", { type: "button", class: "lb-lens-toggle", "aria-pressed": "false", text: "Show BNS 105 wording" });
    container.appendChild(stage);
    container.appendChild(el("p", { class: "lb-lens-key", "aria-hidden": "true" }, [
      el("span", {}, [el("i", { class: "k-rem", text: "life]," }), "words only in IPC 304"]),
      el("span", {}, [el("i", { class: "k-add", text: " " }), "where BNS 105 adds words"]),
    ]));
    container.appendChild(toggle);
    var R = 92;
    function move(x, y) {
      stage.style.setProperty("--lx", x + "px");
      stage.style.setProperty("--ly", y + "px");
    }
    var r0 = function () { return stage.getBoundingClientRect(); };
    move(-400, -400);
    stage.style.setProperty("--lr", R + "px");
    stage.addEventListener("pointermove", function (e) { var r = r0(); move(e.clientX - r.left, e.clientY - r.top); stage.classList.add("is-active"); });
    stage.addEventListener("pointerleave", function () { if (!stage.classList.contains("is-full")) stage.classList.remove("is-active"); });
    stage.addEventListener("pointerdown", function (e) { var r = r0(); move(e.clientX - r.left, e.clientY - r.top); stage.classList.add("is-active"); });
    toggle.addEventListener("click", function () {
      var full = !stage.classList.contains("is-full");
      stage.classList.toggle("is-full", full);
      toggle.setAttribute("aria-pressed", full ? "true" : "false");
      toggle.textContent = full ? "Show IPC 304 wording" : "Show BNS 105 wording";
      bns.setAttribute("aria-hidden", full ? "false" : "true");
      ipc.setAttribute("aria-hidden", full ? "true" : "false");
    });
  }

  /* ---------- collision ---------- */
  function renderCollision(container) {
    var c = D.collision_bns_103.collision;
    container.innerHTML =
      '<p class="lb-col-title"><strong>Section ' + esc(c.number) + " means different things in the two codes.</strong></p>" +
      '<dl class="lb-col-pair"><div class="lb-col-row lb-col-ipc"><dt>IPC ' + esc(c.IPC.section) + "</dt><dd>" + esc(c.IPC.title) + "</dd></div>" +
      '<div class="lb-col-row lb-col-bns"><dt>BNS ' + esc(c.BNS.section) + "</dt><dd>" + esc(c.BNS.title) + "</dd></div></dl>" +
      '<p class="lb-col-note">The judgments in this collection use IPC numbers, so a search for “103” finds private defence of property, not murder. LexBridge searches BNS 103(1) as IPC 302.</p>';
  }

  /* ---------- minimal markdown for answer text (headings, bullets, bold, code) ---------- */
  function md(text) {
    var out = [], list = null;
    text.split("\n").forEach(function (line) {
      var l = line.trim();
      if (!l) { list = null; return; }
      var inline = esc(l).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, '<cite class="lb-cite-ok">$1</cite>').replace(/\*(.+?)\*/g, "<em>$1</em>");
      var h = l.match(/^#{1,6}\s+(.*)$/);
      if (h) { list = null; out.push("<h4>" + inline.replace(/^#{1,6}\s+/, "") + "</h4>"); return; }
      if (/^[*-]\s+/.test(l)) {
        if (!list) { list = []; out.push(list); }
        list.push("<li>" + inline.replace(/^[*-]\s+/, "") + "</li>");
        return;
      }
      list = null;
      out.push("<p>" + inline + "</p>");
    });
    return out.map(function (b) { return Array.isArray(b) ? "<ul>" + b.join("") + "</ul>" : b; }).join("");
  }
  function renderAnswer(container) {
    var q = D.qa_examples[container.getAttribute("data-qa") || "B1"];
    var paras = parseInt(container.getAttribute("data-blocks") || "4", 10);
    var full = md(q.answer);
    var tmp = document.createElement("div");
    tmp.innerHTML = full;
    var kids = Array.prototype.slice.call(tmp.children);
    var shortDiv = document.createElement("div");
    kids.slice(0, paras).forEach(function (k) { shortDiv.appendChild(k.cloneNode(true)); });
    container.innerHTML = shortDiv.innerHTML;
    if (kids.length > paras) {
      var more = el("button", { type: "button", class: "lb-more", text: "Show the full answer" });
      more.addEventListener("click", function () { container.innerHTML = full; });
      container.appendChild(more);
    }
  }
  function renderQuestion(node) { node.textContent = D.qa_examples[node.getAttribute("data-qa") || "B1"].question; }
  function renderSources(container) {
    var q = D.qa_examples[container.getAttribute("data-qa") || "B1"];
    q.sources_used.forEach(function (s) {
      var c = splitCase(s);
      container.appendChild(el("li", { class: "lb-source" }, [el("span", { class: "lb-source-title", text: titleCase(c.title) }), el("span", { class: "lb-source-cite", text: c.cite })]));
    });
  }
  function renderTranslationNote(node) {
    var tr = D.search_demo.translations[0];
    $$("[data-tn-bns]", node).forEach(function (n) { n.textContent = tr.bns; });
    $$("[data-tn-ipc]", node).forEach(function (n) { n.textContent = tr.ipc; });
    $$("[data-tn-title]", node).forEach(function (n) { n.textContent = tr.title; });
  }
  function renderCasesTop(container) {
    var c = D.detail_302.cases;
    c.top.forEach(function (r) {
      container.appendChild(el("li", {}, [el("span", { class: "lb-case-title", text: titleCase(r.title) }), el("span", { class: "lb-case-meta", text: r.year + " · IPC " + r.ipc_sections.join(", ") })]));
    });
  }

  /* ---------- feature preview tilt (landing) ---------- */
  function initTilt() {
    if (reduced.matches) return;
    $$("[data-tilt]").forEach(function (card) {
      card.addEventListener("pointermove", function (e) {
        var r = card.getBoundingClientRect();
        var x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
        card.style.setProperty("--rx", (-y * 4).toFixed(2) + "deg");
        card.style.setProperty("--ry", (x * 5).toFixed(2) + "deg");
      });
      card.addEventListener("pointerleave", function () { card.style.setProperty("--rx", "0deg"); card.style.setProperty("--ry", "0deg"); });
    });
  }

  /* ---------- app view switching (static preview) ---------- */
  function initViews() {
    var links = $$("[data-view-link]");
    if (!links.length) return;
    function show(id) {
      $$("[data-view]").forEach(function (v) { v.hidden = v.getAttribute("data-view") !== id; });
      links.forEach(function (l) {
        if (l.getAttribute("data-view-link") === id) l.setAttribute("aria-current", "page");
        else l.removeAttribute("aria-current");
      });
      closePop(false);
    }
    links.forEach(function (l) { l.addEventListener("click", function (e) { e.preventDefault(); show(l.getAttribute("data-view-link")); }); });
    var want = (location.search.match(/[?&]view=(\w+)/) || [])[1];
    show(want && $('[data-view="' + want + '"]') ? want : links[0].getAttribute("data-view-link"));
  }

  /* Small real example for a landing preview: the T1 trap question's citation, as the checker reports it. */
  function renderTrapMini(container) {
    var t = D.qa_examples.T1;
    var cite = t.echoed_from_question[0].citation;
    container.appendChild(el("p", { class: "a-mini-title" }, [t.question.replace(cite, "").replace(/\s+\[[^\]]+\][^?]*/, " …")]));
    container.appendChild(el("p", { class: "lb-ck-flagged a-key" }, [
      el("span", { class: "lb-ck-icon", "aria-hidden": "true", text: "!" }),
      el("span", { class: "lb-cite-flag", text: cite }),
      el("small", { text: "from your question, not found in the 481 judgments" }),
    ]));
    container.appendChild(el("p", { class: "lb-ck-note", text: "Real test answer (QA check v2, trap question T1): the system declined." }));
  }

  var RENDER = {
    "trap-mini": renderTrapMini,
    results: renderResults, bars: renderBars, dots: renderDots, squares: renderSquares,
    "translation-slider": renderTranslationSlider, "law-change": renderLawChange, checker: renderChecker,
    years: renderYears, tracing: renderTracing, lens: renderLens, collision: renderCollision,
    answer: renderAnswer, question: renderQuestion, sources: renderSources, "translation-note": renderTranslationNote,
    "cases-top": renderCasesTop,
  };

  document.addEventListener("DOMContentLoaded", function () {
    initTheme();
    initBrand();
    $$("[data-lb]").forEach(function (node) {
      var fn = RENDER[node.getAttribute("data-lb")];
      if (fn) fn(node);
    });
    $$("[data-ev]").forEach(function (n) {
      var path = n.getAttribute("data-ev").split(".");
      var v = EVIDENCE;
      path.forEach(function (k) { v = v[k]; });
      n.textContent = typeof v === "number" && path[0] === "ndcg" && path[1] !== "questions" ? v.toFixed(3) : v;
    });
    $$("[data-count-302]").forEach(function (n) { n.textContent = D.detail_302.cases.count; });
    initPopovers();
    initTilt();
    initViews();
    /* Review deep link: ?open=<popover id> opens that popover (used for screenshots). */
    var open = (location.search.match(/[?&]open=([\w-]+)/) || [])[1];
    var trig = open && $('[data-pop="' + open + '"]');
    if (trig) setTimeout(function () { trig.click(); }, 50);
  });
})();
