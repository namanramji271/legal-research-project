# Corpus v2 retrieval gold set: pre-registration

**Status: FROZEN on 2026-11-29.** This file and `backend/eval/gold_v2/questions_v2.json`
(SHA-256 `9b91495f4eb5f04b9298799ef707fc84aca8074e119a94ff95c97568dc3f378f`) were committed together
and tagged `gold-v2-freeze` before any retrieval was run on the questions. After the freeze nothing in
either file changes. Any deviation from this plan is logged under "Deviations" with its date and reason.

## 1. Corpus and systems
- Corpus v2: 481 judgments (430 in_scope, 50 distractor, 1 bns_era). Build manifest:
  `backend/corpus/v2_build_manifest.json` (chunks.jsonl `d21eda4e…`, 5,156 chunks;
  chunks_headnote.jsonl `5054e09f…`, 6,544 chunks).
- Systems: BM25, BM25 + stopwords (production), MiniLM, BGE-M3, each with headnote exclude (body only)
  and include.
- Phrasings: IPC, BNS, plain.
- Runs: 4 systems x 2 headnote variants x 3 phrasings = 24.

## 2. Information needs and phrasings
- 30 needs in five families: PD (6, private defence), HOM (7, 299-301 and the Exceptions to 300),
  P304 (3), SENT (4, sentencing under 302 and 303), GEN (10, general murder-trial topics).
- Each need has a relevance rule for 2 and for 1; everything else is 0. The needs, rules and phrasings
  are in `questions_v2.json`.
- Written from legal concepts, without looking at any retrieval result. No case names. Plain phrasings
  contain no section numbers.
- IPC and BNS phrasings are rendered from one template and differ only in the citations. The one
  exception is S01: BNS 104 is not a mandatory death sentence, so S01 has no template and its BNS
  wording differs.
- Anti-copy check: see Appendix A.

## 3. IPC-BNS mapping
- From `backend/data/ipc_bns_mapping.csv` (SHA-256
  `35578bbca36169bd4a2777fd644144e2fd4807bdc9b18c43f4f7d392bfd2ca74`):
  - homicide: 299→100, 300→101, 301→102, 302→103(1), 303→104, 304→105
  - private defence: 96→34, 97→35, 99→37, 100→38, 102→40, 103→41, 104→42, 105→43
- Sub-provisions follow the CSV section rows:
  - Exceptions 1, 2 and 4 to 300 → Exceptions 1, 2 and 4 to 101
  - Explanation 2 to 299 → Explanation 2 to 100
  - clauses Firstly..Fourthly of 300 → clauses (a)..(d) of 101
  - Approved by the project owner. No source is recorded beyond the CSV.
- **Confirmed** mappings not in the CSV (deliberately kept out of it):
  - IPC 34 → BNS 3(5); Evidence Act 27 → proviso to BSA 23. Source: UP Police BNS-IPC comparative
    table, and the CAPT Bhopal correspondence tables (BNS-IPC and BSA-IEA).
  - IPC 149 → BNS 190; Evidence Act 32(1) → BSA 26(a). Source: the CAPT Bhopal correspondence tables.
  - Evidence Act 105 → BSA 108. Source: India Code BSA text.
  - The first part of BNS 105 has a five-year minimum term. Source: BNS 105 text.
- Pre-registered expectation: BNS numbers collide with IPC numbers in this pre-BNS corpus. BNS 100-106
  are IPC 100-106 (private defence), and BNS 34-44 include IPC 34 (common intention). BNS phrasings are
  expected to score lower than IPC phrasings, most of all for BM25, with collision cases in the top 5.

## 4. Dev/test split
- Seed 20261133 (validation `DEFAULT_SEED` 20261127 + 6). One `random.Random(seed)`, shared across
  families in the order PD, HOM, P304, SENT, GEN.
- In each family: ids sorted, then `rng.sample(ids, k)` with k = 1, 1, 1, 1, 2.
- Dev (6): PD03, H07, C01, M03, G01, G10. Test (24): all other needs.
- Dev needs may be used for tuning. Test needs are never used for tuning.

