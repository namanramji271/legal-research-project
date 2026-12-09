"""Claim-level support on the 20 QA check v2 answers, and agreement with hand labels.

Run from the repository root with:
    python backend/eval/evaluate_claim_support.py score --cache-only --out-dir DIR
    python backend/eval/evaluate_claim_support.py agree --out-dir DIR --labels a.csv [--labels b.csv]

score (never calls Gemini): replays the 20 questions of backend/eval/test_qa_questions_v2.json through
qa.ask_question() with the app defaults, answers read from the eval disk cache only (backend/eval/cache;
it stops before writing anything if a prompt is uncached), and takes /ask's claim_support field. It prints
the thresholds and the commit that froze them (backend/eval/results/claim_support_calibration.json), counts
per label and reason (overall and per category), every claim where the "reported from another case" rule
fires, label counts at thresholds +-0.05 (sensitivity only; the thresholds are not chosen here), and the
known B1 check: the "rarest of rare" claim cited to Mithu must come out weak or unsupported (exit 4 and a
WARNING otherwise). It writes to --out-dir, which must be outside the repository:
- claims.csv: every claim with the tool's label, reason, score, best case, excerpt, attributed_to, and
  empty human_label / notes columns;
- claims_blind.csv: for hand labelling without seeing the tool: question_id, category, claim_index,
  claim_sha, claim_text, cited_cases, excerpt (the passages Gemini saw, in full: the cited cases' passages,
  or all five when the claim cites none), human_label, notes;
- claim_support.json: everything above.

agree: reads one or two hand-label files (claims_blind.csv or claims.csv with human_label filled in:
supported, weak, unsupported, no-source), joined to <out-dir>/claims.csv on question_id, claim_index and
claim_sha (it refuses rows whose claim no longer matches). Reports human vs human first (agreement, Cohen's
kappa over the 4 labels and for unsupported vs the rest; disagreements written to disagreements.csv to
settle), then each human vs the tool, then the tool vs the agreed labels (rows where both humans agree):
confusion matrix, kappa, precision / recall / F1 of "unsupported" detection and of "flagged" (weak or
unsupported), with 95% bootstrap intervals over questions (seed 2026). Writes agreement.json.

NOTE: the "reported from another case" rule (claim_support.reported_from_other_case) was designed after
seeing B1 (the rarest-of-rare -> Mithu mistake), so its result on B1 is not a held-out test; the hand
labels are.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import subprocess
import os
import sys
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterator

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
EVAL_DIR = Path(__file__).resolve().parent
QUESTIONS_PATH = EVAL_DIR / "test_qa_questions_v2.json"
CALIBRATION_PATH = EVAL_DIR / "results" / "claim_support_calibration.json"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Evals stay on Gemini (llm.GEMINI_MODEL) whatever LLM_PROVIDER the app uses: the paper's numbers
# and the eval cache keys (qa.MODEL_NAME) must stay reproducible.
os.environ["LLM_PROVIDER"] = "gemini"

import claim_support  # noqa: E402
import config  # noqa: E402
import qa  # noqa: E402
from eval import qa_cache  # noqa: E402
from eval.evaluate_qa_check_v2 import check_app_defaults, validate_questions  # noqa: E402
from eval.evaluate_qa_production import CONTEXT_MODE, N_RESULTS, _Hooks  # noqa: E402

LABELS = claim_support.LABELS
FLAGGED = {"weak", "unsupported"}
CSV_COLUMNS = ["question_id", "category", "claim_index", "claim_sha", "claim_text", "cited_cases", "label",
               "reason", "score", "best_case", "excerpt", "attributed_to", "human_label", "notes"]
BLIND_COLUMNS = ["question_id", "category", "claim_index", "claim_sha", "claim_text", "cited_cases",
                 "excerpt", "human_label", "notes"]
B1_ID, B1_PHRASE = "B1", "rarest of rare"
SENSITIVITY = 0.05
BOOTSTRAP_SEED, BOOTSTRAP_REPS = 2026, 2000
EXIT_B1_CHECK = 4


class UncachedPrompt(RuntimeError):
    pass


# ---------------------------------------------------------------- helpers

def claim_sha(question_id: str, text: str) -> str:
    return hashlib.sha256(f"{question_id}\n{text}".encode("utf-8")).hexdigest()[:12]


def outside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(REPO_ROOT.resolve())
    except ValueError:
        return True
    return False


def thresholds_commit(path: Path = CALIBRATION_PATH) -> str:
    """The commit that last changed the calibration file ('+modified' if the working copy differs)."""
    try:
        commit = subprocess.run(["git", "log", "-1", "--format=%H", "--", str(path)], cwd=REPO_ROOT,
                                capture_output=True, text=True, check=True).stdout.strip() or "uncommitted"
        dirty = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", str(path)], cwd=REPO_ROOT).returncode
        return commit + ("+modified" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def check_frozen_thresholds(path: Path = CALIBRATION_PATH) -> dict[str, float]:
    frozen = json.loads(path.read_text(encoding="utf-8"))["thresholds"]
    in_code = {"supported": claim_support.SUPPORTED_MIN, "weak": claim_support.WEAK_MIN}
    if in_code != frozen:
        raise RuntimeError(f"claim_support thresholds {in_code} differ from the calibration file {frozen}")
    return frozen


@contextmanager
def thresholds(supported: float, weak: float) -> Iterator[None]:
    saved = claim_support.SUPPORTED_MIN, claim_support.WEAK_MIN
    claim_support.SUPPORTED_MIN, claim_support.WEAK_MIN = supported, weak
    try:
        yield
    finally:
        claim_support.SUPPORTED_MIN, claim_support.WEAK_MIN = saved


def _cache_only_hook(cache_dir: Path) -> Callable[[str], Any]:
    def hook(prompt: str):
        cached = qa_cache.read_cached_answer(qa_cache.cache_key(qa.MODEL_NAME, prompt), cache_dir)
        if cached is None:
            raise UncachedPrompt("uncached prompt")
        return SimpleNamespace(text=cached)
    return hook


def _passage_block(chunk: dict[str, Any], years: dict[str, Any]) -> str:
    name = chunk["case_name"]
    return f"[{name}, {years.get(name, chunk.get('year'))}]\n{chunk.get('chunk_text') or chunk.get('snippet') or ''}"


def claim_rows(entry: dict[str, Any], support: dict[str, Any], chunks: list[dict[str, Any]],
               years: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    blocks = {c["case_name"]: _passage_block(c, years) for c in chunks}
    for claim in support["claims"]:
        best = max(claim["evidence"], key=lambda e: e["score"]) if claim["evidence"] else None
        weakest = (max(claim["evidence"], key=lambda e: claim_support.LABEL_ORDER.index(e["label"]))
                   if claim["cited_cases"] and claim["evidence"] else best)
        shown = claim["cited_cases"] or list(blocks)
        fired = next((e for e in claim["evidence"] if e.get("attributed_to")), None)
        rows.append({
            "question_id": entry["id"], "category": entry["category"], "claim_index": claim["index"],
            "claim_sha": claim_sha(entry["id"], claim["text"]), "claim_text": claim["text"],
            "cited_cases": " | ".join(claim["cited_cases"]), "label": claim["label"], "reason": claim["reason"],
            "score": claim["score"], "best_case": weakest["case_name"] if weakest else "",
            "excerpt": weakest["excerpt"] if weakest else "",
            "attributed_to": fired["attributed_to"] if fired else "",
            "attributed_case": fired["case_name"] if fired else "",
            "attributed_score": fired["score"] if fired else "",
            "blind_excerpt": "\n\n".join(blocks[n] for n in shown if n in blocks),
            "human_label": "", "notes": "",
        })
    return rows


def _write_csv(path: Path, columns: list[str], rows: list[dict[str, Any]], rename: dict[str, str] | None = None) -> None:
    rename = rename or {}
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(rename.get(col, col), "") for col in columns})


def b1_check(rows: list[dict[str, Any]]) -> tuple[bool, str]:
    hits = [r for r in rows if r["question_id"] == B1_ID and B1_PHRASE in r["claim_text"].lower()]
    if not hits:
        return False, f"no {B1_ID} claim contains '{B1_PHRASE}'"
    bad = [r for r in hits if r["label"] not in FLAGGED]
    text = "; ".join(f"claim {r['claim_index']}: {r['label']} ({r['reason']}, score {r['score']}"
                     + (f", attributed to {r['attributed_to']}" if r["attributed_to"] else "") + ")" for r in hits)
    return not bad, text


# ---------------------------------------------------------------- score

def score(questions: list[dict[str, Any]], out_dir: Path, *, cache_dir: Path = qa_cache.CACHE_DIR,
          out: Callable[[str], None] = print) -> dict[str, Any]:
    if not outside_repo(out_dir):
        raise ValueError(f"--out-dir must be outside the repository: {out_dir}")
    validate_questions(questions)
    check_app_defaults(config.SETTINGS)
    frozen = check_frozen_thresholds()
    commit = thresholds_commit()
    from decision_year import years_by_case
    years = years_by_case()

    answers: list[tuple[dict, dict, list]] = []
    missing: list[str] = []
    with _Hooks(_cache_only_hook(cache_dir)) as hooks:
        for entry in questions:
            hooks.reset()
            try:
                response = qa.ask_question(entry["question"], n_results=N_RESULTS, context_mode=CONTEXT_MODE)
            except UncachedPrompt:
                missing.append(entry["id"])
                continue
            answers.append((entry, response, list(hooks.last_chunks)))
    if missing:
        raise RuntimeError(f"uncached prompt(s): {', '.join(missing)}; no Gemini call made, no files written")

    rows: list[dict[str, Any]] = []
    sensitivity: dict[str, Counter] = {}
    deltas = {"-0.05": -SENSITIVITY, "+0.05": SENSITIVITY}
    for entry, response, chunks in answers:
        support = response["claim_support"]
        if support is None:
            raise RuntimeError(f"{entry['id']}: claim_support failed")
        rows.extend(claim_rows(entry, support, chunks, years))
        for name, delta in deltas.items():
            with thresholds(round(frozen["supported"] + delta, 2), round(frozen["weak"] + delta, 2)):
                alt = claim_support.score_claims(response["answer"], chunks, years=years)
            sensitivity.setdefault(name, Counter()).update(c["label"] for c in alt["claims"])

    overall = Counter(r["label"] for r in rows)
    per_category = {cat: Counter(r["label"] for r in rows if r["category"] == cat)
                    for cat in dict.fromkeys(q["category"] for q in questions)}
    reasons = Counter(r["reason"] for r in rows)
    fired = [r for r in rows if r["attributed_to"]]
    b1_ok, b1_text = b1_check(rows)

    out(f"Thresholds: supported >= {frozen['supported']}, weak >= {frozen['weak']} "
        f"(frozen in commit {commit}, {CALIBRATION_PATH.relative_to(REPO_ROOT).as_posix()})")
    out(f"Answers: {len(answers)}; claims: {len(rows)}")
    out("Labels: " + ", ".join(f"{label} {overall[label]}" for label in LABELS))
    for cat, counts in per_category.items():
        out(f"  {cat}: " + ", ".join(f"{label} {counts[label]}" for label in LABELS))
    out("Reasons: " + ", ".join(f"{k} {v}" for k, v in sorted(reasons.items())))
    for name, counts in sensitivity.items():
        out(f"Sensitivity (thresholds {name}): " + ", ".join(f"{label} {counts[label]}" for label in LABELS))
    out(f"'Reported from another case' fired on {len(fired)} claim(s):")
    for r in fired:
        out(f"  {r['question_id']} claim {r['claim_index']} [claim {r['label']}] cited {r['attributed_case']} "
            f"(link score {r['attributed_score']}) -> passage credits {r['attributed_to']}: {r['claim_text']}")
    out(("B1 check OK: " if b1_ok else "WARNING: B1 check FAILED: ") + b1_text)

    out_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(out_dir / "claims.csv", CSV_COLUMNS, rows)
    _write_csv(out_dir / "claims_blind.csv", BLIND_COLUMNS, rows, rename={"excerpt": "blind_excerpt"})
    report = {
        "method": claim_support.METHOD, "thresholds": frozen, "thresholds_commit": commit,
        "answers": len(answers), "claims": len(rows), "labels": dict(overall),
        "per_category": {k: dict(v) for k, v in per_category.items()}, "reasons": dict(reasons),
        "sensitivity": {k: dict(v) for k, v in sensitivity.items()},
        "reported_from_other_case": [{k: r[k] for k in ("question_id", "claim_index", "claim_text", "attributed_case",
                                                        "attributed_score", "attributed_to", "label")} for r in fired],
        "b1_check": {"ok": b1_ok, "detail": b1_text},
        "rows": [{k: r[k] for k in CSV_COLUMNS if k not in ("human_label", "notes")} for r in rows],
    }
    (out_dir / "claim_support.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8")
    out(f"Written: {out_dir / 'claims.csv'}, {out_dir / 'claims_blind.csv'}, {out_dir / 'claim_support.json'}")
    return report


# ---------------------------------------------------------------- agreement maths

def normalise_label(label: str) -> str:
    label = (label or "").strip().lower().replace("_", "-").replace(" ", "-")
    return {"nosource": "no-source", "no-source": "no-source"}.get(label, label)


def cohen_kappa(a: list[str], b: list[str], labels: tuple[str, ...] | None = None) -> float | None:
    n = len(a)
    if n == 0 or n != len(b):
        return None
    labels = labels or tuple(sorted(set(a) | set(b)))
    observed = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[l] * cb[l] for l in labels) / (n * n)
    if expected == 1:
        return 1.0 if observed == 1 else 0.0
    return (observed - expected) / (1 - expected)


def binary(labels: list[str], positive: set[str]) -> list[str]:
    return ["pos" if l in positive else "neg" for l in labels]


def prf(truth: list[str], predicted: list[str], positive: set[str]) -> dict[str, float | int | None]:
    tp = sum(t in positive and p in positive for t, p in zip(truth, predicted))
    fp = sum(t not in positive and p in positive for t, p in zip(truth, predicted))
    fn = sum(t in positive and p not in positive for t, p in zip(truth, predicted))
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = (2 * precision * recall / (precision + recall)) if precision and recall else (
        0.0 if precision is not None and recall is not None else None)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


def confusion(truth: list[str], predicted: list[str]) -> dict[str, dict[str, int]]:
    return {t: {p: sum(1 for x, y in zip(truth, predicted) if x == t and y == p) for p in LABELS} for t in LABELS}


def bootstrap_ci(groups: list[str], truth: list[str], predicted: list[str],
                 stat: Callable[[list[str], list[str]], float | None],
                 reps: int = BOOTSTRAP_REPS, seed: int = BOOTSTRAP_SEED) -> list[float] | None:
    """95% percentile interval resampling whole questions (clusters) with replacement."""
    by_group: dict[str, list[int]] = defaultdict(list)
    for i, g in enumerate(groups):
        by_group[g].append(i)
    keys = sorted(by_group)
    if len(keys) < 2:
        return None
    rng = random.Random(seed)
    values = []
    for _ in range(reps):
        idx = [i for g in (rng.choice(keys) for _ in keys) for i in by_group[g]]
        value = stat([truth[i] for i in idx], [predicted[i] for i in idx])
        if value is not None:
            values.append(value)
    if not values:
        return None
    values.sort()
    return [round(values[int(0.025 * (len(values) - 1))], 4), round(values[int(0.975 * (len(values) - 1))], 4)]


def compare(name: str, groups: list[str], truth: list[str], predicted: list[str]) -> dict[str, Any]:
    unsupported, flagged = {"unsupported"}, FLAGGED
    result = {
        "name": name, "n": len(truth),
        "agreement": round(sum(t == p for t, p in zip(truth, predicted)) / len(truth), 4) if truth else None,
        "kappa": cohen_kappa(truth, predicted, LABELS),
        "kappa_unsupported_vs_rest": cohen_kappa(binary(truth, unsupported), binary(predicted, unsupported)),
        "unsupported": prf(truth, predicted, unsupported),
        "flagged": prf(truth, predicted, flagged),
        "confusion": confusion(truth, predicted),
    }
    result["kappa_ci95"] = bootstrap_ci(groups, truth, predicted, lambda t, p: cohen_kappa(t, p, LABELS))
    result["unsupported_f1_ci95"] = bootstrap_ci(groups, truth, predicted,
                                                 lambda t, p: prf(t, p, unsupported)["f1"])
    return result


def read_labels(path: Path, tool: dict[tuple, dict]) -> dict[tuple, str]:
    labels: dict[tuple, str] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row["question_id"], int(row["claim_index"]))
            if key not in tool:
                raise ValueError(f"{path.name}: {key} is not in claims.csv")
            if row["claim_sha"] != tool[key]["claim_sha"]:
                raise ValueError(f"{path.name}: {key} claim_sha differs from claims.csv (claims changed?)")
            label = normalise_label(row.get("human_label", ""))
            if not label:
                continue
            if label not in LABELS:
                raise ValueError(f"{path.name}: {key} has label {row['human_label']!r}; use one of {', '.join(LABELS)}")
            labels[key] = label
    return labels


def _fmt(value: Any) -> str:
    return "n/a" if value is None else (f"{value:.3f}" if isinstance(value, float) else str(value))


def _print_comparison(result: dict[str, Any], out: Callable[[str], None]) -> None:
    out(f"{result['name']}: n={result['n']}, agreement {_fmt(result['agreement'])}, kappa {_fmt(result['kappa'])} "
        f"(95% CI {result['kappa_ci95']}), kappa unsupported-vs-rest {_fmt(result['kappa_unsupported_vs_rest'])}")
    for key in ("unsupported", "flagged"):
        m = result[key]
        out(f"  {key}: precision {_fmt(m['precision'])}, recall {_fmt(m['recall'])}, F1 {_fmt(m['f1'])} "
            f"(tp {m['tp']}, fp {m['fp']}, fn {m['fn']})"
            + (f", F1 95% CI {result['unsupported_f1_ci95']}" if key == "unsupported" else ""))
    out("  confusion (rows = reference, columns = compared): " + json.dumps(result["confusion"]))


def agree(out_dir: Path, label_paths: list[Path], *, out: Callable[[str], None] = print) -> dict[str, Any]:
    if not 1 <= len(label_paths) <= 2:
        raise ValueError("give one or two --labels files")
    with (out_dir / "claims.csv").open(encoding="utf-8", newline="") as handle:
        tool = {(r["question_id"], int(r["claim_index"])): r for r in csv.DictReader(handle)}
    humans = [read_labels(p, tool) for p in label_paths]
    names = [p.stem for p in label_paths]
    report: dict[str, Any] = {"files": [str(p) for p in label_paths], "comparisons": []}

    if len(humans) == 2:
        both = sorted(set(humans[0]) & set(humans[1]))
        result = compare(f"{names[0]} vs {names[1]} (human vs human)", [k[0] for k in both],
                         [humans[0][k] for k in both], [humans[1][k] for k in both])
        report["comparisons"].append(result)
        _print_comparison(result, out)
        disagreements = [k for k in both if humans[0][k] != humans[1][k]]
        with (out_dir / "disagreements.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["question_id", "claim_index", "claim_sha", "claim_text", f"label_{names[0]}",
                             f"label_{names[1]}", "settled_label"])
            for k in disagreements:
                writer.writerow([k[0], k[1], tool[k]["claim_sha"], tool[k]["claim_text"], humans[0][k],
                                 humans[1][k], ""])
        out(f"  {len(disagreements)} disagreement(s) written to {out_dir / 'disagreements.csv'}")
        report["disagreements"] = len(disagreements)

    for name, labels in zip(names, humans):
        keys = sorted(labels)
        result = compare(f"{name} vs tool", [k[0] for k in keys], [labels[k] for k in keys],
                         [tool[k]["label"] for k in keys])
        report["comparisons"].append(result)
        _print_comparison(result, out)

    if len(humans) == 2:
        agreed = sorted(k for k in set(humans[0]) & set(humans[1]) if humans[0][k] == humans[1][k])
        result = compare("agreed labels vs tool", [k[0] for k in agreed], [humans[0][k] for k in agreed],
                         [tool[k]["label"] for k in agreed])
        report["comparisons"].append(result)
        _print_comparison(result, out)

    (out_dir / "agreement.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    out(f"Written: {out_dir / 'agreement.json'}")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("score", help="label every claim of the 20 cached answers")
    s.add_argument("--cache-only", action="store_true", required=True,
                   help="required: answers come from the eval disk cache only; never calls Gemini")
    s.add_argument("--out-dir", type=Path, required=True, help="output folder outside the repository")
    s.add_argument("--questions", type=Path, default=QUESTIONS_PATH)
    a = sub.add_parser("agree", help="agreement of hand labels with each other and the tool")
    a.add_argument("--out-dir", type=Path, required=True, help="the score run's folder (claims.csv)")
    a.add_argument("--labels", type=Path, action="append", required=True, help="hand-label CSV (once or twice)")
    args = parser.parse_args(argv)
    try:
        if args.mode == "score":
            report = score(json.loads(args.questions.read_text(encoding="utf-8")), args.out_dir)
            return 0 if report["b1_check"]["ok"] else EXIT_B1_CHECK
        agree(args.out_dir, args.labels)
        return 0
    except (RuntimeError, ValueError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
