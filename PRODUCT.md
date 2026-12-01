# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

**Primary: lawyers and judges.** When needs conflict on a shared page (Q&A, Mapping), the design follows their needs. Student and public views are adapted from that base.

- **Lawyers** work under time pressure. They need relevant precedents fast. They want to see why a case matched and whether it is still good law under BNS.
- **Judges** compare cases and draft citation paragraphs. They need precision and sources they can check.
- **Law students** are learning. They use chat-style Q&A, where each answer adds a "Why this matters" note.
- **Public** users need plain-language answers with no jargon. They see a disclaimer banner.

The app gates features by role. Search and document upload are for lawyers and judges only. Case comparison is for judges. Counter-arguments are for lawyers and judges.

**Who judges the demo:** project examiners and faculty, and IEEE reviewers or a conference audience. Evaluation results must make sense to a technical reader who does not already know the project.

## Product Purpose

A legal research assistant for Indian criminal law during the move from the IPC to the BNS. It is a final-year CSE project and the subject of an IEEE paper.

**Core job:** cut the time a lawyer or judge spends finding and checking precedent, and make the IPC → BNS transition safe and easy to understand.

**Success:** a professional can find relevant precedent, see why it matched, trust every citation shown (or see clearly that a citation is unverified), and never confuse an IPC number with a BNS number.

## Positioning

- **Grounded answers that are checked and refused when they should be.** Gemini answers only from the judgments it retrieved. Every cited case is checked against those judgments. Citations it cannot verify are flagged. Questions outside the tool's scope are refused.
- **The retriever was chosen by evaluation.** BM25 is used because a human-graded evaluation picked it over dense models (MiniLM, BGE-M3) on this corpus. The evaluation is the evidence, not a marketing claim.
- **Number collisions are treated as a safety problem.** The judgments use IPC numbers. BNS numbers often point to different IPC sections; for example, BNS 103 is murder but IPC 103 is private defence of property. The tool translates BNS numbers to IPC and warns where the same number means different things.

## Operating Context

- **Corpus:** 481 Supreme Court of India judgments (corpus v2), all pre-BNS, covering murder, culpable homicide and private defence (IPC 299–304 and 96–106). The v1 baseline is 48 ILDC judgments. Coverage is narrow by design, and the UI must state that scope honestly.
- **Workflows:**
  - search judgments
  - ask questions (Q&A)
  - look up IPC ↔ BNS sections on the mapping page: official texts side by side, word-level differences, collision warnings, "what changed" in plain words, and how many judgments in the collection apply each section
  - compare cases (judges)
  - generate counter-arguments
  - write client summaries
  - upload a document to find similar cases
  - export a case file
- **Demo pages:** Search, Q&A, IPC–BNS Mapping, Dashboard (evaluation results). Secondary: comparison, counter-arguments, document upload, login and signup.
- **Runtime limits that show up in the UI:**
  - Gemini free tier: 5 requests a minute, 20 a day per project.
  - Answers can come from a cache, and the UI must label cached answers.
  - The corpus must be built locally before the app runs.

## Capabilities and Constraints

- **Stack:** React + Vite frontend in plain CSS (`frontend/src/App.css`, `index.css`), no router (page state lives in `App.jsx`). FastAPI backend. Gemini through the google-genai SDK.
- **Must keep:** all existing features and API contracts. These must keep passing: `pytest backend/tests`, `npm run build`, `npm run lint`. Use `npm ci`, not `npm install`.
- **Must not change:** legal or statute text, evaluation numbers, or how citations are checked.
- **Terminology:**
  - Always label a section number with its code (IPC or BNS).
  - "Verified", "unverified", "mentioned in the retrieved judgments" (`cited_via_sources`), "cached" and "out of scope" are distinct states, and each must stay distinct in the UI.
- **Product name (provisional): LexBridge.** It is a placeholder and may change. In code it lives in one constant (`frontend/src/brand.js`, `APP_NAME`), which also sets the browser tab title, so renaming takes one line. No logo image carries the name yet.

## Brand Commitments

The name is provisional (LexBridge, see above). No logo or visual identity has been settled. The brief sets these constraints:

- **Tone:** calm and trustworthy, like a professional legal tool, not a flashy marketing site. Modern and pleasant to use, not a bare text site.
- **Avoid generic AI-site looks:** purple gradients, Inter everywhere, cards nested in cards, an icon tile on every heading.
- **Motion and interactive visuals must explain something,** such as IPC → BNS renumbering, collisions, match strength or evaluation numbers. Use them sparingly on reading-heavy pages, and respect `prefers-reduced-motion`.
- **Laptop first,** and still usable on a phone.

## Evidence on Hand

- **Evaluation results:** `backend/eval/` (findings `.md` files, `results/`, `gold_v2/`). These cover gold v2 retrieval, inter-annotator kappa, BNS↔IPC consistency and QA check v2, with the v1 baseline kept separately. The Dashboard shows these numbers, and they must be shown exactly as recorded.
- **Statute data:**
  - The mapping table covers 18 sections; the detail view covers 20, adding confirmed extras.
  - Official texts for 66 sections are in `backend/reference/section_texts.json`, taken from India Code and never edited by hand.
  - Hand-written "what changed" summaries are in `backend/reference/mapping_summaries.json`.
- **Absent:** no testimonials, user studies, real-user metrics, or claims of adoption or deployment. Do not invent any.

## Product Principles

1. **Uncertainty is always visible.** Unverified citations, cached answers, out-of-scope refusals and "not in this tool" states are never visually buried or softened.
2. **Legal text is shown as written.** Statute and judgment text is official. Show it exactly, readable at a comfortable line length and size, and never paraphrase it without saying so.
3. **No IPC/BNS ambiguity.** Every section number says which code it belongs to, and collisions are called out where they appear.
4. **Show why, not just what.** Results explain why they matched and whether they still apply under BNS, so a professional can judge them quickly.
5. **Dense but scannable.** Hierarchy in result cards, answers, badges and numbers lets people grasp the data at a glance without the page feeling cramped.

## Accessibility & Inclusion

- WCAG AA contrast and full keyboard use.
- Respect `prefers-reduced-motion`.
- Long legal text must be easy to read: controlled line length, generous size and spacing.
- The public view uses plain language. Never rely on jargon or colour alone to signal a state such as verified or unverified.
