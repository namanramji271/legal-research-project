# Gold label amendments (split_correct)

Date: 2026-11-28
Checked by: venkatesh, a non-legal annotator, against the PDFs. The question is about page layout, not law.

## Amendment

| doc_id | stratum | field | from | to |
| --- | --- | --- | --- | --- |
| 1991_1_88_97 | explicit | split_correct | no | yes |
| S_2004_4_464_469 | explicit | split_correct | no | yes |

Reason: the PDF of each document has no author or judge line. The text goes
from the counsel list straight to "The following Order of the Court was
delivered", so the body starts at the right place and the split is correct.
The two "no" labels came from an unclear guideline: it only said "normally
the authoring judge's name" and did not cover an order of the whole court
with no named author.

Guideline change: one sentence about unauthored orders was added to the
"Split check" section of `backend/corpus/annotation_guideline.md` (commit
b0770f6 on fix/digital-scr-split). It was added **after** the 55 were
labelled, so all 55 were labelled under the earlier wording.

The gold files themselves are unchanged (`adjudicated_25.csv`,
`validation_sheet_human_30_labelled.csv`). So is `validation.py`.

## Split accuracy over the 55

Stratified percentile bootstrap, 10,000 resamples, seed 20261127 (the same as the report):

| | accuracy | 95% CI |
| --- | --- | --- |
| As labelled (reported) | 0.8545 | [0.7818, 0.9091] |
| With the 2 relabelled yes | 0.8909 | [0.8545, 0.9455] |
