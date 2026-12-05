"""Offline check of the judgment reader's splitter and chunk mapping on the active corpus (v2).

Run locally (needs backend/data, so not in CI), from the repository root:
    backend/venv/Scripts/python.exe backend/scripts/check_judgment_reader.py
    backend/venv/Scripts/python.exe backend/scripts/check_judgment_reader.py --show DOC_ID [--paras 6]

Read-only: judgments come through documents.py's loader, chunks through corpus.v2_records; nothing
is written. Reports court-numbered / parts / failed judgments, separate opinions, OCR gaps, page
markers, a sample of the header lines hidden from the display and of margin letters stripped, and
maps every chunk (in chunk order) and a sample of claim-style excerpts to paragraphs.
Exit 1 when any judgment fails to split or any chunk cannot be mapped.
"""

from __future__ import annotations

import argparse
import random
import sys
import time
from collections import Counter
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402
import judgment_reader as jr  # noqa: E402


def _records() -> list[dict]:
    import documents  # the app's own loader (config.corpus_paths().judgments)

    return list(documents._load_judgments_index().values())


def _chunks() -> list[dict]:
    from corpus.v2_records import read_chunks

    return read_chunks(config.corpus_paths().chunks)


def _problems(record: dict, split: jr.SplitJudgment) -> list[str]:
    """Invariants: blocks tile the raw text, every block has text, keys are unique."""
    raw = record["full_text"]
    paras = split.paragraphs
    found = []
    if not paras:
        return ["no paragraphs"]
    if paras[0].raw_from != 0 or paras[-1].raw_to != len(raw):
        found.append("blocks do not cover the text")
    if any(a.raw_to != b.raw_from for a, b in zip(paras, paras[1:])):
        found.append("blocks are not contiguous")
    if any(not p.text for p in paras):
        found.append("empty block")
    if len({p.key for p in paras}) != len(paras):
        found.append("duplicate keys")
    return found


