# Shape plan: app shell, shared components, and the demo pages

Status: **confirmed direction (rev 4: visual world chosen as direction D, three interactive elements added)**. No code. Branch `design/foundation`.
Source of product truth: [`PRODUCT.md`](../../PRODUCT.md). Read alongside the current code in `frontend/src/`.

This plan decides **structure, hierarchy, states and interaction**. It does not decide the visual world (type, palette, materials): that is direction D, recorded in [`DESIGN.md`](../../DESIGN.md). Where this plan says "accent", "warning tone" or "quiet", it means a role, not a colour.

**Mode:** every surface here is **Operate** (lawyers and judges finishing a task), and the long legal text inside them is **Read**. The "How it works" page is a quiet **Read** page. Nothing is Persuade: no marketing hero, no decorative stagger, no icon tiles, **no stats dashboard**.

**Rev 2 direction: evidence in context.** There is no wall of numbers and no KPI tiles. Each evaluation result appears **where the user is relying on the thing it measures**, behind a small, keyboard-accessible affordance, with its caveat attached:

| Where the user is | Evidence shown | Source |
|---|---|---|
| Search results header | Why BM25: nDCG@5 bars and grader agreement | gold v2 (`backend/eval/gold_v2/`) |
| Q&A trust line "Citations checked" | 0 fabricated in 20 questions, 20 squares | `backend/eval/results/qa_check_v2_summary.json` (committed `1f1e47f`) |
| Translation note (Search and Q&A) | 30-dot rows, 4/30 → 24/30 | gold v2 BNS↔IPC consistency |
| Sidebar footer | Corpus scope | corpus v2 |
| Mapping page | Number-line overview with collisions | `GET /mapping/all` (new, D2) |
| "How it works" (sidebar-bottom link) | Accurate pipeline and method notes | all of the above |

---

## 0. Problems found in the current UI (these drive the plan)

| # | Finding | Where | Why it matters |
|---|---|---|---|
| F1 | The relevance label is **relative to the top result**. The top result is always "Strong match", and a score ≥ 0.85 × the top score is also Strong. BM25 has no cutoff for questions outside the corpus, so an off-topic query still shows "Strong match". | `backend/explainability.py`, `SearchPage.jsx` | The label hides uncertainty (breaks principle 1). It needs honest wording, not a change to how the score is computed. |
| F2 | The **public** persona hides unverified citations, "Mentioned in…" and sources. It shows only the verified/unverified banner. | `QuestionPage.jsx` ~L904 | Public users get the least explanation of what went wrong. Uncertainty has to stay visible for every role, in plain words. |
| F3 | Being **out of scope** or refused is not a state the API reports. It only shows up as Gemini's wording in the answer text. | `/ask` response | Resolved by D1 (`answer_kind`). |
| F4 | **Quota and cache** state is only known after the fact: a 503 error, or `answer_source: "cache"` on a response. No endpoint reports quota. | `qa.py`, `CachedNote.jsx` | The shell can only report what responses have already told it. It must not pretend to know the live quota. |
| F5 | The Dashboard's **"How it works" pipeline is out of date**. It says "Embedding Model (MiniLM) → Vector Search (ChromaDB)", but production uses BM25 + stopwords. The Context paragraph says "semantic retrieval". | `DashboardPage.jsx` | Resolved by D3: the new How it works page uses accurate text. |
| F6 | Eval numbers are shown as big figures with 30–40-word captions, cut off from the features they measure. | Dashboard | Replaced by evidence in context (rev 2). |
| F7 | Status is styled ad hoc on each page: `verification-banner`, `question-warning`, `qa-echoed-note`, `qa-cached-note`, `lookup-not-found`, `collision-warning`, `corpus-scope-note` used for translation notes too. | All pages | We need one status system so each state looks the same everywhere. |
| F8 | The corpus scope note is repeated as a full sentence at the top of every page. | Search, Q&A, Mapping | It moves to the sidebar footer, once. |
| F9 | The Dashboard is the landing page for every role: a launcher with icon-tile feature cards, plus a scroll stagger. | `DashboardPage.jsx` | **Dashboard removed.** Each role lands on its main tool. |
| F10 | `Inter` is the only typeface. | `index.css` | The brief bans Inter everywhere. The new-work step settles the replacement. |
| F11 | QA check v2: the 2 questions that fail the **strict** rules (O3, O4) are out-of-scope questions that **declined correctly but quoted a retrieved case**. They are not fabrications. | `qa_check_v2_summary.json` | Any visual of 18/20 must say so, or it reads as "2 bad answers". |

---

## 1. App shell

### 1.1 What the shell has to do
1. Show **where I am** and **what I'm allowed to do** for this role.
2. Show **what this tool covers**: the corpus scope, once, quietly, always reachable.
3. Report **service state** honestly (cache and quota) without becoming a status bar people learn to ignore.

### 1.2 Site structure, landing and navigation

**Site structure (decided, rev 3):**

