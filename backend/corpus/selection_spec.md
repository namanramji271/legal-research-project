# Corpus v2 selection: pre-registered specification

Status: pre-registered. This file is committed before `selection.py select`
is ever run. Any later change to a rule below is a new pre-registration with
its own commit, and the selection summary records the commit SHA of this file
and of `selection.py` that produced it.

Implementation: `backend/corpus/selection.py`. Tests:
`backend/tests/test_corpus_selection.py` (synthetic data only).

## Purpose

Choose about 500 Supreme Court judgments for the corpus v2 retrieval index:
in-scope judgments with every section group represented, distractors that
mention no in-scope section, and the BNS-era judgments that exist. The
selection is NOT natural prevalence (see Weights).

## Inputs

All read from the work dir (default `~/.cache/legal-research/sc_v2`), never
from `backend/data/`:

- `candidates.jsonl` (census.py: headnote pre-filter candidates),
- `text/<doc_id>.json` (pdf_pipeline.py: extracted headnote and body),
- `pdf_manifest.jsonl` (failed, missing and extraction_failed PDFs),
- `non_candidates.jsonl` (sampler era pool sizes, for the summary),
- the criminal non-candidate sample grown to n = 240
  (`noncandidate_sample_criminal_seed20261126_n240.json`, built with
  `sample_noncandidates.py --pool criminal --n 240 --include <the n = 100 sample>`,
  then downloaded and extracted with `pdf_pipeline.py --ids-file`),
- `backend/corpus/dev_docs.json` (development documents),
- the committed validation evidence (`validation_evidence/`, doc_ids only) for
  the overlap report.

## Seed and randomness

Seed **20261132** (validation base seed 20261127 + 5; +1 calibration, +2 human
subset, +3 the other-30 sheet, +4 split-only validation).

**Every stage, including the BNS-era cap and the distractor stage, uses a
fresh `random.Random(20261132)`.** Within a stage the eligible documents are
sorted by doc_id and then shuffled with that stage's generator. Stages that
add "until a target is reached" walk the shuffled list in order and stop as
soon as the target is met. Nothing depends on file order or dict order: the
same inputs and seed give a byte-identical output.

## Pool

A document is in the pool when all of these hold:

1. it is a headnote pre-filter candidate with extracted text (not a failed,
   missing or extraction_failed PDF; the record has no `error`);
2. its `split_method` is a validated clean split: `jurisdiction+delivered`,
   `jurisdiction+heading` (validation.py, FULL_SPLITS) or
   `jurisdiction+digital_heading` (split_validation.py, accepted). Excluded:
   `jurisdiction` only, `delivered`, `none`;
3. it passes the PRIMARY inclusion rule unchanged
   (`ipc_detect.include_sections` defaults: some in-scope section has at
   least 2 accepted body mentions, or a headnote mention plus at least 1
   explicit body mention);
4. it is not a development document (`dev_docs.json`).

At registration the pool has 2,475 documents before and **2,438** after the
dev exclusion.

`ipc_detect.py` and the inclusion rule are not changed by this selection.

## Section groups and plain 304

Groups, as in `prefilter.section_group`: `private_defence` (96-106), `303`,
`299-301`, `304`, `302`. A document belongs to every group it passes.

`ipc_detect` reads `304A` and `304B` as 304 (its number pattern takes the
digits only). For the selection, a 304 mention is **plain** when its
reference contains a bare `304` that is not followed by an `A` or `B`
suffix (`304A`, `304-A`, `304 A`, `304(B)` are not plain), or a range that
covers 304 strictly inside it (`300 to 306`). `304 Part II` is plain. The
inclusion rule is then re-applied with the non-plain 304 mentions removed;
304 is a **plain-304** group of the document when it still passes.
Only the 304 mentions are filtered, so no other section changes.

- The `groups` column writes `304` only for plain-304. A document whose 304
  passes the primary rule only through 304A/304B mentions gets `304AB`
  instead, so it is never labelled 304.
- A document that passes the inclusion rule **only** through 304A/304B
  mentions cannot pass private defence, 303, 299-301, plain 304 or 302
  (otherwise it would pass without them). Its groups are `304AB` alone, so
  **it is in the pool but eligible for no stage**. At registration there are
  75 such pool documents; `count` reports the number and confirms that none
  of them has a stage group. None of the 60 validation and calibration
  documents is among them, so their inclusion precision is unvalidated.