## 5. Pooling
- Each run retrieves 100 chunks (dense: `distance_threshold=None`; BM25: positive scores only). The
  chunks are collapsed to cases by first occurrence. `case_name` maps 1:1 to `doc_id` in v2.
- Pool per need: the union of the top 5 cases of all 24 runs. There is no deeper extension. Dev and
  test needs are both pooled and judged.
- If the pool exceeds 650 (need, case) rows, it is reported to the project owner before the judging
  sheet is built. Nothing changes automatically.
- The pool file (outside the repo) records the runs and ranks that retrieved each case. The judging
  sheet does not show them.
- Best chunk shown per (need, case): the chunk with the best rank in any run. Ties are broken by run
  order, then by `chunk_id`.

## 6. Judging
- Sheet: xlsx, one row per (need, case), grouped by need. Needs in seeded order, and cases in seeded
  order within each need (seed 20261133). System, rank and document type are hidden.
- Columns:
  - `row_id` (opaque), `need_id`, need description and relevance rule
  - case title, citation, year
  - headnote (truncated past 32,000 characters with a visible marker; the full text is available in a
    separate file), best chunk
  - `relevance_A` (0/1/2), `notes_A`, `needed_full_text_A`, `relevance_B`, `notes_B`
- Decision procedure:
  1. Does the judgment address the issue at all? If no, 0.
  2. Does the court decide the issue as part of the reasoning that leads to the outcome (not
     necessarily the only issue)? If yes, 2. Otherwise (recited, argued, discussed, or applied without
     contest), 1.
- Hypothetical examples, not from the corpus (H04):
  - 2: the court holds that Exception 4 fails because the accused attacked an unarmed man repeatedly.
  - 1: the trial court's reliance on Exception 4 is recited, and the appeal turns on identification.
  - 0: a poisoning case decided on circumstantial evidence.
- Annotators: Venkatesh and Naman (not legally trained) split the needs. Both judge the first 3 test
  needs in sheet order, to measure their mutual agreement. A blank relevance cell is an error, not 0.

## 7. Expert agreement
- A law-trained annotator re-judges 100 rows from test needs only.
- Sampling: seed 20261134. Rows are allocated across needs in proportion to their pool sizes (largest
  remainder), then drawn at random within each need.
- Reported: Cohen's kappa on the strict label (2 vs below 2) and linear-weighted kappa on 0/1/2, each
  with a bootstrap CI and the prevalence.
- A strict kappa below 0.60 is flagged in the findings. The first annotator's labels remain the gold
  labels.

## 8. Scoring (test needs only)
- A need with zero strict-relevant (2) cases after judging is excluded from scoring and reported.
- Fully judged at depth 5:
  - graded nDCG@5: DCG = sum over ranks i of rel_i / log2(i + 1), with gains 0/1/2. The ideal ranking
    is built from all judged cases of the need.
  - strict P@5 (rel = 2); lenient P@5 (rel >= 1)
  - MRR@5 (strict)
  - recall@5 against the pool (strict)
  - distractors in the top 5
- Beyond depth 5 (nDCG@10, recall@10): reported only as partially judged, with judged@10. Unjudged
  cases count as 0.
- **Primary comparison:** BGE-M3 minus BM25 + stopwords; headnote exclude; IPC phrasing; mean graded
  nDCG@5 over the test needs.
  - 95% paired bootstrap CI: 10,000 resamples, seed 20261133.
  - Two-sided paired sign-flip permutation test: 100,000 flips, seed 20261133, alpha 0.05.
- **Secondary comparisons** (exploratory; Holm-adjusted as one family):
  - strict P@5, MRR@5 and lenient P@5 for the primary pair
  - headnote include vs exclude, per system
  - IPC vs BNS phrasing, per system (collision pre-registered in section 3)
  - plain vs IPC phrasing, per system
  - plain BM25 vs BM25 + stopwords
