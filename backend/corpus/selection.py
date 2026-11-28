"""Pre-registered selection of the corpus v2 documents (spec: corpus/selection_spec.md).

Types, in assignment order: bns_era (all eligible, up to 20), in_scope (430 in
four seeded stages: rare groups, 299-301, plain-304, 302) and distractor (50
criminal non-candidates, era-matched to the selected in-scope documents).
Every stage uses a fresh random.Random(SEED) over doc_id-sorted eligible
documents. ipc_detect.py and the inclusion rule are not changed.

Usage (run from the repository root):
    python backend/corpus/selection.py count [--noncandidate-sample <sample.json>]
        # aggregate counts only, no draw, writes nothing
    python backend/corpus/selection.py select --out-dir <dir outside the repo> \\
        --noncandidate-sample <work-dir>/noncandidate_sample_criminal_seed20261126_n240.json
        # writes selected_500.csv and selection_summary.json once
    python backend/corpus/selection.py export-ids --from <selected_500.csv> --out <ids.csv>
        # doc_id, type, tier only; after the owner has approved the list
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import random
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from corpus import sc_source  # noqa: E402
from corpus.ipc_detect import (  # noqa: E402
    AMBIGUOUS_AFTER, CODE, CODE_AFTER, LOOKAHEAD_CHARS, LOOKBEHIND_CHARS, REFERENCE, SENTENCE_END,
    Detection, _numbers, detect, include_sections, normalise, summarise,
)
from corpus.pdf_pipeline import DEV_DOCS_PATH, excluded_ids, load_dev_ids, load_records  # noqa: E402
from corpus.prefilter import ERAS, era, section_group  # noqa: E402
from corpus.validation import DEFAULT_SEED, FULL_SPLITS  # noqa: E402

REPO_DIR = BACKEND_DIR.parent
SPEC_PATH = Path(__file__).with_name("selection_spec.md")
EVIDENCE_DIR = Path(__file__).with_name("validation_evidence")

SEED = DEFAULT_SEED + 5  # 20261132
CLEAN_SPLITS = (*FULL_SPLITS, "jurisdiction+digital_heading")
IN_SCOPE_TARGET = 430
TARGET_299_301 = 80
TARGET_304 = 120
DISTRACTOR_TARGET = 50
BNS_MAX = 20
SHORTFALL_LIMIT = 5
BNS_FROM_YEAR = 2024
BNS_SECTIONS = frozenset(str(s) for s in range(100, 107))
ERA_LABELS = tuple(f"{a}-{b}" for a, b in ERAS)
GROUP_ORDER = ("private_defence", "303", "299-301", "304", "302")
AB_GROUP = "304AB"
RARE_GROUPS = frozenset({"private_defence", "303"})
TIERS = ("bns_era", "stage1_rare", "stage2_299-301", "stage3_304", "stage4_302", "distractor")
TYPE_ORDER = ("in_scope", "distractor", "bns_era")
CSV_COLUMNS = ("doc_id", "tier", "groups", "year", "est_chunks_words", "type")
ID_COLUMNS = ("doc_id", "type", "tier")
OUT_CSV = "selected_500.csv"
OUT_SUMMARY = "selection_summary.json"
WORDS_PER_CHUNK, OVERLAP_WORDS = 450, 50  # 500-token chunks with 50 overlap: a whitespace estimate

# Section-level precision, main analysis (adjudicated gold), validation_report_55.md.
SECTION_PRECISION = {
    "source": "validation_evidence/validation_report_55.md, main analysis (adjudicated gold), section level",
    "private_defence": {"tp": 8, "fp": 5, "precision": 0.6154, "ci": [0.3552, 0.8229]},
    "299-301": {"tp": 2, "fp": 2, "precision": 0.5, "ci": [0.15, 0.85]},
    "302": {"tp": 38, "fp": 3, "precision": 0.9268, "ci": [0.8057, 0.9748]},
    "303": {"tp": 0, "fp": 1, "precision": 0.0, "ci": [0.0, 0.7935]},
    "304": {"tp": 5, "fp": 3, "precision": 0.625, "ci": [0.3057, 0.8632]},
}


class SelectionStop(Exception):
    """A pre-registered stop condition: nothing is written."""


# --- plain 304 and BNS detection ------------------------------------------------

_BARE_304 = re.compile(r"(?<!\d)304(?![0-9A-Za-z])")
_AB_SUFFIX = re.compile(r"^\s*[-(]?\s*[AaBb]\b")
_RANGE = re.compile(r"(\d{1,3})\s*(?:to|-)\s*(\d{1,3})", re.IGNORECASE)
_BNS_CODE = re.compile(r"(?i)(?:Bh\w*\s+)?Nyaya\s+Sanhita|B\s?\.?\s?N\s?\.?\s?S\b\.?")


def reference_has_plain_304(text: str, start: int) -> bool:
    """True when the reference starting at ``start`` (normalised text) cites a bare 304, not 304A/304B."""
    ref = REFERENCE.match(text, start)
    if ref is None:
        return True  # not reproducible: keep the detector's reading
    numbers, base = ref.group("numbers"), ref.start("numbers")
    for m in _BARE_304.finditer(numbers):
        if not _AB_SUFFIX.match(text[base + m.end(): base + m.end() + 6]):
            return True
    return any(int(a) < 304 < int(b) <= int(a) + 20 for a, b in _RANGE.findall(numbers))


def without_304ab(text: str, detection: Detection) -> Detection:
    """``detection`` minus the 304 mentions whose reference has no plain 304."""
    t = normalise(text)
    kept = [m for m in detection.mentions if m.section != "304" or reference_has_plain_304(t, m.start)]
    return Detection(detection.names_ipc, kept)


def _attributed_code(text: str, start: int, end: int) -> str | None:
    """The 'other' code a reference is attributed to, by ipc_detect's rule; None for IPC, ambiguous or none."""
    after = CODE_AFTER.match(text[end: end + LOOKAHEAD_CHARS])
    if after:
        return after.group("other")
    if AMBIGUOUS_AFTER.match(text[end: end + LOOKAHEAD_CHARS]):
        return None
    before = text[max(0, start - LOOKBEHIND_CHARS):start]
    breaks = list(SENTENCE_END.finditer(before))
    if breaks:
        before = before[breaks[-1].end():]
    codes = list(CODE.finditer(before))
    return codes[-1].group("other") if codes else None


