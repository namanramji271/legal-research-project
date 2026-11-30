"""Score the 24 corpus v2 runs on a declared subset of fully judged test needs (gold_spec_v2.md section 8).

- --needs names the needs to score. Refuses any dev need, unknown need, or need that is not fully judged,
  and refuses while any shared disagreement has no adjudicated grade (check_labels_v2.final_grades). The
  results record that a subset was used, which needs, and why (Deviations, 2026-11-30).
- Refuses unless questions_v2.json has the frozen SHA-256 and the row map, pool and runs files chain by
  SHA-256 (row map -> pool -> runs).
- Each run's ranked chunk ids (runs_v2.json) collapse to cases by first occurrence. Every case in the top 5
  of every run for every scored need must have a grade; otherwise the scorer stops.
- A need with no grade-2 case is excluded from scoring and reported.
- Metrics per run and need: graded nDCG@5 (gains 0/1/2; ideal from all judged cases of the need; primary),
  strict P@5 (2), lenient P@5 (>= 1), MRR@5 (strict), recall@5 against the pool (strict), distractors in
  the top 5 (document type read from the v2 judgments file, read-only), and nDCG@10 / recall@10 with
  judged@10 (partially judged: unjudged cases count as 0).
- Primary comparison: BGE-M3 minus BM25 + stopwords, headnote exclude, IPC phrasing, nDCG@5. 95% paired
  bootstrap CI (10,000 resamples) and a two-sided paired sign-flip test (100,000 flips), both seed 20261133.
- Secondary comparisons (Holm-adjusted as one family), held at exclude / IPC / nDCG@5 (Deviations,
  2026-11-30): strict P@5, MRR@5 and lenient P@5 for the primary pair; include vs exclude, BNS vs IPC and
  plain vs IPC per system; plain BM25 vs BM25 + stopwords.
- Writes results/scores_v2.json and results/scores_v2.md outside the repo; never overwrites unless --overwrite.

Usage (from the repository root):
    python backend/eval/score_gold_v2.py --needs PD05,PD04,H01,H02,G04,H03,H04,M02,S01 \
        [--adjudication CSV] [--in-dir DIR] [--out-dir DIR] [--reason TEXT] [--overwrite]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EVAL_DIR = Path(__file__).resolve().parent
BACKEND_DIR = EVAL_DIR.parent
REPO_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402
from eval import check_labels_v2 as cl  # noqa: E402
from eval import gold_v2_questions as gq  # noqa: E402
from eval.build_pool_v2 import POOL_NAME, RUN_IDS, RUNS_NAME, SYSTEMS, collapse  # noqa: E402
from eval.metrics import paired_bootstrap_ci  # noqa: E402

FROZEN_QUESTIONS_SHA256 = "9b91495f4eb5f04b9298799ef707fc84aca8074e119a94ff95c97568dc3f378f"
SEED = 20261133
BOOTSTRAP_RESAMPLES = 10_000
PERMUTATION_FLIPS = 100_000
ALPHA = 0.05
K = 5
DEEP_K = 10
STRICT, LENIENT = 2, 1
PRIMARY_A, PRIMARY_B = "bge_m3|exclude|ipc", "bm25_stopwords|exclude|ipc"
PRIMARY_METRIC = "ndcg5"
DEFAULT_REASON = "only these test needs were fully judged; see gold_spec_v2.md Deviations (2026-11-30)"
HELD_FIXED = ("Secondary comparisons hold the other factors at the primary setting: headnote exclude, IPC "
              "phrasing, graded nDCG@5 (the three primary-pair comparisons vary the metric only). "
              "Section 8 does not specify this; see Deviations (2026-11-30).")
METRICS = {
    "ndcg5": "nDCG@5", "strict_p5": "strict P@5", "lenient_p5": "lenient P@5", "mrr5": "MRR@5",
    "recall5": "recall@5 (pool)", "distractors5": "distractors@5",
    "ndcg10": "nDCG@10 (partial)", "recall10": "recall@10 (partial)", "judged10": "judged@10",
}
JSON_NAME, MD_NAME = "scores_v2.json", "scores_v2.md"


class ScoreError(Exception):
    """A refused scoring run; nothing is written."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- inputs and refusals

