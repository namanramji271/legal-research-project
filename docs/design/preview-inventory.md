# Preview D inventory: every element, its page and its phase

Source: `docs/design/directions/d/landing.html` and `d/app.html` (behaviour in `d/d.js` and `shared/lb.js`), checked element by element. Visual rules for all of it: [`DESIGN.md`](../../DESIGN.md). Structure and states: [`shape-plan.md`](shape-plan.md).

Phases: **1** = foundation (done, `feat/phase1-foundation`) · **2** = public landing page + sign in / sign up · **3** = Search, Ask and IPC ↔ BNS pages.

Every number and text in the previews is real project data; the real build reads the same sources (`frontend/src/evidence.js`, the API, `backend/eval/results/qa_check_v2_summary.json`).

## Already delivered in Phase 1

| Element | Where it is now |
|---|---|
| Tokens: Fresh paper / navy ink palette, ochre IPC / petrol BNS, status colours, type scale, radii, shadows, easing, layer order | `frontend/src/index.css` |
| Fonts: Albert Sans + Literata, self-hosted with OFL | `frontend/src/assets/fonts/` |
| Name in one constant (sidebar, tab title, `index.html`) | `frontend/src/brand.js` |
| Navy sidebar, grouped by job (Research / Documents), role order, current page marked | `components/Sidebar.jsx` |
| Corpus scope block and its details popover ("What this collection covers") | `Sidebar.jsx`, `components/Popover.jsx` |
| "How it works" quiet link and page (pipeline, method notes with anchors, v1, footer) | `pages/HowItWorksPage.jsx` |
| User name, role as a word, Log out | `Sidebar.jsx` |
| Phone top bar + menu sheet (the preview's compact top bar) | `Sidebar.jsx` |
| Compact ruled page header: title, one-line purpose, right-hand slot, back link | `components/PageHeader.jsx` |
| Pin / unpin with the label-fade-then-width collapse; no hover-expand | `Sidebar.jsx`, `App.css` |
| One interface icon set (20px, 1.75 stroke) | `components/Icon.jsx` |
| Reading text in Literata (snippets, answers, statute texts); badges in the interface face | `App.css` (Phase 1 readability block) |
| Role landing pages; Dashboard and page fade removed | `App.jsx` |
| Reduced motion: transitions and animations cut to 1ms | `index.css` |

The preview's disabled "Upload" item is a real, enabled nav item for lawyers and judges (Phase 1).

## Landing page (`d/landing.html`) → Phase 2 (done, `feat/phase2-landing`)

| # | Element | What it does | Real page |
|---|---|---|---|
| L1 | Header on the navy field | Wordmark; "Sign in" (quiet pill) and "Try it" (primary pill) | ✅ Landing: `pages/LandingPage.jsx` |
| L2 | Hero | Headline "The number changed. The precedent didn't.", subline, Try it / Sign in | ✅ Landing: `pages/LandingPage.jsx` |
| L3 | Section number row | 299 … 304A; each IPC number flips to its BNS number (420ms) as the sheet passes it | ✅ Landing: `landing/TracingHero.jsx` |
| L4 | Tracing-paper hero | IPC 302 page under a BNS 103(1) sheet revealed with `clip-path`; follows the pointer, drags, or a native range slider; plays once after 700ms (1.6s); reduced motion shows the end state; a live region announces the result | ✅ Landing: `landing/TracingHero.jsx` |
| L5 | Hint line | How to use the tracing slider | ✅ Landing: `landing/TracingHero.jsx` |
| L6 | "Try a section number" box | Type a number: one line per code (IPC n / BNS n) with titles, a Caution collision line when both codes use it, chip links to IPC ↔ BNS, "Not in this tool" Notice, input hint; example-number pills; polite live region; fixed minimum height (no jump). Data: `GET /mapping/all` (D2). Decision D10 | ✅ Landing: `landing/SectionBox.jsx`, `landing/sectionLookup.js`; data `GET /mapping/all` |
| L7 | Marginal notes | Brass rule, bold section citation, short gloss beside each section; hidden below 880px | ✅ Landing: `pages/LandingPage.jsx` (`Row`) |
| L8 | Lens | IPC 304 text with BNS 105 wording inside a 62px ring with a centre dot following the pointer; insertion and deletion marks; "Show BNS 105 wording" toggle for keyboard and touch; key | ❌ Removed (`chore/final-polish-2`): the pointer-following lens hid most of the text at any moment and did nothing on touch. Its place shows the real IPC 304 → BNS 105 redline from `GET /mapping/detail/IPC/304`, the same `Redline` component as IPC ↔ BNS (`landing/LandingRedline.jsx`) |
| L9 | Before/after slider ("BNS 103 is murder. IPC 103 is not.") | Two fixed, stacked panes of real top-5 results, translation off vs on, revealed with `clip-path`; only the round handle drags (pointer capture, rAF); `role="slider"` with arrows, Shift, Page Up/Down, Home/End; key sections marked (IPC outlined, BNS filled) | ❌ Removed (`chore/final-polish-2`): a clip-path slider shows two fixed-size panes, so long case names had to be cut; it could not be made to never cut them. The consistency dots (L11) make the same point with the real numbers |
| L10 | Four feature cards | Search (query + one result row), Ask (question + "Citations checked"), IPC ↔ BNS (collision), Citation check (trap T1 flagged); hover / focus: 3px lift, shadow-2, preview text steps to ink; tilt at most ~1.5° (mouse only, off for reduced motion) | ❌ Removed (`chore/final-polish-2`): the 2×2 cards with tilt repeated what the real redline, the section box and the evidence below already show, and their previews cut case names |
| L11 | Consistency dots | 30 dots, Translation off / on segmented control, animates 4 → 24 (22ms stagger), caveat line; reduced motion static | ✅ Landing (the same visual returns in Phase 3's "How translation helps" popover): `landing/Evidence.jsx` (`ConsistencyDots`) |
| L12 | Citation checker, on and off | Segmented control; real T1 (trap) and B1 answers; Caution and OK status lines; inline wavy flag on the invented citation; flagged list | ✅ Landing: `landing/Evidence.jsx` (`CitationChecker`) |
| L13 | Close band | "Built for one corner of criminal law, and honest about it.", scope paragraph, Try it / Sign in | ✅ Landing: `pages/LandingPage.jsx` |
| L14 | Footer line | The preview's "Design preview D…" note is preview-only; the real footer gets the scope / source line | ✅ Landing: `pages/LandingPage.jsx` (source line, no preview note) |
| L15 | Field buttons and focus | Inverted pills on navy; field focus ring | ✅ Landing: `landing/landing.css` |

Not in the previews but part of Phase 2: the **sign in and sign up** screens in the same world, and their error states (shape-plan 2.5 Error level). ✅ Done: `pages/AuthPage.jsx`, `auth/AuthVisual.jsx`, `auth/roles.js`, `auth/auth.css`.

## App pages (`d/app.html`)

### Search → Phase 3 (Search done in 3a, `feat/phase3a-search`)

| # | Element | What it does | Real page |
|---|---|---|---|
| S1 | Search form | One input (1.5px navy stroke, card paper) and the app button | ✅ 3a: `components/SearchPage.jsx` |
| S2 | Translation note | Notice line with the BNS / IPC plate (BNS filled, IPC outlined) and the sentence "BNS 103(1) is IPC 302 … this search used IPC 302" | ✅ 3a: `ResultParts.jsx` (`TranslationNotice`, `SectionPlate`) |
| S3 | "How translation helps" evidence popover | Claim, 30-dot visual (plays once per open), numbers 24/30 vs 4/30, caveat, "Method notes →" to How it works `#translation` | ✅ 3a: `EvidenceVisuals.jsx` (`TranslationEvidence`) |
| S4 | Results line | Count · ranked by keyword relevance (BM25) · strength is relative to the best match; 2px navy rule under it | ✅ 3a: `SearchPage.jsx` (results line) |
| S5 | "Why this search method?" evidence popover | nDCG@5 bars (grow 700ms once per open), 0.858 vs 0.708 on 9 questions, p = 0.22 caveat, κ = 0.82 on 81 results, "Method notes →" `#search` | ✅ 3a: `EvidenceVisuals.jsx` (`SearchMethodEvidence`) |
| S6 | Result rows | Numbered index with hairlines; case name in Literata; match meter (3 steps + word) on the right; court · year · citation meta; mapping badges (IPC → BNS, "changed" flag, "no BNS mapping in this tool"); Literata snippet with matched terms tinted; "Matched on" line | ✅ 3a: `ResultParts.jsx` (`ResultRow`, `MatchMeter`, `SectionBadges`, `Snippet`) |
| S7 | Result actions | Client summary, Add to case file, Compare (judge): quiet text buttons, 16px icon nudges 2px, underline grows from the left, same for all three | ✅ 3a: `ResultParts.jsx` (`ResultAction`) |

### Ask → Phase 3 (Ask done in 3b, `feat/phase3b-ask`)

| # | Element | What it does | Real page |
|---|---|---|---|
| Q1 | Question box | The question in Literata on card paper | ✅ 3b: `QuestionPage.jsx` (`.ask-question`; hidden when it repeats the field) |
| Q2 | Trust line + "Citations checked" evidence popover | OK level with tick and "5 judgments used"; popover: claim, 20 squares by category with legend (strict pass / declined but quoted / trap ring), "0 fabricated citations in 20", caveat, "Method notes →" `#answers` | ✅ 3b: `AskParts.jsx` (`TrustLine`, `CitationsEvidence`; also the unverified list and the declined Notice, D1) |
| Q3 | Translation notice | Plate + "the sources for this answer were retrieved using IPC 302" | ✅ 3b: `ResultParts.jsx` (`TranslationNotice`, shared with Search) |
| Q4 | Answer | Literata, headings in the interface face, citations lightly tinted; "Show full answer" / "Show less" toggle (`aria-expanded`, keeps the button in place, never ends on an orphan heading) | ✅ 3b: `AskParts.jsx` (`AnswerText`, `CitationRef`), `utils/askText.js` |
| Q5 | Sources | "Judgments this answer used": case name and citation per row | ✅ 3b: `AskParts.jsx` (`SourcesList`, rows are the 3a `ResultRow`) |

### IPC ↔ BNS → Phase 3 (done in 3c, `feat/phase3c-mapping`)

| # | Element | What it does | Real page |
|---|---|---|---|
| M1 | Lookup | IPC / BNS segmented control, number field, Look up | ✅ 3c: `MappingParts.jsx` (`CodeToggle`), `MappingLookup.jsx` (accepts "IPC 302", "304a") |
| M2 | Collision warning | Caution block with a full amber border: "Section 103 means different things in the two codes", both titles, the note on how search treats it | ✅ 3c: `MappingParts.jsx` (`CollisionCaution`; collisions from the API, e.g. 34 and 302) |
| M3 | Map line | Large BNS / IPC plate and the title | ✅ 3c: `MappingParts.jsx` (`MapLine`, the 3a `SectionPlate`) |
| M4 | "Cases in this collection" | Bar chart of judgments per decision year for the section, axis, peak year | ✅ 3c: `MappingParts.jsx` (`YearChart`; `cases.by_year` on /mapping/detail) |
| M5 | "Most specific first" | Top cases, fewest IPC sections first, then most recent | ✅ 3c: `MappingParts.jsx` (`TopCases`; Search link for lawyer / judge) |
| M6 | "What changed" law-change slider | Range moves from IPC 304 to BNS 105 text; removed words (ochre, struck) and added words (petrol tint) flip in reading order; status line; summary; India Code source line | ✅ 3c: `MappingParts.jsx` (`LawChange`, one change per arrow step; plus `OfficialTexts`) |

### Shared app pieces in the previews → Phase 3 (unless marked)

| # | Element | What it does | Status |
|---|---|---|---|
| X1 | Evidence popover component | One popover for every "why can I trust this" trigger: ⓘ + words, focus to heading, Esc / close / outside click, focus returns, one open at a time, bottom sheet below 640px. The mechanics exist from Phase 1 (`Popover.jsx`); the evidence content and visuals are Phase 3 | ✅ Search 3a; Ask 3b: `AskParts.jsx` (`CitationsEvidence`) |
| X2 | Status lines | Caution, Notice, Info, Error, OK, each with a word (DESIGN.md) | ✅ Search 3a; Ask 3b: `StatusLine` in the trust line, declined Notice, busy Error |
| X3 | Reference chips, mapping badges, plates | IPC outlined ochre, BNS filled petrol, labels always printed | ✅ 3a: `SectionChip.jsx`, `ResultParts.jsx` |
| X4 | Match meter | Three steps plus Strong / Moderate / Weak | ✅ 3a: `ResultParts.jsx` (`MatchMeter`) |
| X5 | "Method notes →" links | Ordinary links to How it works anchors (page and anchors exist from Phase 1) | ✅ Search 3a; Ask 3b: `#answers` from the Citations checked popover |
| X6 | Motion in the app | Bars grow, dots fill, squares settle, each once per popover open; reduced motion shows end states | ✅ Search 3a; Ask 3b: squares settle once per open; reduced motion shows them still |

## Planned elements that are not in the previews

So that nothing is left without a phase, these come from the shape plan, not the previews:

| Element | Phase |
|---|---|
| Empty, loading, no-results and error states for Search, Ask and IPC ↔ BNS (shape-plan 2.5) | 3 ✅ (Search 3a; Ask 3b; IPC ↔ BNS 3c: the overview is the empty state, skeleton, Error with Try again) |
| Service chip ("Cached answers in use" / "AI service busy"); the empty slot exists in PageHeader from Phase 1 | 3 ✅ 3a (`ServiceStatus.jsx`) |
| "All results scored about the same" Notice; "Not in this tool" Notice on IPC ↔ BNS | 3 ✅ (Search Notice 3a; IPC ↔ BNS 3c: `NotInTool`, with the covered sections below) |
| Ctrl+K quick jump (shape-plan 4.6.2, D11) | 3 ✅ 3c: `components/QuickJump.jsx`, `quickJump.js`; sidebar "Jump to… Ctrl K" |
| Citation hover / focus preview in answers (4.6.3, D12) | 3 ✅ 3b: `AskParts.jsx` (`CitationRef`; passage from `source_details[].passage`) |
| Fixing the answer heading levels and nested cards the detector reports today | 3 ✅ 3b for Ask (hidden h2 "Answer", answer headings h3/h4; detector clean) |
| Sign in / sign up restyle and their errors | 2 ✅ |
| Upload, Compare and Counter-arguments page bodies: not in the previews; Phase 1 gave them PageHeader and tokens only. Done alongside Search, since Compare and Counter-arguments are launched from it | 3 ✅ 3a (`DocumentUploadPage.jsx`, `pages/ComparisonPage.jsx`, `pages/CounterArgumentsPage.jsx`) |
| Dark mode polish (dark tokens exist, unused; the previews are light only) | after Phase 3 (not yet scheduled) |