```
Public (logged out)                    App (logged in)
┌──────────────────────┐  Sign in /   ┌──────────────────────────────┐
│ Landing page         │──Try it────▶ │ lawyer/judge → Search        │
│ (the front door)     │              │ student/public → Ask         │
└──────────────────────┘              │ + IPC↔BNS, Upload, How it    │
   ├─ Sign in                         │   works (sidebar bottom)     │
   └─ Sign up                         └──────────────────────────────┘
```

- **Landing page (§4.5)** is what a logged-out visitor sees first: what LexBridge does, the IPC→BNS problem shown interactively, the key features as visual previews, and Sign in / Try it. It replaces showing the login form first.
- **Sign in / sign up** stay their own views, reached from the landing page.
- **After login the app opens straight into the tool**, with no dashboard in between.
- **Motion budget differs by surface:** the landing page (Persuade) may be bolder and more animated; the tool pages (Operate/Read) stay calm, with motion only where it explains.
- **Name:** "LexBridge" is provisional. It comes from **one constant**, `APP_NAME` in `frontend/src/brand.js`, used for the sidebar wordmark, the landing page and the browser tab title (`document.title`; `index.html` gets the same value at build). No logo image carries the name yet.

**Landing pages after login:**
- **No Dashboard.** `activePage` starts at the role's main tool:
  - **lawyer, judge → Search**
  - **student, public → Ask** (Q&A)
- When a role is sent away from a page it can't use (today that falls back to `"dashboard"`), it falls back to **its own landing page**.
- On logout the page resets to the landing page of whoever logs in next.

### 1.3 Structure
```
┌────────────────┬─────────────────────────────────────────────────────┐
│ Sidebar        │ Page header                                         │
│                │  Title · one-line purpose           [service chip]  │
│  Search        │  ────────────────────────────────────────────────── │
│  Ask           │ Page body                                           │
│  IPC↔BNS       │                                                     │
│  ─────         │                                                     │
│  Upload        │                                                     │
│                │                                                     │
│ ────────────── │                                                     │
│ 481 Supreme    │  ← corpus scope (button → details popover)          │
│ Court judgments│                                                     │
│ IPC 299–304 ·  │                                                     │
│ 96–106 · pre-  │                                                     │
│ BNS        ⓘ   │                                                     │
│ How it works   │  ← quiet text link                                  │
│ ────────────── │                                                     │
│ name · Judge   │                                                     │
│ Log out        │                                                     │
└────────────────┴─────────────────────────────────────────────────────┘
```

**Sidebar**
- Group items by job: **Research** (Search, Ask, IPC↔BNS) and **Documents** (Upload). Only show groups with at least one item the role can see.
- Order by role. Lawyer and judge: Search, Ask, IPC↔BNS, Upload. Student and public: Ask, IPC↔BNS.
- Compare and Counter-arguments stay **flows launched from Search**, not nav items. While one is open, Search stays highlighted and the page header shows "← Back to results".
- **Footer, in order:**
  1. **Corpus scope**, once: "481 Supreme Court judgments · IPC 299–304, 96–106 · pre-BNS". The whole block is a button that opens a **details popover** (§2.6): what the collection is (5,156 indexed passages, built from ILDC/NyayaAnumana), what "pre-BNS" means ("judgments cite IPC numbers; BNS questions are translated"), what is *not* covered, and a "How it works →" link. This replaces the scope note repeated on every page (F8).
  2. **How it works**: a quiet text link (no icon tile), opens that page (§4.4).
  3. User name and **role as a plain word** ("Judge"), then Log out.
- Collapsing: keep the pin/unpin control. Drop the expand-on-hover, because hover-expand flickers on a laptop trackpad and doesn't work with the keyboard. Collapsed: icons with tooltip labels. The scope block becomes one ⓘ button that opens the same popover.
- Phone (< 768px): the sidebar becomes a top bar with a menu button and a sheet. Scope and How it works sit at the bottom of the sheet.

**Page header** (one shared component, used by every page): title, a one-line purpose, and optionally the service chip on the right. It replaces the `h1` + `lookup-lead` + `corpus-scope-note` stack on every page.

**Service chip** (honest cache and quota state, F4)
- **Hidden by default.** It appears only once a response in this session has told us something:
  - `Cached answers in use`: shown after any response with `answer_source: "cache"`. Popover: "Some answers on this page were saved earlier and are being reused. Each one is labelled with the date it was generated."
  - `AI service busy`: shown after a 503 from `/ask` or a document feature. Popover: "The answer service (Gemini, free tier: 5 requests a minute, 20 a day) is busy or out of quota. Saved answers still work; new questions may fail until it resets. Search and IPC↔BNS mapping don't use it."
- It never claims a live quota count. It clears on a successful non-cached response or on page reload.

### 1.4 Remove
- `DashboardPage` as a page and nav item. Its accurate content moves to How it works (§4.4); the launcher cards, hero, tech-stack chip grid and scroll stagger are deleted.
- The `page-fade` remount on every navigation.
- The repeated corpus scope paragraphs (F8).

