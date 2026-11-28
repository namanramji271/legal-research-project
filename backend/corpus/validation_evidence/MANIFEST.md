# Validation evidence: manifest

Hand labels, LLM labels, adjudication log and reports for the corpus v2
validation (`backend/corpus/validation.py`) and the split-only validation
(`backend/corpus/split_validation.py`). The originals stay outside the repo and
were not modified.

Derivation of the label CSVs: read as UTF-8 (BOM accepted); keep only the
listed columns, in the listed order; keep every row in source order; values
verbatim (no stripping or case change); written as UTF-8 without BOM, LF line
endings. Files marked "copy" are byte-identical to the original. This
directory is `-text` in `.gitattributes`, so Git stores these bytes exactly.

Dropped columns hold sheet metadata or judgment text (`body_starts_with`, which
carries Excel mojibake in some originals), the LLM's `reason`, and the unscored
`passing_sections`.

Not committed: `validation_key.json`, `split_validation_key.json`, the extracted
texts and every other file in the work dir or the labels folder.

| File | Source | Rows | Original SHA-256 | Committed SHA-256 | Columns kept | Columns dropped |
| --- | --- | ---: | --- | --- | --- | --- |
| `calibration_labels.csv` | `~/OneDrive/Documents/validation_labels/calibration_sheet_labelled.csv` | 5 | `4dcf7ea5eed67801e2a888574beb661abbf819223a0dcd328e34c958e13b9eb5` | `7b3871aac06ba17129eb47383bd88d4d1f2923f885c25622a5dd2cc6872aa151` | doc_id, in_scope, section_as_charge, sections_at_issue, split_correct, notes | item, title, citation, pdf_url, body_starts_with, passing_sections |
| `human_25_blind.csv` | `~/OneDrive/Documents/validation_labels/validation_sheet_human_25_labelled.csv` | 25 | `caa231c382d85dd35183e3bb99b2c5ed2b5bb2679ed5f6d7c80f3329f5f1d188` | `53526ad88f7987f331e9fe1184cde2f30107025e77763306086f079ead486284` | doc_id, in_scope, section_as_charge, sections_at_issue, split_correct, notes | item, title, citation, pdf_url, body_starts_with, passing_sections |
| `human_30_blind.csv` | `~/OneDrive/Documents/validation_labels/validation_sheet_human_30_labelled.csv` | 30 | `864aac735f1c0e13506ebd87530c4ee3d80f639a1b8fd82ce57e14967ebd5284` | `f138146498fe64abc85bc41bfb2c7c3f9c4260b47601419c0ac5a5cd539098d0` | doc_id, in_scope, section_as_charge, sections_at_issue, split_correct, notes | item, title, citation, pdf_url, body_starts_with |
| `adjudicated_25.csv` | `~/OneDrive/Documents/validation_labels/adjudicated_25.csv` | 25 | `a4aba3bc36cc407431720878913821b55e711b1a8003221b77522f6bb56f731e` | `cd8913f54eefc5a36eac526fbbd2e0a135052f5d90c4585be3a3177f3581133d` | doc_id, in_scope, section_as_charge, sections_at_issue, split_correct, notes | item, title, citation, pdf_url, body_starts_with, passing_sections |
| `split_labels_40.csv` | `~/OneDrive/Documents/validation_labels/split_validation_sheet_labelled.csv` | 40 | `389a17962c34cfc3fcb7e564ce39f414ba0a40153c8a6fb1cff7d40d68552dcf` | `73282cdf9511caca7ede521f58a206caf46aab329b61e81bf52e54b9c2573217` | doc_id, split_correct, notes | item, title, pdf_url, body_starts_with |
| `llm_labels_55.csv` | `~/.cache/legal-research/sc_v2/validation/validation_sheet_LLM.csv` | 55 | `eeb4415a0dd91cde05809dd980c45967ef4374d95002a9dab818d46d643b6a15` | `cd37232dcaf1c0c49714d54f04b09f49a9f681079fcf39e0d75302a2c7dfe0d7` | doc_id, in_scope, section_as_charge, sections_at_issue, split_correct, notes | item, title, citation, pdf_url, body_starts_with, passing_sections, reason |
| `adjudication_log.csv` | `~/OneDrive/Documents/validation_labels/adjudication_log.csv` | copy | `0ff368fe946b5b85d759118a68f2ef690781b1701efe55be26a591e8da51c8b6` | `0ff368fe946b5b85d759118a68f2ef690781b1701efe55be26a591e8da51c8b6` | all (copy) | none |
| `validation_report_25.md` | `~/OneDrive/Documents/validation_labels/validation_report_25.md` | copy | `21cd883ccd4ca9a9f26936b7baaad0a290193703c456502d397c7173abcaf5c0` | `21cd883ccd4ca9a9f26936b7baaad0a290193703c456502d397c7173abcaf5c0` | all (copy) | none |
| `validation_report_55.md` | `~/OneDrive/Documents/validation_labels/validation_report_55.md` | copy | `f7436a1616cc9ad46473101a83e6fb6b09c31d83e1f683b2b716f6f9c9768ee0` | `f7436a1616cc9ad46473101a83e6fb6b09c31d83e1f683b2b716f6f9c9768ee0` | all (copy) | none |
| `split_validation_report.md` | `~/OneDrive/Documents/validation_labels/split_validation_report.md` | copy | `99da80e35c0ae35155e1ff2b1a063e1a1bfaedf3decd1771e7e71efa6bcc1b3a` | `99da80e35c0ae35155e1ff2b1a063e1a1bfaedf3decd1771e7e71efa6bcc1b3a` | all (copy) | none |
| `gold_amendments.md` | `~/OneDrive/Documents/validation_labels/gold_amendments.md` | copy | `c210107a9f21266cd421ab8d9834951657a727718d81a3139fc314b498da0abc` | `c210107a9f21266cd421ab8d9834951657a727718d81a3139fc314b498da0abc` | all (copy) | none |