def bns_sections(text: str) -> list[str]:
    """BNS 100-106 sections cited in ``text`` and attributed to the BNS (not the BNSS or another code)."""
    text = normalise(text)
    found: set[str] = set()
    for match in REFERENCE.finditer(text):
        sections = [n for n in _numbers(match.group("numbers")) if n in BNS_SECTIONS]
        if not sections:
            continue
        code = _attributed_code(text, match.start(), match.end())
        if code and _BNS_CODE.fullmatch(code.strip()):
            found.update(sections)
    return sorted(found, key=int)


# --- per-document features ------------------------------------------------------

def est_chunks_words(body: str) -> int:
    return max(1, math.ceil((len(body.split()) - OVERLAP_WORDS) / WORDS_PER_CHUNK))


def features(record: dict[str, Any], year: int) -> dict[str, Any]:
    """Selection features of one extracted text record. No text is kept."""
    body_text, head_text = record.get("body", ""), record.get("headnote", "")
    body, head = detect(body_text), detect(head_text)
    primary = include_sections(body, head)
    plain = include_sections(without_304ab(body_text, body), without_304ab(head_text, head))
    groups = {section_group(s) for s in plain}
    if "304" in primary and "304" not in plain:
        groups.add(AB_GROUP)
    return {
        "doc_id": record["doc_id"], "year": year, "era": era(year),
        "split_method": record.get("split_method"),
        "clean": record.get("split_method") in CLEAN_SPLITS,
        "passes": bool(primary),
        "groups": [g for g in (*GROUP_ORDER, AB_GROUP) if g in groups],
        "bns_sections": bns_sections(head_text + "\n\n" + body_text) if year >= BNS_FROM_YEAR else [],
        "est_chunks_words": est_chunks_words(body_text),
    }


def _read_text(work_dir: Path, doc_id: str) -> dict[str, Any] | None:
    path = work_dir / "text" / f"{doc_id}.json"
    if not path.is_file():
        return None
    record = json.loads(path.read_text(encoding="utf-8"))
    return None if record.get("error") else record