---

## 2. Shared building blocks

One component each, one look each, used on every page. Today's components are kept and restyled where they exist: `BnsBadges`, `CachedNote`, `CitationCheck`, `TranslationNote`, `LoadingSpinner`.

### 2.1 Status system (F7)

Every state has **three things**: a **word** (always present, never colour alone), a **shape or icon** (secondary), and a **level**. There are four levels, each with a fixed visual weight:

| Level | Meaning | Visual weight |
|---|---|---|
| **Caution** | The user must not rely on this without checking | Strongest: warning tone, sits above or beside the content it qualifies, never collapsed |
| **Notice** | Changes how to read the content | Medium: tinted line, inline with the content |
| **Info** | Useful context, no risk | Quiet: muted text line |
| **Error** | The request failed | Strong, with a retry action |

| State | Level | Word on screen | Where it appears | Data source |
|---|---|---|---|---|
| Citations checked | Info, plus a positive mark. **Evidence popover** (§4.2) | "Citations checked: all cited cases are in the retrieved judgments" | Answer trust line | `verified: true` and no unverified citations |
| **Unverified citation** | **Caution** | "Not found in the retrieved judgments. Don't rely on this citation." It lists each one, and the citation is marked **inline in the answer text** too | Trust line (summary) and inline | `unverified_citations` |
| Mentioned in retrieved judgments | Info | "Quoted inside a retrieved judgment, not itself in the collection" | List under the answer | `cited_via_sources` |
| Echoed from question | Notice | "From your question. Not found in the 481 judgments." | Under the answer | `echoed_from_question` |
| Cached | Notice | "Saved answer · generated 30 Nov 2026" | In the trust line, **not** at the bottom of the answer as today | `answer_source`, `cached_at` |
| **Declined / out of scope** | **Caution** (different icon from unverified) | "Outside this tool's collection. The answer below explains what it can't cover." | Replaces the trust line | `answer_kind: "declined"` (D1) |
| Not in this tool | Notice | "IPC 120B is not in this tool's mapping (18 sections covered)." Includes a link to the scope | Mapping 404, unmapped badges, translation misses | 404 detail, `bns: null`, `ipc: null` |
| Translated query | Notice. **Evidence popover** (§2.7) | "BNS 103 → IPC 302 (Murder). The judgments predate BNS, so this search used IPC 302." | Above results or the answer | `translations` |
| Collision | Caution | "Section 103 means different things in IPC and BNS" | Mapping page; also wherever a bare number is typed (see 4.3) | `collision` |
| Error | Error | Plain cause and next step: "Search service unreachable. Check the backend is running." / "AI service busy, try again later." | Where the result would appear | HTTP status |

Rules:
- Caution states are **never** inside a collapsed `<details>`, never behind a hover, never inside a popover, and never hidden for any role (fixes F2). The public view uses plainer words but shows the same state: "We couldn't confirm 1 case this answer mentions. Don't rely on it."
- **Evidence popovers attach only to reassuring or neutral states** (checked, translated, ranked). They explain *why the reassurance is earned*. They never hold a warning the user needs to see.
- Inline marking: an unverified citation gets an underline mark and a footnote-style marker in the answer text, linked to the list. This is display only: string matching on `unverified_citations` in rendered markdown. **The citation checker itself is unchanged.**
- At most one caution banner per answer. Several issues go into one banner with a count.

### 2.2 Section reference: IPC → BNS badge

A section number **always carries its code** (principle 3). There are two forms:

- **Reference chip**: `IPC 302`. The code is a small label before the number, and IPC and BNS get distinct but calm treatments, a consistent pairing used across the whole app.
- **Mapping badge**: `IPC 302 → BNS 103(1)`. Markers:
  - `changed`: Notice level, the word "changed". Clicking it opens the note inline.
  - `i`: Info.
  - Unmapped: a chip with "no BNS mapping in this tool" (Notice).
  - **New:** each badge links to the IPC↔BNS page for that section, so the badge is a doorway, not a dead end.
- A badge row wraps; it doesn't scroll. With 6 or more sections it shows the first 4 and "+2 more", which expands.
- The `title=` hover tooltip becomes a real popover, so it works by keyboard and touch.

### 2.3 Relevance label (F1)

- Keep the three labels from the backend. Present them honestly:
  - Visible: a 3-step **match meter** (filled steps) plus the word: "Strong", "Moderate", "Weak".
  - A results-level line, said once: "Strength is relative to the best match for this query, not an absolute score."
  - When **every** result is Strong (typical of off-topic queries), show a Notice: "All results scored about the same. This query may not match the collection well."
- The per-card method badge ("Matched by keyword search") is always the same under production BM25. **Remove it**; the results line says "Ranked by keyword relevance (BM25)" once, next to the "Why this search method?" affordance (§4.1).
- "Why it matched": keep the highlighted `matched_terms` in the snippet. Add a "Matched on: provocation, sudden, grave" line built from `matched_terms`.

