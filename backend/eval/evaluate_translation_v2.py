"""Additional analysis, NOT pre-registered: BNS -> IPC query translation on the corpus v2 gold set.

Logged under Deviations (2026-11-30) in backend/eval/gold_v2/gold_spec_v2.md. Uses the existing grades
only (no new judging) and never calls Gemini.

1. Reproduction check: re-runs the untranslated IPC and BNS phrasings (headnote exclude, the 4 systems,
   all 30 needs) through build_pool_v2.production_retriever(), the code that built the pool, and counts
   how many (run, need) results match runs_v2.json (all 100 chunk ids, and the top-5 cases).
2. Translated runs: the BNS phrasing passed through query_translation.translate_query(), same systems.
3. (a) nDCG@5 on the 9 judged test needs with the adjudicated grades (score_gold_v2 / check_labels_v2
   functions). Cases outside the judged pool count as 0, so translated scores are a LOWER BOUND; judged@5
   is reported. IPC and BNS-untranslated come from the stored runs (fully judged at depth 5).
   (b) IPC <-> BNS consistency on all 30 needs: top-5 case overlap (count out of 5 and Jaccard) between
   the IPC phrasing and the BNS phrasing, untranslated vs translated, per system.
4. Writes results/translation_eval.json and translation_eval.md outside the repo.

Usage (from the repository root):
    python backend/eval/evaluate_translation_v2.py --adjudication CSV [--in-dir DIR] [--out-dir DIR] [--overwrite]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

EVAL_DIR = Path(__file__).resolve().parent
BACKEND_DIR = EVAL_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from eval import build_pool_v2 as bp  # noqa: E402
from eval import check_labels_v2 as cl  # noqa: E402
from eval import score_gold_v2 as ss  # noqa: E402
from query_translation import translate_query  # noqa: E402

HEADNOTE = "exclude"
JUDGED_NEEDS = ("PD05", "PD04", "H01", "H02", "G04", "H03", "H04", "M02", "S01")
VARIANTS = ("ipc", "bns", "bns_translated")
JSON_NAME, MD_NAME = "translation_eval.json", "translation_eval.md"
NOT_PREREGISTERED = ("Additional analysis, not pre-registered: BNS->IPC query translation evaluated on the 9 "
                     "judged needs and top-5 overlap on all 30 needs (gold_spec_v2.md Deviations, 2026-11-30).")
SYSTEM_NAMES = {"bm25": "BM25", "bm25_stopwords": "BM25 + stopwords", "minilm": "MiniLM", "bge_m3": "BGE-M3"}

Runner = Callable[[str, str], list[str]]  # (system, query) -> ranked chunk ids


def run_id(system: str, phrasing: str) -> str:
    return f"{system}|{HEADNOTE}|{phrasing}"


def top_cases(chunk_ids: list[str], k: int = ss.K) -> list[str]:
    return [doc_id for doc_id, _c, _r in bp.collapse(chunk_ids)][:k]


def make_runner() -> Runner:
    retrieve = bp.production_retriever()
    index = bp.ChunkIndex.for_variant(HEADNOTE)

    def run(system: str, query: str) -> list[str]:
        return [index.chunk_id(r) for r in retrieve(system, HEADNOTE, query)[: bp.CHUNK_DEPTH]]

    return run


def reproduce(doc: dict[str, Any], stored: dict[str, dict[str, list[str]]], run: Runner) -> dict[str, Any]:
    """Re-run the untranslated IPC and BNS phrasings and compare them with runs_v2.json."""
    per_run = {}
    for system in bp.SYSTEMS:
        for phrasing in ("ipc", "bns"):
            rid = run_id(system, phrasing)
            exact = top5 = 0
            differing = []
            for need in doc["needs"]:
                fresh = run(system, need["phrasings"][phrasing])
                old = stored[rid][need["id"]]
                exact += fresh == old
                same5 = top_cases(fresh) == top_cases(old)
                top5 += same5
                if not same5:
                    differing.append(need["id"])
            per_run[rid] = {"needs": len(doc["needs"]), "chunks_identical": exact, "top5_identical": top5,
                            "top5_differs": differing}
    total = sum(r["needs"] for r in per_run.values())
    return {"per_run": per_run, "total": total,
            "chunks_identical": sum(r["chunks_identical"] for r in per_run.values()),
            "top5_identical": sum(r["top5_identical"] for r in per_run.values())}


def translated_runs(doc: dict[str, Any], run: Runner) -> tuple[dict[str, dict[str, list[str]]], dict[str, Any]]:
    queries = {n["id"]: translate_query(n["phrasings"]["bns"], enabled=True) for n in doc["needs"]}
    runs = {system: {nid: run(system, q) for nid, (q, _t) in queries.items()} for system in bp.SYSTEMS}
    info = {nid: {"query": q, "translations": [(t["bns"], t["ipc"]) for t in tr]} for nid, (q, tr) in queries.items()}
    return runs, info


def ranked_variants(doc: dict[str, Any], stored: dict, translated: dict) -> dict[str, dict[str, dict[str, list[str]]]]:
    """system -> variant -> need -> top cases (depth 5)."""
    return {system: {"ipc": {n["id"]: top_cases(stored[run_id(system, "ipc")][n["id"]]) for n in doc["needs"]},
                     "bns": {n["id"]: top_cases(stored[run_id(system, "bns")][n["id"]]) for n in doc["needs"]},
                     "bns_translated": {n["id"]: top_cases(translated[system][n["id"]]) for n in doc["needs"]}}
            for system in bp.SYSTEMS}


def score_judged(top: dict, qrels: dict[str, dict[str, int]], needs: tuple[str, ...] = JUDGED_NEEDS) -> dict[str, Any]:
    out = {}
    for system, variants in top.items():
        out[system] = {}
        for variant in VARIANTS:
            per_need = {n: {"ndcg5": ss.ndcg_at_k(variants[variant][n], qrels[n], ss.K),
                            "judged5": ss.judged_at_k(variants[variant][n], qrels[n], ss.K)} for n in needs}
            out[system][variant] = {"mean_ndcg5": ss.mean([v["ndcg5"] for v in per_need.values()]),
                                    "mean_judged5": ss.mean([v["judged5"] for v in per_need.values()]),
                                    "per_need": per_need}
    return out


def overlap(a: list[str], b: list[str]) -> tuple[int, float]:
    sa, sb = set(a), set(b)
    union = sa | sb
    return len(sa & sb), (len(sa & sb) / len(union) if union else 1.0)


def consistency(doc: dict[str, Any], top: dict) -> dict[str, Any]:
    families = {n["id"]: n["family"] for n in doc["needs"]}
    out = {}
    for system, variants in top.items():
        per_need = {}
        for nid in families:
            c0, j0 = overlap(variants["ipc"][nid], variants["bns"][nid])
            c1, j1 = overlap(variants["ipc"][nid], variants["bns_translated"][nid])
            per_need[nid] = {"untranslated": {"count": c0, "jaccard": j0}, "translated": {"count": c1, "jaccard": j1}}
        summary = {}
        for label, ids in [("all", list(families))] + [(f, [n for n in families if families[n] == f])
                                                       for f in sorted(set(families.values()))]:
            summary[label] = {k: {"mean_count": ss.mean([per_need[n][k]["count"] for n in ids]),
                                  "mean_jaccard": ss.mean([per_need[n][k]["jaccard"] for n in ids]),
                                  "identical_top5": sum(per_need[n][k]["count"] == ss.K for n in ids),
                                  "needs": len(ids)}
                              for k in ("untranslated", "translated")}
        out[system] = {"summary": summary, "per_need": per_need}
    return out


def _f(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def render_markdown(result: dict[str, Any]) -> str:
    rep, scores, cons = result["reproduction"], result["judged"], result["consistency"]
    lines = ["# BNS -> IPC query translation: corpus v2 gold set", "",
             f"**{NOT_PREREGISTERED}**", "",
             f"Created {result['meta']['created_at_utc']} at git `{result['meta']['git_head'][:12]}`. Headnote "
             "exclude. No new judging; no Gemini calls.", "",
             "## 1. Reproduction check", "",
             f"The untranslated IPC and BNS runs were re-run with the code that built the pool: "
             f"{rep['top5_identical']}/{rep['total']} (run, need) top-5 case lists and {rep['chunks_identical']}/"
             f"{rep['total']} full 100-chunk lists match `runs_v2.json`.", "",
             "| Run | Top-5 identical | 100 chunks identical | Needs whose top 5 differ |", "|---|---|---|---|"]
    for rid, r in rep["per_run"].items():
        lines.append(f"| {ss._cell(rid)} | {r['top5_identical']}/{r['needs']} | {r['chunks_identical']}/{r['needs']} | "
                     f"{', '.join(r['top5_differs']) or '-'} |")
    lines += ["", "## 2. nDCG@5 on the 9 judged test needs (lower bound for translated)", "",
              "Adjudicated grades; a case outside the judged pool counts as 0, so the translated score is a lower "
              "bound (see judged@5). IPC and untranslated BNS are fully judged at depth 5. Descriptive only: "
              f"n = {len(JUDGED_NEEDS)} needs, no tests.", "",
              "| System | IPC | BNS untranslated | BNS translated | judged@5 (translated) | Translated - untranslated |",
              "|---|---|---|---|---|---|"]
    for system, v in scores.items():
        diff = v["bns_translated"]["mean_ndcg5"] - v["bns"]["mean_ndcg5"]
        lines.append(f"| {SYSTEM_NAMES[system]} | {_f(v['ipc']['mean_ndcg5'])} | {_f(v['bns']['mean_ndcg5'])} | "
                     f"{_f(v['bns_translated']['mean_ndcg5'])} | {_f(v['bns_translated']['mean_judged5'])} | "
                     f"{diff:+.3f} |")
    lines += ["", "Per need (nDCG@5: IPC / BNS untranslated / BNS translated, judged@5 of translated):", "",
              "| Need | " + " | ".join(SYSTEM_NAMES[s] for s in scores) + " |", "|---|" + "---|" * len(scores)]
    for n in JUDGED_NEEDS:
        cells = []
        for system, v in scores.items():
            cells.append(" / ".join(_f(v[k]["per_need"][n]["ndcg5"]) for k in VARIANTS)
                         + f" ({_f(v['bns_translated']['per_need'][n]['judged5'])})")
        lines.append(f"| {n} | " + " | ".join(cells) + " |")
    lines += ["", "## 3. IPC <-> BNS consistency on all 30 needs (top-5 case overlap with the IPC phrasing)", "",
              "| System | Untranslated: mean overlap /5 | Jaccard | identical top 5 | Translated: mean overlap /5 | "
              "Jaccard | identical top 5 |", "|---|---|---|---|---|---|---|"]
    for system, c in cons.items():
        u, t = c["summary"]["all"]["untranslated"], c["summary"]["all"]["translated"]
        lines.append(f"| {SYSTEM_NAMES[system]} | {_f(u['mean_count'])} | {_f(u['mean_jaccard'])} | "
                     f"{u['identical_top5']}/{u['needs']} | {_f(t['mean_count'])} | {_f(t['mean_jaccard'])} | "
                     f"{t['identical_top5']}/{t['needs']} |")
    families = [f for f in next(iter(cons.values()))["summary"] if f != "all"]
    lines += ["", "Mean overlap /5 by family (untranslated -> translated):", "",
              "| System | " + " | ".join(f"{f} (n={next(iter(cons.values()))['summary'][f]['untranslated']['needs']})"
                                        for f in families) + " |", "|---|" + "---|" * len(families)]
    for system, c in cons.items():
        lines.append(f"| {SYSTEM_NAMES[system]} | " + " | ".join(
            f"{_f(c['summary'][f]['untranslated']['mean_count'])} -> {_f(c['summary'][f]['translated']['mean_count'])}"
            for f in families) + " |")
    lines += ["", "Per need overlap /5 with the IPC top 5 (untranslated -> translated):", "",
              "| Need | " + " | ".join(SYSTEM_NAMES[s] for s in cons) + " | Translated BNS query differs from IPC by |",
              "|---|" + "---|" * len(cons) + "---|"]
    for nid, q in result["translated_queries"].items():
        lines.append(f"| {nid} | " + " | ".join(
            f"{c['per_need'][nid]['untranslated']['count']} -> {c['per_need'][nid]['translated']['count']}"
            for c in cons.values()) + f" | {q['differs_from_ipc']} |")
    lines += ["", "## Notes", "",
              "- Translation replaces each explicit BNS reference with its IPC form (`query_translation.py`). BSA "
              "references (G03, G05, PD02) are not translated, and the BNS template wording can still differ from "
              "the IPC phrasing (e.g. \"clause (c)\" for \"clause Thirdly\"), so translated BNS is not always "
              "identical to IPC.",
              "- Untranslated IPC and BNS rankings come from the stored `runs_v2.json` (the judged pool); translated "
              "rankings are fresh runs with the same code (see the reproduction check).", ""]
    return "\n".join(lines)


def describe_difference(translated: str, ipc: str) -> str:
    if translated == ipc:
        return "identical"
    import difflib
    a, b = translated.split(), ipc.split()
    changes = [f"'{' '.join(a[i1:i2])}' vs '{' '.join(b[j1:j2])}'"
               for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b).get_opcodes() if op != "equal"]
    return "; ".join(changes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--adjudication", type=Path, required=True)
    parser.add_argument("--in-dir", type=Path, default=cl.DEFAULT_IN_DIR)
    parser.add_argument("--out-dir", type=Path, help="default: <in-dir>/results")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    in_dir = args.in_dir.expanduser()
    try:
        out_dir = cl.results_dir(args.out_dir or in_dir / cl.RESULTS_NAME)
        targets = [out_dir / JSON_NAME, out_dir / MD_NAME]
        if any(t.exists() for t in targets) and not args.overwrite:
            raise ss.ScoreError(f"refusing to overwrite {[str(t) for t in targets if t.exists()]} (pass --overwrite)")
        doc = ss.check_questions()
        labels = cl.load_labels(in_dir)
        ss.check_needs(list(JUDGED_NEEDS), doc, cl.coverage(labels)["fully_judged_needs"])
        final = cl.final_grades(labels, cl.read_adjudication(args.adjudication, labels))
        qrels = ss.qrels_for(list(JUDGED_NEEDS), labels["row_map"], final)
        pool_bytes, runs_bytes = (in_dir / bp.POOL_NAME).read_bytes(), (in_dir / bp.RUNS_NAME).read_bytes()
        if labels["row_map"]["pool_sha256"] != ss.sha256_bytes(pool_bytes):
            raise ss.ScoreError("sheet_rows_v2.json was built from a different pool_v2.json")
        if json.loads(pool_bytes)["runs_sha256"] != ss.sha256_bytes(runs_bytes):
            raise ss.ScoreError("pool_v2.json was built with a different runs_v2.json")
        stored = json.loads(runs_bytes)["runs"]
    except (ss.ScoreError, cl.LabelError, FileNotFoundError) as exc:
        print(f"STOP: {exc}", file=sys.stderr)
        return 1

    run = make_runner()
    print("reproduction check (240 queries) ...", file=sys.stderr)
    reproduction = reproduce(doc, stored, run)
    print(f"  top-5 identical {reproduction['top5_identical']}/{reproduction['total']}, "
          f"100 chunks identical {reproduction['chunks_identical']}/{reproduction['total']}", file=sys.stderr)
    print("translated BNS runs (120 queries) ...", file=sys.stderr)
    translated, queries = translated_runs(doc, run)
    ipc_text = {n["id"]: n["phrasings"]["ipc"] for n in doc["needs"]}
    for nid, q in queries.items():
        q["differs_from_ipc"] = describe_difference(q["query"], ipc_text[nid])
    top = ranked_variants(doc, stored, translated)
    result = {
        "meta": {"created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "git_head": ss._git_head(), "not_preregistered": NOT_PREREGISTERED, "headnote": HEADNOTE,
                 "judged_needs": list(JUDGED_NEEDS), "adjudication": str(args.adjudication),
                 "questions_sha256": ss.FROZEN_QUESTIONS_SHA256, "pool_sha256": ss.sha256_bytes(pool_bytes),
                 "runs_sha256": ss.sha256_bytes(runs_bytes),
                 "translated_runs_sha256": hashlib.sha256(json.dumps(translated, sort_keys=True).encode()).hexdigest()},
        "reproduction": reproduction,
        "translated_queries": queries,
        "judged": score_judged(top, qrels),
        "consistency": consistency(doc, top),
        "top5": top,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    targets[0].write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    targets[1].write_text(render_markdown(result), encoding="utf-8")
    print(f"wrote {targets[0]} and {targets[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