- **Descriptive only:**
  - distractors in the top 5
  - dev-need scores
  - MiniLM truncation caveat: MiniLM truncates at 256 wordpiece tokens. 97.3% (exclude) and 97.7%
    (include) of chunks are truncated, and about 41% of tokens are seen. BGE-M3 sees whole chunks.

## 9. Known limitations
- Relevance is judged by non-lawyers.
- The pool is the union of the systems being compared, so recall is relative to the pool.
- 24 test needs give wide confidence intervals.
- The include variant indexes reporter headnotes, which are also shown to the judges.
- Pool depth 5 leaves deeper ranks unjudged.

## Outputs
- Outside the repo until committed deliberately: `~/.cache/legal-research/gold_v2/` (pool_v2.json,
  judging_sheet_v2.xlsx, kappa_sample_v2.xlsx, the returned label sheets).
- To be committed later: qrels_v2.csv, `backend/eval/results/retrieval_v2.json`,
  `backend/eval/retrieval_v2_findings.md`.

## Appendix A: anti-copy check

Method:
- Tokens: lowercase `[a-z0-9]+`, the same as the BM25 tokenizer.
- Every phrasing in `questions_v2.json` was compared with every chunk of both v2 chunk files (5,156
  exclude, 6,544 include).
- Reported: each maximal span of 6 or more tokens shared with any chunk.
- Counts are chunks / documents containing the span.

Result: 57 spans in 31 of the 90 phrasings. The longest (12 tokens) is the wording of clause Thirdly of
Section 300. No span is copied judgment wording. Every span is statute text, a citation, or generic
phrasing, and all are kept.

