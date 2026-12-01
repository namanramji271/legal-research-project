"""Print mapped IPC/BNS pairs from backend/reference/section_texts.json in full, for spot-checking
against India Code before merging. No network, no Gemini.

    python backend/scripts/check_section_texts.py              # 3 random mapped pairs
    python backend/scripts/check_section_texts.py --seed 7     # a repeatable choice
    python backend/scripts/check_section_texts.py --flagged    # every section flagged "uncertain"
    python backend/scripts/check_section_texts.py --pair 302   # one pair, by IPC section
"""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import mapping  # noqa: E402
import section_texts  # noqa: E402


def format_entry(entry: dict | None, label: str) -> str:
    if entry is None:
        return f"--- {label}: not in section_texts.json\n"
    lines = [f"--- {entry['code']} {entry['section']}. {entry['title']}",
             f"    source: {entry['source_url']}"
             + (f" (PDF pages {', '.join(map(str, entry['pdf_pages']))})" if entry.get("pdf_pages") else ""),
             f"    retrieved on: {entry['retrieved_on']}"]
    if entry.get("extract_of"):
        lines.append(f"    extract of section {entry['extract_of']}")
    if entry.get("uncertain"):
        lines.append(f"    FLAGGED: {'; '.join(entry['uncertain'])}")
    lines.append("")
    lines += entry["text"].split("\n")
    for block in entry.get("illustrations", []):
        lines.append(f"  [Illustrations, after: {block['after']}]")
        lines += [f"    {item}" for item in block["items"]]
    if entry.get("amendment_footnotes"):
        lines.append("  [Amendment footnotes]")
        lines += [f"    {note}" for note in entry["amendment_footnotes"]]
    return "\n".join(lines) + "\n"


def format_pair(row: dict[str, str]) -> str:
    ipc, bns = row["ipc_section"], row["bns_section"]
    header = f"===== IPC {ipc} -> BNS {bns} ====="
    return "\n".join([header, format_entry(section_texts.get("IPC", ipc), f"IPC {ipc}"),
                      format_entry(section_texts.get("BNS", bns), f"BNS {bns}")])


def main() -> None:
    parser = argparse.ArgumentParser(description="Print section texts for spot-checking.")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--count", type=int, default=3)
    parser.add_argument("--flagged", action="store_true", help="print every flagged-uncertain section")
    parser.add_argument("--pair", help="print the pair for this IPC section")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    rows = mapping.load_mapping_rows()
    if args.flagged:
        flagged = [e for e in section_texts.all_sections() if e.get("uncertain")]
        print(f"{len(flagged)} flagged section(s)\n")
        for entry in flagged:
            print(format_entry(entry, f"{entry['code']} {entry['section']}"))
        return
    if args.pair:
        chosen = [r for r in rows if r["ipc_section"].upper() == args.pair.upper()]
        if not chosen:
            sys.exit(f"IPC {args.pair} is not a mapped section")
    else:
        chosen = random.Random(args.seed).sample(rows, min(args.count, len(rows)))
    for row in chosen:
        print(format_pair(row))


if __name__ == "__main__":
    main()
