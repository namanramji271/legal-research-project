"""Choose the claim-support thresholds (claim_support.SUPPORTED_MIN / WEAK_MIN) from the corpus alone.

Run from the repository root with:
    python backend/eval/calibrate_claim_support.py [--out PATH]

Never reads the QA test answers. Claims are sentences of the SCR headnotes of corpus v2 (reporter-
written; the app's chunks exclude them), split with claim_support.split_claims and kept when they
have 6-40 content words, at most 3 per judgment (seeded). Each is scored with claim_support's word
coverage against:
- hard negatives: every body chunk of ONE other judgment that shares an IPC section with it (the
  max over that judgment's chunks, i.e. a topically close wrong case), and
- same-judgment pairs: every body chunk of its own judgment (reported as a sanity check only;
  headnotes paraphrase, so this is not a clean positive set).
Rule, fixed before running: WEAK_MIN = 90th percentile of the hard-negative scores, SUPPORTED_MIN =
99th percentile, each rounded up to 0.01. So "weak" means more overlap than 90% of wrong cases reach,
"supported" more than 99% do.

Reads the corpus read-only through config.corpus_paths(). Writes numbers only (no corpus text) to
--out (default backend/eval/results/claim_support_calibration.json), which is committed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import claim_support  # noqa: E402
import config  # noqa: E402

DEFAULT_OUT = BACKEND_DIR / "eval" / "results" / "claim_support_calibration.json"
SEED = 2026
MIN_TOKENS, MAX_TOKENS = 6, 40
PER_JUDGMENT = 3
WEAK_PERCENTILE, SUPPORTED_PERCENTILE = 90, 99


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile (q in 0-100) of a non-empty list."""
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[rank - 1]


def round_up(value: float, step: float = 0.01) -> float:
    return round(math.ceil(round(value / step, 6)) * step, 2)


def _read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def calibrate(judgments: list[dict], chunks: list[dict], seed: int = SEED) -> dict:
    rng = random.Random(seed)
    tokens_by_case: dict[str, list] = defaultdict(list)
    for chunk in chunks:
        tokens_by_case[chunk["case_name"]].append(claim_support._positioned_tokens(chunk["text"]))
    by_section: dict[str, list[str]] = defaultdict(list)
    for j in judgments:
        for section in j.get("ipc_sections") or []:
            by_section[str(section)].append(j["case_name"])

    negatives, same = [], []
    used_judgments = 0
    for j in sorted(judgments, key=lambda r: r["case_name"]):
        name = j["case_name"]
        if not (j.get("headnote") or "").strip() or name not in tokens_by_case:
            continue
        others = sorted({o for s in j.get("ipc_sections") or [] for o in by_section[str(s)]
                         if o != name and o in tokens_by_case})
        if not others:
            continue
        claims = [c for c in claim_support.split_claims(j["headnote"])
                  if MIN_TOKENS <= len(set(claim_support.content_tokens(claim_support._strip_citations(c["text"]))))
                  <= MAX_TOKENS]
        if not claims:
            continue
        used_judgments += 1
        for claim in rng.sample(claims, min(PER_JUDGMENT, len(claims))):
            words = claim_support.content_tokens(claim_support._strip_citations(claim["text"]))
            other = rng.choice(others)
            negatives.append(max(claim_support.best_window(words, "", t)["score"] for t in tokens_by_case[other]))
            same.append(max(claim_support.best_window(words, "", t)["score"] for t in tokens_by_case[name]))

    weak = round_up(percentile(negatives, WEAK_PERCENTILE))
    supported = round_up(percentile(negatives, SUPPORTED_PERCENTILE))
    quantiles = (10, 25, 50, 75, 90, 95, 99)
    return {
        "method": claim_support.METHOD,
        "seed": seed,
        "rule": f"weak = p{WEAK_PERCENTILE}, supported = p{SUPPORTED_PERCENTILE} of hard-negative scores, rounded up to 0.01",
        "judgments_used": used_judgments,
        "claims": len(negatives),
        "hard_negative_quantiles": {f"p{q}": percentile(negatives, q) for q in quantiles},
        "same_judgment_quantiles": {f"p{q}": percentile(same, q) for q in quantiles},
        "same_judgment_at_or_above": {
            "weak": round(sum(s >= weak for s in same) / len(same), 4),
            "supported": round(sum(s >= supported for s in same) / len(same), 4),
        },
        "thresholds": {"supported": supported, "weak": weak},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    paths = config.corpus_paths("v2", "exclude")
    report = calibrate(_read_jsonl(paths.judgments), _read_jsonl(paths.chunks))
    report["inputs_sha256"] = {"judgments": _sha256(paths.judgments), "chunks": _sha256(paths.chunks)}
    report["module_params"] = {"stem_chars": claim_support.STEM_CHARS,
                               "min_window_tokens": claim_support.MIN_WINDOW_TOKENS}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: report[k] for k in ("claims", "judgments_used", "hard_negative_quantiles",
                                             "same_judgment_quantiles", "same_judgment_at_or_above",
                                             "thresholds")}, indent=2))
    print(f"Written: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