## Types and order

Each selected document has exactly one `type`, assigned in this order:

1. `bns_era`, then
2. `in_scope` (stages 1-4), then
3. `distractor`.

### Stage 0: BNS-era (type `bns_era`, tier `bns_era`)

All eligible documents, up to 20 (if more than 20, the first 20 of the
seeded shuffle). Eligible: extracted candidate, year 2024 or later, clean
split, not a dev document, and at least one section 100-106 reference
attributed to the BNS. BNS-era documents are removed from the in-scope pool
before stage 1, even when they also pass the IPC rule.

Detection (`selection.bns_sections`): the same references and the same
attribution logic as `ipc_detect` (a code named right after the reference,
else the nearest code named before it in the same sentence), applied to
headnote and body. A section counts only when the attributed code is the BNS
(`BNS`, `B.N.S.`, `Bharatiya Nyaya Sanhita`, `Nyaya Sanhita`), not the BNSS
or another code. `ipc_detect.detect` rejects these references as
`other_code_*` but does not record the code, so it cannot be reused
directly; `ipc_detect.py` is not changed.

Limit: only pre-filter candidates have extracted text, so 2024+
non-candidates are never checked. The pre-filter keywords are murder,
culpable homicide, homicide, private/self defence and right of defence, plus
an IPC/Penal Code name with an in-scope section; BNS / Nyaya Sanhita is not a
keyword (it appears only as a code that rejects a section number). At
registration 2 documents qualify and 1 of them is a dev document, so the
type is expected to hold **1** document.

### In-scope target: 430 documents

1. **Stage 1** (tier `stage1_rare`): ALL pool documents that pass
   `private_defence` or `303`.
2. **Stage 2** (tier `stage2_299-301`): from the unselected pool documents
   that pass `299-301`, add documents until at least **80** selected
   documents pass `299-301`.
3. **Stage 3** (tier `stage3_304`): from the unselected pool documents that
   pass **plain-304**, add documents until at least **120** selected
   documents pass plain-304. 304A/304B-only documents neither count nor are
   drawn.
4. **Stage 4** (tier `stage4_302`): from the unselected pool documents that
   pass `302`, take the first `430 - selected` of the shuffle.

A document counts under every group it passes (a stage-2 document that also
passes plain-304 counts towards the stage-3 target).

Stops (the command writes nothing and reports why):

- the selected count exceeds 430 after stage 1, 2 or 3 (no trimming);
- a stage's eligible documents run out before its target is reached
  (stage 2, 3 or 4).

Expected at registration: stage 1 = 69 (60 private defence, 9 for 303, none
both), stage 2 about 62, stage 3 about 44 (91 at most), stages 1-3 about 175
(222 at most), stage 4 about 255.

### Distractors: 50 documents (type and tier `distractor`)

Source: the criminal non-candidate sample (n = 240, see Inputs). A sampled
document survives when its text exists without `error`, its split is clean,
it is not a dev document, and the full-text detector finds no accepted
in-scope mention in body or headnote (`ipc_detect.summarise`: empty
`body_counts` and `headnote_counts`; the test `screen_noncandidates.py`
uses).

Era matching. Eras: 1950-1979, 1980-1999, 2000-2009, 2010-2026. The era
targets are 50 x the era shares of the 430 selected in-scope documents (as
realised by stages 1-4), rounded by largest remainder (ties to the earlier
era). For each era in order: sort its survivors by doc_id, shuffle with the
stage's generator (one fresh generator for the whole distractor stage), take
the target.

Short era rule: an era with fewer survivors than its target is taken whole.
If the total shortfall is **at most 5**, it is filled from the nearest era
that still has unused survivors (by era distance; on a tie the more recent
era), taking that era's next documents in shuffled order. If the total
shortfall is **more than 5**, or the fill runs out, the command stops and
writes nothing. The summary records target and actual per era.

## Output

`select --out-dir <dir outside the repository>` writes two files and refuses
to run if either exists, if the directory is inside the repository, or if
`selection_spec.md` or `selection.py` has uncommitted changes:

