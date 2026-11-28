# Corpus v2 selection: distractor keyword check

Read-only check, made after the pre-registered selection was drawn. The
selection was not changed.

- Selection: `selected_500.csv` (kept outside the repository), SHA-256
  `bf695e240b8ef69860119a00b71e8cb93d4859032e4e799811a81808cb3d8e22`.
  Committed ids: `selected_500_ids.csv` (doc_id, type, tier), SHA-256
  `127d9f75bb29b7d4057d4bc5aa10f9297780fb5c6649942524719c23ae1e8a07`.
- Spec: `backend/corpus/selection_spec.md`, commit `f3f1cfe`.
- `selection.py`: commit `5f82d8f`.

## Check

The extracted body of each of the 50 distractors was searched,
case-insensitively, for `murder` (with its forms), `culpable homicide` and
`private defence` / `private defense`.

- 7 of 50 contain "murder".
- None contains "culpable homicide" or "private defence".

| doc_id | Hits | Context |
| --- | ---: | --- |
| 1969_2_104_112 | 1 | example in an evidence discussion ("if in a trial for murder he says…") |
| 1983_2_61_158 | 1 | background: a report relating to the murder of L.N. Mishra |
| 2005_1_450_455 | 1 | weapon reasoning ("no such thing as a regular or earmarked weapon for committing murder or… a hurt") |
| 2011_9_680_688 | 3 | the appellant had been convicted for murdering a sex worker (see below) |
| 2024_5_1011_1037 | 7 | training camps where members were taught to "attack, assault, maim and murder" |
| 2025_5_627_652 | 1 | a quoted precedent ("one of the circumstances in an offence of murder") |
| S_1988_2_611_622 | 8 | the respondent "was tried for the murder of Keshav Kumar" (see below) |

## The two candidates read

The headnote and the start of the body of both were read from the extracted
text.

- **S_1988_2_611_622** (State of U.P. v. Anil Singh, 1988). This is a murder
  appeal with the offence at issue: the State appeals against a High Court
  acquittal of murder, and the appeal is allowed. The text cites no IPC section
  number anywhere. The only section references are CrPC 82/83, which are
  correctly rejected. So neither the headnote pre-filter (the listing excerpt
  stops before "tried for the murder") nor the section-based inclusion rule
  can catch it.
- **2011_9_680_688** (Budhadev Karmaskar v. State of West Bengal, 2011). This
  is a PIL follow-up order on the rehabilitation of sex workers. The murder
  appeal was dismissed in an earlier order (14 February 2011), so here murder
  is background only. The text has no section reference of any kind.

## Result

1 of the 50 distractors (S_1988_2_611_622) is an in-scope judgment. It is
kept, as pre-registered (no swaps). It must be disclosed wherever the
distractor set is reported, and marked relevant if it is retrieved during gold
labelling.

Side note: in S_1988_2_611_622, "Cr. Penal Code" matches the IPC-name pattern,
so `names_ipc` is true. The document has no in-scope section numbers, so this
has no effect. The detector is unchanged.
