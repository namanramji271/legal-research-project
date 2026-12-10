# Project: AI-Powered Legal Research Platform (IPC-BNS)

## What this is
Final year project: RAG-based legal research tool for Indian law.
Bidirectional IPC-BNS section mapping, semantic search over judgments,
citation-backed QA with a citation verification safeguard.

## Stack
- Backend: FastAPI (Python)
- Frontend: React + Vite, plain CSS (src/App.css, src/index.css). No Tailwind, no router; page state is one useState in App.jsx.
- Vector DB: ChromaDB
- Retrieval: BM25 with query stopword filtering is the production retriever for /search and /ask (`RETRIEVER=bm25`, see Production retriever below). all-MiniLM-L6-v2 is the dense ChromaDB index (`RETRIEVER=dense`, and the dense half of the explainability badge). BGE-M3 was compared and is built separately (see the BGE-M3 section); neither dense model beats BM25 on this corpus.
- LLM: since feat/openrouter every call goes through `backend/llm.py`; `LLM_PROVIDER=openrouter` (default; openai SDK, `OPENROUTER_MODEL` + `OPENROUTER_FALLBACK_MODELS`) or `gemini`. Evals stay on Gemini. See "LLM provider layer" below; the Gemini history follows.
- Gemini API (google-genai SDK). MODEL_NAME was gemini-2.5-flash,
  changed to gemini-3.6-flash in both qa.py and documents.py after
  discovering gemini-2.5-flash returns 404 ("no longer available to new
  users") on newly-created Google Cloud projects - an early sign of its
  scheduled Oct 16 2026 deprecation. MODEL_NAME is duplicated in both
  files (not shared from a single constant) - if changed again, update
  both.
  Free-tier quota observed in practice: 5 requests/minute, 20 requests/day
  per Google Cloud project - any evaluation script calling ask_question()
  repeatedly must pace requests (15-30s delay) and expect to span multiple
  days for larger test sets. Attempted upgrade to Gemini's pay-as-you-go
  billing twice; both attempts were blocked by Google's fraud-detection
  system during UPI-autopay signup (no charge occurred either time,
  mandate was cancelled after each attempt) - project currently remains
  on the free tier. Workaround for heavier testing days: create a second
  Google Cloud project + API key for an independent 20/day quota pool
  (confirmed each project's quota is genuinely independent, but note the
  new-user model-availability issue above applies per-project too).
- Data: judgment corpus filtered from ILDC/NyayaAnumana for
  murder/culpable homicide/private defence (IPC 299-304, 96-106)

## Current status
- IPC-BNS mapper: complete — SQLite-backed, real data (18 sections:
  murder/culpable homicide block IPC 299-304+304A, private defence
  block IPC 96-106), both directions working
- Judgment corpus: complete — 48 judgments in backend/data/judgments.jsonl,
  filtered from IL-TUR/ILDC, manually triaged (2 false positives removed
  where the target IPC section appeared only in passing). Fields: case_name,
  court, year, ipc_sections, full_text. Not committed to git (IL-TUR license
  restricts redistribution — regenerate via backend/scripts/build_corpus.py
  with own Hugging Face access token)
- Embeddings/vector DB: complete — 533 chunks from 48 judgments, embedded
  with all-MiniLM-L6-v2 via a shared embedding function in backend/embeddings.py
  (JudgmentEmbeddingFunction), stored in ChromaDB at backend/data/chroma_db
  (generated artifact, rebuild via backend/scripts/build_embeddings.py).
  CORRECTED: backend/.gitignore originally listed the wrong path
  (chroma_store/, an unrelated leftover folder) instead of the real
  chroma_db/ path — fixed during the BGE-M3 comparison work below, so
  chroma_db/, chroma_db_bge/, and data/judgments.jsonl are now all
  correctly gitignored.
  Any code opening this collection MUST use the same shared embedding function
  from embeddings.py, or ChromaDB silently falls back to its own default model
  and results become meaningless — this caused a real bug once already.
  NOTE: backend/chroma_store is an unrelated leftover from an early toy-RAG
  test, not the real data — safe to delete, do not confuse the two paths.
- Semantic search backend: complete — search_judgments() in backend/search.py
  (the dense retriever) returns a flat list of {case_name, court, year,
  ipc_sections, snippet, chunk_text}. GET /search?q={query}&n_results={n} is
  registered in main.py, no /api prefix; since step 2b it calls
  retrieve_cases() (RETRIEVER, default bm25) and returns up to n_results
  cases — see Production retriever. Tested and confirmed working via browser/docs.
  RELEVANCE THRESHOLD (Day 4): SEARCH_DISTANCE_THRESHOLD = 0.65 (module-level
  constant in search.py). Chroma cosine distance, lower = more similar;
  chunks with distance > 0.65 are discarded inside search_judgments() before
  the response is built. Distance itself is NOT exposed in the response
  shape — filtering is internal only. IMPORTANT BEHAVIORAL CHANGE: n_results
  is now the number of candidates fetched from Chroma before filtering, not
  a guaranteed return count — a query can return fewer than n_results
  (including zero) once weak matches are dropped. Manually tested:
  on-topic queries ("murder during self defence", "culpable homicide sudden
  provocation") return relevant results; off-topic/gibberish queries
  ("dgadfad sdfsdf", "culprit") correctly return no matches instead of
  forcing weak matches through. No database/embedding changes were made.
  UPDATED (step 2b): the 0.65 threshold applies only to the dense
  retriever. BM25 has no threshold: only queries with no word in the corpus
  vocabulary (e.g. "dgadfad sdfsdf") return nothing; real-word off-topic
  queries still return cases.
- Semantic search frontend: complete — SearchPage.jsx, deduplicated results,
  tabbed navigation. Quality note: MiniLM is a general-purpose model, so
  results are a mix of strong and weak matches — demo with pre-tested
  queries (e.g. "right of private defence", culpable-homicide-distinction
  queries perform well) rather than arbitrary live queries. With
  RETRIEVER=dense, weak matches are filtered by the threshold before reaching
  the frontend; BM25 (default since step 2b) has no such filter, so off-topic
  real-word queries still return results. Empty-result
  states should still be handled gracefully in the UI (verify SearchPage.jsx
  shows a clear "no results" state, not a blank list).
- Citation-backed QA backend: complete — backend/qa.py, ask_question()
  retrieves the best chunk of each of the top n cases via retrieve_cases()
  (n_results=5 cases by default since step 2b; previously top-n chunks via
  search_judgments() with n_results=10 default, increased from 5 since 5 was
  too few to reliably surface good context),
  builds a grounded prompt instructing Gemini to answer only from provided
  context and cite exact case names, calls Gemini, returns
  {answer, verified, sources_used, unverified_citations, retrieved_sources}.
  Exposed via POST /ask (JSON body: {question, n_results}), no /api prefix.
  Tested directly via Python — confirmed real, grounded answers with correct
  citations on well-supported questions (e.g. "When does the right of
  private defence exceed reasonable force?"), and confirmed honest "not
  enough information" responses rather than hallucination when retrieval
  context is weak.
  NOTE (Day 4): since search_judgments() now applies SEARCH_DISTANCE_THRESHOLD,
  ask_question()'s existing "no relevant judgments found" empty-chunks path
  can now trigger even when Chroma returned n_results candidates, if all of
  them fell above the 0.65 distance cutoff. CONFIRMED (evaluation phase):
  end-to-end behavior through POST /ask is correct — see QA evaluation below.
  UPDATED (step 2b): with RETRIEVER=bm25 this empty path only triggers when
  no query word is in the corpus vocabulary; the 0.65 cutoff applies to
  RETRIEVER=dense only.
  KNOWN ISSUE: sources_used can contain duplicate case names (same case
  cited multiple times in one answer) — extract_cited_cases() needs to
  deduplicate while preserving first-occurrence order.
  RESOLVED: extract_cited_cases() now deduplicates sources_used in
  first-occurrence order. Verified via an isolated unit test
  (backend/eval/test_dedup_logic.py) that calls the function directly
  with a sample answer text containing a repeated citation, rather than
  relying on Gemini happening to produce a repeated citation in a live
  response (which would also cost API quota unnecessarily to test).
- Citation verifier: complete (SUPERSEDED for v2 by the checker described in
  "Corpus v2 in the app" below) — folded into backend/qa.py via
  find_unverifiable_citations(), which scans the answer text for
  ILDC-case-name-shaped strings (regex pattern "ILDC case \d{4}_\d+") not
  present in the retrieved chunk set, and flags them. Response's `verified`
  field is False if any unverifiable citation is found. Tested: returns
  verified=True with zero unverified citations on a well-supported question.
  CONFIRMED (evaluation phase): verified=True with zero fabricated citations
  across all 13 QA evaluation questions, including 4 deliberately off-topic
  ones — see QA evaluation below.
- Citation-backed QA frontend: complete — QuestionPage.jsx, shows verified/
  unverified banner, deduplicated sources list. Tested and confirmed working
  on both a well-supported question (graceful honest answer) and a
  deliberately off-topic question (correctly declined rather than
  hallucinating — verifier confirmed working as intended).

## Evaluation (Day 4/5) — complete
Formal evaluation replacing manual spot-checks. All files in backend/eval/.

### Retrieval evaluation
- backend/eval/test_queries.json — 15 labeled queries covering private
  defence (96-106) and IPC 299-304, each with a manually-verified
  relevant_cases list drawn from backend/data/judgments.jsonl.
  IPC 302 queries were originally too broad (one label covered 40/48
  corpus cases, making precision/recall meaningless) and were re-derived
  via backend/eval/ipc302_themes.json, which thematically tags each
  302-labeled judgment (death penalty vs life sentencing, circumstantial
  evidence, common intention/Section 34, dying declaration, motive/
  premeditation) so queries could be split into narrower, well-labeled
  themes instead.
- backend/eval/evaluate_retrieval.py — calls search_judgments() for each
  labeled query, computes precision@5, recall@5, and reciprocal rank
  against the labeled relevant_cases (deduplicated to unique case names,
  first-occurrence order, before taking top 5). Read-only, does not
  modify search.py.
- Results (backend/eval/findings.md): mean precision@5 = 0.307, mean
  recall@5 = 0.494, MRR = 0.595, 0/15 queries returned zero results (the
  0.65 threshold is not overly aggressive for these queries).
  KEY FINDING: both IPC 304 queries scored precision@5 = recall@5 = 0.000.
  Debug output showed only 2 of 9 expected relevant cases appeared in the
  top 10 results at all (ranked 6th-7th, just outside top-5), with IPC-302-
  only judgments dominating the top 5. Explanation: corpus imbalance
  (IPC 302 ~40/48 judgments vs sparse IPC 304 coverage) biases the dense
  embedding space toward 302-adjacent language, compounded by comparative/
  negation query phrasing ("not amounting to murder") that embeddings
  handle poorly. Motivates two already-planned future work items: expanding
  corpus coverage for underrepresented sections, and hybrid (dense + BM25)
  search to catch exact-term contrasts embeddings miss.

### QA evaluation
- backend/eval/test_qa_questions.json — 13 questions: 9 in-corpus
  (expected_answerable=true) covering private defence and IPC 299-304,
  4 deliberately out-of-corpus (GST, NDPS bail, Hindu Marriage Act divorce,
  BNS-420 mapping question — expected_answerable=false).
- backend/eval/evaluate_qa.py — calls ask_question() per question, checks
  (a) verified is True (no fabricated citations — should hold regardless
  of answerability) and (b) insufficient-context behavior matches
  expected_answerable, via regex over the answer text. Paces requests with
  a delay (15-30s) to stay under Gemini free-tier rate limits (5/min,
  20/day observed) and catches API errors per-question rather than
  crashing the whole run.
  LESSON LEARNED: initial version conflated "verified" (no fabricated
  citations) with "matched expected answerability" — these are different
  properties; a correctly-behaving system should have verified=True on
  every response, answerable or not. Fixed to check verified is True
  directly.
- Results (backend/eval/qa_findings.md):
  - 13/13 responses had zero fabricated citations, including all 4
    off-topic questions — the citation verifier holds regardless of
    whether a question is answerable. This is the headline safety result.
  - 10/13 questions showed expected answer-or-decline behavior. 3 genuine
    mismatches (private-defence force limits, private-defence-of-property
    timing, IPC 299 definition) are retrieval-precision misses consistent
    with the retrieval findings above — topic present in corpus, but
    top-5 chunks lacked the specific detail asked, so the system correctly
    declined rather than guessing (conservative failure mode, not
    hallucination). A 4th apparent mismatch (Hindu Marriage Act divorce
    question) was a detection-pattern gap in evaluate_qa.py's regex
    (required the word "enough", missed "does not contain information
    regarding..."), not a system failure — fixed by broadening the regex,
    which raised the score from 9/13 to 10/13 with no new API calls needed.
  - Operational note: Gemini free-tier daily quota (20 requests/day) was
    hit mid-evaluation; reproducing this eval may require spreading runs
    across multiple days or upgrading the API plan.

## BGE-M3 vs MiniLM comparison — complete
Goal: compare retrieval quality of BGE-M3 against the existing MiniLM setup,
using the same evaluation harness built in the Evaluation section above.
MiniLM's existing collection/index was untouched throughout — BGE-M3 lives in
fully separate files/paths (backend/data/chroma_db_bge, judgments_bge_m3
collection) so both coexist and can be compared side by side.

- backend/embeddings.py: `BGEM3EmbeddingFunction` (BAAI/bge-m3 via
  sentence-transformers), same Chroma embedding function interface as
  `JudgmentEmbeddingFunction`. `BGE_COLLECTION_NAME = "judgments_bge_m3"`,
  `BGE_CHROMA_DB_PATH = backend/data/chroma_db_bge`. `_get_bge_model()` /
  `get_bge_embedding_function()` cache the model process-wide so it loads
  once, not per batch/call (an earlier version let Chroma invoke the
  embedding function internally per add() batch, which reloaded the
  ~2.27GB model repeatedly and inflated build time from ~37min to ~50min
  for no benefit — fixed by embedding each batch explicitly and passing
  raw embeddings= to Chroma).
- backend/scripts/build_embeddings_bge.py: builds the BGE-M3 collection
  from the same corpus/chunking as the MiniLM build. CONFIRMED WORKING:
  533 chunks built successfully. TIMING (CPU only, no GPU): ~37-38 minutes
  (2262.7s), vs. MiniLM's near-instant build — a real, citable cost
  trade-off, not a bug.
- backend/search.py: `search_judgments_bge(query, n_results=5)` mirrors
  `search_judgments()` exactly (same 0.65 threshold, same response shape),
  querying the BGE-M3 collection instead. `search_judgments()` and the
  `/search` route are unchanged. Manually verified working via a debug
  script — plausible, on-topic results for a private-defence query.
- backend/eval/evaluate_retrieval_comparison.py: runs both
  search_judgments() and search_judgments_bge() against all 15 labeled
  queries in test_queries.json, reports precision@5/recall@5/MRR for both.

### Results (backend/eval/embedding_comparison_findings.md)
| Model | precision@5 | recall@5 | MRR |
| --- | ---: | ---: | ---: |
| MiniLM | 0.307 | 0.494 | 0.595 |
| BGE-M3 | 0.360 | 0.524 | 0.644 |

BGE-M3 improves all three aggregate metrics modestly. The improvement is
NOT uniform across queries (queries 6, 11, 12, 13 saw BGE-M3 tie or
underperform MiniLM) — it is concentrated in the previously-weak IPC 304
queries: MiniLM scored 0.000/0.000 precision/recall on both IPC 304
queries (see findings.md), BGE-M3 improved these to 0.400/0.222 each,
supporting the findings.md hypothesis that stronger embeddings handle
comparative/negation phrasing ("not amounting to murder") better.
CONCLUSION: not an unconditional upgrade — the ~37min build-time cost is
real, and gains are topic-specific. Recommended as a future-work item
(potentially combined with corpus expansion for IPC 304, or a hybrid
dense+BM25 approach) rather than an immediate wholesale switch.

## Hybrid search (BM25 + dense RRF) — complete
Goal: test whether combining BM25 keyword retrieval with dense (MiniLM)
retrieval via reciprocal rank fusion (RRF) would outperform either alone,
motivated by the IPC 304 negation-phrasing weakness found in the retrieval
evaluation above.

- backend/bm25_search.py: `bm25_search(query, n_results=10)` — BM25 index
  (rank_bm25 library) built once from the same 533 chunks/chunking as the
  dense index (reuses build_chunk_records()), cached in memory, same
  response shape as search_judgments(). Deduplicates to unique case names
  in first-occurrence order, same pattern as search_judgments().
- backend/hybrid_search.py: `hybrid_search(query, n_results=5)` — fetches
  15 candidates from both search_judgments() (dense) and bm25_search(),
  deduplicates each to unique case names in first-occurrence order, then
  merges via RRF (k=60): score = sum(1/(60+rank)) across whichever list(s)
  a case appears in, sorted descending, top n_results returned.
  LESSON LEARNED: an early version computed RRF ranks on the raw
  (un-deduplicated) result lists before removing duplicate chunks from the
  same case — this could inflate a relevant case's effective rank whenever
  duplicate chunks from an irrelevant case preceded it. Fixed by
  deduplicating both input lists to unique case names first, then assigning
  RRF ranks on the deduplicated order.
- backend/eval/evaluate_retrieval_hybrid.py: three-way comparison
  (MiniLM/BM25/Hybrid) against the same 15 labeled queries in
  test_queries.json.

### Results (backend/eval/hybrid_search_findings.md)
| Method | precision@5 | recall@5 | MRR |
| --- | ---: | ---: | ---: |
| MiniLM dense | 0.307 | 0.494 | 0.595 |
| BM25 keyword | 0.413 | 0.548 | 0.733 |
| Hybrid RRF | 0.320 | 0.475 | 0.645 |

KEY FINDING (counter to the original hypothesis): BM25 alone outperforms
BOTH MiniLM dense retrieval AND the RRF hybrid, on every metric. Explanation:
these legal queries share highly specific, formal vocabulary with the
judgment text itself (section numbers, doctrinal phrases like "dying
declaration"), which favors literal keyword match over semantic
approximation. Naive unweighted RRF underperforms pure BM25 because rank
fusion rewards agreement between two rankers of similar quality — when one
ranker (BM25) is consistently stronger, blending in the weaker one (dense)
dilutes rather than improves the ranking, a known limitation of unweighted
rank fusion.

DATA QUALITY FINDING (discovered during BM25 implementation): 37 of 48
judgments (77%) contain text corruption from the source ILDC dataset's
anonymization pipeline — common words are garbled (e.g. "not" → "number",
"court" → "companyrt", "convicted" → "companyvicted"). This is a pre-existing
corpus artifact, not something introduced by this project. It likely limits
BM25's ability to exploit negation phrasing specifically (e.g. "not
amounting to murder" reads as "number amounting to murder" in most of the
corpus), even though BM25 still won overall. Documented as a corpus
limitation; not fixed (targeted find-and-replace was judged too risky to
attempt safely across 37 judgments in remaining project time).

CONCLUSION / recommendation: BM25 is the strongest single retrieval method
found so far for this domain — worth considering as primary retrieval (adopted in step 2b), or
revisiting with a *weighted* fusion (giving BM25 more influence than dense)
rather than unweighted RRF. This directly contradicts the original hybrid-
search hypothesis and is genuinely useful negative-result material for the
paper.

## Document Upload — complete
Goal (from original project plan, Phase 2 item #6): let a user upload a
legal document and find related judgments from the existing corpus,
reusing search_judgments() rather than building new retrieval logic.
Chosen scope: extract text + find related judgments (not summarization —
that's planned separately as Phase 2 item #7, AI Case Summary, which
depends on this).

- backend/documents.py: new FastAPI router.
  - POST /documents/upload — accepts .pdf or .txt file upload
    (multipart/form-data), extracts text in memory (pdfplumber for PDF,
    UTF-8 decode for .txt), does NOT persist the file to disk. Returns
    {filename, extracted_text, char_count, related_judgments}.
  - find_related_judgments(document_text, sample_size=3,
    n_results_per_chunk=5): chunks the uploaded document using the same
    chunker as the corpus build (chunk_text() from
    scripts/build_embeddings.py), evenly samples `sample_size` chunks
    spread across the FULL document (not just the first N — e.g. for 40
    chunks and sample_size=3, samples indices ~0, ~20, ~39), searches
    each sampled chunk via search_judgments(), and ranks matched cases by
    how many sampled chunks they matched (match_count), tie-broken by
    first-appearance order. Returns the same shape as search_judgments()
    plus a match_count field.
  - LESSON LEARNED: an initial version truncated to only the FIRST
    sample_size chunks of the document (e.g. just the first ~2 pages),
    which would silently ignore the bulk of a long real-world judgment
    (judgments frequently run 50-100+ pages per the paper's own framing).
    Fixed to sample evenly across the whole document instead.
  - requirements.txt: added python-multipart (required for FastAPI file
    uploads) and pdfplumber (PDF text extraction).
- Registered in main.py, no /api prefix (consistent with existing routes).
- frontend/src/DocumentUploadPage.jsx (built in Cursor): file input
  (.pdf/.txt), upload button with loading state, related judgments shown
  with the same result-card style as SearchPage.jsx plus a match_count
  badge, empty-state message ("no closely related judgments found"),
  collapsible raw extracted_text section, error handling matching the
  app's existing lookup-message/lookup-error pattern. Added as a new tab
  in App.jsx alongside Mapping, Search, and Ask a Question. SearchPage.jsx
  and QuestionPage.jsx were not modified.

CONFIRMED WORKING end-to-end (manually tested):
- PDF and TXT upload both extract text correctly (verified against a
  real IEEE-formatted PDF: correct char count, clean text).
- Self-retrieval sanity check: uploading a corpus judgment's own text
  correctly returned itself as the #1 related result with
  match_count=3/3 (all sampled chunks agreed) — strong validation the
  pipeline works correctly end-to-end.
- Frontend renders correctly: loading state, result cards, match_count
  badges, collapsible extracted-text section all confirmed via browser
  testing.
NOT YET TESTED: a genuinely long real-world judgment/legal document (50+
pages) to see whether sample_size=3 remains sufficient at that length, or
whether it should be increased. Also not yet tested: wrong-file-type
error path and browser console error-checking (should be confirmed
before treating this as fully verified).

## Frontend redesign — complete
Superseded by DESIGN.md (direction D) and "Phase 1 foundation" below: the Dashboard, Inter and the monochrome palette are gone.
Goal: original frontend was functional but visually plain ("basic vibe-coded"
look) — redesigned for a modern, minimal, professional look suitable for
project review/demo/conference presentation. Built entirely in Cursor
(which built the original frontend too, so it has full existing context).
Purely visual/structural — no API calls, data fetching, or page logic were
changed during this work.

- Design system: "Minimal Monochrome" — near-black/off-white palette,
  single restrained accent color, single sans-serif typeface (dropped an
  earlier navy/gold + serif direction that was tried first and replaced).
  Slow (300-400ms) ease-in-out animations only; no bounce/scale-pop effects.
- Navigation: replaced the original top tab bar with a Claude-style left
  sidebar (expanded by default, collapse/expand toggle, hover-to-preview
  when collapsed, active-page highlight).
- New Dashboard page (new default route, replacing direct landing on the
  Mapping tool): hero section (large headline + supporting text, properly
  scaled/spaced), four feature cards linking to the existing tools
  (Mapping, Judgment Search, Ask a Question, Document Upload), plus four
  additional content sections added in a follow-up pass:
  - "How It Works" pipeline (Query -> Embedding -> Vector Search -> LLM
    Generation -> Citation Verification -> Verified Answer), animated
    step-by-step on scroll.
  - Evaluation Results stat grid, using REAL project numbers only (no
    invented stats): 48 curated judgments, 533 indexed chunks, 0
    fabricated citations across 13 QA evaluation questions (9 in-corpus +
    4 deliberately out-of-scope), MRR 0.733 (this is the BM25 result
    specifically — see hybrid_search_findings.md; do not confuse with
    MiniLM's 0.595 or Hybrid's 0.645 if this section is ever edited
    again), 18 IPC<->BNS section mappings.
  - Tech Stack section (FastAPI, React, ChromaDB, Gemini, Sentence
    Transformers MiniLM/BGE-M3, SQLite) as simple typographic chips.
  - Context/Motivation section explaining the IPC-to-BNS 2024 transition
    problem and why keyword search misses conceptually related judgments.
  - All sections use scroll-triggered fade/slide-up animation (Intersection
    Observer pattern), staggered, consistent with the feature cards'
    existing animation.
- Layout: Dashboard content centered with a ~64rem max-width container
  (the four tool pages remain at the narrower ~52rem they already used).
- Design inspiration process: explored a marketing-agency-style reference
  (Outcrowd) for motion/typography confidence, but deliberately did NOT
  adopt its structure (parallax hero, fake stats/testimonials, one-time
  scroll-to-convert layout) since this is a repeatedly-used functional
  tool, not a one-time marketing page. Borrowed only: typographic
  confidence in the hero, and a tasteful scroll-triggered reveal for cards
  instead of load-triggered. Better long-term reference category for
  future frontend work: functional SaaS/dev tools (Linear, Vercel,
  Notion, Perplexity for AI-answer/citation display specifically), not
  marketing/branding agency sites.
NOT independently re-verified by Claude (no visual access to the running
app) — verify in-browser that the Evaluation Results section's MRR value
is correctly labeled as the BM25 result specifically before treating this
as final, since three different MRR values exist across the eval findings
docs and mislabeling one on the dashboard would be an easy, avoidable
inconsistency against the paper.

## AI Case Summary — complete
Builds on Document Upload (#6) + Judgment Summarization (#4) from the original
plan, combined into one feature per design decision: summarize both the
uploaded document AND individual related judgments, on demand.

- backend/documents.py: added Gemini client setup identical to qa.py's
  pattern (load_dotenv, GEMINI_API_KEY check/RuntimeError, MODEL_NAME =
  "gemini-3.6-flash", client = genai.Client(...)) — kept self-contained in
  documents.py, qa.py untouched.
- summarize_legal_text(text: str, max_chars: int = 20000) -> str: truncates
  input over max_chars (appends a truncation note to output when triggered),
  prompts Gemini for a structured summary under 200 words across four
  labeled sections (Facts / Issue/Question of Law / Holding/Decision /
  Reasoning), using only the provided text. Verified: correctly declines to
  invent Holding/Reasoning when the input doesn't state them (tested on a
  synthetic thin fact pattern), and correctly extracts real legal reasoning
  when given a real judgment (tested on ILDC case 1951_30 — Section 439 CrPC
  scope-of-revision case).
- POST /documents/summarize-uploaded: body {extracted_text: string}, returns
  {summary: string}. 400 on empty/whitespace-only extracted_text. Separate
  from /documents/upload by design — summarization is never automatic.
- GET /judgments/{case_name}/summary: looks up case_name (URL-decoded via
  unquote(), handles names with spaces e.g. "ILDC case 2013_35") against a
  cached in-memory index (_load_judgments_index(), @lru_cache(maxsize=1),
  keyed by case_name from judgments.jsonl). Returns {case_name, summary} or
  404 if not found.
- DESIGN CONSTRAINT (deliberate): summarization is entirely on-demand,
  never automatic on upload/search/page-load. Same Gemini free-tier limits
  as before (5 req/min, 20/day) — auto-summarizing every upload or search
  result would burn quota fast. Every summary requires an explicit user
  click on its specific button.
- Frontend (built in Cursor initially, finished in Antigravity after a
  Cursor rate limit): DocumentUploadPage.jsx only — SearchPage.jsx and
  QuestionPage.jsx untouched.
  - "Summarize Document" button near the collapsible extracted-text
    section; result rendered via a new SummaryBody component that splits
    on **Label:** markdown-bold tokens into labeled .summary-section
    blocks, falling back to plain text if the format doesn't parse
    (defensive against Gemini output drift).
  - Per-card "Summarize" button on each related-judgment card. State is
    tracked per-card via a Map<case_name, {loading, error, summary}> —
    clicking one card's button has zero effect on any other card.
  - case_name URL-encoded via encodeURIComponent() before the GET request.
  - 404s shown as an inline error on the specific card.
  - All summary state clears on new file selection/upload.

CONFIRMED WORKING end-to-end (manually tested, screenshots reviewed):
- Document summary: real 37,019-char PDF upload, truncation note appeared
  correctly, all four sections rendered as distinct visual blocks.
- Per-card judgment summary: tested on ILDC case 1974_115 (Bombay
  Municipal Corporation Act / Article 14 case) — accurate four-section
  summary, only that card updated, all other cards (1971_142, 1957_64,
  2002_580, 1964_288, 1955_0) remained independently clickable and
  unaffected.
- No auto-summarization observed anywhere; all summaries required explicit
  clicks.

KNOWN MINOR ISSUE (not yet fixed): Gemini sometimes prepends an
unrequested preamble sentence before the Facts section (e.g. "Here is a
concise, structured legal summary based *only* on the provided text:").
SummaryBody's fallback rendering handles this gracefully (shown as plain
text above the labeled sections), so it's cosmetic, not a functional bug.
Fix if revisited: tighten the prompt in summarize_legal_text() to
explicitly forbid preamble/introductory sentences.

## Dashboard restructure — complete
Superseded: DashboardPage.jsx was removed in Phase 1; its numbers live in frontend/src/evidence.js and the How it works page.
Context: Phase 1 academic review is complete; going forward the
Dashboard's primary audience is resume/portfolio viewers and future
conference reviewers, not an evaluator checking the live site against a
rubric. Goal: make the Dashboard read as a confident, usable product
first, with technical/evaluation depth repositioned as secondary
supporting evidence rather than primary content.

- frontend/src/DashboardPage.jsx restructured into two visually distinct
  zones on the same page (no route split — no router exists in this app,
  page state is a single useState in App.jsx):
  - Zone 1 (product, unchanged): hero + 4 feature cards, primary
    above-the-fold content.
  - Zone 2 (technical/evidence, demoted not deleted): How It Works
    pipeline, Evaluation Results stat grid, Tech Stack, Context
    paragraph — now wrapped in a distinct container with a lighter
    background shade shift and a "ARCHITECTURE & EVALUATION / Technical
    reference" section intro, marking a deliberate transition rather
    than a plain divider.
  - Not made collapsible/accordion — still visible on scroll, just
    repositioned as secondary.
  - Evaluation Results stat grid also rebalanced during this pass (was
    4-then-1-orphaned across rows; now displays as a clean 3+2 layout at
    all breakpoints).
  - All existing scroll-triggered reveal animations (useInView,
    dashboardCardReveal stagger, connector line animations) preserved
    exactly as they worked before.
- Confirmed working via screenshots: clean product-first landing, clear
  visual break before the technical section, stat grid no longer
  orphaned.

## Frontend polish pass — complete
Goal: fix large empty dead-zones below the input on every tool page
(Mapping, Search, Ask a Question), add scope calibration, and audit
button-label consistency.

- Suggested/example chips added below the input on:
  - frontend/src/components/SearchPage.jsx — 3 example queries (sudden
    provocation, private defence/reasonable force, common intention
    Section 34).
  - frontend/src/components/QuestionPage.jsx — 3 example questions,
    same topics.
  - frontend/src/components/MappingLookup.jsx — 3 example sections
    (302, 304, 96).
  - Clicking a chip auto-populates the input AND auto-submits (no
    second click needed) — confirmed working via screenshot (Section
    302 chip → correct Punishment for murder / IPC 302 → BNS 103(1)
    result returned automatically).
  - Chips only shown before a result exists.
- Corpus scope reminder added below the page description on all three
  tool pages above: "Corpus scope: Murder & Culpable Homicide (IPC
  299–304) · Private Defence (IPC 96–106)" — small, muted styling,
  doesn't compete with the heading.
- Button label casing audited across SearchPage.jsx, QuestionPage.jsx,
  MappingLookup.jsx, DocumentUploadPage.jsx, and Sidebar.jsx —
  standardized to sentence case throughout.
- Confirmed working via screenshots on all three tool pages plus one
  live chip-click test.

## Explainable Retrieval — complete
Goal (from original Phase 1 plan, item #8, "planned for Month 3"): make
retrieval results interpretable rather than a black-box ranking — show
why a result surfaced, not just that it did. Scoped as a three-layer
feature building directly on the project's own evaluation findings
(BM25 alone outperforming both dense and hybrid RRF — see
backend/eval/hybrid_search_findings.md) rather than inventing a new,
unrelated scoring heuristic.

- backend/explainability.py: new standalone module,
  compute_match_explanation(query, case_name, snippet, dense_case_names,
  bm25_case_names) -> dict. Does not call ChromaDB/BM25 itself — takes
  already-retrieved case-name lists as input. Returns:
  - matched_methods: ["dense"] and/or ["bm25"] depending on which
    retrieval method(s) surfaced this case.
  - matched_terms: non-stopword query terms (single characters skipped)
    found as whole words in the text passed in, order-preserved,
    deduplicated, capped at 8. Query and text are both tokenized with
    bm25_search._tokenize, so badge terms are the query terms BM25 could
    match in that text. Hardcoded stopword list, no new NLP dependency.
    UPDATED (fix/badge-matched-terms): /search passes each result's full
    chunk_text, not the 200-char snippet; previously strong BM25 matches
    often showed no terms (e.g. 1967_328 for "right of private defence
    exceeded"), and substring matching let "act" match inside "fact".
  - relevance_label (SUPERSEDED 2026-12-01: now from the BM25 score, see
    "UI fixes and relevance labels" below): "Strong match" if both dense and BM25 agree on this
    case (method-agreement-as-confidence is the project's own empirical
    finding, not an invented heuristic), "Moderate match" if only one
    method surfaced it, "Weak match" if neither (shouldn't occur in
    normal use, handled gracefully rather than erroring).
  Verified via a standalone test script (no server/API calls) across 4
  scenarios: both-methods-agree, dense-only, bm25-only, and a no-match
  edge case — all returned correct labels/methods with clean term
  extraction.
- backend/search.py: GET /search route handler (not search_judgments()
  itself, which is untouched) now additionally calls bm25_search()
  (n_results=15) per query, then compute_match_explanation() per result,
  merging matched_methods/matched_terms/relevance_label into each result
  object alongside the existing 5 fields. Backward-compatible additive
  change — existing consumers of the original 5-field shape are
  unaffected. Wrapped in try/except so that if BM25 or explanation
  computation fails, core search results still return with fallback
  values (matched_methods: ["dense"], matched_terms: [], relevance_label:
  "Moderate match") rather than the endpoint erroring out.
  UPDATED (step 2b): results now come from retrieve_cases(), and the
  fallback matched_methods names the active retriever (["bm25"], ["dense"]
  or ["dense", "bm25"] for hybrid).
  Verified via TestClient (all 8 keys present, correct types) AND a real
  running-server request (both agree) — top result on a well-tested
  private-defence query correctly returned "Strong match"/both methods.
- frontend/src/components/SearchPage.jsx: term highlighting
  (HighlightedSnippet — wraps matched_terms in a subtle, monochrome-
  consistent <mark>, not a jarring yellow), method-attribution badge
  (methodLabel — "Matched by keyword + semantic search" / "...semantic
  search" / "...keyword search", omitted if empty), relevance badge
  (Strong match visually more prominent via accent-bordered style,
  Moderate more muted, both distinct from the existing IPC-section tags).
  deduplicateByCaseName updated to reconcile duplicate case_name entries
  (same case can appear once per matching chunk) by keeping whichever
  duplicate has the stronger relevance_label, rather than silently
  dropping the new explainability fields during dedup.
  NOTE: relevance_label reflects cross-method retrieval agreement, not
  literal term overlap — a result can correctly show "Strong match" with
  no highlighted terms if the specific chunk shown doesn't happen to
  repeat the query's exact wording. This is intentional, not a bug (see
  QuestionPage.jsx/SearchPage.jsx design: matched_terms and
  relevance_label are computed independently).
  UPDATED (fix/badge-matched-terms): matched_terms now comes from the full
  chunk_text, so it is rarely empty; the on-screen highlight can still be
  empty because HighlightedSnippet only covers the 200-char snippet.

CONFIRMED WORKING end-to-end (manually tested, screenshots reviewed; pre-2b, dense retrieval):
- "Sudden provocation reducing murder to culpable homicide": top result
  Strong match/both methods with correctly highlighted terms; two
  Moderate match/dense-only results below, giving a real, visible
  illustration of the project's own BM25-vs-dense findings.
- "Common intention under Section 34": mostly Strong match/both methods
  results, one Moderate match/semantic-only result at the tail —
  confirms method-attribution varies correctly across different result
  positions, not hardcoded.
- No duplicate case_name cards observed across either test.
- Gibberish/off-topic query: existing empty-results message still
  displays correctly, no crash from the new explainability code path.
- No backend calls beyond the existing free /search endpoint were needed
  for any of this testing — no Gemini quota impact anywhere in this
  feature.

Scoped to SearchPage.jsx only, per design — QuestionPage.jsx uses a
different data shape (QA answer + sources, not a ranked result list) and
was intentionally left out of this feature's scope.

## Authentication & Role-Based Access — Stage 2 complete
Context: see "Future work" section below for the full staged plan. Stage 1
(frontend-only persona toggle) was skipped; went straight to Stage 2 based
on a clearer articulation of the actual goal — role-gated features per
persona, not just prompt/UI framing. Role is self-declared at signup, NOT
identity-verified — this is role-based PERSONALIZATION enforced at the API
layer, not a security boundary against someone falsely claiming a
professional identity. State this explicitly in the paper if this feature
is described there. All items below are built and verified.

- backend/auth.py: users table (id, username, password_hash, role,
  created_at) in a dedicated SQLite file (backend/data/users.db), kept
  fully separate from mapping.db. Only CREATE TABLE IF NOT EXISTS is used
  - users.db must never be regenerated/dropped.
  - Password hashing: bcrypt directly (NOT passlib - passlib's bcrypt
    backend-detection is broken on newer bcrypt/Python versions).
  - JWT via python-jose, HS256, 24h expiry, secret from JWT_SECRET_KEY in
    .env. No refresh-token flow, no email verification, no password reset.
  - POST /auth/signup and POST /auth/login, both return
    {access_token, token_type, username, role}.
  - require_role(*roles) dependency factory for gating other routers.
  - Roles: lawyer, judge, student, public.
- Role-gated backend routes (require_role("lawyer", "judge")): GET /search,
  POST /documents/upload, POST /documents/summarize-uploaded,
  GET /judgments/{case_name}/summary. POST /ask and all /mapping/* routes
  remain open to all roles.
- Frontend: frontend/src/api.js exports authFetch(). Sign in / sign up:
  pages/AuthPage.jsx with role cards (Phase 2; formerly LoginPage.jsx and
  SignupPage.jsx). App.jsx blocks all tool pages until auth
  exists in localStorage. Sidebar.jsx hides Search/Document Upload nav
  links for student/public and shows username/role/logout in a footer.
  Route-level enforcement (not just nav-link hiding) - App.jsx blocks
  direct navigation and Dashboard's feature cards are hidden/disabled for
  student/public on those two tools. Collapsed sidebar shows icon-only
  avatar/logout.

### Judge features (all complete)
- Comparison view: POST /judgments/compare (judge-only, 2-3 case_names),
  reuses summarize_legal_text() per case. Frontend: ComparisonPage.jsx,
  judge-only "Compare" toggle on SearchPage.jsx (capped at 3).
- Sentencing pattern insight: POST /judgments/theme-stats (judge-only),
  pure aggregation over backend/eval/ipc302_themes.json - zero Gemini
  calls. Returns is_relevant flag (true only if at least one selected
  case is in the labeled IPC 302 theme set), aggregate theme counts across
  the labeled corpus, and per-selected-case theme membership. Frontend
  panel on ComparisonPage.jsx highlights themes shared by 2+ selected
  cases; hidden entirely when is_relevant is false. Presented as
  descriptive counts only (no "prediction"/"statistics" language) given
  the current 48-judgment corpus size - see corpus expansion note below.
- Citation-ready order excerpt: POST /judgments/citation-excerpt
  (judge-only), one additional Gemini call synthesizes already-summarized
  compared cases into a single citable paragraph in Indian judicial-order
  style. Explicitly instructed (and verified) to only cite/summarize what
  the cases held - never drafts a finding, reasoning, or outcome for a new
  matter; the judge remains the decision-maker. Frontend: button on
  ComparisonPage.jsx, copy-to-clipboard.

### Lawyer features (all complete)
- Case-file export: POST /documents/export-case-file (lawyer+judge,
  1+ case_names), generates a .docx via python-docx (case headings,
  metadata, four-section AI summary per case, page breaks between cases),
  returned as a StreamingResponse download. Frontend: separate "Add to
  case file" toggle (independent selection state from judge's Compare
  toggle, no cap), sticky export bar, blob-based file download.
- Counter-argument finder: POST /documents/counter-arguments
  (lawyer+judge). For each selected case, one Gemini call generates a
  short adversarial search query (framed to find precedent that argues
  against/distinguishes that case's holding), then that query runs
  through the existing search_judgments() unchanged - no new retrieval
  infrastructure. Dedupes candidate results to unique case names
  (first-occurrence order) and excludes the originally-selected cases.
  Frontend: "Find counter-arguments" button in the case-file sticky bar,
  new CounterArgumentsPage.jsx shows each case's counter_query (shown to
  the user for transparency) plus up to 5 counter-case results.
- Client-ready plain-language summary: POST /documents/client-summary
  (lawyer+judge, ONE case_name at a time - not a batch operation, since
  explaining a case to a client is naturally one-case-at-a-time). Prompt
  forbids legal jargon, case names, and section numbers in the output.
  Frontend: inline accordion-style "Client summary" button on each
  SearchPage.jsx result card, cached per-card after first load.

### Student feature (complete)
- Tutor mode: /ask gains optional persona and conversation_history fields
  (see qa.py changes below). True multi-turn conversation, but history is
  held in frontend state only (not persisted to any DB - clears on
  refresh/logout). Capped to the last 5 exchanges actually forwarded to
  Gemini (older turns stay visible in the UI thread but aren't resent) to
  bound prompt size/cost on long study sessions. Frontend: QuestionPage.jsx
  renders a chat-bubble thread for student role only; citations and the
  verified/unverified badge stay visible (student persona does NOT hide
  citations, unlike public); each answer gets a "Why this matters:"
  section appended by the backend prompt; static/hardcoded follow-up
  question chips (no extra Gemini cost); "Clear conversation" button
  resets thread + history state.
  FIX: retrieval (search_judgments()) originally only ever searched the
  raw current question text, with no awareness of conversation history -
  vague follow-ups like "can you give an example?" had no matchable legal
  vocabulary and correctly-but-unhelpfully returned "no relevant judgments
  found". Fixed via _build_retrieval_query() in qa.py, which anchors
  retrieval to the previous turn's question text concatenated with the
  new question - this only changes what's searched, not what's shown to
  the user or sent to Gemini as "the question".

### Public feature (complete)
- Simplified QA: same /ask endpoint with persona="public". Prompt
  instructs plain English, no jargon, no case names/section numbers in
  the answer text. Backend still computes sources_used/verified/
  unverified_citations as normal (citation verifier is completely
  unaffected by persona) - only the frontend suppresses rendering these
  fields for this role. Frontend: persistent, non-dismissible disclaimer
  banner ("not legal advice, consult a lawyer") always visible at the top
  of QuestionPage.jsx for this role; one-shot layout (no chat thread -
  that's student-only).

### qa.py changes (supporting student + public personas)
- AskRequest gained persona: str | None and
  conversation_history: list[ConversationTurn] (each turn:
  {question, answer}).
- PERSONA_INSTRUCTIONS dict holds the two prompt-injection blocks
  (student's "why this matters" instruction, public's plain-language
  instruction) - lawyer/judge/None get no injection, unchanged behavior.
- build_prompt() now also accepts persona and conversation_history,
  appending a capped (MAX_HISTORY_TURNS = 5) history block to the prompt
  when present.
- _call_gemini_with_retry() added: retries once on any exception (2s
  delay) before raising a clean HTTPException(503, ...) instead of
  propagating a raw error - qa.py previously had NO error handling around
  its Gemini call at all; documents.py's summarize_legal_text() already
  had this pattern, qa.py now matches it.

### Cross-cutting fixes made during this work
- FIX: Compare/Export toggle button alignment on SearchPage.jsx result
  cards was inconsistent across differing case-name lengths (wrapped
  inline with the title in some cases) - fixed to a consistent flex row
  layout, separate from the case title.
- FIX: Compare bar and case-file Export bar could stack in normal
  document flow when a judge had both active simultaneously, forcing a
  scroll to see the second bar - fixed to both render as position: fixed,
  stacked directly above one another, always simultaneously visible.
- FIX: SearchPage's query text and results array were owned by local
  component state, so navigating away (Compare/Export/Counter-arguments
  pages) and back lost the previous search entirely - lifted this state
  up to App.jsx, passed down as props, so it now persists across
  navigation.
- FIX (documents.py): summarize_legal_text()'s Gemini call previously had
  no error handling at all - now retries once (2s delay) before raising a
  clean HTTPException(503, ...) instead of an unhandled 500. The same
  retry pattern was then also added fresh to qa.py's Gemini call (see
  above), which had never had any error handling.
- DESIGN NOTE (now resolved): Compare and Export originally surfaced
  near-identical content (the same per-case AI summary, just reshaped) -
  flagged as insufficiently differentiated for judges' and lawyers'
  actual real-world needs. The four features above (sentencing insight +
  citation excerpt for judges; counter-argument finder + client summary
  for lawyers) were built specifically to resolve this and give each role
  genuinely distinct capabilities, not just a different display of the
  same output.

## Future work (not yet built, documented for later)
Persona-aware legal research platform, staged plan (see "Authentication &
Role-Based Access" section above for everything actually built - Stage 2
is now complete in full, including all four judge/lawyer differentiation
features and both student/public personas). Stage 3 (true
identity-verified RBAC) remains deliberately out of scope — no credential
verification pipeline (e.g. against Bar Council enrollment or judicial ID
systems) is planned; role stays self-declared/personalization-only
forever. Document Stage 3's absence explicitly as a scoping decision in
the paper, not an oversight.

Built since this section was first written: voice assistant (browser Web Speech API, no Gemini cost) and image upload with Tesseract OCR for all four personas. Still deferred: regional-language TTS. Out of scope: handwriting recognition, visual evidence recognition, identity-verified RBAC.

Corpus expansion: currently 48 judgments. We build it ourselves from IL-TUR/ILDC (access already held); there is no dependency on the law-student contact. See ROADMAP.md step 3.

## Repo hygiene — resolved
backend/.gitignore previously listed the wrong path (chroma_store/, an
unrelated leftover folder from early testing) instead of the real active
paths. Fixed: chroma_db/, chroma_db_bge/, and data/judgments.jsonl are now
correctly gitignored and untracked. git status confirmed clean working
tree after the fix. judgments.jsonl was already untracked prior to this
fix (git rm --cached had been run earlier) — the gitignore update just
prevents it from being accidentally re-added.

## Conventions
- Backend lives in /backend, frontend in /frontend
- API routes have NO prefix — e.g. /mapping/ipc/{section}, not
  /api/mapping/ipc/{section}. Keep all future routes consistent with this,
  no /api prefix.
- Mapping data source of truth is backend/data/ipc_bns_mapping.csv —
  backend/data/mapping.db is a generated SQLite file built from it on
  server startup (auto-rebuilds if the CSV is newer than the DB), and
  is gitignored, not committed
- Mapper response shape: {ipc_section, bns_section, title, notes}
- Search response shape: list of {case_name, court, year, ipc_sections, snippet,
  matched_methods, matched_terms, relevance_label, bns_equivalents}, one entry per case, no
  chunk_text. May be shorter than requested n_results, including empty, when
  fewer cases match (dense: 0.65 threshold; bm25: no query word in the corpus)
- QA endpoint is POST /ask (not GET — question text as a JSON body, not a
  URL query param), request body: {question: string, n_results?: number}
- QA response shape: {answer, verified, sources_used, unverified_citations,
  cited_via_sources, echoed_from_question, retrieved_sources, translations, source_details,
  answer_kind, citation_mentions}
  (source_details: [{case_name, ipc_sections, bns_equivalents, court, year, passage}] per retrieved
  case, passage = the chunk's Search snippet; [] and no retrieved_sources when nothing is retrieved)
  answer_kind: "declined" when `eval.refusal_patterns.is_insufficient_context(answer)` or nothing was
  retrieved, else "answer" (D1). citation_mentions: [{text, status: source|via_sources|echoed|unverified,
  case_name, mark}] per citation in text order (`qa.citation_mentions`, the checker's own outcome;
  `mark` is the span to underline: no leading "In"/"See", cut to the matched source's respondent).
  echoed_from_question: citations matching no retrieved source and not in the retrieved text, but present in the
  current question (`qa.is_echoed`, not history); they keep `verified` true. QuestionPage shows them as a neutral line.
- `GET /evidence/qa-check` (backend/evidence.py, D7): backend/eval/results/qa_check_v2_summary.json as is;
  public, read-only, no Gemini (the Ask "Citations checked" popover). Tests: test_evidence_qa_check.py.
- bns_equivalents (mapping.bns_equivalents(), CSV + confirmed extras, read-only): per IPC
  section {ipc, bns, title, changed, note}. changed is true only for a real change (currently
  IPC 103, 105, 303, 304, 304A); "Wording retained" and "substance unchanged" (300) are
  false; 302 is false by an explicit override in mapping.py (103(1) keeps 302's punishment;
  the note is about the new 103(2)); 300 and 302 keep their notes as info; extras 34/149 have changed false, note null; unmapped sections get
  bns null. Accepts "IPC 302", "s. 302", "304 Part II" and ranges ("96-106"). Shown by
  frontend BnsBadges.jsx on search cards and Q&A sources.
- GET /translate?q= (lawyer/judge, like /search): {retrieval_query, translations}
- Citation verifier must check every LLM-cited case name against
  retrieved chunk metadata before returning a response as verified
- Evaluation scripts (backend/eval/) are read-only against search.py/qa.py
  by convention — they measure behavior, they don't modify it. Any future
  eval script should follow this pattern.
- When writing eval-script text-matching logic (e.g. detecting a decline/
  insufficient-context response via regex), test against multiple real
  phrasing variants before trusting the aggregate metric — a narrow regex
  can silently misclassify correct behavior as a failure (happened once
  already with the "enough information" pattern).
- When combining or ranking results from multiple retrieval sources (or
  reporting precision/recall over a result list), always deduplicate to
  unique case names in first-occurrence order BEFORE computing rank
  positions or applying any rank-based scoring (e.g. RRF). Computing ranks
  on a raw, duplicate-containing list can silently inflate or deflate a
  case's effective rank — this caused a real bug in hybrid_search() once
  already.
- Auth: role is self-declared at signup, never treated as identity-verified
  anywhere in the codebase or docs. Any new route that should be
  restricted uses require_role(*roles) from auth.py as a Depends() — don't
  invent a second gating pattern.
- users.db (backend/data/users.db) follows the same rule as chroma_db/ and
  judgments.jsonl: gitignored, never committed, never assumed to exist on
  a fresh clone.
- Every model call goes through `backend/llm.py` (`llm.generate`, or `gemini.generate_text` /
  `gemini.cached_generate` for the answer cache). No feature imports `google.genai` or `openai`
  (`test_llm.py` checks). The pinned Gemini model is `llm.GEMINI_MODEL` (= `gemini.MODEL_NAME` =
  `qa.MODEL_NAME`); change it in one place.

## Audit findings (verified 2026-11-25) — fixes tracked in ROADMAP.md
- QA context is truncated: search_judgments() returns snippet = first 200 chars of a ~2,800-char chunk (~7%), and qa.py build_prompt feeds that snippet to Gemini. The 13-question QA eval ran on truncated context and must be re-run after the fix. RESOLVED in step 2: `context_mode="full"` (default) sends full `chunk_text` to Gemini; the QA v2 re-run is quota_exhausted with 6 calls remaining.
- Retrieval comparison is not like for like: the dense eval takes 10 chunks, which collapse to fewer unique cases after dedup and the 0.65 threshold, while bm25_search returns 10 unique cases. BM25 numbers reproduce offline (P@5 0.413, R@5 0.548, MRR 0.733). Re-run all methods at case level with equal candidate depth. RESOLVED in step 2: `evaluate_retrieval_fair.py` compares all methods at 100 chunks with case-level collapse.
- /ask and /search still use dense MiniLM as primary retriever; BM25 only feeds the explainability badge. RESOLVED in step 2b: both now follow `RETRIEVER` (default bm25).
- The IPC-BNS mapper (18 rows) is a standalone lookup, not used in retrieval or QA.
- Corpus: 48 judgments, all Supreme Court, 1949-2002. IPC 302 x41, 304 x9, 300 x4, 299 x2, 301 x1; IPC 96-105 appear in one judgment total; 106 has none. UI "Corpus scope" text overstates private-defence coverage.
- Case names are anonymized ILDC ids; no real case names or SCC/AIR citations exist in the data.
- Citation verifier only regex-checks "ILDC case \d{4}_\d+" against the retrieved set; it does not check that claims are supported.
- Eval sets: 4 of 15 retrieval queries have one relevant case; mean max achievable P@5 is 0.68; label provenance unverified (believed AI-assisted); single annotator; no confidence intervals; QA answerability detected by regex.
- Security: /ask and /mapping/* need no login; roles are self-declared; CORS allows *; JWT in localStorage; no rate limiting or upload size limit; /documents/summarize-uploaded accepts arbitrary text; prompt injection from uploads is unhandled.
- MODEL_NAME and the Gemini client are duplicated in qa.py and documents.py. RESOLVED in feat/openrouter (`backend/llm.py`).

## Decisions and constraints
- Priority is the IEEE paper; do not finalize the paper's evaluation numbers before ROADMAP.md step 2 is done.
- Done (feat/openrouter): a thin LLM provider layer (`backend/llm.py`). The app defaults to OpenRouter free models; evals stay pinned to Gemini with cached responses so the paper's numbers stay reproducible.
- Dense models (MiniLM, BGE-M3, rerankers) cannot run in Claude's cloud environment (Hugging Face is blocked there). Run them on Colab (free T4) or locally; keep scripts notebook-friendly.
- Team: Venkatesh on Windows, Naman on macOS. Code must be cross-platform: no hardcoded Windows paths, LF line endings.

## Working rules for agents
- Read this file and ROADMAP.md; do only the assigned roadmap step; no refactors outside its scope.
- One branch per task, never commit to main, do not push unless told.
- Verify with real command output, not syntax checks.
- Never commit .env, data files, indexes, or users.db.
- Update the relevant section of this file in the same commit as the change, in small edits.
- Gemini free tier is about 20 requests/day and 5/minute; OpenRouter free models are 50 requests/day per account (`GET /health/llm` shows `free_model_daily_requests`): no live-LLM tests; use cached responses.
- project_status_checklist.md is the historical Phase 1 tracker; ROADMAP.md is current.

## Fair evaluation (ROADMAP step 2)
- `search_judgments()` and `search_judgments_bge()` return both the unchanged 200-character `snippet` and full `chunk_text`. Their optional `distance_threshold` defaults to `SEARCH_DISTANCE_THRESHOLD` (0.65); pass `None` to disable filtering. The `/search` route strips `chunk_text` before returning its UI response.
- `bm25_search()` also returns `chunk_text`; `bm25_search_chunks(query, n_chunks, min_score=0.0, stopwords=None)` ranks chunks scoring above `min_score` without case deduplication; `stopwords` filters query tokens only. The project owner switched `/ask` and `/search` to `RETRIEVER` (default bm25) in step 2b; see Production retriever below.
- `qa.build_prompt()` and `qa.ask_question()` accept `context_mode="full"` by default. `full` passes complete chunk text to Gemini; `snippet` reproduces the former truncated prompt. The Gemini generation call uses temperature 0.
- `backend/eval/metrics.py` owns case-level collapse, P@5, R@5, MRR, nDCG@5, Hit@5, weighted RRF (k=60), and paired bootstrap CIs. Its hand-computed tests live in `backend/tests/test_eval_metrics.py`; pytest is pinned in `backend/requirements-dev.txt`.
- `backend/eval/evaluate_retrieval_fair.py` compares up to 100 chunks per method before case-level collapse, reports 95% bootstrap CIs and paired differences, and writes `fair_retrieval_findings.md` plus `results/fair_retrieval.json`. RRF weights are exploratory when measured on the same 15-query set. If `backend/data/chroma_db_bge` is missing, BGE-M3 is skipped with a warning. The `BM25 + stopwords` row (production BM25) sits beside the unchanged no-filter `BM25` row: 0.440/0.563/0.756 vs 0.413/0.548/0.733 (P@5/R@5/MRR). Every paired 95% CI includes zero, so the gain is small and not significant, and the filter was chosen after seeing these 15 queries. Hybrid rows use plain BM25.
- `backend/eval/evaluate_qa_v2.py` compares snippet/full context using disk cache entries in `backend/eval/cache/`, keyed by SHA-256 of model name concatenated with prompt. The cache is gitignored, survives quota stops, and lets later runs resume. It paces uncached generations by 15 seconds by default and records results in `qa_v2_findings.md`. It is pinned to its original dense 5-chunk retrieval (it patches `qa.retrieve_cases`), so it stays resumable and comparable after the BM25 switch; last run was quota_exhausted with 6 of 26 calls uncached.
- Refusal patterns were widened after seeing Q10 (GST): Gemini declined correctly with "there is no information about ...", which no pattern matched. Both QA eval scripts now import `INSUFFICIENT_CONTEXT_PATTERNS` / `is_insufficient_context()` from `backend/eval/refusal_patterns.py`, which adds `\bno information (?:about|on|regarding)\b` and, after the QA check v2 GST answer, `\bno information explaining\b` (tests: `backend/tests/test_refusal_patterns.py`). Offline re-score of the cache: Q10 now passes in both modes, Q8 full now fails (a missed decline on an answerable question); snippet 3/10 -> 4/10, full 8/10 -> 8/10, on the old dense 5-chunk retrieval. QA must be re-run on the production BM25 retriever (full-context mode, 13 questions) once Gemini quota allows; the paper's QA numbers must come from that run.

## Production retriever (ROADMAP step 2b)
- `backend/config.py` is the only place that reads `RETRIEVER` (`bm25` | `dense` | `hybrid`, default `bm25`) and `BM25_MIN_SCORE` (default 0). It exposes `config.SETTINGS`; invalid values raise at import. Both are in `.env.example`.
- `search.retrieve_chunks(query, n_chunks, retriever=None, distance_threshold=0.65)` dispatches on the setting. bm25: `bm25_search_chunks` with `explainability.STOPWORDS` removed from the query, chunks scoring above `BM25_MIN_SCORE`, no distance threshold. dense: `search_judgments` with the 0.65 threshold. hybrid: 1:1 weighted RRF (k=60) of both, one record per case.
- `search.retrieve_cases(query, n_cases)` over-fetches `CASE_OVERFETCH_CHUNKS` (50) chunks, collapses to unique cases and keeps the best chunk of each top case.
- GET /search returns the top `n_results` cases. It still strips `chunk_text` (and the internal `score`/`rrf_score`). The badge methods are computed as before (`bm25_search(q, 15)` vs `search_judgments(q, n_results)`, independent of `RETRIEVER`); the exception fallback names the active retriever. `relevance_label` comes from the BM25 score (see "UI fixes and relevance labels"). `matched_terms` is computed from the full `chunk_text` before it is stripped (see the explainability section).
- POST /ask: `ask_question()` sends the best chunk of each of the top `n_results` cases (`AskRequest.n_results` default 5) to Gemini with full `chunk_text`. Prompt and citation verifier are unchanged. The frontend sends `n_results: 5` (QA_RESULT_LIMIT in frontend/src/components/QuestionPage.jsx, changed from 10 in b757ef6), so the live app uses 5 cases.
- RETRIEVER covers /search, /ask and (since fix/gemini-features) documents.py's similar-document search and counter-argument finder, which call `search.retrieve_cases` (see "Gemini document features").
- `backend/eval/check_production_retriever.py` (run with `RETRIEVER=bm25` and `RETRIEVER=dense`) checks the production path at the fair-eval setup (100 chunks, dense threshold off) against `results/fair_retrieval.json` and exits 1 on mismatch. Verified: bm25 0.440/0.563/0.756 (matches `BM25 + stopwords`), dense 0.307/0.494/0.595 (matches MiniLM). Production defaults (50-chunk over-fetch, top 5 cases): bm25 0.440/0.563/0.756, dense 0.307/0.494/0.577. The former 5-chunk default gave bm25 0.293/0.438/0.733 and dense 0.293/0.460/0.563.
- BM25 has no relevance cutoff at the default `BM25_MIN_SCORE=0`. Gibberish returns nothing (no token in the vocabulary), but every out-of-corpus QA question still returns 5 cases with top-1 scores of 8.3-15.3, against 14.1-29.7 for labeled queries. The ranges overlap (the GST question scores 15.3), so no single threshold separates them; /ask relies on Gemini declining. The old dense "no relevant judgments" empty path now triggers only for queries with no vocabulary match.
- Tests: `backend/tests/test_retriever.py` (monkeypatched; no Gemini, ChromaDB or model downloads).
- Open issue: BM25 has no out-of-corpus cutoff; /ask relies on Gemini declining. To test after quota reset.
- Open item: SearchPage.jsx could show a 'Matched terms' line; the highlight only covers the 200-char snippet.
- Open item: Decide whether documents.py features should follow RETRIEVER.

## Corpus v2 in the app
- The app runs on corpus v2 by default: `DEFAULT_CORPUS_VERSION = "v2"`, `CORPUS_HEADNOTE=exclude`, `RETRIEVER=bm25` (BM25 + stopwords, judgment body only), as chosen by the gold v2 evaluation (PR #21, `backend/eval/gold_v2/`). v1 (48 ILDC judgments) stays selectable with `CORPUS_VERSION=v1`.
- v2 lives under `backend/data/corpora/v2/` (gitignored, built locally by `backend/corpus/build_v2.py`). `main.py` calls `config.check_corpus_built()` at import: for v2 it requires the chunk file of the chosen variant (BM25), `judgments.jsonl` (documents.py) and the MiniLM index (the /search badge, documents.py, dense/hybrid), and raises `CorpusNotBuiltError` naming the missing paths and the build commands. BGE-M3 is not needed by the app. v1 is not checked. Tests use tmp_path fixtures; CI has no v2 index.
- v1 is protected by a content fingerprint, not a raw hash: `build_v2.py` checks `judgments.jsonl` by raw SHA-256 and each v1 Chroma index by a content fingerprint read with sqlite `mode=ro` (`python backend/corpus/build_v2.py v1-fingerprint`); Chroma rewrites its files on a query-only open, so raw hashes of `chroma_db/` and `chroma_db_bge/` are informational only.
- v1 scripts after the default switch: `scripts/build_embeddings.py` / `build_embeddings_bge.py` need `--corpus v1` (without it they refuse, as they do for v2). The v1 eval scripts (`eval/evaluate_retrieval*.py`, `evaluate_qa_production.py`) read the active corpus, so run them with `CORPUS_VERSION=v1`; they were not changed.
- v2 case names are `"<TITLE> <SCR citation>"`, e.g. `"ABID versus STATE OF U. P. [1990] 1 S.C.R. 12"` (title `X versus Y`).
- Citation checker (`backend/qa.py`): `build_prompt` tells Gemini to cite cases exactly by the case name in their [Source N] line and never from memory. `classify_citations()` finds every citation-like string in the answer: `ILDC case NNNN_N`, SCR citations (`[1990] 1 S.C.R. 12`, `(2002) Supp 1 SCR 718`), AIR (`AIR 1962 SC 605`), SCC (`(1983) 2 SCC 690`) and `X v./vs/versus Y` party names. A mention is verified when it matches a retrieved source: ILDC by exact name; SCR by `normalise_citation()` (case, spacing, brackets, dots, `S.C.R.`->`SCR`, `SUPPL.`->`SUPP`); party names when both sides match the source title as whole-word prefixes (lower-case alphanumerics; the petitioner may also match after `@ / , : &` or without `M/S.`; leading sentence words such as "In"/"See" and "THE" are dropped). AIR/SCC never match a source. A non-matching mention whose normalised form appears in the retrieved chunk text (a precedent the retrieved judgment quotes) goes to `cited_via_sources` and keeps `verified` true; one found in neither goes to `unverified_citations` and sets `verified` false. These checks also run in v1 mode. Known trade-off: a party name abbreviated differently from the title (e.g. "State of Uttar Pradesh" for "STATE OF U. P.") is flagged. Markdown labels are not party names: a party match is skipped when it sits in a colon-terminated bold/underscore label or `#` heading (`**Normal Sentence vs. Exceptional Sentence:**`) and neither side has a party word (State, Union, Ors., Anr., Ltd., Bank, ...); bold case names and SCR/AIR/SCC/ILDC detection are unaffected. Trade-off: a person-v-person name with no citation, written as such a label, is not checked (10 of 481 v2 titles).
- `extract_cited_cases()` (sources_used) matches a source by exact name, normalised SCR citation or party names, deduplicated in first-occurrence order.
- Checked read-only on the 481 v2 case names (counts only): every citation and title parses; each case name verifies against itself and is flagged against a different source. Tests: `backend/tests/test_qa_citations.py` (no Gemini).
- Frontend: the corpus scope note says 481 Supreme Court judgments (pre-BNS); the dashboard's main stats are the corpus v2 evaluation (December 2026: gold v2 retrieval, kappa, BNS<->IPC consistency, QA check v2), with the v1 numbers in a smaller "v1 baseline (48 ILDC cases)" block; the ComparisonPage IPC 302 themes are labelled v1 (48 ILDC cases); QuestionPage lists `cited_via_sources` as "Mentioned in the retrieved judgments".

## BNS -> IPC query translation
- Corpus v2 predates BNS, so judgments cite IPC numbers only, and BNS numbers collide with unrelated IPC sections (BNS 100-106 homicide vs IPC 100-106 private defence; BNS 34-44 private defence vs IPC 34-44). `backend/query_translation.py` `translate_query(text)` -> `(retrieval_query, translations)` REPLACES each explicit BNS reference with its IPC form (never appends), so the colliding number leaves the query. `translations` is a list of `{bns, ipc, title, note}`.
- Detected: a section list followed by the code (`Section 103 BNS`, `103(1) BNS`, `Sections 100 and 101 BNS`, `Sections 34 to 40 BNS`, `s. 101 of the Bharatiya Nyaya Sanhita[, 2023]`, `Section 103(1) read with Section 3(5) BNS`) or the code followed by a list (`BNS 103(1)`, `BNS section 41`, `B.N.S. s. 104`). Left unchanged: bare numbers (`Section 103`), IPC and BSA references, 4-digit years; `Exception 2 to Section 101 BNS` -> `Exception 2 to Section 300 IPC` (a bare number before "to Section" is never read as a range).
- Lookup: `mapping.load_mapping_rows()` (the CSV read-only, plus `CONFIRMED_EXTRA_ROWS`): exact BNS key, else plain N via N(1) (103 -> 302, 106 -> 304A). Anything else (103(2), 106(2)) is unmapped: it stays in the query labelled BNS and is reported with `ipc: null` and the note "no IPC mapping in this tool". A fully mapped match is swapped in place (numbers, and the code -> `IPC`); a range stays a range only if its IPC numbers are consecutive.
- The CSV is unchanged (SHA-256 frozen in gold_spec_v2.md section 3). The confirmed extras IPC 34 -> BNS 3(5) and IPC 149 -> BNS 190 live in `mapping.CONFIRMED_EXTRA_IPC_BNS` / `CONFIRMED_EXTRA_ROWS`; `eval/gold_v2_questions.EXTRA_IPC_BNS` imports them (same values), so the app does not depend on eval code. The /mapping endpoints still serve the CSV's 18 rows.
- `QUERY_TRANSLATION` (on/off, default on) is read in config.py (`Settings.query_translation`).
- /search translates the query for retrieval and the explainability badge; the response stays a plain list, and the frontend calls GET /translate alongside it for the note (`TranslationNote.jsx`). /ask translates the `_build_retrieval_query()` output (so follow-ups anchored on a BNS question are translated), sends Gemini the user's own question plus one prompt line ("Note: the judgments use IPC numbering; BNS 103(1) corresponds to IPC 302."), and returns `translations`. Without translations the prompt is byte-identical to before (QA cache keys unchanged).
- All 30 gold v2 BNS phrasings translate with no BNS reference left and nothing unmapped (BSA references remain). Tests: `backend/tests/test_query_translation.py`.
- Evaluation (additional, not pre-registered; spec Deviations 2026-11-30): `backend/eval/evaluate_translation_v2.py --adjudication CSV` reproduces the stored untranslated runs (240/240 identical), runs the translated BNS phrasing (4 systems, headnote exclude), scores nDCG@5 on the 9 judged needs (unjudged = 0, judged@5 reported) and measures IPC<->BNS top-5 overlap on all 30 needs. Result: overlap with the IPC top 5 rises from 2.2-3.6 to 4.5-4.8 of 5 across systems; nDCG@5 on the 9 judged needs moves to about the IPC level (BNS untranslated scored slightly above IPC on that subset). Output in `~/.cache/legal-research/gold_v2/results/translation_eval.{json,md}` (not committed). Tests: `backend/tests/test_evaluate_translation_v2.py`.

## /ask answer cache (demo safety)
- `backend/answer_cache.py` holds the Gemini answer cache: key = SHA-256 of `MODEL_NAME + prompt` (formula unchanged from the eval cache), entries `{model, prompt_sha256, answer, cached_at}` written atomically. `backend/eval/qa_cache.py` is a thin shim over it that keeps `backend/eval/cache/`, so the eval scripts and their entries are unchanged; old entries without `cached_at` fall back to the file time.
- `ANSWER_CACHE` (config.py, `Settings.answer_cache`): `read_write` (default; hit = saved answer, no Gemini call; miss = Gemini, then save a non-empty answer), `read_only` (hits served, never writes), `off` (old behaviour). App entries live in `backend/cache/answers/` (gitignored; never commit them). `ask_question(..., answer_cache=...)` overrides it per call.
- The cache sits inside `qa._call_gemini_with_retry` (which delegates to `gemini.cached_generate`, shared with the document features); the Gemini request itself is `qa._gemini_generate`. The eval scripts replace `_call_gemini_with_retry`, so they never read or write the app cache; `eval/evaluate_qa.py` passes `answer_cache="off"` to measure live answers.
- The prompt contains the question, history, persona instructions, BNS note and full retrieved context, so any change there (or in the corpus or retriever) is a miss. Everything after the call (citation checks, translations, source_details) runs on cached answers too. Responses add `answer_source` (`gemini`/`cache`) and, for cache, `cached_at`; QuestionPage shows "Answer from cache (generated 30 Nov 2026)".
- Gemini failure with no cached answer: 503 "The answer service is busy or out of quota; try again later." (`qa.AnswerServiceUnavailable`, marked `is_wrapper` so `answer_cache.is_quota_error()` judges the underlying error).
- `backend/scripts/warm_demo_cache.py questions.txt [--persona lawyer|judge|public|student] [--delay 15] [--dry-run | --from-eval-cache]` asks each question as the website does for that role (default lawyer: `n_results=5`, `persona="lawyer"`, no history; `test_warm_demo_cache.py` checks QuestionPage still sends that), paces Gemini calls, stops cleanly on quota, and reports which questions will hit the cache on the website. `--from-eval-cache` copies exact-key matches from `backend/eval/cache` and never calls Gemini. Follow-ups with history are not covered. Tests: `backend/tests/test_answer_cache.py`, `backend/tests/test_warm_demo_cache.py` (no Gemini).
- `warm_demo_cache.py --showcase` (no questions file) copies the two answers the landing page shows (QA check v2 T1 and B1, keys from `landing.cache_key_for`) from `backend/eval/cache` into `backend/cache/answers/` when missing; never calls Gemini, exits 1 naming any still missing. Tests in `test_warm_demo_cache.py`.

## UI fixes and relevance labels (2026-12-01)
- Relevance label (`explainability.label_by_score`, called in `search.search` before the badge searches): Strong if a result's BM25 `score` >= 0.85 x the query's top score (`STRONG_MATCH_MIN_RATIO`), Moderate if >= 0.60 x (`MODERATE_MATCH_MIN_RATIO`), else Weak; the #1 result is always Strong. A UI cue, not an evaluated metric: hand-picked, not fitted on the gold v2 grades (test data); no absolute floor, so an out-of-corpus query's top result is still Strong. `RETRIEVER=dense/hybrid` (no BM25 score) gives Moderate for all. Dense + BM25 agreement (`compute_match_explanation`) now drives only `matched_methods` (the method badge). SearchPage has a "Show strong matches only (n)" filter; order stays BM25. Tests: `backend/tests/test_relevance_labels.py`.
- /mapping 404 detail: "BNS 302 is not in this tool's mapping table (18 sections covered)" (or "IPC ..."; count = CSV rows served, `mapping.mapping_table_size()`). MappingLookup shows a 404 as a neutral note; other failures as errors. Tests: `backend/tests/test_mapping_not_found.py`.
- `frontend/src/components/MarkdownText.jsx` (react-markdown 10.1.0) renders Gemini text: /ask answers (single view, student chat, image explanations), the client summary, and free-form summary sections (`SummaryBody` in `CaseSummary.jsx`, used by ComparisonPage and DocumentUploadPage). No raw HTML (`skipHtml`, no rehype-raw); unsafe links (javascript:, data:) become plain text; links open with `target=_blank rel="noopener noreferrer nofollow"`; images are not loaded; headings are demoted. `speakText` strips markdown (`utils/markdownText.js stripMarkdown`) before read-aloud.
- `frontend/src/components/ErrorBoundary.jsx` wraps each page in App.jsx (keyed by page): a render error shows a message and "Try again" instead of a blank screen.
- Lint (`frontend/.oxlintrc.json`) enables `no-undef` with browser globals; it would have caught the missing `exportError` state that blanked SearchPage on "Add to case file".

## Gemini document features (fix/gemini-features, 2026-12-01)
- `backend/gemini.py` is the one cached Gemini helper: `cached_generate(prompt, generate)` (used by qa.py) and `generate_text(prompt) -> GeneratedText(text, answer_source, cached_at)` (documents.py; two attempts, empty answers retried and never cached). Same key (model + exact prompt), `ANSWER_CACHE` setting, `use_answer_cache()` override and `backend/cache/answers/` folder as /ask; failure with nothing cached is the 503 "The answer service is busy or out of quota; try again later." (`gemini.AnswerServiceUnavailable`, re-exported by qa). Tests replace `gemini.request`.
- All documents.py Gemini calls go through it: uploaded-document summary, judgment summary (`/judgments/{case}/summary`, `/judgments/compare`, citation excerpt and the case-file export), citation excerpt, counter-argument query, client summary, document explanation. Prompts are built by `_..._prompt()` functions; the uploaded-summary (4 sections), counter-query, client-summary and explanation prompts are byte-identical to before. Responses with generated text add `answer_source` and, from cache, `cached_at` (compare and counter-arguments per item); the UI shows `CachedNote` ("Summary from cache (generated ...)").
- Corpus judgment summaries: `summarize_case(record)` uses a prompt with five fixed plain-text sections (Facts, Issue, Held, Sections applied, Outcome); `parse_summary_sections()` returns `summary_sections` [{label, body}] (labels tolerated with markdown, inline emphasis stripped, missing -> "Not stated in the text.", no labels -> [] and the raw text). `summary` is the "Label: body" text; `source_truncated` when the judgment exceeded 20,000 characters. `CaseSummary.jsx` renders bold labels and plain bodies.
- Citation checks with `qa.classify_citations`: each judgment summary against that judgment (source text = the 20,000 characters sent), the citation excerpt against the compared cases (source texts = their summaries). Fields `verified`, `unverified_citations`, `cited_via_sources`; ComparisonPage shows them with `CitationCheck.jsx`. The former checker quirk (a party name followed by "and" capturing the "and") is fixed, see Mapping page below.
- `/judgments/compare` returns `bns_equivalents`; ComparisonPage shows `BnsBadges`.
- Similar cases on upload (`find_related_judgments`, `retrieve_cases(chunk, 5)` per sampled chunk) and counter-arguments (`retrieve_cases(query, 5 + selected)`, selected cases dropped, top 5) use the production retriever instead of dense `search_judgments`; record keys unchanged, internal scores dropped. Known limitation: BM25 has no relevance cutoff, so an unrelated upload still lists similar cases (dense search used to drop chunks beyond distance 0.65).
- `backend/scripts/warm_demo_features.py jobs.txt [--dry-run] [--delay 15]`: jobs `compare: A | B`, `excerpt: A | B` (same order as selected), `counter: A`, `client: A`, `summary: A`; runs the real endpoints read_write with every Gemini request paced, stops on quota; `--dry-run` runs them read-only with Gemini replaced by a guard. Tests: `backend/tests/test_gemini_features.py`, `backend/tests/test_warm_demo_features.py`.

## Mapping page (feat/mapping-page, 2026-12-01)
- Official texts: `backend/reference/section_texts.json` (66 sections; regenerate with `backend/scripts/fetch_section_texts.py`, needs network; never edit by hand). India Code moved to indiacode.gov.in (the .nic.in site only shows a migration page). BNS: per-section records via its DSpace REST API (`dc.identifier.section_page_note`). IPC: no per-section records for the repealed Act, so the official consolidated PDF (amended up to 2019) on the record "The Indian Penal Code, 45 of 1860 (Rep., Act 45 of 2023)", parsed by font size (11 pt body, 9 pt Illustrations/footnotes, 7 pt markers, large watermark letters dropped); state amendments left out. Each entry: code, section, title, text, illustrations, source_url, retrieved_on; IPC adds pdf_pages and amendment_footnotes; parsing doubts under `uncertain`. Stored: the mapped pairs, the confirmed extras, and for each mapped number the same number in the other code; BNS 3(5)/103(1)/106(1) as extracts. `backend/scripts/check_section_texts.py [--seed N | --flagged | --pair 302]` prints texts for spot-checking.
- `backend/section_texts.py`: `get()`, `word_diff()` (difflib on words; brackets, quote style and case are not changes), `collisions()` (numbers on either side of the mapping that both codes use with different titles; computed, not typed). Query translation behaviour is unchanged.
- `GET /mapping/detail/{code}/{section}` (`backend/mapping_detail.py`): mapping row (CSV + confirmed extras; BNS N also matches N(1)), both texts + diff, summary from `backend/reference/mapping_summaries.json` (hand-written, with `based_on`), the BnsBadges `changed` tag, collision, and cases: corpus v2 judgments listing the IPC section in `ipc_sections` (count, year range, `by_year` [{year, count}] for the chart (years with none left out), top 5 ordered fewest IPC sections first, then most recent). Its 404 counts 20 sections (CSV + extras); `/mapping/ipc|bns` are unchanged. MappingLookup.jsx shows all of it; lawyers/judges can click a case to run Search with "<title> section N IPC" (Search highlights it, or says it is not in the top results: title queries found the case in the top 15 for 77 of 85 top cases). Tests: `backend/tests/test_mapping_page.py`.
- qa.py: a party side no longer ends on "and" ("State of Punjab v. Surjit Singh and another" -> "State of Punjab v. Surjit Singh"). Over corpus v2 chunks 42 of 5755 party matches change, each only losing the "and"; 481-name self-check and QA check v2 cache-only re-score unchanged.

## Phase 1 foundation (feat/phase1-foundation, 2026-12-02)
- Visual system: DESIGN.md (direction D, "Fresh paper"; previews in docs/design/directions/d/). Tokens in `frontend/src/index.css`; the old names App.css uses (`--text`, `--accent`, `--bg-*`, ...) are aliases until Phase 3 moves each page over. Light mode only: dark tokens sit under `:root[data-theme="dark"]`, which nothing sets (no toggle yet; the OS setting no longer switches the app). Root font stays 16px so rem tokens match DESIGN.md; body text is 15px.
- Fonts: Albert Sans and Literata self-hosted in `frontend/src/assets/fonts/` (SIL OFL, `OFL.txt`); no Google Fonts requests.
- Name: `frontend/src/brand.js` `APP_NAME = "LexBridge"` (provisional) for the sidebar, `document.title` and index.html's `<title>` (filled at build by a hook in vite.config.js).
- Shell (shape-plan 1.3): `Sidebar.jsx` (navy, grouped by job and ordered by role, scope popover, How it works link, pin/unpin, phone top bar + menu sheet), `Popover.jsx` (non-modal, keyboard accessible), `PageHeader.jsx` on every page. After login: lawyer/judge land on Search, student/public on Ask; a role sent away from a page it can't use goes to its own landing page. No Dashboard, no page-fade.
- How it works (`pages/HowItWorksPage.jsx`, anchors #search #translation #answers #mapping, deep link `onNavigate("how-it-works#search")`): pipeline text checked against qa.py / search.py / query_translation.py. Recorded numbers only in `frontend/src/evidence.js`, with sources.

## Phase 2 landing and sign-in (feat/phase2-landing, 2026-12-02)
- Logged-out visitors see `pages/LandingPage.jsx` (preview D L1-L15, ticked in docs/design/preview-inventory.md); "Sign in" / "Create account" open `pages/AuthPage.jsx`. App.jsx holds `publicView` (landing | login | signup); logged-in users skip it and land on their role page; the wordmark (sidebar, top bar, auth page) opens the landing page without logging out (header then shows "Back to Search"/"Back to Ask"); logout goes to Sign in. `Popover.jsx` places panels where they fit in the window (centred with a backdrop when they can't); phones keep the bottom sheet. A section picked in the landing box opens on IPC <-> BNS right after sign-in (`MappingLookup initialLookup`).
- Public, read-only, no auth: `GET /mapping/all` (mapping_detail.py; CSV rows + confirmed extras with both official titles, `changed`, computed collisions, stored unmapped sections; one table with /mapping/detail) and `GET /landing/showcase` (backend/landing.py; no parameters: top 5 for "Section 103 BNS" with translation off and on, one Search row for "BNS 103 sudden fight", and QA check v2 T1/B1 replayed with that run's arguments and read from the app answer cache only, never Gemini; a miss returns null and the page shows the recorded counts from evidence.js). Tests: `test_mapping_all.py`, `test_landing_showcase.py`.
- Landing code: `frontend/src/landing/` (useLandingData, sectionLookup + SectionBox, TracingHero, Lens, TranslationSlider, FeatureCards, Evidence, landing.css scoped under `.lp`). Shared for Phase 3: `components/SectionChip.jsx`, `components/StatusLine.jsx` (CSS at the end of App.css).
- Auth code: `pages/AuthPage.jsx`, `pages/authRequests.js` (the former login/signup calls, unchanged), `auth/AuthVisual.jsx` (IPC 303/304A/101 turning into BNS from /mapping/detail; `AUTH_PHOTO` slot for one real photo later), `auth/roles.js` (role-card text, derived from the role gates in App.jsx, Sidebar.jsx, search.py, documents.py, qa.py).
- Demo/viva steps: before a demo on a new machine run `backend/venv/Scripts/python.exe backend/scripts/warm_demo_cache.py --showcase` so the landing citation checker shows the real T1/B1 answers (without it the page still loads and shows the recorded counts).
- Known data quirk: the stored BNS 103(1) text ends "fine.." (backend/reference/section_texts.json, generated; not edited by hand); it shows in the tracing hero.

## Phase 3a Search and documents (feat/phase3a-search, 2026-12-02)
- Search, Compare, Counter-arguments and Upload are on DESIGN.md tokens (`frontend/src/research.css`; preview D S1-S7, X3, X4 ticked in docs/design/preview-inventory.md; X1, X2, X5, X6 done for Search, Ask follows in 3b). Shared: `components/ResultParts.jsx` (numbered ResultRow, MatchMeter, SectionBadges, SectionPlate, TranslationNotice, Snippet, ResultAction, SkeletonRows), `components/EvidenceVisuals.jsx` (translation dots, search-method bars; once per popover open), `components/ServiceStatus.jsx` + `serviceState.js` (session chip "cached answers" / "AI service busy", SavedNote, ErrorNotice), `apiErrors.js` (busy only for gemini.py's 503 "answer service is busy" detail; other 503s are plain errors).
- Case names are title-cased for display only (`utils/caseName.js`); the raw name stays the key for every API call.
- Compare rows are the `summary_sections` labels from documents.py (`CASE_SUMMARY_LABELS`: Facts, Issue, Held, Sections applied, Outcome); a missing label shows "Not stated in the summary".
- Search keys (only outside text fields and popovers): `/` focus search, ↑/↓ move between results, `c` toggles Compare (judges).
- App.css: the old rules for these four pages are gone; the alias tokens in index.css stay until Ask and IPC <-> BNS move over (3b).

## Phase 3b Ask (feat/phase3b-ask, 2026-12-02)
- Ask is on DESIGN.md tokens (preview D Q1-Q5; X1, X2, X5, X6 now done for Ask too). `components/QuestionPage.jsx`: lawyer/judge one answer (`SingleAsk`), student multi-turn chat with "Why this matters" and follow-up chips (`StudentChat`), public plain wording + "Ask by voice" + disclaimer + understand-a-document. All roles: voice input, read aloud, saved-answer note, BNS translation notice. The /ask request body is unchanged (`postAsk`; `test_warm_demo_cache.py` reads it).
- `components/AskParts.jsx`: `TrustLine` (Citations checked popover / numbered unverified list / declined Notice from `answer_kind`, saved-answer date inside), `CitationRef` (D12), `AnswerText` (answer headings h3/h4 under a hidden h2 "Answer"; Show full answer when 6+ blocks and 900+ chars, a heading counts as its own block), `SourcesList`, `CitationsEvidence` (20 squares from `GET /evidence/qa-check`). Display helpers in `utils/askText.js`; popover maths in `components/popoverLayout.js`.
- Citation marks are display only: the frontend marks the `citation_mentions[].mark` text (or a source's full `case_name`) in the answer; it never re-checks a citation. `mark` drops leading filler ("In", "Referencing") and, for a matched source, trims the respondent to the source's length.
- D12 preview: hover or focus opens after 150 ms, closes 200 ms after the pointer leaves, on Esc or outside press; a touch tap toggles it, a mouse/keyboard click goes to the source row (unverified: to its note). It shows `source_details` court, year, citation, mapping badges and `passage` (no fetch).
- qa.py citation split: two case names joined by "and" ("Sandhya Jadhav v. State of Maharashtra and Thankachan & Anr. v. ...") are two mentions. QA check v2 cache-only and the 481-name self-check are unchanged by it (18/20 strict, 20/20 relaxed, 0 unverified, traps 3/3).
- A 503 shows the busy ErrorNotice and service chip, keeps the question, offers Try again; in the student chat it sits inside the sticky form.
- App.css: the 78 Ask-only classes are gone, and so is the `--sans` alias. The other aliases are still used by IPC <-> BNS and shared pages.

## Phase 3c IPC <-> BNS and Ctrl+K (feat/phase3c-mapping, 2026-12-02)
- IPC <-> BNS is on DESIGN.md tokens (preview D M1-M6). `components/MappingLookup.jsx` (the page, states) and `components/MappingParts.jsx`: `CodeToggle` (IPC | BNS), `CollisionCaution`, `MapLine`, `WhatChanged`, `YearChart` (`cases.by_year`), `TopCases` (Search link for lawyer/judge), `LawChange` (slider: one change per arrow step; the text reads exactly as stored at either end), `OfficialTexts` (side by side; phone: IPC | BNS toggle), `MappingOverview` (the empty state), `NotInTool`.
- Collisions are never hard-coded: the overview's marks, the page's Caution and Ctrl+K all read `collisions` from `GET /mapping/all` / `/mapping/detail` (section_texts.collisions; 31 numbers today, including 34: IPC common intention vs BNS private defence). `mappingData.js` `useMappingAll()` fetches /mapping/all once per page load; `parseSectionInput` reads "IPC 302", "bns 103(1)", "304a".
- Overview keys: arrows move along a line, Up/Down switch lines, Home/End, Enter opens; hover or focus highlights the pair and the collision twin. The connecting lines draw once per page load (none with reduced motion).
- Ctrl+K / Cmd+K (`components/QuickJump.jsx`, `quickJump.js`), or the sidebar's "Jump to… Ctrl K" (also in the phone menu): a modal combobox from every app page. Options by role: the role's pages; section numbers (a bare colliding number lists both meanings, marked "collision"); a question fills Ask and is never sent; a case name runs Search (lawyer/judge) or becomes "Ask about …" (filled, not sent). No search while typing (approved deviation, shape-plan 4.6.2). App passes `prefill` to QuestionPage and `runRequest` to SearchPage.
- Token migration finished: no Phase 1 alias tokens remain (index.css alias block and --text-disabled removed; App.css uses DESIGN.md tokens), the "Phase 1 readability fixes" block is folded into its base rules, LoadingSpinner.jsx and the old mapping/auth rules are gone. A computed-style snapshot of every element on 10 pages at 1440 and 390 showed no change.

## Final polish part 1 (chore/final-polish, 2026-12-03)
- Word diff (`section_texts.word_diff`): words are compared without the punctuation and brackets around them (inside a word it still counts: 3(4) vs 3(5)); a punctuation-only token joins the word before it; a clause label such as "(1)" at the start of one extract is a `label` op, not an added word. `equal` ops carry `old_text`, so `side_text` rebuilds each side exactly as stored. `diff_stats` counts words only. IPC 302 -> BNS 103(1) and 34 -> 3(5) now have no word changes. The `changed` flags (mapping.py) and mapping_summaries.json are not touched by it. Frontend: `diffText.js` (landing Lens, sign-in panel).
- IPC <-> BNS: the `LawChange` slider and the side-by-side `OfficialTexts` diff are replaced by one redline paragraph (IPC-only words struck in ochre, BNS-only words tinted petrol), with an IPC | Changes | BNS toggle (default Changes; IPC/BNS show the text as stored) and Previous / Next change (wrapping, announced "Change n of m"). No word change: "IPC 302 and BNS 103(1) read the same, word for word (punctuation aside)." A section no judgment lists (IPC 34, 304A) shows a Notice instead of an empty chart.
- Sign-in panel struck words at full-strength colours (AA); How it works uses `text-wrap: pretty`.
- `backend/pytest.ini` (`testpaths = tests`): a bare `pytest` in backend/ collects the same 841 tests as `pytest backend/tests` and skips the live-server scripts `test_auth.py` / `test_theme_stats.py`.

## Final polish part 2 (chore/final-polish-2, 2026-12-03)
- Corpus facts (checked against `backend/corpus/selection/selected_500_ids.csv`, the source metadata and the judgment PDFs): 430 in_scope, 50 distractor (20 of them cite no IPC section: NDPS, food adulteration, forest, Negotiable Instruments Acts ...), 1 bns_era (cites IPC 302 with "(Section 103(1) BNS)"). 24 judgments were decided on or after 1 July 2024, all for earlier offences under the IPC. The source is the Dattam Labs Indian Supreme Court Judgments dataset (CC-BY-4.0), not ILDC / NyayaAnumana. All scope copy reads `CORPUS.scopeLong` (How it works) / `scopeShort` (landing, sidebar popover) / `label` / `citesIpc` / `source` in `frontend/src/evidence.js`.
- Years: v2 `year` is the law-report volume year; for 27 of 481 it is one year after the decision. `backend/decision_year.py` shows the decision year (`decision_date`) in responses only: /search, /landing/showcase, /ask `source_details`, /judgments summary/compare/export, similar cases, counter-arguments, /mapping/detail `cases` (`by_year`, `year_range`, `top[].year`). Corpus files, chunk metadata and the Gemini prompt keep the stored year (answer-cache keys unchanged); citations keep their bracketed year. Tests: `backend/tests/test_decision_year.py`.
- Case names: `utils/caseName.js` is the only formatter (landing's `splitCase` is gone). `shortCaseTitle()` (citation and co-parties dropped) and `OCR_FIXES` (B!HAR, THROUH; display only).
- Ask: a matched case prints as its short title and only its first mention is marked (`askText.js` `remarkCitations(mentions, alreadyMarked)`, `citedKeys`, `citationDisplay`); unverified citations print as written. "Citations checked" lists this answer's citations and the judgment each matched; the 20-square QA check chart is on How it works #answers.
- Search: flat results (all Strong) hide the meter and the strong-only filter; one quiet info line; sections every row shares show once above the list; "Matched on" lists only typed words (`utils/resultWords.js`).
- IPC <-> BNS: order map line, redline, What changed, chart, top cases. The Changes list under the redline replaces Previous/Next (hover marks without scrolling; focus/click scroll only when off screen, block "nearest"; arrows move between rows). A code chosen by the toggle, "IPC 302" or a link gets a one-line collision Notice; a bare number keeps the Caution. The plate puts the looked-up code first. The tag is from the word diff: "Same wording (103(1))" / "Wording changed".
- Landing: the lens, the before/after slider and the feature cards are removed (preview-inventory L8-L10); the IPC 304 -> BNS 105 `Redline` takes the lens's place. Sign-in panel: one static IPC 303 -> BNS 104 example, hidden below 640px.
- Wording: "Saved" not "Cached"; lawyer-facing pages say keyword match (How it works keeps BM25 / nDCG@5); Compare's citation lists drop leading sentence words ("Referencing"); Ctrl K hint hidden on touch/phones; Upload uses one "Choose a file" button.
- Open: DESIGN.md still describes the lens, the translation slider and the feature cards.

## Legal accuracy and honest wording (fix/legal-trust, 2026-12-03)
- Source: the 2026-12-03 audit (IDs L1-L10, U1-U9, P1, P7, A1-A4). Display, copy and data files only: chunks, BM25, `qa.build_prompt`, persona instructions, `query_translation` (incl. `prompt_note`), answer-cache keys and the citation checker are unchanged. Verified: QA check v2 `--cache-only` re-score identical (20/20, strict 18/20, 0 unverified, traps 3/3, all 20 prompts cache hits) and the 481-name self-check identical (481/481 self-verified, 481/481 flagged against another source, same output hash).
- `backend/reference/mapping_summaries.json` (hand-written) gains, per IPC key: `key_difference` (one line, exactly the pairs with `changed` true: 103, 105, 303, 304, 304A), `status` / `status_note` (303 `struck_down`: void in Mithu v. State of Punjab, 1983, s.302 until BNS 104; 304A `partly_not_in_force`: BNS 106(2) not brought into force, S.O. 850(E) of 23 Feb 2024), `case_notes` (full case name -> note; Mithu "Struck down s.303"), and a top-level `status_sources` with the sources and check date. Re-check 106(2) on India Code / the Gazette before relying on it. `/mapping/detail` passes them through (`cases.top[].note`); `/mapping/all` rows carry `key_difference`, `status`, `status_note`. Tests: `backend/tests/test_legal_status.py`.
- IPC <-> BNS shows the status above the redline, the case note in Top cases, "Not tagged in this collection" (section metadata covers only IPC 299-304, 96-106) instead of "No cases", and links unmapped sections to the BNS on India Code. The BNS -> IPC translation notice (Search and Ask) adds the key difference and status from `/mapping/all`.
- Ask: "Cited cases found in sources" with the caveat inline ("not that it says what the answer claims"); no tick when no case from the sources is cited ("Written from N judgments; not checked by a lawyer"); citation marks carry hidden screen-reader text; a one-shot answer takes focus; a saved answer clears the busy chip.
- Copy: "Most of the precedent didn't" (landing, sign-in; the sign-in example is IPC 103 -> BNS 41), "usually declined", "checks that every case an answer cites was among the judgments used". Official links and NALSA helpline 15100 (nalsa.gov.in; DoT short code) in `evidence.js` `OFFICIAL`. Privacy notes (`PrivacyNote.jsx`) on Upload, the photo explainer and voice input: Gemini free tier may be read by people at Google (ai.google.dev/gemini-api/terms); Chrome speech goes to Google.
- Auth: sign-up preselects no role; `PATCH /auth/role` (signed-in user, own account, returns a new token; tests `backend/tests/test_auth_role.py`) behind "Change role" in the sidebar account area; a 401 on an authenticated request (`api.js` `AUTH_EXPIRED_EVENT`) clears the login and opens Sign in with "Your session expired".
- Known limitation: roles are self-declared at sign-up and via Change role, and never verified; anyone can switch to Judge. Role gates are personalisation enforced at the API layer, not a security boundary.

## Security and robustness (fix/security, 2026-12-03)
- Source: the 2026-12-03 audit, section 4 (S1-S10). Unchanged: chunks, BM25, `qa.build_prompt`, persona instructions, `query_translation` / `prompt_note`, the citation checker and every answer-cache key except the two upload prompts (S10). Verified: QA check v2 `--cache-only` re-score identical (20/20, strict 18/20, 0 unverified, traps 3/3) and the 481-name self-check identical (same hash).
- `/ask` needs a login (any role). The persona is the token's role, the same string the frontend sent before (SingleAsk: the role; Student Chat: "student"), so saved answers still hit; `persona` in the body is ignored. Tests: `tests/test_ask_auth.py`.
- Request bounds (422, never trimmed): question at most 2,000 chars, `n_results` 1-10 on /ask and 1-20 on /search, history at most 20 turns (question 2,000 / answer 20,000 chars). `request_limits.BodySizeLimit`: 413 for uploads over 10 MB (`UPLOAD_MAX_BYTES`) and other bodies over 1 MB (`BODY_MAX_BYTES`), from Content-Length or while streaming; it sits inside CORS so the 413 is readable. Upload and explain-image return at most 20,000 chars of extracted text (`truncated`, full `char_count`); summarize-uploaded takes `truncated` back. Tests: `tests/test_request_limits.py`.
- Rate limits (`ratelimit.py`, in memory, one process: counts reset on restart and are per worker; use a shared store before running several workers). `api_limits.gemini_limits` guards /ask and every Gemini-backed endpoint (case summary, compare, citation excerpt, counter-arguments, client summary, upload summary, explain-image). Env (defaults): `RATE_LIMITS` (on), `RATE_GEMINI_USER_PER_MIN` (10), `RATE_GEMINI_IP_PER_MIN` (30), `GEMINI_DAILY_CAP_PER_USER` (20), `GEMINI_DAILY_CAP_TOTAL` (0 = off), `RATE_LOGIN_IP_PER_MIN` (20), `RATE_LOGIN_FAILURES_PER_USER` (10 per 15 min; a success clears them). The daily cap counts only calls that reach Gemini (`gemini.cached_generate` charges it on a cache miss): saved answers never count, and evals and scripts (no signed-in user) are never capped. The per-minute limits count every request; 6 saved example questions in a row are fine (tested). A hit is a 429 with Retry-After and calm text; the frontend shows it like the busy state. `tests/conftest.py` resets the counts per test. Tests: `tests/test_rate_limits.py`.
- New sign-ups only (`auth.SignupRequest`): usernames trimmed and lower-cased, `[a-z0-9._-]{3,50}`, unique ignoring case; passwords 10+ chars, not in `reference/common_passwords.txt` (SecLists, MIT; see its README), not containing the username. Login finds existing accounts as typed, then trimmed, then ignoring case if exactly one matches, so old accounts keep working. Tests: `tests/test_signup_rules.py`.
- Config: `CORS_ORIGINS` (comma-separated; default `http://localhost:5173,http://127.0.0.1:5173`); `LEXBRIDGE_ENV=production` turns off /docs, /redoc and /openapi.json; frontend `VITE_API_BASE` (default `http://localhost:8000`, see `frontend/.env.example`). User-facing errors stay generic (OCR setup, unknown case names); details go to the server log (`lexbridge.documents`). Tests: `tests/test_app_config.py`.
- S10: the upload summary and photo explanation prompts fence the uploaded text between `UPLOADED_DOCUMENT` markers and say to treat it as data. Their earlier saved answers miss once; no warm script saves them. No other prompt changed.
- Sign-in panel: no opacity fade (it left the text below AA mid-animation); renumbered clause labels and cross-referenced section numbers show plain, only real wording changes are struck or tinted (display only).
- Known limitations: (S6) the login token is a 24-hour JWT kept in `localStorage`, readable by any XSS, with no server-side logout or revocation; httpOnly cookies or short tokens with refresh are out of scope. Conversation history still comes from the client, so a caller can write fake earlier turns into a prompt; it is bounded and validated, and only server-stored history would close it. The common-password list is static.

## Claim support (feat/claim-support, 2026-12-04)
- What: each /ask answer is split into claims (sentences with their citations attached; `s. 302`, `v.`, `Smt.`, `(1)`, `S.C.R.`, initials and anything inside brackets or backticks never split; headings and lone bold labels are not claims) and each claim is labelled against the passages that answer was built from: `supported`, `weak`, `unsupported`, `no-source` (an uncited general statement: framing, disclaimer, decline, question, 3 content words or fewer). `backend/claim_support.py`; /ask adds `claim_support` {method, thresholds, summary, claims[{index, start, end, text, label, reason, score, cited_cases, evidence[{case_name, year, score, label, excerpt, attributed_to}]}]} (additive; null if it fails, never breaking /ask). Tests: `test_claim_support.py`, `test_ask_claim_support.py`.
- Unchanged: chunks, BM25, `qa.build_prompt`, persona instructions, `query_translation` / `prompt_note`, the citation checker (its helpers are only called) and every answer-cache key. No Gemini call. Cached answers get labels too: retrieval runs before the cache lookup, so the passages are always at hand. Verified: QA check v2 `--cache-only` identical to main (20/20, strict 18/20, 0 unverified, traps 3/3) and the 481-name self-check identical (same hash).
- Method `lexical-v1`: the share of a claim's content words (citations, bold labels and markdown removed; `explainability.STOPWORDS` dropped; words cut to 6 characters) found in the best window (at least 30 content tokens) of a passage's full chunk text. A claim citing retrieved cases (checker matching; a precedent quoted in a retrieved judgment counts as that judgment) is scored against each cited passage and takes the weakest link; an uncited claim takes the best of all passages; citations to cases not among the sources cap it at weak.
- Thresholds frozen in commit 608e0ac from `backend/eval/calibrate_claim_support.py` (corpus headnotes only, never the QA answers): supported >= 0.86, weak >= 0.58 = p99 / p90 of 1,293 headnote sentences scored against a different judgment sharing an IPC section (seed 2026). Strict: only 39% of headnote sentences reach supported against their own judgment, so "weak" mostly means the same point in other words. Numbers in `backend/eval/results/claim_support_calibration.json`; a test checks the code matches it.
- "Reported from another case" rule: a cited link scoring at least weak is labelled weak when the matched passage credits the point to a different named case ("ruled in Bachan Singh that ..."). Designed after seeing QA check v2 B1 (rarest of rare cited to Mithu, whose passage reports Bachan Singh), so B1 is not a held-out test of it. On the 20 answers it fires 5 times (B1 x2, IS4, IS8 x2); each needs a hand check.
- `backend/eval/evaluate_claim_support.py score --cache-only --out-dir DIR` (outside the repo; eval cache only, stops on any uncached prompt): counts per label/reason/category, sensitivity at +-0.05, every attribution firing, the B1 check (exit 4 if B1's rarest-of-rare claim is not weak/unsupported), the thresholds' commit; writes `claims.csv`, a blind `claims_blind.csv` (no tool columns; full passages Gemini saw) and `claim_support.json`. First run: 134 claims, 49 supported, 42 weak, 20 unsupported, 23 no-source; B1 check OK. `agree --out-dir DIR --labels a.csv [--labels b.csv]`: human vs human kappa and `disagreements.csv`, each human vs tool, tool vs agreed labels (confusion, kappa, P/R/F1 of unsupported and of weak+unsupported, cluster bootstrap 95% CIs). Tests: `test_evaluate_claim_support.py`.
- Ask UI (`AskParts.jsx`, `utils/claimText.js`): a small marker after each claim (tick, half circle, ringed ?, dash); only claims with no matching passage get a dotted amber underline. The Popover (new optional `inline` and `openOnHover` props) shows the plain label ("Closely matches a judgment passage" / "Similar passage found (different wording)" / "No matching passage found in the judgments used" / "General statement, no source"), the closest passage with short case title and decision year (public: no case name), the attribution note and "Checked by matching words ..., not by a lawyer." Summary under the answer: "4 of 5 statements match a judgment passage (1 closely) · 1 not found · 1 general statement" (supported + weak count as a match) and a one-line legend; nothing for declined answers. `npm test` runs `node --test` on the pure helpers.
- 429: ErrorNotice shows it at Notice level (info icon, role=status) with "Ready again in about N seconds/minutes/hours" from Retry-After (`apiErrors.waitText`). Rate-limit logic unchanged.
- Limitations: word matching misses paraphrase (a correct claim in other words reads weak or unsupported) and cannot judge legal correctness (a claim using the passage's words can still misstate the law); the attribution rule may over-fire when a later case applies an earlier case's test as its own reasoning (e.g. "the test laid down in Virsa Singh"). Labels are a reading aid, not a verification.

## Judgment reader (feat/judgment-reader, 2026-12-05)
- Routes (any signed-in role, no Gemini, corpus v2 only, else 404): `GET /judgments/read` (`doc_id` or `case`, optional `chunk_id` and `excerpt` for a highlight; `backend/judgment_reader.py`) and `GET /judgments/export?doc_id=&format=docx|txt[&keys=para-3,para-4]` (`backend/judgment_export.py`; at most 300 keys, each checked against the split, else 422). Frontend: `pages/JudgmentReaderPage.jsx`, `utils/reader.js`, `utils/readerLink.js`; link `#/judgment/<doc_id>/para-12`, kept through sign-in.
- Paragraphs (splitter `paras_v1`, display only; stored text never changed): the court's numbering is used only as a validated chain 1, 2, 3 ...; otherwise LexBridge's generated "part N". Where OCR lost numbers a block is "paras 8–9", never a confident "para 8". A restart at 1 after a judge's name is a separate opinion ("opinion 2, para 3"). `para_1_marked` is false when the court numbers its paragraphs but "1." is not in the text (the reader and export say so). Page headers become page markers and are hidden; margin letters are stripped.
- Pinpoints: court paragraphs cite the paragraph; a part cites its page ("at 571", or "at 571–572" across two pages); a wider page range gives the citation alone.
- `other_report`: text from the next case in the law report, in 5 judgments, including 2001_3_409_423 (Raju), where most of the text is M.N. Damani v. S.K. Sinha. Shown after a divider, no pinpoint, never exported and cannot be selected (the export says it was left out). `/search` results and `/ask` `source_details` carry a display-only `from_other_report` flag (chunk at least 50% in that text).
- Public role: no party names in the reader heading, the export heading and file properties, or a copied citation (pinpoint alone). The judgment text and headnote still name the parties.
- Additive response keys only: `chunk_id` (search results, `source_details`, claim evidence) and `from_other_report`. Chunks, BM25, `qa.build_prompt`, persona instructions, `query_translation` / `prompt_note`, the citation checker and answer-cache keys are unchanged; QA check v2 `--cache-only`, claim-support scoring and the 481-name self-check (`backend/scripts/self_check_481.py`, output sha256 a42de1eb4d5eaba94c72fc014323eb0be53c131537089aa2a47caf230a0b27ab) are identical to main. Splitter checks: `backend/scripts/check_judgment_reader.py`. Tests: `test_judgment_paragraphs.py`, `test_judgment_reader_route.py`, `test_judgment_export.py`, `frontend/src/utils/reader.test.js`.
- Known limits: part numbers can change if the splitter changes (the court's numbers do not); some running headers are left mid-line in the text; the first search is slow while models load.
- Known issue (not fixed): Ask's sources list ("Judgments this answer is based on", `SourcesList` in `frontend/src/components/AskParts.jsx`) shows full case names to the public role, because `ResultRow` (`components/ResultParts.jsx`) has no role switch. The reader, the cites / cited-by panel, the claim popover and exports leave party names out for public.

## LLM provider layer (feat/openrouter, 2026-12-09)
- `backend/llm.py` is the only module that calls a model SDK. `generate(prompt, system=None, max_tokens=None, temperature=None, *, retry_empty=False)` returns `LLMText` (a `str` with `.text`, `.provider`, `.model`, `.answered_by`, `.finish_reason`); `request(..., provider=, timeout=)` is one attempt with no retry (eval scripts). `gemini.py` keeps its name and the answer cache; `gemini.request` / `qa._gemini_generate` call llm.
- `LLM_PROVIDER` = `openrouter` (default) | `gemini`, read per call. OpenRouter: openai SDK, `base_url=https://openrouter.ai/api/v1`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, optional comma-separated `OPENROUTER_FALLBACK_MODELS` sent as `extra_body.models` (primary first), headers `HTTP-Referer` (`OPENROUTER_SITE_URL`, default http://localhost:5173) and `X-Title: LexBridge`, `reasoning: {effort: low, exclude: true}`, 60 s timeout, SDK retries off. Gemini: `llm.GEMINI_MODEL` = gemini-3.6-flash; no config when no setting is given (same request as before).
- `main.py` calls `llm.check_config()` at startup: openrouter needs `OPENROUTER_API_KEY` and `OPENROUTER_MODEL`, gemini needs `GEMINI_API_KEY`; a readable RuntimeError, never a silent fallback. qa.py and documents.py no longer check keys when imported.
- Errors: one retry after 2 s on a per-minute/upstream 429, 408, 5xx, timeout, connection or unknown error; other 4xx (401, 400, 404 such as "no endpoints matching your data policy") fail at once. A daily cap (`free-models-per-day`, `X-RateLimit-Remaining: 0` with a reset over 120 s away in the HTTP or body-metadata headers, Gemini `PerDay` quota) is never retried and gives 503 "The answer service is busy: the daily limit for new answers is reached; try again tomorrow." Everything else gives the existing 503 "The answer service is busy or out of quota; try again later." Both contain "answer service is busy", so the frontend shows its busy state (never offline).
- Empty content (a reasoning model out of tokens: `content=None`, `finish_reason=length`) counts as a failure for /ask and the document features (`retry_empty=True`): retried once, then the 503; never a blank answer, never cached. Each live answer logs `LLM answered: provider=... model=<the model that answered> attempt=N chars=N finish_reason=...`.
- Responses: `answer_source` stays `gemini` (live) / `cache`; live answers add `answered_by` ("openrouter:<model>"), on /ask and the document features' `marker()`.
- Cache keys: the app cache (`backend/cache/answers/`) is keyed by the active model (`llm.model()`), so Gemini-era entries miss on OpenRouter (re-warming the 12 non-showcase entries = 12-24 calls). The landing showcase stays keyed by gemini-3.6-flash. Eval scripts set `LLM_PROVIDER=gemini` when imported and keep `qa.MODEL_NAME` keys; `warm_demo_cache.py --from-eval-cache` refuses unless the provider is gemini.
- `GET /health/llm` (`backend/llm_health.py`, any signed-in user; there is no admin role): `provider`, `model`, `fallback_models`, `key_check`, `free_model_daily_requests` ({used, limit, remaining}) and `key` with only the usage/limit fields of OpenRouter `GET /api/v1/key` (`llm.KEY_FIELDS`). Never the key, its label or account ids. Gemini mode: provider and model only.
- Tests: `tests/conftest.py` sets `LLM_PROVIDER=gemini` with a dummy `GEMINI_API_KEY` (CI needs no OpenRouter key); `tests/test_llm.py` (no network). Prompts, the citation checker and the citation formats are unchanged; QA check v2 `--cache-only` (20/20, strict 18/20, 0 unverified), claim-support scoring (134 claims, 49/42/20/23, B1 OK) and the 481-name self-check (sha256 a42de1eb...) are identical to main with `LLM_PROVIDER=gemini`.
- Live check 2026-12-09 (ANSWER_CACHE=off): with gemma-4-31b-it:free as primary, every OpenRouter request was answered by the first fallback, nvidia/nemotron-3-ultra-550b-a55b:free. IS1 and IS3 cite the same 5 cases as the cached Gemini answers to the identical prompts, verified. The GST question (O1) is declined in substance ("does not contain any information about"); it cites the one retrieved case that mentions GST. That wording matched no refusal pattern at first; since fix/refusal-patterns (`backend/eval/refusal_patterns.py`) it is detected (live re-check: `answer_kind` "declined", verified). The "does/do not contain … information" patterns accept "any", and a new "(context|sources|judgments) (does|do) not <verb> any" pattern requires "any", so hedged answers ("does not specify X, but ...") stay answers. No cached Gemini answer changes class; the paper proofs are identical. Other models may still word declines differently.