| Need | Phrasing | Tokens | Exclude | Include | Shared span | Disposition |
|---|---|---|---|---|---|---|
| C01 | ipc | 6 | 10 / 6 | 0 / 0 | part ii of section 304 ipc | citation, kept |
| C01 | ipc | 7 | 0 / 0 | 1 / 1 | part ii of section 304 ipc and | citation, kept |
| C02 | bns | 7 | 12 / 7 | 14 / 7 | to culpable homicide not amounting to murder | statute text, kept |
| C02 | bns | 8 | 5 / 5 | 10 / 5 | culpable homicide not amounting to murder under section | statute text, kept |
| C02 | ipc | 7 | 12 / 7 | 14 / 7 | to culpable homicide not amounting to murder | statute text, kept |
| C02 | ipc | 10 | 2 / 2 | 3 / 2 | culpable homicide not amounting to murder under section 304 ipc | statute text and citation, kept |
| C02 | plain | 9 | 0 / 0 | 1 / 1 | lesser offence of culpable homicide not amounting to murder | statute text, kept |
| C02 | plain | 8 | 12 / 9 | 0 / 0 | offence of culpable homicide not amounting to murder | statute text, kept |
| C02 | plain | 8 | 1 / 1 | 1 / 1 | of culpable homicide not amounting to murder and | statute text, kept |
| C03 | bns | 7 | 11 / 9 | 12 / 11 | for culpable homicide not amounting to murder | statute text, kept |
| C03 | bns | 8 | 5 / 5 | 10 / 5 | culpable homicide not amounting to murder under section | statute text, kept |
| C03 | ipc | 7 | 11 / 9 | 12 / 11 | for culpable homicide not amounting to murder | statute text, kept |
| C03 | ipc | 11 | 2 / 2 | 3 / 2 | culpable homicide not amounting to murder under section 304 ipc and | statute text and citation, kept |
| G02 | bns | 9 | 1 / 1 | 1 / 1 | that the accused was last seen with the deceased | generic, kept |
| G02 | ipc | 9 | 1 / 1 | 1 / 1 | that the accused was last seen with the deceased | generic, kept |
| G02 | plain | 6 | 3 / 3 | 3 / 3 | the fact that the accused was | generic, kept |
| G02 | plain | 6 | 2 / 1 | 2 / 1 | the last person seen with the | generic, kept |
| G03 | ipc | 6 | 0 / 0 | 1 / 1 | a dying declaration under section 32 | citation, kept |
| G03 | ipc | 7 | 1 / 1 | 1 / 1 | section 32 1 of the evidence act | citation, kept |
| G05 | ipc | 7 | 28 / 18 | 42 / 18 | under section 27 of the evidence act | citation, kept |
| G07 | ipc | 8 | 1 / 1 | 1 / 1 | murder under section 302 read with section 34 | citation, kept |
| G07 | ipc | 8 | 50 / 38 | 69 / 43 | under section 302 read with section 34 ipc | citation, kept |
| G08 | bns | 6 | 3 / 3 | 3 / 3 | are members of an unlawful assembly | statute text, kept |
| G08 | bns | 6 | 1 / 1 | 1 / 1 | of an unlawful assembly liable for | generic, kept |
| G08 | ipc | 6 | 3 / 3 | 3 / 3 | are members of an unlawful assembly | statute text, kept |
| G08 | ipc | 6 | 1 / 1 | 1 / 1 | of an unlawful assembly liable for | generic, kept |
| G08 | ipc | 8 | 1 / 1 | 1 / 1 | murder under section 302 read with section 149 | citation, kept |
| G08 | ipc | 9 | 7 / 6 | 11 / 6 | under section 302 read with section 149 ipc and | citation, kept |
| H01 | ipc | 6 | 1 / 1 | 2 / 2 | ipc on the basis of the | generic, kept |
| H02 | bns | 12 | 15 / 13 | 25 / 13 | bodily injury sufficient in the ordinary course of nature to cause death | statute text, kept |
| H02 | ipc | 12 | 15 / 13 | 25 / 13 | bodily injury sufficient in the ordinary course of nature to cause death | statute text, kept |
| H02 | ipc | 7 | 10 / 10 | 15 / 11 | under clause thirdly of section 300 ipc | citation, kept |
| H02 | ipc | 7 | 3 / 2 | 2 / 2 | clause thirdly of section 300 ipc and | citation, kept |
| H03 | ipc | 6 | 4 / 2 | 3 / 2 | under exception 1 to section 300 | citation, kept |
| H03 | ipc | 6 | 1 / 1 | 4 / 2 | exception 1 to section 300 ipc | citation, kept |
| H04 | bns | 6 | 1 / 1 | 1 / 1 | in a sudden fight without premeditation | statute text, kept |
| H04 | bns | 11 | 52 / 33 | 61 / 35 | taken undue advantage or acted in a cruel or unusual manner | statute text, kept |
| H04 | ipc | 6 | 66 / 41 | 97 / 42 | exception 4 to section 300 ipc | citation, kept |
| H04 | ipc | 6 | 1 / 1 | 1 / 1 | in a sudden fight without premeditation | statute text, kept |
| H04 | ipc | 11 | 52 / 33 | 61 / 35 | taken undue advantage or acted in a cruel or unusual manner | statute text, kept |
| H05 | bns | 6 | 2 / 2 | 3 / 2 | an act so imminently dangerous that | statute text, kept |
| H05 | ipc | 6 | 2 / 2 | 3 / 2 | an act so imminently dangerous that | statute text, kept |
| H05 | ipc | 6 | 1 / 1 | 1 / 1 | under clause fourthly of section 300 | citation, kept |
| M01 | ipc | 6 | 5 / 3 | 4 / 3 | murder under section 302 ipc and | citation, kept |
| M02 | ipc | 6 | 1 / 1 | 1 / 1 | sentence for murder under section 302 | citation, kept |
| PD01 | bns | 7 | 1 / 1 | 2 / 1 | while exercising the right of private defence | generic, kept |
| PD01 | ipc | 7 | 1 / 1 | 2 / 1 | while exercising the right of private defence | generic, kept |
| PD01 | ipc | 7 | 3 / 2 | 8 / 2 | under exception 2 to section 300 ipc | citation, kept |
| PD02 | ipc | 7 | 1 / 1 | 1 / 1 | section 105 of the evidence act and | citation, kept |
| PD03 | bns | 8 | 21 / 16 | 23 / 16 | the right of private defence of the body | statute text, kept |
| PD03 | bns | 6 | 10 / 7 | 17 / 8 | apprehension of death or grievous hurt | statute text, kept |
| PD03 | ipc | 8 | 21 / 16 | 23 / 16 | the right of private defence of the body | statute text, kept |
| PD03 | ipc | 6 | 10 / 7 | 17 / 8 | apprehension of death or grievous hurt | statute text, kept |
| PD04 | bns | 6 | 4 / 4 | 7 / 5 | claim the right of private defence | generic, kept |
| PD04 | bns | 7 | 1 / 1 | 1 / 1 | the right of private defence and when | generic, kept |
| PD04 | ipc | 6 | 4 / 4 | 7 / 5 | claim the right of private defence | generic, kept |
| PD04 | ipc | 7 | 1 / 1 | 1 / 1 | the right of private defence and when | generic, kept |