def check_questions(path: Path = gq.QUESTIONS_PATH) -> dict[str, Any]:
    data = path.read_bytes()
    if sha256_bytes(data) != FROZEN_QUESTIONS_SHA256:
        raise ScoreError(f"{path.name} does not have the frozen SHA-256 {FROZEN_QUESTIONS_SHA256}")
    try:
        return gq.validate(json.loads(data.decode("utf-8")))
    except gq.QuestionsError as exc:
        raise ScoreError(str(exc)) from exc


def parse_needs(text: str) -> list[str]:
    needs = [n.strip() for n in text.split(",") if n.strip()]
    if not needs:
        raise ScoreError("--needs is empty")
    dup = sorted({n for n in needs if needs.count(n) > 1})
    if dup:
        raise ScoreError(f"needs listed twice: {dup}")
    return needs


def check_needs(needs: list[str], doc: dict[str, Any], fully_judged: list[str]) -> None:
    split = {n["id"]: n["split"] for n in doc["needs"]}
    unknown = [n for n in needs if n not in split]
    dev = [n for n in needs if split.get(n) == "dev"]
    unjudged = [n for n in needs if n in split and split[n] == "test" and n not in fully_judged]
    problems = []
    if unknown:
        problems.append(f"unknown needs {unknown}")
    if dev:
        problems.append(f"dev needs are never scored {dev}")
    if unjudged:
        problems.append(f"needs not fully judged {unjudged}")
    if problems:
        raise ScoreError("; ".join(problems))


def load_doc_types(path: Path | None = None) -> dict[str, str]:
    """doc_id -> document type (in_scope, distractor, bns_era) from the v2 judgments file. Read-only."""
    path = path or config.corpus_paths("v2", "exclude").judgments
    types = {}
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                j = json.loads(line)
                types[j["doc_id"]] = j["type"]
    return types


def qrels_for(needs: list[str], row_map: dict[str, Any], final: dict[str, int]) -> dict[str, dict[str, int]]:
    """need -> {doc_id: final grade}; refuses a pooled row with no final grade."""
    qrels: dict[str, dict[str, int]] = {n: {} for n in needs}
    missing = []
    for r in row_map["rows"]:
        if r["need_id"] in qrels:
            if r["row_id"] not in final:
                missing.append(r["row_id"])
            else:
                qrels[r["need_id"]][r["doc_id"]] = final[r["row_id"]]
    if missing:
        raise ScoreError(f"{len(missing)} pooled rows of the scored needs have no final grade: {missing[:20]}")
    return qrels


def ranked_cases(runs: dict[str, dict[str, list[str]]], needs: list[str]) -> dict[str, dict[str, list[str]]]:
    missing = [r for r in RUN_IDS if r not in runs]
    if missing:
        raise ScoreError(f"runs missing from runs_v2.json: {missing}")
    gaps = [f"{r} {n}" for r in RUN_IDS for n in needs if n not in runs[r]]
    if gaps:
        raise ScoreError(f"(run, need) results missing: {gaps[:10]}")
    return {r: {n: [d for d, _, _ in collapse(runs[r][n])] for n in needs} for r in RUN_IDS}


def check_top5_graded(ranked: dict[str, dict[str, list[str]]], qrels: dict[str, dict[str, int]]) -> None:
    missing = [f"{r} {n} {d}" for r, by_need in ranked.items() for n, cases in by_need.items()
               for d in cases[:K] if d not in qrels[n]]
    if missing:
        raise ScoreError(f"{len(missing)} top-{K} cases have no grade (the pool and the runs disagree): {missing[:10]}")


# ---------------------------------------------------------------- metrics

def dcg(gains: list[int]) -> float:
    return sum(g / math.log2(i + 1) for i, g in enumerate(gains, start=1))


def ndcg_at_k(ranked: list[str], grades: dict[str, int], k: int) -> float | None:
    """Graded nDCG; the ideal ranking uses all judged cases of the need; unjudged cases gain 0."""
    ideal = dcg(sorted(grades.values(), reverse=True)[:k])
    if ideal == 0:
        return None
    return dcg([grades.get(d, 0) for d in ranked[:k]]) / ideal


