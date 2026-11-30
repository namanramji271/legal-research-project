"""Load and validate the frozen corpus v2 gold question set (backend/eval/gold_v2/questions_v2.json).

The rules come from backend/eval/gold_v2/gold_spec_v2.md (sections 2-4):

- 30 needs in five families, each with 0/1/2 relevance rules and ipc/bns/plain phrasings;
- IPC and BNS phrasings are the template rendered with that code's citations (S01 has no template);
- IPC phrasings cite no BNS/BSA, BNS phrasings cite no IPC/Evidence Act, plain phrasings have no digits;
- every IPC citation maps to its BNS citation through ipc_bns_mapping.csv or the confirmed extras;
- the dev/test split is the seeded, family-stratified draw recorded in the file.

``validate`` raises QuestionsError listing every problem; it never changes the file.
"""

from __future__ import annotations

import csv
import json
import random
import re
from pathlib import Path
from typing import Any

from mapping import CONFIRMED_EXTRA_IPC_BNS

EVAL_DIR = Path(__file__).resolve().parent
BACKEND_DIR = EVAL_DIR.parent
QUESTIONS_PATH = EVAL_DIR / "gold_v2" / "questions_v2.json"
MAPPING_PATH = BACKEND_DIR / "data" / "ipc_bns_mapping.csv"

SPLIT_SEED = 20261133
FAMILY_ORDER = ("PD", "HOM", "P304", "SENT", "GEN")
FAMILY_SIZES = {"PD": 6, "HOM": 7, "P304": 3, "SENT": 4, "GEN": 10}
DEV_PER_FAMILY = {"PD": 1, "HOM": 1, "P304": 1, "SENT": 1, "GEN": 2}
PHRASINGS = ("ipc", "bns", "plain")
NO_TEMPLATE = {"S01"}  # BNS 104 is not a mandatory death sentence (spec section 2)

# Confirmed mappings kept out of the CSV (spec section 3). Defined in mapping.py so the app
# does not depend on eval code; the values are unchanged.
EXTRA_IPC_BNS = CONFIRMED_EXTRA_IPC_BNS
IEA_BSA = {"32(1)": "26(a)", "27": "23", "105": "108"}
CLAUSES = {"Firstly": "(a)", "Secondly": "(b)", "Thirdly": "(c)", "Fourthly": "(d)"}
SECTION_NUMBER = re.compile(r"(?:Sections?|to) (\d+[A-Z]?(?:\([0-9a-z]+\))?)")


class QuestionsError(Exception):
    """The question file breaks a frozen rule."""