def load_candidate_features(work_dir: Path) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Features of every extracted candidate, sorted by doc_id, and load counts."""
    candidates = load_records(work_dir / "candidates.jsonl")
    failed = excluded_ids(work_dir)
    out, counts = [], Counter(candidates=len(candidates))
    for meta in sorted(candidates, key=lambda r: r["doc_id"]):
        if meta["doc_id"] in failed:
            counts["failed_pdf"] += 1
            continue
        record = _read_text(work_dir, meta["doc_id"])
        if record is None:
            counts["no_text_or_error"] += 1
            continue
        out.append(features(record, int(meta["year"])))
    counts["extracted"] = len(out)
    return out, dict(counts)


def screen_noncandidates(work_dir: Path, sample_docs: list[dict[str, Any]], dev: set[str]
                         ) -> tuple[list[dict[str, Any]], dict[str, dict[str, int]]]:
    """Distractor survivors (sorted by doc_id) and per-era screening counts."""
    stats = {e: Counter() for e in ERA_LABELS}
    survivors = []
    for doc in sorted(sample_docs, key=lambda d: d["doc_id"]):
        year = int(doc["year"])
        e = era(year)
        c = stats.setdefault(e, Counter())
        c["sampled"] += 1
        if doc["doc_id"] in dev:
            c["dev"] += 1
            continue
        record = _read_text(work_dir, doc["doc_id"])
        if record is None:
            c["no_text_or_error"] += 1
            continue
        if record.get("split_method") not in CLEAN_SPLITS:
            c["weak_split"] += 1
            continue
        s = summarise(record)
        if s["body_counts"] or s["headnote_counts"]:
            c["flagged"] += 1
            continue
        c["survivors"] += 1
        survivors.append({"doc_id": doc["doc_id"], "year": year, "era": e, "groups": [],
                          "est_chunks_words": est_chunks_words(record.get("body", ""))})
    return survivors, {e: dict(c) for e, c in stats.items()}


# --- the selection --------------------------------------------------------------

@dataclass
class Params:
    seed: int = SEED
    in_scope: int = IN_SCOPE_TARGET
    target_299_301: int = TARGET_299_301
    target_304: int = TARGET_304
    distractors: int = DISTRACTOR_TARGET
    bns_max: int = BNS_MAX
    shortfall_limit: int = SHORTFALL_LIMIT


@dataclass
class Selection:
    rows: list[dict[str, Any]] = field(default_factory=list)
    stages: dict[str, dict[str, Any]] = field(default_factory=dict)
    distractor_eras: dict[str, dict[str, int]] = field(default_factory=dict)


def _shuffled(items: Iterable[dict[str, Any]], seed: int) -> list[dict[str, Any]]:
    ordered = sorted(items, key=lambda f: f["doc_id"])
    random.Random(seed).shuffle(ordered)
    return ordered


def _group_counts(docs: list[dict[str, Any]]) -> dict[str, int]:
    return {g: sum(g in d["groups"] for d in docs) for g in (*GROUP_ORDER, AB_GROUP)}


def era_targets(in_scope: list[dict[str, Any]], total: int) -> dict[str, int]:
    """Largest-remainder allocation of ``total`` over the era shares of ``in_scope`` (ties: earlier era)."""
    counts = Counter(d["era"] for d in in_scope)
    n = sum(counts[e] for e in ERA_LABELS)
    if n == 0:
        raise SelectionStop("no in-scope documents to match distractor eras to")
    exact = {e: total * counts[e] / n for e in ERA_LABELS}
    targets = {e: math.floor(exact[e]) for e in ERA_LABELS}
    order = sorted(ERA_LABELS, key=lambda e: (-(exact[e] - targets[e]), ERA_LABELS.index(e)))
    for e in order[: total - sum(targets.values())]:
        targets[e] += 1
    return targets


def pick_distractors(survivors: list[dict[str, Any]], targets: dict[str, int], seed: int,
                     shortfall_limit: int) -> tuple[list[dict[str, Any]], dict[str, dict[str, int]]]:
    """Era-matched draw with the pre-registered short-era rule (nearest-era fill up to the limit, else stop)."""
    rng = random.Random(seed)  # one fresh generator for the whole distractor stage
    leftovers, chosen = {}, {}
    for e in ERA_LABELS:
        members = sorted((d for d in survivors if d["era"] == e), key=lambda d: d["doc_id"])
        rng.shuffle(members)
        chosen[e] = members[: targets[e]]
        leftovers[e] = members[targets[e]:]
    short = {e: targets[e] - len(chosen[e]) for e in ERA_LABELS if len(chosen[e]) < targets[e]}
    shortfall = sum(short.values())
    report = {e: {"target": targets[e], "survivors": len(chosen[e]) + len(leftovers[e])} for e in ERA_LABELS}
    if shortfall > shortfall_limit:
        raise SelectionStop(f"distractor shortfall {shortfall} > {shortfall_limit}: "
                            + ", ".join(f"{e} needs {n} more" for e, n in short.items()))
    filled_from = Counter()
    for e, need in short.items():
        i = ERA_LABELS.index(e)
        nearest = sorted((x for x in ERA_LABELS if x != e),
                         key=lambda x: (abs(ERA_LABELS.index(x) - i), -ERA_LABELS.index(x)))
        for source in nearest:
            while need and leftovers[source]:
                chosen[source].append(leftovers[source].pop(0))
                filled_from[(e, source)] += 1
                need -= 1
        if need:
            raise SelectionStop(f"distractor fill ran out: {e} still needs {need}")
    for e in ERA_LABELS:
        report[e]["actual"] = len(chosen[e])
        report[e]["shortfall"] = short.get(e, 0)
        report[e]["lent_to_short_eras"] = {t: n for (t, s), n in filled_from.items() if s == e}
    return [d for e in ERA_LABELS for d in chosen[e]], report


def select(pool_features: list[dict[str, Any]], survivors: list[dict[str, Any]], dev: set[str],
           params: Params | None = None) -> Selection:
    """The pre-registered selection on already computed features. Pure: no I/O."""
    p = params or Params()
    result = Selection()
    selected: list[dict[str, Any]] = []
    ids: set[str] = set()

    def add(docs: list[dict[str, Any]], tier: str, kind: str) -> None:
        for d in docs:
            selected.append({**d, "tier": tier, "type": kind})
            ids.add(d["doc_id"])

    # Stage 0: BNS-era.
    bns = [f for f in pool_features
           if f["year"] >= BNS_FROM_YEAR and f["clean"] and f["bns_sections"] and f["doc_id"] not in dev]
    bns_taken = _shuffled(bns, p.seed)[: p.bns_max]
    add(sorted(bns_taken, key=lambda f: f["doc_id"]), "bns_era", "bns_era")
    result.stages["bns_era"] = {"population": len(bns), "added": len(bns_taken),
                                "fraction": _fraction(len(bns_taken), len(bns)),
                                "sections": {f["doc_id"]: f["bns_sections"] for f in bns_taken}}

    pool = [f for f in pool_features if f["clean"] and f["passes"] and f["doc_id"] not in dev
            and f["doc_id"] not in ids]
    in_scope: list[dict[str, Any]] = []

    def record(stage: str, population: int, added: int) -> None:
        result.stages[stage] = {"population": population, "added": added,
                                "fraction": _fraction(added, population),
                                "selected_after": len(in_scope), "groups_after": _group_counts(in_scope)}
        if len(in_scope) > p.in_scope:
            raise SelectionStop(f"{stage}: {len(in_scope)} in-scope documents exceed the target {p.in_scope}")

    # Stage 1: every rare-group document.
    rare = sorted((f for f in pool if RARE_GROUPS & set(f["groups"])), key=lambda f: f["doc_id"])
    in_scope += rare
    record("stage1_rare", len(rare), len(rare))
    tiers = {f["doc_id"]: "stage1_rare" for f in rare}

    # Stages 2-3: add until the group target is met.
    for stage, group, target in (("stage2_299-301", "299-301", p.target_299_301),
                                 ("stage3_304", "304", p.target_304)):
        chosen = {f["doc_id"] for f in in_scope}
        eligible = [f for f in pool if group in f["groups"] and f["doc_id"] not in chosen]
        have = sum(group in f["groups"] for f in in_scope)
        added = 0
        for f in _shuffled(eligible, p.seed):
            if have >= target:
                break
            in_scope.append(f)
            tiers[f["doc_id"]] = stage
            have += 1
            added += 1
        if have < target:
            raise SelectionStop(f"{stage}: only {have} documents pass {group}; target {target}")
        record(stage, len(eligible), added)

    # Stage 4: fill from 302.
    chosen = {f["doc_id"] for f in in_scope}
    eligible = [f for f in pool if "302" in f["groups"] and f["doc_id"] not in chosen]
    need = p.in_scope - len(in_scope)
    if len(eligible) < need:
        raise SelectionStop(f"stage4_302: {len(eligible)} eligible documents, {need} needed")
    fill = _shuffled(eligible, p.seed)[:need]
    in_scope += fill
    tiers.update({f["doc_id"]: "stage4_302" for f in fill})
    record("stage4_302", len(eligible), len(fill))
    for f in in_scope:
        add([f], tiers[f["doc_id"]], "in_scope")

    # Distractors.
    eligible_d = [d for d in survivors if d["doc_id"] not in dev and d["doc_id"] not in ids]
    targets = era_targets(in_scope, p.distractors)
    picked, report = pick_distractors(eligible_d, targets, p.seed, p.shortfall_limit)
    add(picked, "distractor", "distractor")
    result.stages["distractor"] = {"population": len(eligible_d), "added": len(picked),
                                   "fraction": _fraction(len(picked), len(eligible_d))}
    result.distractor_eras = report

    result.rows = sorted(selected, key=lambda d: (TYPE_ORDER.index(d["type"]), TIERS.index(d["tier"]), d["doc_id"]))
    return result


def _fraction(k: int, n: int) -> float | None:
    return round(k / n, 6) if n else None


# --- files ----------------------------------------------------------------------

def csv_bytes(rows: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for r in rows:
        writer.writerow({"doc_id": r["doc_id"], "tier": r["tier"], "groups": ";".join(r["groups"]),
                         "year": r["year"], "est_chunks_words": r["est_chunks_words"], "type": r["type"]})
    return buf.getvalue().encode("utf-8")


def summary_bytes(summary: dict[str, Any]) -> bytes:
    """Sorted keys, indent 1, LF only, ASCII escapes: byte-identical on every platform.

    The summary holds no timestamps and no absolute paths (sample files by name only)."""
    return (json.dumps(summary, indent=1, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")


def sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO_DIR, capture_output=True, text=True, check=True).stdout.strip()


def git_state() -> dict[str, Any]:
    """Commit SHAs of the spec and this module, HEAD, and whether the tree is clean."""
    spec, module = SPEC_PATH.relative_to(REPO_DIR).as_posix(), Path(__file__).relative_to(REPO_DIR).as_posix()
    return {
        "head": _git("rev-parse", "HEAD"),
        "spec_commit": _git("log", "-1", "--format=%H", "--", spec) or None,
        "selection_py_commit": _git("log", "-1", "--format=%H", "--", module) or None,
        "spec_and_module_uncommitted": bool(_git("status", "--porcelain", "--", spec, module)),
        "working_tree_clean": not _git("status", "--porcelain"),  # untracked files count as not clean
        "tracked_changes": len(_git("status", "--porcelain", "--untracked-files=no").splitlines()),
        "untracked_files": sum(x.startswith("??") for x in _git("status", "--porcelain").splitlines()),
    }


def _evidence_ids(name: str) -> set[str]:
    path = EVIDENCE_DIR / name
    if not path.is_file():
        return set()
    with path.open(newline="", encoding="utf-8-sig") as f:
        return {row["doc_id"] for row in csv.DictReader(f)}  # doc_id only; labels are not read


def overlaps(rows: list[dict[str, Any]]) -> dict[str, Any]:
    chosen = {r["doc_id"] for r in rows}
    out = {}
    for label, name in (("validation_55", "llm_labels_55.csv"), ("calibration_5", "calibration_labels.csv"),
                        ("split_validation_40", "split_labels_40.csv")):
        common = sorted(chosen & _evidence_ids(name))
        out[label] = {"count": len(common), "doc_ids": common}
    return out


def _out_paths(out_dir: Path) -> tuple[Path, Path]:
    out_dir = out_dir.expanduser().resolve()
    if out_dir.is_relative_to(REPO_DIR.resolve()):
        raise ValueError(f"--out-dir must be outside the repository ({REPO_DIR}); got {out_dir}")
    paths = out_dir / OUT_CSV, out_dir / OUT_SUMMARY
    existing = [str(p) for p in paths if p.exists()]
    if existing:
        raise ValueError(f"refusing to overwrite existing files: {existing}")
    return paths


def run_select(work_dir: Path, out_dir: Path, sample_paths: list[Path], dev_path: Path = DEV_DOCS_PATH,
               params: Params | None = None, git: Callable[[], dict[str, Any]] = git_state,
               out: Callable[[str], None] = print) -> dict[str, Any]:
    csv_path, summary_path = _out_paths(out_dir)
    state = git()
    if state["spec_and_module_uncommitted"]:
        raise ValueError("selection_spec.md or selection.py has uncommitted changes; commit them first")
    dev = load_dev_ids(dev_path)
    feats, load_counts = load_candidate_features(work_dir)
    sample_docs, samples = [], []
    for path in sample_paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        sample_docs += data["documents"]
        samples.append({"file": path.name, "sha256": sha256(path), "pool": data.get("pool"),
                        "seed": data.get("seed"), "n": data.get("n"), "pool_size": data.get("pool_size")})
    unique = {d["doc_id"]: d for d in sample_docs}
    survivors, screening = screen_noncandidates(work_dir, list(unique.values()), dev)
    result = select(feats, survivors, dev, params)
    p = params or Params()

    in_scope = [r for r in result.rows if r["type"] == "in_scope"]
    summary = {
        "spec": "backend/corpus/selection_spec.md", "seed": p.seed,
        "params": vars(p),
        "git": state,
        "inputs_sha256": {"candidates.jsonl": sha256(work_dir / "candidates.jsonl"),
                          "pdf_manifest.jsonl": sha256(work_dir / "pdf_manifest.jsonl"),
                          "dev_docs.json": sha256(dev_path)},
        "noncandidate_samples": samples,
        "load": load_counts,
        "pool": _pool_counts(feats, dev),
        "stages": result.stages,
        "distractor_screening_by_era": screening,
        "distractor_sampler_era_pool": _sampler_era_pool(work_dir),
        "distractor_eras": result.distractor_eras,
        "types": dict(Counter(r["type"] for r in result.rows)),
        "tiers": dict(Counter(r["tier"] for r in result.rows)),
        "in_scope_by_era": {e: sum(r["era"] == e for r in in_scope) for e in ERA_LABELS},
        "by_era_and_type": {e: dict(Counter(r["type"] for r in result.rows if r["era"] == e)) for e in ERA_LABELS},
        "by_year": dict(sorted(Counter(r["year"] for r in result.rows).items())),
        "in_scope_groups": _group_counts(in_scope),
        "est_chunks_words_total": sum(r["est_chunks_words"] for r in result.rows),
        "overlaps": overlaps(result.rows),
        "section_precision": SECTION_PRECISION,
    }
    data = csv_bytes(result.rows)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.write_bytes(data)
    summary["selected_500_csv_sha256"] = hashlib.sha256(data).hexdigest()
    summary_path.write_bytes(summary_bytes(summary))
    out(f"Selected {len(result.rows)}: {summary['types']}")
    out(f"Wrote {csv_path} and {summary_path}")
    return summary


def _sampler_era_pool(work_dir: Path) -> dict[str, int] | None:
    path = work_dir / "non_candidates.jsonl"
    if not path.is_file():
        return None
    counts = Counter()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if r.get("criminal"):
                counts[era(int(r["year"]))] += 1
    return {e: counts[e] for e in ERA_LABELS}


def _pool_counts(feats: list[dict[str, Any]], dev: set[str]) -> dict[str, Any]:
    pool_all = [f for f in feats if f["clean"] and f["passes"]]
    pool = [f for f in pool_all if f["doc_id"] not in dev]
    ab_only = [f for f in pool if f["groups"] == [AB_GROUP]]
    return {
        "pool_with_dev": len(pool_all), "pool": len(pool), "dev_in_pool": len(pool_all) - len(pool),
        "groups_with_dev": _group_counts(pool_all), "groups": _group_counts(pool),
        "passes_only_through_304ab": len(ab_only),
        "passes_only_through_304ab_with_a_stage_group": sum(bool(set(f["groups"]) & set(GROUP_ORDER))
                                                            for f in ab_only),
    }


def count(work_dir: Path, sample_paths: list[Path], dev_path: Path = DEV_DOCS_PATH) -> dict[str, Any]:
    """Aggregate figures for the plan and the spec. No draw; writes nothing."""
    dev = load_dev_ids(dev_path)
    feats, load_counts = load_candidate_features(work_dir)
    pool_c = _pool_counts(feats, dev)
    pool = [f for f in feats if f["clean"] and f["passes"] and f["doc_id"] not in dev]
    bns = [f for f in feats if f["year"] >= BNS_FROM_YEAR and f["clean"] and f["bns_sections"]]
    bns_ids = {f["doc_id"] for f in bns if f["doc_id"] not in dev}
    pool_in = [f for f in pool if f["doc_id"] not in bns_ids]
    rare = [f for f in pool_in if RARE_GROUPS & set(f["groups"])]
    rest = [f for f in pool_in if not RARE_GROUPS & set(f["groups"])]
    have_299, have_304 = sum("299-301" in f["groups"] for f in rare), sum("304" in f["groups"] for f in rare)
    e2 = [f for f in rest if "299-301" in f["groups"]]
    split = Counter(f["split_method"] for f in feats)
    out = {
        "load": load_counts, "split_methods": dict(sorted(split.items(), key=lambda kv: str(kv[0]))),
        "pool": pool_c,
        "bns_era": {"eligible_incl_dev": len(bns), "eligible": len(bns_ids),
                    "also_pass_ipc_rule": sum(f["passes"] for f in bns),
                    "sections": dict(Counter(s for f in bns for s in f["bns_sections"]))},
        "stage1": {"documents": len(rare), "private_defence": sum("private_defence" in f["groups"] for f in rare),
                   "303": sum("303" in f["groups"] for f in rare),
                   "both": sum(RARE_GROUPS <= set(f["groups"]) for f in rare),
                   "also_299-301": have_299, "also_plain_304": have_304},
        "stage2": {"eligible": len(e2), "to_add": max(0, TARGET_299_301 - have_299),
                   "share_also_plain_304": round(sum("304" in f["groups"] for f in e2) / len(e2), 4) if e2 else None},
        "stage3": {"eligible_before_stage2": sum("304" in f["groups"] for f in rest),
                   "to_add_at_most": max(0, TARGET_304 - have_304)},
        "stages_1_to_3_at_most": len(rare) + max(0, TARGET_299_301 - have_299) + max(0, TARGET_304 - have_304),
        "stage4_eligible_before_stages_2_3": sum("302" in f["groups"] for f in rest),
        "pool_by_era": {e: sum(f["era"] == e for f in pool_in) for e in ERA_LABELS},
        "pool_est_chunks_words_mean": round(sum(f["est_chunks_words"] for f in pool_in) / len(pool_in), 2)
        if pool_in else None,
    }
    if sample_paths:
        docs = {}
        for path in sample_paths:
            docs |= {d["doc_id"]: d for d in json.loads(path.read_text(encoding="utf-8"))["documents"]}
        survivors, screening = screen_noncandidates(work_dir, list(docs.values()), dev)
        out["distractors"] = {"samples": [p.name for p in sample_paths], "survivors": len(survivors),
                              "by_era": screening}
    return out


def export_ids(source: Path, target: Path, out: Callable[[str], None] = print) -> int:
    if target.exists():
        raise ValueError(f"refusing to overwrite {target}")
    with source.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    missing = [c for c in ID_COLUMNS if rows and c not in rows[0]]
    if missing:
        raise ValueError(f"{source.name}: missing columns {missing}")
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(ID_COLUMNS)
    writer.writerows([r[c] for c in ID_COLUMNS] for r in rows)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(buf.getvalue().encode("utf-8"))
    out(f"Wrote {target}: {len(rows)} rows ({', '.join(ID_COLUMNS)})")
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work-dir", type=Path, default=sc_source.DEFAULT_WORK_DIR)
    parser.add_argument("--dev-docs", type=Path, default=DEV_DOCS_PATH)
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("count", help="aggregate counts only (no draw, writes nothing)")
    c.add_argument("--noncandidate-sample", type=Path, action="append", default=[])
    s = sub.add_parser("select", help="write selected_500.csv and selection_summary.json once")
    s.add_argument("--out-dir", type=Path, required=True)
    s.add_argument("--noncandidate-sample", type=Path, action="append", required=True)
    e = sub.add_parser("export-ids", help="doc_id, type, tier only")
    e.add_argument("--from", dest="source", type=Path, required=True)
    e.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    work_dir = args.work_dir.expanduser()
    try:
        if args.command == "count":
            print(json.dumps(count(work_dir, [p.expanduser() for p in args.noncandidate_sample], args.dev_docs),
                             indent=1))
        elif args.command == "select":
            run_select(work_dir, args.out_dir, [p.expanduser() for p in args.noncandidate_sample], args.dev_docs)
        else:
            export_ids(args.source.expanduser(), args.out.expanduser())
    except (SelectionStop, ValueError) as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