### 2.4 Search result card

Hierarchy, first to last:
1. **Case name** (heading), then court · year as one muted line.
2. **Match meter + label** on the right of the title row.
3. **Sections row**: mapping badges (2.2), the "is it still good law under BNS" answer at a glance.
4. **Snippet** with highlighted terms. Readable size, never smaller than body text. 3 lines, then "Show more".
5. **Actions** (lawyer/judge): Client summary · Add to case file · Compare (judge). They sit in a quiet row at the bottom and become visible on hover or focus on laptop; they're always visible on touch.

One card, one surface: no nested cards. Inline panels such as the client summary open **below the card body as a region with a left rule**, not as a card inside a card.

### 2.5 Empty, loading and error states

| Page | Empty (first visit) | Loading | No results | Error |
|---|---|---|---|---|
| Search | 3 example queries **plus** "Try a BNS section, e.g. 'BNS 103 sudden fight'". This shows off translation. | Skeleton cards in the final layout and "Searching 481 judgments…". No spinner as well. | "No judgment in the collection uses these words." Followed by: check spelling, try the IPC number, scope link | Error level |
| Ask | Example questions grouped by type ("Point of law", "BNS question", "Out of scope, to see the refusal") | A staged line: "Retrieving judgments → Writing answer → Checking citations". Labelled as one wait, **not** a fake progress bar | n/a | 503 → service chip plus "AI service busy. Saved answers still work." |
| Mapping | The number-line overview (4.3) is the empty state | Short inline skeleton | "Not in this tool" Notice, plus the list of sections covered | Error level |

Loading never blocks the input. The submit button shows the pending state, the field stays editable, and pressing Enter again replaces the old request.

### 2.6 Evidence popover (new shared component)

One component for every "why can I trust this?" affordance: Search method, Citations checked, Translation, Corpus scope.

- **Trigger:** a small text button with a leading ⓘ and **words** ("Why this search method?", "Citations checked", "How translation helps", the scope block). It's never a bare icon, and it's never hover-only.
- **Behaviour:** a non-modal popover anchored to the trigger. Click, Enter or Space opens it; Esc, clicking outside or the close button closes it; focus moves into the popover on open and **returns to the trigger** on close. `aria-expanded` and `aria-controls` on the trigger; the popover is labelled by its heading. One open at a time. Phone: a bottom sheet with the same content.
- **Content order (fixed):**
  1. **Claim** in plain words (one sentence)
  2. **Visual** (small, about 280×120 at laptop size)
  3. **Numbers exactly as recorded**
  4. **Caveat** in the same type size as the numbers (never in fine print)
  5. "Method notes →" link to How it works, at the matching section