def show(record: dict, split: jr.SplitJudgment, limit: int) -> None:
    print(f"== {record['doc_id']}  {record['citation']}  numbering={split.numbering} "
          f"opinions={split.opinions} paragraphs={len(split.paragraphs)} pages={split.page_range} "
          f"markers={len(split.page_markers)}")
    picks = split.paragraphs if limit <= 0 else split.paragraphs[:limit]
    for p in picks:
        pin = jr.pinpoint(record["citation"], p, split.opinions)
        text = p.text if len(p.text) <= 260 else p.text[:180] + " ... " + p.text[-70:]
        print(f"-- [{p.key}] {pin}  (pages {p.page_from}-{p.page_to}, {len(p.text)} chars)\n   {text}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--show", action="append", default=[], help="print a judgment's paragraphs")
    parser.add_argument("--paras", type=int, default=0, help="with --show: first N paragraphs (0 = all)")
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()

    if config.corpus_paths().version != "v2":
        print("The judgment reader is for corpus v2 (doc_id, citation); set CORPUS_VERSION=v2.")
        return 2
    records = _records()
    by_id = {r["doc_id"]: r for r in records}
    if args.show:
        for doc_id in args.show:
            show(by_id[doc_id], jr.split_judgment(by_id[doc_id]), args.paras)
        return 0

    rng = random.Random(args.seed)
    counts: Counter = Counter()
    failures, hidden, margins, splits, timings = [], [], [], {}, []
    gap_docs, opinion_docs, pages_docs = [], [], []
    for record in sorted(records, key=lambda r: r["doc_id"]):
        start = time.perf_counter()
        try:
            split = jr.split_judgment(record)
        except Exception as error:  # noqa: BLE001 - report and carry on
            failures.append((record["doc_id"], f"{type(error).__name__}: {error}"))
            continue
        timings.append((time.perf_counter() - start, len(record["full_text"]), record["doc_id"]))
        problems = _problems(record, split)
        if problems:
            failures.append((record["doc_id"], "; ".join(problems)))
        splits[record["doc_id"]] = split
        counts[split.numbering] += 1
        counts["margin_lines"] += len(split.margin_lines)
        margins.extend(split.margin_lines)
        if split.opinions > 1:
            opinion_docs.append(record["doc_id"])
        if any(p.kind == "court" and p.n_to != p.n for p in split.paragraphs):
            gap_docs.append(record["doc_id"])
        if split.page_markers:
            pages_docs.append(record["doc_id"])
        hidden.extend((record["doc_id"], line) for line in split.hidden_lines)

    print(f"splitter {jr.SPLITTER_VERSION}; judgments {len(records)}")
    print(f"  court-numbered {counts['court']}  parts (fallback) {counts['parts']}  failures {len(failures)}")
    for doc_id, why in failures[:20]:
        print(f"    FAIL {doc_id}: {why}")
    court_paras = [len([p for p in s.paragraphs if p.kind == 'court']) for s in splits.values() if s.numbering == "court"]
    part_paras = [len(s.paragraphs) for s in splits.values() if s.numbering == "parts"]
    if court_paras:
        print(f"  court paras per judgment: median {sorted(court_paras)[len(court_paras) // 2]}, max {max(court_paras)}")
    if part_paras:
        print(f"  parts per judgment: median {sorted(part_paras)[len(part_paras) // 2]}, max {max(part_paras)}")
    print(f"  with separate opinions {len(opinion_docs)}: {opinion_docs[:10]}")
    print(f"  with OCR gaps (a 'paras 8-9' block) {len(gap_docs)}")
    lost_first = [d for d, s in splits.items() if s.first_number == 2]
    print(f"  court-numbered where '1.' was not found (para 1 sits in the intro block) {len(lost_first)}")
    others = {d: s for d, s in splits.items() if s.other_report_from is not None}
    print(f"  with text from another law report (an other_report block) {len(others)}:")
    for doc_id, split in sorted(others.items()):
        raw = by_id[doc_id]["full_text"]
        start = split.other_report_from
        print(f"    {doc_id}: from {100 * start / len(raw):.0f}% of the text: "
              f"{' / '.join(raw[start:start + 120].splitlines()[:3])!r}")
    certain = sum(1 for s in splits.values() for p in s.paragraphs if p.page_from is not None and p.page_from == p.page_to)
    total = sum(len(s.paragraphs) for s in splits.values())
    print(f"  with page markers {len(pages_docs)}; blocks with an exact page {certain}/{total}")
    print(f"  header lines hidden {len(hidden)}; lines with a margin letter stripped {counts['margin_lines']}")
    print("  sample of hidden header lines:")
    for doc_id, line in rng.sample(hidden, min(25, len(hidden))):
        print(f"    {doc_id}: {line!r}")
    print("  sample of margin letters stripped (line -> shown):")
    for line, shown in rng.sample(margins, min(15, len(margins))):
        print(f"    {line!r} -> {shown!r}")
    slowest = max(timings)
    print(f"  slowest split {slowest[0] * 1000:.0f} ms ({slowest[2]}, {slowest[1]:,} chars)")

    # Chunks -> paragraphs, in chunk order per judgment (the order they were cut).
    chunks = sorted(_chunks(), key=lambda c: (c["doc_id"], c["chunk_index"]))
    normalised: dict[str, tuple[str, list[int]]] = {}
    hint: dict[str, int] = {}
    mapped, misses, spans, in_other = 0, [], Counter(), []
    excerpt_tries, excerpt_hits = 0, 0
    for chunk in chunks:
        record, split = by_id[chunk["doc_id"]], splits.get(chunk["doc_id"])
        if split is None:
            misses.append(chunk["chunk_id"])
            continue
        norm = normalised.setdefault(chunk["doc_id"], jr.normalise_with_offsets(record["full_text"]))
        found = jr.locate_text(record["full_text"], chunk["text"], norm, start_hint=hint.get(chunk["doc_id"], 0))
        if found is None or not jr.display_ranges(split, *found):
            misses.append(chunk["chunk_id"])
            continue
        mapped += 1
        hint[chunk["doc_id"]] = norm[1].index(found[0]) if found[0] in norm[1] else 0
        covered = jr.paragraphs_for(split, *found)
        spans[min(len(covered), 6)] += 1
        if any(p.kind == "other_report" for p in covered):
            in_other.append(chunk["chunk_id"])
        if rng.random() < 0.1:  # a claim-support style excerpt from inside this chunk
            words = chunk["text"].split()
            if len(words) > 40:
                a = rng.randrange(0, len(words) - 30)
                excerpt = "…" + " ".join(words[a:a + 30]) + "…"
                excerpt_tries += 1
                hit = jr.locate_text(record["full_text"], excerpt, norm, within=found)
                excerpt_hits += bool(hit and jr.display_ranges(split, *hit))
    print(f"chunks mapped {mapped}/{len(chunks)}; misses {len(misses)} {misses[:10]}")
    print(f"  chunks reaching into an other_report block {len(in_other)}: {in_other}")
    print("  paragraphs a chunk spans: " + ", ".join(f"{k if k < 6 else '6+'}: {v}" for k, v in sorted(spans.items())))
    print(f"excerpts (30 words, '...' padded) mapped {excerpt_hits}/{excerpt_tries}")
    return 1 if failures or misses else 0


if __name__ == "__main__":
    raise SystemExit(main())
