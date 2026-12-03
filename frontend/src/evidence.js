// Recorded project numbers shown in the UI, in ONE place (shape-plan 2.6). Do not change a number
// without changing its source; every value below says where it comes from. These were the
// Dashboard's EVAL_STATS / V1_STATS / EVAL_FOOTNOTE (removed in Phase 1), moved here unchanged.

// Corpus v2: backend corpus metadata (481 judgments; 5,156 chunks in the BM25/dense index), built by
// backend/corpus/build_v2.py from the Dattam Labs Indian Supreme Court Judgments dataset (CC-BY-4.0).
// Split by type in backend/corpus/selection/selected_500_ids.csv: 430 in_scope, 50 distractor, 1 bns_era.
// Decision dates (source metadata, checked against the judgment PDFs, 2026-12-03): 24 on or after
// 1 July 2024, all citing the IPC (the bns_era one adds "(Section 103(1) BNS)" once). 20 of the 50
// distractors cite no IPC section (NDPS, food adulteration, forest, Negotiable Instruments Acts ...).
const SPLIT = { inScope: 430, other: 50, otherNonIpc: 20, bnsEra: 1, afterBns: 24 };
const SCOPE_HEAD =
  `481 Supreme Court criminal judgments: ${SPLIT.inScope} on murder, culpable homicide and private defence ` +
  `(IPC 299–304, 96–106), ${SPLIT.other} other criminal cases that search must tell apart`;
const SCOPE_AFTER = `${SPLIT.afterBns} were decided after the BNS came into force on 1 July 2024, for offences committed before it`;

export const CORPUS = {
  judgments: 481,
  passages: "5,156",
  court: "Supreme Court",
  sections: "IPC 299–304, 96–106",
  split: SPLIT,
  label: "IPC-era cases", // the sidebar's short scope label
  // The one scope sentence. Long: How it works. Short: landing page and the sidebar's 481 popover.
  scopeLong:
    `${SCOPE_HEAD} (${SPLIT.otherNonIpc} of them under other Acts, such as the NDPS Act), and ${SPLIT.bnsEra} that ` +
    `also cites the BNS. ${SCOPE_AFTER}, so they still apply the IPC.`,
  scopeShort: `${SCOPE_HEAD}, and ${SPLIT.bnsEra} that also cites the BNS. ${SCOPE_AFTER}.`,
  // Lead-in for the Search and IPC <-> BNS notes: "The judgments cite IPC numbers, so ...".
  citesIpcClause: "the judgments cite IPC numbers",
  citesIpc: "The judgments cite IPC numbers, so",
  source: "Indian Supreme Court Judgments (Dattam Labs, CC-BY-4.0)",
};

// Search method: nDCG@5 on the gold v2 set (backend/eval/gold_v2/; hand-judged grades).
export const SEARCH_EVAL = {
  metric: "nDCG@5",
  bm25: "0.858", // BM25 + stopwords, the production retriever (RETRIEVER=bm25)
  bgeM3: "0.708", // BGE-M3 dense embeddings
  questions: 9,
  p: "0.22", // difference not statistically significant
  source: "backend/eval/gold_v2/",
};

// Grader agreement on the gold v2 judgments: Cohen's kappa over doubly judged results.
export const ANNOTATION = { kappa: "0.82", results: 81, annotators: 2 };

// BNS <-> IPC consistency: 30 questions asked in BNS wording and in IPC wording; a question counts
// when both return identical top-5 results (BM25 + stopwords).
export const CONSISTENCY = { withTranslation: 24, withoutTranslation: 4, total: 30 };

// QA check v2 (production /ask path): backend/eval/results/qa_check_v2_summary.json
// (generated 2026-12-01, gemini-3.6-flash, cache-only re-score).
export const QA_CHECK = {
  questions: 20,
  categories: [
    { label: "in scope", count: 8 },
    { label: "BNS-worded", count: 4 },
    { label: "out of scope", count: 5 },
    { label: "trap", count: 3 },
  ],
  passed: 20,
  passedStrict: 18,
  trapsPassedStrict: 3,
  traps: 3,
  fabricatedCitations: 0, // unverified_citations_total
  outOfScopeStrict: 3, // out-of-scope questions passing the first run's stricter rule (of 5)
  model: "gemini-3.6-flash",
  source: "backend/eval/results/qa_check_v2_summary.json",
};

// IPC <-> BNS mapping: rows in backend/data/ipc_bns_mapping.csv plus the confirmed extras in
// backend/mapping.py (CONFIRMED_EXTRA_ROWS: IPC 34 -> BNS 3(5), IPC 149 -> BNS 190).
export const MAPPING = { tableRows: 18, confirmedExtras: 2 };

// v1 baseline (48 ILDC cases), kept for reference.
export const V1 = {
  judgments: 48,
  chunks: 533,
  mrr: "0.733", // BM25 retrieval evaluation (not MiniLM's 0.595 or Hybrid's 0.645)
  qaQuestions: 13,
  qaOutOfScope: 4,
  fabricatedCitations: 0,
};

export const EVAL_FOOTNOTE =
  "Evaluated December 2026 on corpus v2; details in backend/eval/gold_v2/ and the QA check report.";

// Official places to go next (checked 2026-12-03, fix/legal-trust).
// - BNS on India Code: the Act's section-wise page (indiacode.gov.in/act/<uuid>, found via India Code search).
// - NALSA helpline 15100: listed on nalsa.gov.in and allocated as NALSA's free legal-service short code by
//   the Department of Telecommunications (dot.gov.in/node/27489).
// - Gemini terms: ai.google.dev/gemini-api/terms ("Do not submit sensitive, confidential, or personal
//   information to the Unpaid Services"; human reviewers may read unpaid-tier input and output). The
//   project runs on the free tier (AGENTS.md "Stack").
export const OFFICIAL = {
  bnsActUrl: "https://indiacode.gov.in/act/4bb3e636-ed67-4731-8fb1-7ebfd83e1584",
  nalsaPhone: "15100",
  nalsaUrl: "https://nalsa.gov.in/",
  geminiTermsUrl: "https://ai.google.dev/gemini-api/terms",
};