def precision_at_k(ranked: list[str], grades: dict[str, int], k: int, threshold: int) -> float:
    return sum(grades.get(d, 0) >= threshold for d in ranked[:k]) / k


def mrr_at_k(ranked: list[str], grades: dict[str, int], k: int, threshold: int = STRICT) -> float:
    for rank, d in enumerate(ranked[:k], start=1):
        if grades.get(d, 0) >= threshold:
            return 1.0 / rank
    return 0.0


def recall_at_k(ranked: list[str], grades: dict[str, int], k: int, threshold: int = STRICT) -> float | None:
    relevant = sum(g >= threshold for g in grades.values())
    if relevant == 0:
        return None
    return sum(grades.get(d, 0) >= threshold for d in ranked[:k]) / relevant


def judged_at_k(ranked: list[str], grades: dict[str, int], k: int) -> float | None:
    top = ranked[:k]
    return sum(d in grades for d in top) / len(top) if top else None


def need_metrics(ranked: list[str], grades: dict[str, int], doc_types: dict[str, str]) -> dict[str, float | None]:
    return {
        "ndcg5": ndcg_at_k(ranked, grades, K),
        "strict_p5": precision_at_k(ranked, grades, K, STRICT),
        "lenient_p5": precision_at_k(ranked, grades, K, LENIENT),
        "mrr5": mrr_at_k(ranked, grades, K),
        "recall5": recall_at_k(ranked, grades, K),
        "distractors5": float(sum(doc_types[d] == "distractor" for d in ranked[:K])),
        "ndcg10": ndcg_at_k(ranked, grades, DEEP_K),
        "recall10": recall_at_k(ranked, grades, DEEP_K),
        "judged10": judged_at_k(ranked, grades, DEEP_K),
    }