- `selected_500.csv`: `doc_id, tier, groups, year, est_chunks_words, type`.
  About 481 rows (430 + 50 + 1). Rows are ordered by type, tier, doc_id.
  `groups` is `;`-separated in the order private_defence, 303, 299-301, 304,
  302, 304AB (empty for distractors).
  `est_chunks_words = max(1, ceil((body_words - 50) / 450))`, body only (the
  default `CORPUS_HEADNOTE=exclude`). **It is a whitespace estimate, not the
  real chunk count.** The token chunker (`build_embeddings.chunk_text`, 500
  whitespace tokens, 50 overlap) cuts at sentence and paragraph boundaries
  before a unit would overflow, so real chunks average about 416 words and
  the real count is slightly higher (registration pool: estimate mean 10.29,
  chunker mean 10.7; both medians 8).
- `selection_summary.json`: seed; spec and selection.py commit SHAs, HEAD,
  whether the working tree was clean; SHA-256 of every input file; pool
  counts; per stage the eligible population, the number added, the sampling
  fraction and the group counts after the stage; the 304A/B-only count; the
  BNS-era count and sections; distractor sampler pool size, sampled,
  survivors, target and actual per era; the era and year distribution of the
  selection; overlaps with the 55 validation, 5 calibration and 40
  split-validation documents (counts and doc_ids); the section-level
  precision table below.

No judgment text and no labels are written.

`export-ids --from <selected_500.csv> --out <path>` writes `doc_id, type,
tier` only and refuses to overwrite. The committed copy
(`backend/corpus/selection/selected_500_ids.csv`) is made only after the
project owner approves the reviewed list.

## Weights

Stage 1 and BNS-era take every eligible document (fraction 1). Stages 2-4
and the distractors are random within their eligible sets; the summary gives
each stage's population and fraction. These are approximate inclusion
weights: a document eligible for several stages had several chances, so its
inclusion probability is not its tier's fraction alone. Corpus-level
statistics must be weighted or reported per tier.

## Overlap policy

The 55 validation, 5 calibration and 40 split-validation documents are not
excluded (removing them would remove a non-random set; their labels are
useful). Overlaps are reported. At registration the pool holds 35 of the 55,
3 of the 5 and 36 of the 40; stage 1 holds 2 of the 55 and 1 calibration
document for certain; about 8 of the 60 and about 5 of the 40 are expected.

## Known biases

1. Group labels are detector groups. Section-level precision on the 55
   (main analysis, adjudicated gold, `validation_report_55.md`):

   | Group | TP | FP | Precision [95% Wilson] |
   | --- | ---: | ---: | --- |
   | private_defence | 8 | 5 | 0.615 [0.355, 0.823] |
   | 299-301 | 2 | 2 | 0.5 [0.15, 0.85] |
   | 302 | 38 | 3 | 0.927 [0.806, 0.975] |
   | 303 | 0 | 1 | 0.0 [0.0, 0.794] |
   | 304 | 5 | 3 | 0.625 [0.306, 0.863] |

   A quota on a group is a quota on the detector's group, not on judgments
   where that section is at issue. The section-level gold of the 25
   adjudicated documents (`sections_at_issue`) is not covered by the
   adjudication log.
2. 304A/304B: 75 pool documents pass only through them (eligible for no
   stage); the plain-304 rule keeps them out of the stage-3 count.
3. The headnote clause (headnote mention + 1 explicit body mention) admits a
   section that is only recited in the headnote, which inflates multi-group
   membership. Headnotes are present in about 100% of documents in every
   decade, so it does not skew eras.
4. The pool exists only through the headnote pre-filter; judgments whose
   excerpt lacks the keywords are never candidates.
5. Excluding dev documents and weak splits leaves a slightly cleaner pool
   than the population.
6. Rare groups are taken whole and quotas are set, so the selection is not
   natural prevalence (see Weights).
7. Documents without 302 can enter only through stages 1-3.
8. Distractors come only from clean-split criminal non-candidates; the era
   rule bounds, but does not remove, an era mismatch.

Expected in-scope eras at registration: 1950-79 about 5.4%, 1980-99 about
13.2%, 2000-09 about 38.3%, 2010-26 about 43.1%; about 20 documents from 2024
onwards.
