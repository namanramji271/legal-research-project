"""Regenerate shared/data.js for the static design previews (directions A-D).

Read-only: calls the backend's own functions (search, mapping detail, corpus metadata) and reads
the QA check v2 results file. It makes no Gemini calls and writes nothing inside backend/.

Usage (from the repo root, with the backend venv):
    backend/venv/Scripts/python docs/design/directions/make_data.py
    backend/venv/Scripts/python docs/design/directions/make_data.py --qa <qa_check_v2.json> --out <data.js>

The QA file defaults to the evaluator's output (~/.cache/legal-research/qa_v2/qa_check_v2.json).
If it is missing, recreate it from the answer cache without new API calls:
    cd backend && python eval/evaluate_qa_check_v2.py --cache-only

data.js is gitignored: it contains judgment snippets and generated answers.
"""
import argparse
import collections
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parents[2] / "backend"
DEFAULT_QA = Path.home() / ".cache" / "legal-research" / "qa_v2" / "qa_check_v2.json"
DEFAULT_OUT = HERE / "shared" / "data.js"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--qa", type=Path, default=DEFAULT_QA, help="QA check v2 results JSON")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where to write data.js")
    args = parser.parse_args()
    qa_path, out_path = args.qa.resolve(), args.out.resolve()

    # The backend modules resolve their data paths relative to backend/.
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    import mapping  # noqa: E402
    import mapping_detail  # noqa: E402
    import search as search_mod  # noqa: E402

    def run_search(q, n, translate=True):
        if translate:
            return search_mod.search(q=q, n_results=n, user=None)
        original = search_mod.translate_query
        search_mod.translate_query = lambda text: (text, [])
        try:
            return search_mod.search(q=q, n_results=n, user=None)
        finally:
            search_mod.translate_query = original

    def slim(r):
        return {k: r.get(k) for k in ("case_name", "court", "year", "ipc_sections", "snippet",
                                      "relevance_label", "matched_terms", "bns_equivalents")}

    data = {}

    # Translation before/after: "Section 103 BNS"
    q = "Section 103 BNS"
    data["translation_slider"] = {
        "query": q,
        "translations": search_mod.translate_query(q)[1],
        "retrieval_query_on": search_mod.translate_query(q)[0],
        "off": [slim(r) for r in run_search(q, 5, translate=False)],
        "on": [slim(r) for r in run_search(q, 5, translate=True)],
    }

    # Search page demo: a BNS query that gets translated
    q2 = "BNS 103 sudden fight"
    data["search_demo"] = {
        "query": q2,
        "translations": search_mod.translate_query(q2)[1],
        "results": [slim(r) for r in run_search(q2, 3)],
    }

    # Law change IPC 304 -> BNS 105, IPC 302 detail, and the BNS 103 collision
    d304 = mapping_detail.detail("ipc", "304")
    d302 = mapping_detail.detail("ipc", "302")
    d103 = mapping_detail.detail("bns", "103")
    keep = ("mapping", "ipc_text", "bns_text", "diff", "diff_stats", "summary", "changed", "collision")
    data["detail_304"] = {k: d304.get(k) for k in keep}
    data["detail_302"] = {k: d302.get(k) for k in keep}
    data["detail_302"]["cases"] = d302.get("cases")
    data["collision_bns_103"] = {"collision": d103.get("collision"), "mapping": d103.get("mapping")}

    # Mapping rows (number lines, section-number box)
    data["mapping_rows"] = mapping.load_mapping_rows()
    data["confirmed_extra_rows"] = [dict(r) for r in mapping.CONFIRMED_EXTRA_ROWS]

    # Per-section year timeline from corpus metadata
    records = mapping_detail._corpus_records()
    for sec in ("302", "304", "300", "100"):
        years = collections.Counter(
            int(r["year"]) for r in records
            if r.get("year") and sec in {str(s).strip().upper() for s in (r.get("ipc_sections") or [])}
        )
        data.setdefault("year_counts", {})[sec] = dict(sorted(years.items()))
    data["corpus_size"] = len(records)

    # Citation checker demo + Q&A answer, from the QA check v2 results
    qa = json.loads(qa_path.read_text(encoding="utf-8"))
    by_id = {x["id"]: x for x in qa["results"]}
    fields = ("id", "category", "question", "answer", "verified", "refused", "sources_used",
              "unverified_citations", "echoed_from_question", "cited_via_sources", "translations")
    data["qa_examples"] = {i: {k: by_id[i].get(k) for k in fields} for i in by_id}
    data["qa_meta"] = {"generated_at": qa["generated_at"], "model": qa["model"], "cache_only": qa["cache_only"]}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("// REAL data extracted read-only from the LexBridge backend for the design previews.\n")
        fh.write("// Sources: search.search(), mapping_detail.detail(), corpus v2 metadata, QA check v2 results.\n")
        fh.write("// Local preview material: do not commit (contains judgment snippets and generated answers).\n")
        fh.write("window.LB_DATA = ")
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write(";\n")
    print("ok", out_path, {k: (len(v) if hasattr(v, "__len__") else v) for k, v in data.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