Before the freeze, three phrasings were reworded to remove judge-made or generic spans: H02 IPC/BNS
("intention to cause that particular injury"), PD06 IPC/BNS ("when the prosecution fails to explain")
and H05 plain ("there was no intention to kill"). H07 now cites Explanation 2 to Section 299 / 100,
which removed its earlier span "for culpable homicide under section 299".

## Deviations
- 2026-11-29: Source note (no rule change): Exceptions 1, 2, 4 to s.300 -> Exceptions to BNS 101; Explanation 2 to s.299 -> Explanation 2 to BNS 100; clauses Firstly-Fourthly -> BNS 101(a)-(d), per the BNS text (India Code).
- 2026-11-29: The pool has 1,000 rows (240 dev, 760 test), above the 650 limit. Only the 24 test needs are judged now, with the pre-registered top-5 pool unchanged. Dev needs are not judged because no tuning is done; no dev result is reported unless they are judged later. Decided from row counts only, before any judging.
- 2026-11-30: Only 9 of the 24 test needs were judged: PD05, PD04 and H01 (shared), H02, G04 and H03 (Venkatesh), H04, M02 and S01 (Naman). The other 15 test needs and the 6 dev needs are unjudged and not reported. Scores are computed on this declared subset only (`score_gold_v2.py --needs`), and every result file records it.
- 2026-11-30: For the 6 non-shared judged needs (H02, G04, H03, H04, M02, S01), Claude drafted grades and the assigned judge re-judged every row, with their own grade final (Venkatesh changed 13 of 70, Naman 1 of 59). The 3 shared needs (PD05, PD04, H01) were judged independently with no drafts, for kappa.
- 2026-11-30: Section 8 does not say which phrasing, headnote variant and metric the secondary comparisons hold fixed. They are held at the primary setting: headnote exclude, IPC phrasing, graded nDCG@5 (except the three primary-pair metric comparisons, which vary the metric). Decided before any scoring.
- 2026-11-30: Additional analysis, not pre-registered: BNS->IPC query translation evaluated on the 9 judged needs and top-5 overlap on all 30 needs (`backend/eval/evaluate_translation_v2.py`; existing adjudicated grades only, unjudged cases count as 0, no change to the pre-registered results).
- 2026-11-30: Source note (no rule or data change): the SHA-256 of `backend/data/ipc_bns_mapping.csv` recorded in section 3 (`35578bbca36169bd4a2777fd644144e2fd4807bdc9b18c43f4f7d392bfd2ca74`) was taken from a Windows working copy with CRLF line endings. The committed file (LF, per `.gitattributes`) has SHA-256 `7fc31f5bf6f4887c496ba5aa58ff8a2fd686af56626b930bc1ebff832a42bea4`. The content is identical and unchanged: the committed file with CRLF line endings hashes to the recorded value.