def mean(values: list[float | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


# ---------------------------------------------------------------- statistics

def sign_flip_p(diffs: list[float], n_flips: int = PERMUTATION_FLIPS, seed: int = SEED) -> float:
    """Two-sided paired sign-flip permutation test on the mean difference; p = (hits + 1) / (flips + 1)."""
    n = len(diffs)
    observed = abs(sum(diffs)) / n
    rng = random.Random(seed)
    hits = 0
    for _ in range(n_flips):
        bits = rng.getrandbits(n)
        total = sum(-d if (bits >> i) & 1 else d for i, d in enumerate(diffs))
        if abs(total) / n >= observed - 1e-12:
            hits += 1
    return (hits + 1) / (n_flips + 1)


def holm(pvalues: list[float]) -> list[float]:
    """Holm step-down adjusted p-values, in the input order."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


def comparisons() -> list[dict[str, str]]:
    """The primary comparison, then the secondary family in spec order."""
    out = [{"label": "BGE-M3 vs BM25 + stopwords (primary)", "a": PRIMARY_A, "b": PRIMARY_B,
            "metric": PRIMARY_METRIC, "role": "primary"}]
    for metric in ("strict_p5", "mrr5", "lenient_p5"):
        out.append({"label": f"BGE-M3 vs BM25 + stopwords, {METRICS[metric]}", "a": PRIMARY_A, "b": PRIMARY_B,
                    "metric": metric, "role": "secondary"})
    for s in SYSTEMS:
        out.append({"label": f"{s}: headnote include vs exclude", "a": f"{s}|include|ipc", "b": f"{s}|exclude|ipc",
                    "metric": PRIMARY_METRIC, "role": "secondary"})
    for s in SYSTEMS:
        out.append({"label": f"{s}: BNS vs IPC phrasing", "a": f"{s}|exclude|bns", "b": f"{s}|exclude|ipc",
                    "metric": PRIMARY_METRIC, "role": "secondary"})
    for s in SYSTEMS:
        out.append({"label": f"{s}: plain vs IPC phrasing", "a": f"{s}|exclude|plain", "b": f"{s}|exclude|ipc",
                    "metric": PRIMARY_METRIC, "role": "secondary"})
    out.append({"label": "plain BM25 vs BM25 + stopwords", "a": "bm25|exclude|ipc", "b": "bm25_stopwords|exclude|ipc",
                "metric": PRIMARY_METRIC, "role": "secondary"})
    return out


def compare(spec: dict[str, str], per_need: dict[str, dict[str, dict[str, float | None]]],
            needs: list[str]) -> dict[str, Any]:
    a = [per_need[spec["a"]][n][spec["metric"]] for n in needs]
    b = [per_need[spec["b"]][n][spec["metric"]] for n in needs]
    diffs = [x - y for x, y in zip(a, b)]
    ci = paired_bootstrap_ci(a, b, n_resamples=BOOTSTRAP_RESAMPLES, seed=SEED)
    return {**spec, "mean_a": sum(a) / len(a), "mean_b": sum(b) / len(b), "mean_diff": ci["estimate"],
            "ci95": [ci["lower"], ci["upper"]], "p_sign_flip": sign_flip_p(diffs),
            "per_need_diff": dict(zip(needs, diffs)),
            "wins_ties_losses": [sum(d > 0 for d in diffs), sum(d == 0 for d in diffs), sum(d < 0 for d in diffs)]}


# ---------------------------------------------------------------- scoring

def score(needs: list[str], qrels: dict[str, dict[str, int]], runs: dict[str, dict[str, list[str]]],
          doc_types: dict[str, str], reason: str = DEFAULT_REASON) -> dict[str, Any]:
    ranked = ranked_cases(runs, needs)
    check_top5_graded(ranked, qrels)
    untyped = sorted({d for by_need in ranked.values() for cases in by_need.values() for d in cases[:K]
                      if d not in doc_types})
    if untyped:
        raise ScoreError(f"no document type for top-{K} cases: {untyped[:10]}")
    excluded = [n for n in needs if not any(g == STRICT for g in qrels[n].values())]
    scored = [n for n in needs if n not in excluded]
    if len(scored) < 2:
        raise ScoreError(f"fewer than 2 needs left to score after excluding needs with no grade-2 case {excluded}")
    per_need = {r: {n: need_metrics(ranked[r][n], qrels[n], doc_types) for n in scored} for r in RUN_IDS}
    runs_out = {r: {"mean": {m: mean([per_need[r][n][m] for n in scored]) for m in METRICS},
                    "per_need": per_need[r]} for r in RUN_IDS}
    results = [compare(spec, per_need, scored) for spec in comparisons()]
    secondary = [c for c in results if c["role"] == "secondary"]
    for c, adj in zip(secondary, holm([c["p_sign_flip"] for c in secondary])):
        c["p_holm"] = adj
        c["significant_holm"] = adj < ALPHA
    primary = results[0]
    primary["significant"] = primary["p_sign_flip"] < ALPHA
    return {
        "subset": {"needs_requested": needs, "needs_scored": scored, "reason": reason,
                   "note": f"Scored on a declared subset of {len(needs)} of the 24 test needs."},
        "excluded_no_strict_relevant": excluded,
        "small_n_warning": (f"n = {len(scored)} needs is small: confidence intervals are wide and tests have "
                            "little power. Read the per-need differences, not just the mean."),
        "pool_sizes": {n: len(qrels[n]) for n in scored},
        "grade_counts": {n: {g: sum(v == g for v in qrels[n].values()) for g in (0, 1, 2)} for n in scored},
        "settings": {"k": K, "deep_k": DEEP_K, "seed": SEED, "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
                     "permutation_flips": PERMUTATION_FLIPS, "alpha": ALPHA, "held_fixed": HELD_FIXED,
                     "depth10_note": "nDCG@10 and recall@10 are partially judged: unjudged cases count as 0; "
                                     "see judged@10."},
        "runs": runs_out,
        "primary": primary,
        "secondary": secondary,
    }


# ---------------------------------------------------------------- report

def _f(x: float | None, digits: int = 3) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"


def _cell(text: str) -> str:
    """Table-cell text: run ids contain '|', which would split a Markdown table cell."""
    return text.replace("|", "\\|")


def render_markdown(result: dict[str, Any], meta: dict[str, Any]) -> str:
    sub, p = result["subset"], result["primary"]
    scored = sub["needs_scored"]
    lines = ["# Corpus v2 retrieval scores (gold v2)", "",
             f"Spec: `backend/eval/gold_v2/gold_spec_v2.md` section 8. Created {meta['created_at_utc']} "
             f"at git `{meta['git_head'][:12]}`.", "",
             f"**Subset:** {sub['note']} Needs: {', '.join(sub['needs_requested'])}. Why: {sub['reason']}.", "",
             f"**Warning:** {result['small_n_warning']}", ""]
    if result["excluded_no_strict_relevant"]:
        lines += [f"Excluded (no grade-2 case after judging): {', '.join(result['excluded_no_strict_relevant'])}.", ""]
    lines += ["## Primary comparison", "",
              f"BGE-M3 minus BM25 + stopwords, headnote exclude, IPC phrasing, graded nDCG@5, over {len(scored)} "
              "test needs.", "",
              f"- Mean: BGE-M3 {_f(p['mean_a'])}, BM25 + stopwords {_f(p['mean_b'])}; difference "
              f"**{p['mean_diff']:+.3f}**, 95% paired bootstrap CI [{p['ci95'][0]:+.3f}, {p['ci95'][1]:+.3f}] "
              f"({BOOTSTRAP_RESAMPLES:,} resamples, seed {SEED}).",
              f"- Two-sided sign-flip permutation p = {p['p_sign_flip']:.4f} ({PERMUTATION_FLIPS:,} flips, seed "
              f"{SEED}); {'significant' if p['significant'] else 'not significant'} at alpha {ALPHA}.",
              f"- Needs where BGE-M3 is better / tied / worse: {' / '.join(map(str, p['wins_ties_losses']))}.", "",
              "| Need | BGE-M3 | BM25 + stopwords | Difference |", "|---|---|---|---|"]
    a_runs, b_runs = result["runs"][p["a"]]["per_need"], result["runs"][p["b"]]["per_need"]
    for n in scored:
        lines.append(f"| {n} | {_f(a_runs[n]['ndcg5'])} | {_f(b_runs[n]['ndcg5'])} | {p['per_need_diff'][n]:+.3f} |")
    lines += ["", "## Secondary comparisons (exploratory, Holm-adjusted as one family)", "", HELD_FIXED, "",
              "| Comparison (A vs B) | Metric | Mean A | Mean B | A - B | 95% CI | p | Holm p | Better / tied / worse |",
              "|---|---|---|---|---|---|---|---|---|"]
    for c in result["secondary"]:
        lines.append(f"| {c['label']} | {METRICS[c['metric']]} | {_f(c['mean_a'])} | {_f(c['mean_b'])} | "
                     f"{c['mean_diff']:+.3f} | [{c['ci95'][0]:+.3f}, {c['ci95'][1]:+.3f}] | {c['p_sign_flip']:.4f} | "
                     f"{c['p_holm']:.4f}{' *' if c['significant_holm'] else ''} | "
                     f"{' / '.join(map(str, c['wins_ties_losses']))} |")
    lines += ["", "\\* Holm-adjusted p < 0.05.", "", "Per-need differences (A - B):", "",
              "| Comparison | " + " | ".join(scored) + " |", "|---|" + "---|" * len(scored)]
    for c in result["secondary"]:
        lines.append(f"| {c['label']} ({METRICS[c['metric']]}) | "
                     + " | ".join(f"{c['per_need_diff'][n]:+.3f}" for n in scored) + " |")
    lines += ["", "## Mean per run", "", result["settings"]["depth10_note"], "",
              "| Run | " + " | ".join(METRICS.values()) + " |", "|---|" + "---|" * len(METRICS)]
    for r in RUN_IDS:
        means = result["runs"][r]["mean"]
        lines.append(f"| {_cell(r)} | " + " | ".join(_f(means[m]) for m in METRICS) + " |")
    lines += ["", "## nDCG@5 per need", "", "| Run | " + " | ".join(scored) + " |", "|---|" + "---|" * len(scored)]
    for r in RUN_IDS:
        lines.append(f"| {_cell(r)} | " + " | ".join(_f(result["runs"][r]["per_need"][n]["ndcg5"]) for n in scored) + " |")
    lines += ["", "## Judged pool per need", "", "| Need | Pooled cases | Grade 0 | Grade 1 | Grade 2 |",
              "|---|---|---|---|---|"]
    for n in scored:
        g = result["grade_counts"][n]
        lines.append(f"| {n} | {result['pool_sizes'][n]} | {g[0]} | {g[1]} | {g[2]} |")
    lines += ["", "## Inputs", ""] + [f"- {k}: `{v}`" for k, v in meta["inputs"].items()] + [""]
    return "\n".join(lines)


def _git_head() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_DIR, capture_output=True, check=True,
                              text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--needs", required=True, help="comma-separated, fully judged test needs")
    parser.add_argument("--adjudication", type=Path, help="CSV with row_id, final_grade, reason")
    parser.add_argument("--in-dir", type=Path, default=cl.DEFAULT_IN_DIR)
    parser.add_argument("--out-dir", type=Path, help="default: <in-dir>/results")
    parser.add_argument("--reason", default=DEFAULT_REASON)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    in_dir = args.in_dir.expanduser()
    try:
        out_dir = cl.results_dir(args.out_dir or in_dir / cl.RESULTS_NAME)
        targets = [out_dir / JSON_NAME, out_dir / MD_NAME]
        existing = [str(t) for t in targets if t.exists()]
        if existing and not args.overwrite:
            raise ScoreError(f"refusing to overwrite {existing} (pass --overwrite)")
        needs = parse_needs(args.needs)
        doc = check_questions()
        labels = cl.load_labels(in_dir)
        check_needs(needs, doc, cl.coverage(labels)["fully_judged_needs"])
        adjudicated = cl.read_adjudication(args.adjudication, labels) if args.adjudication else {}
        final = cl.final_grades(labels, adjudicated)
        pool_bytes = (in_dir / POOL_NAME).read_bytes()
        runs_bytes = (in_dir / RUNS_NAME).read_bytes()
        pool, runs_doc = json.loads(pool_bytes), json.loads(runs_bytes)
        if labels["row_map"]["pool_sha256"] != sha256_bytes(pool_bytes):
            raise ScoreError("sheet_rows_v2.json was built from a different pool_v2.json")
        if pool["runs_sha256"] != sha256_bytes(runs_bytes):
            raise ScoreError("pool_v2.json was built with a different runs_v2.json")
        if runs_doc["questions_sha256"] != FROZEN_QUESTIONS_SHA256:
            raise ScoreError("runs_v2.json was built from a different questions_v2.json")
        qrels = qrels_for(needs, labels["row_map"], final)
        result = score(needs, qrels, runs_doc["runs"], load_doc_types(), args.reason)
    except (ScoreError, cl.LabelError, FileNotFoundError) as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 1
    meta = {"created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_head": _git_head(),
            "spec": "backend/eval/gold_v2/gold_spec_v2.md section 8 and Deviations",
            "inputs": {"questions_sha256": FROZEN_QUESTIONS_SHA256, "pool_sha256": sha256_bytes(pool_bytes),
                       "runs_sha256": sha256_bytes(runs_bytes),
                       "adjudication": str(args.adjudication) if args.adjudication else "none",
                       "adjudicated_rows": len(adjudicated)}}
    out_dir.mkdir(parents=True, exist_ok=True)
    targets[0].write_text(json.dumps({"meta": meta, **result}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    targets[1].write_text(render_markdown(result, meta), encoding="utf-8")
    p = result["primary"]
    print(result["small_n_warning"])
    print(f"primary nDCG@5 difference {p['mean_diff']:+.3f}, CI [{p['ci95'][0]:+.3f}, {p['ci95'][1]:+.3f}], "
          f"p = {p['p_sign_flip']:.4f}")
    print("per need: " + ", ".join(f"{n} {d:+.3f}" for n, d in p["per_need_diff"].items()))
    print(f"wrote {targets[0]} and {targets[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