def load(path: Path = QUESTIONS_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def ipc_to_bns(path: Path = MAPPING_PATH) -> dict[str, str]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        mapping = {row["ipc_section"].strip(): row["bns_section"].strip() for row in csv.DictReader(f)}
    return {**mapping, **EXTRA_IPC_BNS}


def seeded_split(needs: list[dict[str, Any]], seed: int = SPLIT_SEED) -> list[str]:
    """Dev ids: one generator, families in FAMILY_ORDER, ids sorted, rng.sample(ids, k)."""
    rng = random.Random(seed)
    dev: list[str] = []
    for family in FAMILY_ORDER:
        ids = sorted(n["id"] for n in needs if n["family"] == family)
        dev += rng.sample(ids, DEV_PER_FAMILY[family])
    return sorted(dev)


def citation_pair_problem(ipc: str, bns: str, mapping: dict[str, str]) -> str | None:
    """Why the IPC citation does not map to the BNS citation, or None if it does."""
    evidence = "Evidence Act" in ipc
    if evidence != ("BSA" in bns) or (not evidence and not (ipc.endswith("IPC") and bns.endswith("BNS"))):
        return "codes do not correspond"
    table = IEA_BSA if evidence else mapping
    ipc_nums, bns_nums = SECTION_NUMBER.findall(ipc), SECTION_NUMBER.findall(bns)
    if not ipc_nums or len(ipc_nums) != len(bns_nums):
        return f"section numbers {ipc_nums} vs {bns_nums}"
    for a, b in zip(ipc_nums, bns_nums):
        if table.get(a) != b:
            return f"{a} does not map to {b}"
    if evidence and ipc_nums == ["27"] and "proviso" not in bns:
        return "Evidence Act 27 maps to the proviso to BSA 23"
    for word in ("Exception", "Explanation"):
        if re.findall(rf"{word} (\d+)", ipc) != re.findall(rf"{word} (\d+)", bns):
            return f"{word} numbers differ"
    clause = re.search(r"clause (\w+)", ipc)
    if clause and f"clause {CLAUSES.get(clause.group(1), '?')}" not in bns:
        return f"clause {clause.group(1)} does not map"
    if ("Part I" in ipc) != ("first part" in bns) or ("Part II" in ipc) != ("second part" in bns):
        return "Part I/II do not map to the first/second part"
    return None


def problems(doc: dict[str, Any], mapping: dict[str, str] | None = None) -> list[str]:
    mapping = mapping if mapping is not None else ipc_to_bns()
    needs = doc.get("needs", [])
    found: list[str] = []
    ids = [n.get("id") for n in needs]
    if len(ids) != 30 or len(set(ids)) != 30:
        found.append(f"expected 30 unique need ids, got {len(ids)} ({len(set(ids))} unique)")
    families = {f: sum(n.get("family") == f for n in needs) for f in FAMILY_ORDER}
    if families != FAMILY_SIZES or any(n.get("family") not in FAMILY_SIZES for n in needs):
        found.append(f"family sizes {families} != {FAMILY_SIZES}")
    for n in needs:
        nid = n.get("id")
        rel = n.get("relevance", {})
        if set(rel) != {"0", "1", "2"} or not all(isinstance(v, str) and v.strip() for v in rel.values()):
            found.append(f"{nid}: relevance needs non-empty rules for 0, 1 and 2")
        ph = n.get("phrasings", {})
        if set(ph) != set(PHRASINGS) or not all(isinstance(v, str) and v.strip() for v in ph.values()):
            found.append(f"{nid}: phrasings need non-empty ipc, bns and plain")
            continue
        if re.search(r"\d", ph["plain"]):
            found.append(f"{nid}: plain phrasing contains a digit")
        if re.search(r"\b(?:BNS|BSA)\b", ph["ipc"]):
            found.append(f"{nid}: IPC phrasing cites BNS/BSA")
        if re.search(r"\bIPC\b|Evidence Act", ph["bns"]):
            found.append(f"{nid}: BNS phrasing cites IPC/Evidence Act")
        template, cites = n.get("template"), n.get("citations") or {}
        if nid in NO_TEMPLATE:
            if template is not None:
                found.append(f"{nid}: must have no template")
            continue
        if not template:
            found.append(f"{nid}: missing template")
            continue
        ipc, bns = cites.get("ipc") or [], cites.get("bns") or []
        if len(ipc) != len(bns) or not ipc:
            found.append(f"{nid}: citation lists differ in length")
            continue
        if template.format(*ipc) != ph["ipc"] or template.format(*bns) != ph["bns"]:
            found.append(f"{nid}: phrasings are not the template rendered with the citations")
        for a, b in zip(ipc, bns):
            why = citation_pair_problem(a, b, mapping)
            if why:
                found.append(f"{nid}: {a!r} -> {b!r}: {why}")
    if not found:
        dev = seeded_split(needs, doc.get("split", {}).get("seed", SPLIT_SEED))
        split = doc.get("split", {})
        test = sorted(n["id"] for n in needs if n["id"] not in dev)
        if doc.get("split", {}).get("seed") != SPLIT_SEED:
            found.append(f"split seed {split.get('seed')} != {SPLIT_SEED}")
        if split.get("dev") != dev or split.get("test") != test:
            found.append(f"recorded split differs from the seeded split (dev {dev})")
        for n in needs:
            if n.get("split") != ("dev" if n["id"] in dev else "test"):
                found.append(f"{n['id']}: split field {n.get('split')!r} differs from the seeded split")
    return found


def validate(doc: dict[str, Any], mapping: dict[str, str] | None = None) -> dict[str, Any]:
    found = problems(doc, mapping)
    if found:
        raise QuestionsError("questions_v2.json is invalid:\n  " + "\n  ".join(found))
    return doc


def needs_by_id(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {n["id"]: n for n in doc["needs"]}