- **Width:** about 22–26rem; it never covers the content it qualifies (it flips to whichever side has room).
- **Motion:** the visual animates **once per open** (≤ 800ms). With `prefers-reduced-motion: reduce` it shows its final state instantly. No information depends on watching it.
- **Data:** all recorded numbers live in **one frontend module** (e.g. `src/evidence.js`, moved from today's `EVAL_STATS` in `DashboardPage.jsx`, numbers unchanged, with source comments). The QA squares are fetched from a small read-only endpoint that serves `backend/eval/results/qa_check_v2_summary.json` (D7). If the fetch fails, the popover shows the totals without the squares.

### 2.7 Translation note with evidence

The Notice from 2.1 ("BNS 103 → IPC 302 (Murder). The judgments predate BNS, so this search used IPC 302.") gets a trailing evidence trigger, **"How translation helps"**, on Search and Q&A, whenever `translations` is non-empty.

Popover:
1. **Claim:** "BNS and IPC numbers often mean different things, so a BNS question is searched with its IPC number."
2. **Visual:** two rows of 30 dots, one dot per test question. A dot is filled when the BNS-worded and IPC-worded versions of the question returned **the same top 5 judgments**.
   - A **Translation off | on** toggle (a segmented control, keyboard operable). Switching it animates the dots between **4/30 (off)** and **24/30 (on)**: the 20 extra dots fill in reading order, about 600ms in total. On open it starts at *off* and animates to *on* once.
   - Reduced motion: both rows shown statically, labelled "Without translation 4/30" and "With translation 24/30"; the toggle only switches emphasis.
3. **Numbers:** "24 of 30 questions gave identical top-5 results for BNS and IPC wording with BNS→IPC translation; 4 of 30 without (BM25 + stopwords)."
4. **Caveat:** "The other 6 still differ: translation makes results consistent more often, not always."
5. Method notes link.

Dots are **counts, not specific questions**. They make no claim about which 24.

---

## 3. Motion rules (all pages)

- Motion only when it **explains a change of state or a relationship**: renumbering, collision, match strength, an evaluation comparison inside an evidence popover. Nothing fades in on scroll.
- Reading-heavy areas (answer text, statute text, snippets) never move.
- `prefers-reduced-motion: reduce` replaces each explanatory animation with its **end state plus a static diagram** carrying the same information.
- Durations are short (state changes under 250ms; explanatory sequences under 1.2s, started by the user or played once per open).

---

## 4. Pages

### 4.1 Search (lawyer, judge: landing page)

**First 3 seconds:** "These are the cases that fit my query, strongest first, and each one shows whether its sections still exist under BNS."

**Hierarchy**
1. Page header and a **query field that's large and focused on load**.
2. A translation Notice (2.7), when there is one, directly under the field.
3. A **results line**: "15 judgments · ranked by keyword relevance (BM25) · strength is relative to the best match" + **ⓘ Why this search method?** + the "Strong only (n)" filter.
4. Result cards (2.4).
5. A dock for selection actions (compare and case file), kept as today.

**"Why this search method?" popover** (2.6)
1. **Claim:** "We tested several search methods against cases graded by hand. Keyword search (BM25) did at least as well as the AI-embedding method, so we use the simpler one."
2. **Visual:** two horizontal bars on a shared 0–1 scale:
   - `BM25 + stopwords  0.858` (in use)
   - `BGE-M3  0.708`
   - The bars grow from 0 once on open; reduced motion shows them static.
3. **Numbers:** "nDCG@5: 0.858 vs 0.708, on 9 hand-judged test questions." nDCG@5 has a one-line plain gloss: "1.0 means the 5 best cases came back in the best order."
4. **Caveat**, same size as the numbers: "The difference is **not statistically significant** (p = 0.22). We don't claim BM25 is better, only that it's not worse."
5. **Grader agreement**, one line: "The grades are reliable: two people judged the same 81 results independently and agreed strongly (Cohen's κ = 0.82)."
6. "Method notes →" link to How it works § Search.

**Other interactions**
- Type a BNS reference → submit → the translation Notice appears. Show the BNS chip turning into the IPC chip once (`BNS 103` → `IPC 302`). Reduced motion: both chips with an arrow.
- Opened from Mapping: the focused case is highlighted, scrolled to, and labelled "Opened from IPC↔BNS: IPC 302". If it isn't in the results, keep the existing honest message.
- Keyboard: `/` focuses search, ↑/↓ moves between cards, `Enter` expands the snippet, `c` toggles compare (judge).

**Motion that explains:** the BNS→IPC chip morph; the match meter fills once when results arrive (no stagger); the bars and dots inside popovers.

**Remove:** the per-card method badge; the repeated scope paragraph; suggested-query chips after the first search; "keyword + semantic" wording.

### 4.2 Q&A (student, public: landing page)

**First 3 seconds:** "Here's the answer, and here's how far I can trust it." The trust line is read **before** the answer text.

**Hierarchy (lawyer, judge, public: single answer)**
1. Question field (kept as is, plus the voice button for public).
2. **Trust line**: one line combining citation status, cached, and declined (2.1), with a count of sources. When there are no unverified citations and the answer isn't declined, it reads **"✓ Citations checked"** and is the evidence trigger.
3. **Answer text**: readable measure (about 65–75 characters a line), generous line height. Citations in the text are **linked** to their source in the list below. Unverified ones are marked inline.
4. A translation Notice with "How translation helps" (2.7), when there is one.
5. **Sources**: retrieved judgments with mapping badges. "Mentioned in the retrieved judgments" and "From your question" go in a separate, quieter group.
6. Public: the same structure in plain words; the disclaimer becomes a quiet line under the answer, not a banner above the form.

**"Citations checked" popover** (2.6)
1. **Claim:** "Every case this answer cites was checked against the judgments it was written from. A case that can't be found is flagged above the answer. It's never hidden."
2. **Visual: 20 squares**, one per test question, read from `qa_check_v2_summary.json`:
   - Filled = passed the strict rules (18).
   - The 2 that didn't (O3, O4) are drawn **outlined with a distinct pattern**, labelled "declined correctly, but quoted a retrieved case" (F11).
   - The 3 trap questions get a small marker; all 3 passed.
   - Squares are grouped by category (in scope 8 · BNS 4 · out of scope 5 · trap 3), with category labels under the groups. Hover or focus on a square shows its category and outcome; the squares are focusable as a list, each with a text label.
   - Animation: the squares settle in category order once on open (≤ 600ms); reduced motion: static.
3. **Numbers:** "In testing: **0 fabricated citations** in 20 questions. 18/20 passed the strict rules, including 3/3 trap questions."
4. **Caveat:** "Trap questions are designed to tempt the system into inventing a case. This test checks citations, not whether the legal reasoning is correct."
5. "Method notes →" link to How it works § Answers.

When the trust line is a **Caution** (unverified or declined), the evidence trigger isn't shown there. The warning stands alone, uncluttered. Method notes stay reachable from How it works.

**Student (chat):** each assistant turn gets the same trust line (and the same popover) at its top; "Why this matters" is set as a distinct aside. Follow-up chips appear under the latest turn only.

**Key interactions**
- Click a citation in the answer → its source is highlighted and scrolled into view. Focus or hover shows a preview: case, year, sections.
- Copy answer with citations (judge drafting): plain text and the source list. Display-only.
- 503 → error in place, plus the service chip. The question stays in the field.

**Remove:** the big green or red verification banner (it becomes the trust line); the separate "Answer" `h2`; the cached note at the bottom (it moves to the trust line).

### 4.3 IPC–BNS mapping

**First 3 seconds:** "IPC 302 is now BNS 103(1). Here's what changed in the words, and careful: 103 means something else in the other code."

**Hierarchy**
1. Lookup: a **code toggle (IPC | BNS)** as a segmented control, replacing the `<select>`, then the section number field.
2. **Collision Caution** first when it applies, with both meanings and a "show the other one" action.
3. **Mapping line**: `IPC 302 Murder → BNS 103(1) Murder`. Large, with the "changed / same wording" tag.
4. **What changed**, in plain words, with the summary's `based_on` caption kept.
5. **Official texts side by side** (IPC left, BNS right): the word diff, a fixed legend, a readable measure per column. On a phone they stack, with a tab toggle IPC | BNS | Diff. Statute text is **never** truncated or altered; illustrations stay in a disclosure.
6. **Cases in this collection**: "{count} of 481 judgments list IPC 302 ({year range})", using the counts the API returns; the top 5 list; click → Search (lawyer/judge).

**Empty state = the renumbering overview** (the interactive visual that **explains**):
- Two number lines, IPC on top and BNS below, covering only the blocks this tool handles (IPC 96–106 and 299–304; BNS 34–44 and 100–106). Lines connect mapped pairs.
- **Collisions are marked where the same number sits on both lines** (100–106), so the hazard is something you can see.
- Hover or focus a number to highlight its pair and its collision twin; click or Enter to open that section's detail. Numbers are a keyboard-navigable list (arrow keys along a line, Tab between lines), each with a text label: "IPC 302, Murder, maps to BNS 103(1). BNS 302 is a different offence".
- Motion: on first view the connecting lines draw once (under 1.2s); reduced motion: drawn immediately.
- Data: `GET /mapping/all` (D2, approved). Read-only, additive; returns the CSV rows plus the confirmed extras with titles, `changed`, and collision numbers.

**Remove:** the "Direction" select; the scope paragraph; example chips (the overview replaces them).

### 4.4 How it works (quiet reference page; nobody lands on it)

Reached only from the sidebar-bottom link and from "Method notes →" in evidence popovers. Read mode: one narrow column, headings, and a diagram. **No KPI tiles, no big-number cards.** Numbers appear inside sentences, where they explain a method.

1. **What this tool covers**: the corpus in two sentences (481 Supreme Court judgments, 5,156 passages, pre-BNS, IPC 299–304 and 96–106; built from ILDC/NyayaAnumana), plus what it doesn't cover.
2. **How an answer is made**: an **accurate pipeline diagram** (D3, approved):
   `Question → BNS→IPC translation → Keyword retrieval (BM25 + stopwords, 5 judgments) → Answer written only from retrieved text (Gemini) → Citation check → Answer with trust status`.
   A horizontal line on a laptop, vertical on a phone. Each step has a one-sentence note. The search steps also note that Search uses the same retrieval and translation steps, without Gemini. Static, with no animation needed; the diagram is the explanation.
3. **Method notes**, short sections that popovers deep-link to (`#search`, `#translation`, `#answers`, `#mapping`):
   - **#search**: what nDCG@5 means; 9 hand-judged questions; 0.858 vs 0.708; not significant (p = 0.22); why BM25 anyway; grader agreement κ = 0.82 on 81 doubly judged results, 2 annotators; a link to `backend/eval/gold_v2/`.
   - **#translation**: the collision problem in one example (BNS 103 vs IPC 103); 24/30 vs 4/30.
   - **#answers**: what the citation check does and doesn't check; the 20-question test, its categories, 18/20 strict, 3/3 traps, 0 fabricated; the out-of-scope rule relaxed after the first run, stated plainly (from `rules_note`).
   - **#mapping**: 18 mappings in the table plus 2 confirmed for translation; official texts from India Code.
   - **Earlier version (v1)**: one short paragraph, 48 ILDC judgments, MRR 0.733, 0 fabricated in 13 questions, clearly labelled as the earlier baseline.
4. Footer: "Built with FastAPI, React, Gemini, SQLite" as a single line; the evaluation date (December 2026) and source paths.

---

### 4.5 Landing page (public, logged out: Persuade)

**First 3 seconds:** "LexBridge finds Indian criminal-law precedent and makes the IPC → BNS switch safe. I can see the problem it solves, and I can try it."

The landing page is the one place where the design may be bolder and more animated. It still follows these rules: every claim is backed by the evaluation, every visual uses real project data, and with `prefers-reduced-motion` each interaction shows its end state.

**Sequence**
1. **Hero:** the headline and a subline, plus the **tracing-paper interaction**. An IPC section is set as a printed page. Hovering or dragging slides a translucent BNS sheet over it, and the section numbers rearrange (302 → 103(1)). Primary action: **Try it** (sign up), with **Sign in** next to it.
2. **Lens:** a circular spotlight follows the cursor over IPC text and shows the BNS wording inside the circle. Keyboard and touch get a "Show BNS wording" toggle.
3. **The collision problem**, made concrete: the translation before/after slider shows search results for "Section 103 BNS" with translation off (private defence of property, IPC 103) and on (murder, IPC 302). Real results.
4. **Features as visual previews:** Search, Ask, IPC↔BNS mapping and citation checking, each as a framed piece of real UI. Each preview tilts slightly on hover and highlights its key element (the match meter, the trust line, the collision mark, the flagged citation).
5. **Evidence, in plain words:** the consistency dots (4/30 → 24/30) and the citation checker on/off, each with its caveat.
6. **Close:** what the collection covers (481 Supreme Court judgments, pre-BNS) and what it doesn't, then Sign in / Try it again.

**Rules:** no stock photos, no photos of people, and no gavels, scales or marble. Visuals are made from the project's own material: statute text, section numbers, case metadata and evaluation counts. No testimonials, user counts or adoption claims (PRODUCT.md).

### 4.6 Interactive elements (rev 4)

Three small interactions, each answering a question users actually ask. Each one keeps the status system (2.1): a collision is always Caution, "not in this tool" is always Notice.

#### 4.6.1 "Try a section number" box (landing, no login)

**Built in the preview:** `docs/design/directions/d/landing.html`, under the hero.

- **What it does:** type a number (for example `103`) and see, as you type, what it means in **each** code. That is one line per code: "IPC 103 = When right of private defence of property extends to causing death", "BNS 103(1) = Punishment for murder".
  - When both codes use the number for different offences, a **Caution** line says so first ("Collision: section 103 means different things in the two codes.").
  - Each line ends with the IPC → BNS (or BNS → IPC) badge, which links to that section's IPC ↔ BNS page.
- **Data:** the same rows `GET /mapping/all` serves (D2): 18 CSV mappings plus the 2 confirmed extras.
  - A number is matched against each code separately, so `103` finds IPC 103 and BNS 103(1).
  - A number outside the tool's mapping gets a **Notice**: "Section 200 is not among the 20 sections this tool maps (IPC 299–304A, 96–106, 34 and 149)."
  - Input that isn't a section number gets a plain hint. No request is made, no login is needed, and no search runs.
- **Accessibility:**
  - It is a real `<form role="search">` with a visible label, and it says what it covers in a hint linked by `aria-describedby`.
  - The result sits in an `aria-live="polite"`, `aria-atomic` region, so the whole result is read once it settles.
  - Example numbers are buttons that fill the field and return focus to it.
  - The collision is a word plus a "!" mark, never colour alone. IPC chips are outlined and BNS chips filled, both labelled.
  - The links name their destination ("IPC 103 is BNS 41: open in IPC ↔ BNS").
- **Reduced motion:** nothing animates. The result swaps in place, and the result card has a minimum height so the page doesn't jump.

#### 4.6.2 Ctrl+K quick jump (app, every role)

**Real build only.**

- **What it does:** Ctrl+K (⌘K on macOS), or a visible "Jump to…" button in the sidebar, opens a palette. Typing:
  - `IPC 302` / `BNS 105` / a bare number → that section's IPC ↔ BNS detail. A bare colliding number shows **both** destinations, each with its code, plus the Caution word "collision".
  - A case name → Search with that name, with exact name matches first. It reads the existing search endpoint; there is no new index.
  - *As built (3c, approved deviation):* the palette does not query the search endpoint while you type. A case name becomes one option, "Search judgments for …", and Search runs it once when chosen (students and the public get "Ask about …", filled in and not sent). Section numbers and collisions come from `GET /mapping/all`, never from a hard-coded list.
  - A question (anything ending in "?" or starting with what/when/how/is/can) → Ask, with the text prefilled, **not** submitted.
- **Roles:** the palette only lists destinations the role can open.
  - Search is for lawyers and judges.
  - Ask and IPC ↔ BNS are for every role.
  - For students and the public, a case name goes to Ask ("Ask about <case>") instead of Search.
  - It never offers a route the server would refuse.
- **Accessibility:**
  - It follows the combobox pattern: an input with `role="combobox"`, `aria-expanded` and `aria-activedescendant`, and a `role="listbox"` of options.
  - ↑/↓ move, Enter opens, Esc closes and returns focus to whatever had it before.
  - It is a modal dialog with focus kept inside while open, because it does take over the screen.
  - Each option says where it goes ("Open IPC 302 in IPC ↔ BNS").
  - The shortcut is shown on the sidebar button, and the button itself works by mouse and touch.
- **Reduced motion:** it opens and closes without scale or slide; the normal version is a ≤150ms opacity fade.

#### 4.6.3 Citation preview in Q&A answers

**Real build only.**

- **What it does:** each case cited in an answer (already marked by the renderer) gets a preview on hover **and** keyboard focus.
  - It shows: case name, court · year, the IPC sections with their IPC → BNS badges (2.2), and "Go to source", which scrolls to and focuses that judgment in "Judgments this answer used".
  - The data is the answer's own `sources` metadata. Nothing is fetched and nothing is re-checked.
- **Unverified citations** never get a reassuring preview. They keep their Caution marking and footnote (2.1), and the preview only says "Not found in the retrieved judgments".
- **Accessibility:**
  - The cited case is a focusable button with `aria-describedby` pointing at the preview, so the preview content is announced.
  - The preview opens on focus or hover after about 150ms, stays open while the pointer is over it, and closes on Esc or blur.
  - It never hides text the reader needs, and works on touch by tap (tap again or tap outside to close).
  - It is not an evidence popover (2.6). It holds facts about one case, not a claim about the system.
- **Reduced motion:** no fade; it appears and disappears instantly.

## 5. Constraints this plan respects

- No change to legal or statute text, eval numbers, caveats, or the citation checker. Inline marking of unverified citations reads the checker's output; it doesn't re-check.
- **API additions (approved, additive only):** `answer_kind` on `/ask` (D1), `GET /mapping/all` (D2) and the read-only QA summary endpoint (D7). Every existing field and route keeps its shape; `test_warm_demo_cache.py` still sees the same request from QuestionPage.
- Plain CSS, no router, page state in `App.jsx`. New shared components (PageHeader, StatusLine, EvidencePopover, SectionChip, MatchMeter) are plain files.
- `pytest backend/tests`, `npm run build`, `npm run lint` stay green; the new backend fields get tests.
- WCAG AA, a full keyboard path (popovers included), and reduced-motion fallbacks carrying the same information.

## 6. Decisions

| # | Decision | Status |
|---|---|---|
| D1 | Add `answer_kind: "answer" \| "declined"` to `/ask`, computed with `refusal_patterns.is_insufficient_context()`; the citation checker is untouched | **Approved**, built in 3b (`qa.py`) |
| D2 | Add read-only `GET /mapping/all` for the number-line overview | **Approved**, built; the overview uses it in 3c |
| D3 | Accurate pipeline text (BM25, not MiniLM/ChromaDB; no "semantic retrieval" claim) | **Approved** |
| D4 | Per-question QA summary committed: `backend/eval/results/qa_check_v2_summary.json` (`1f1e47f`, counts only, no question or answer text, source SHA-256 recorded) | **Done** |
| D5 | No Dashboard; landing pages: lawyer/judge → Search, student/public → Ask; evidence in context; quiet How it works page | **Approved (rev 2)** |
| D6 | Visual world (type, palette, materials replacing Inter and grey/slate) via `/impeccable` new-work → `DESIGN.md` | **Done: direction D** (`docs/design/directions/d/`, recorded in `DESIGN.md`) |
| D7 | The frontend reads the QA summary through a **small read-only endpoint** (e.g. `GET /evidence/qa-check`) that returns `backend/eval/results/qa_check_v2_summary.json` as is. Vite `fs.allow` is not widened | **Approved**, built in 3b (`backend/evidence.py`) |
| D8 | Product name "LexBridge", **provisional**, in one constant (`frontend/src/brand.js` `APP_NAME`, also the tab title); no logo image yet | **Approved** |
| D9 | Public landing page before login; after login, straight into the tool by role | **Approved (rev 3)** |
| D10 | Landing "Try a section number" box (4.6.1), reading the `GET /mapping/all` data, no login | **Approved (rev 4)**, built in preview D |
| D11 | Ctrl+K quick jump (4.6.2), role-aware, keyboard-first | **Approved (rev 4)**, built in 3c (`QuickJump.jsx`; no live search, see 4.6.2) |
| D12 | Citation hover/focus preview in Q&A answers (4.6.3) | **Approved (rev 4)**, built in 3b (`AskParts.jsx` `CitationRef`) |

## 7. Suggested build order (after D6)

1. ~~Visual world + `DESIGN.md`~~: done, direction D (previews A–D in `docs/design/directions/`).
2. Tokens + shell: sidebar, footer scope popover, How it works link, page header, service chip, role landing pages, Dashboard removed.
3. Shared parts: status system, EvidencePopover, section chip/badge, match meter.
4. Backend additions D1 and D2, with tests (separate `feat/` commits).
5. Search → Q&A → Mapping → How it works, then the landing page with the section-number box (4.6.1), Ctrl+K (4.6.2) and the citation preview (4.6.3), one commit per page or element, each checked with build, lint and pytest, plus a screenshot at laptop and phone widths, with reduced motion on and off.
