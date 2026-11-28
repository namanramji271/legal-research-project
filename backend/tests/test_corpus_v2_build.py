"""corpus/build_v2.py: corpus v2 files and indexes (synthetic data in tmp_path; no models)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import config  # noqa: E402
from corpus import build_v2  # noqa: E402
from corpus.v2_records import read_chunks  # noqa: E402

FILLER = "The evidence of the witnesses was considered at length by the court below. " * 60
MURDER = "He was convicted under section 302 IPC. The conviction under section 302 IPC is upheld. "
HEADNOTE = "STATE OF KARNA\nA\nv.\nRAMU\nB\nPenal Code, 1860 - s. 302 - murder. UNIQUE-HEADNOTE-PHRASE"

DOCS = [  # doc_id, type, tier, body, in metadata
    ("2005_1_10_20", "in_scope", "stage1_rare", MURDER + "Exhibit A was seized. C\n" + FILLER, True),
    ("2006_2_30_40", "in_scope", "stage4_302", MURDER + FILLER, True),
    ("S_1990_3_50_60", "in_scope", "stage4_302", MURDER + FILLER, False),  # no metadata: fallbacks
    ("1995_1_70_80", "distractor", "distractor", "A tenancy dispute about the lease. " * 80, True),
    ("2025_4_90_99", "bns_era", "bns_era", "Charged under Section 103 of the BNS, 2023. " + MURDER + FILLER, True),
]


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    data = tmp_path / "data"
    (data / "chroma_db").mkdir(parents=True)
    (data / "chroma_db_bge").mkdir()
    (data / "judgments.jsonl").write_bytes(b'{"case_name": "ILDC case 1970_1"}\n')
    (data / "chroma_db" / "chroma.sqlite3").write_bytes(b"v1-minilm")
    (data / "chroma_db_bge" / "chroma.sqlite3").write_bytes(b"v1-bge")
    monkeypatch.setattr(config, "DATA_DIR", data)
    work = tmp_path / "work"
    (work / "text").mkdir(parents=True)
    cands, non = [], []
    for i, (doc_id, kind, _tier, body, has_meta) in enumerate(DOCS):
        (work / "text" / f"{doc_id}.json").write_text(json.dumps(
            {"doc_id": doc_id, "error": None, "split_method": "jurisdiction+delivered",
             "headnote": HEADNOTE, "body": body}), encoding="utf-8")
        if has_meta:
            row = {"doc_id": doc_id, "year": int(doc_id[:4]), "title": "SAME TITLE versus STATE" if i < 2 else
                   f"PARTY {i} versus STATE", "citation": f"[{doc_id[:4]}] {i} S.C.R. {i * 10}",
                   "decision_date": f"{doc_id[:4]}-01-0{i + 1}"}
            (non if kind == "distractor" else cands).append(row)
    (work / "candidates.jsonl").write_text("\n".join(json.dumps(r) for r in cands), encoding="utf-8")
    (work / "non_candidates.jsonl").write_text("\n".join(json.dumps(r) for r in non), encoding="utf-8")
    ids = tmp_path / "ids.csv"
    ids.write_text("doc_id,type,tier\n" + "".join(f"{d},{k},{t}\n" for d, k, t, _, _ in DOCS), encoding="utf-8")
    return {"data": data, "work": work, "ids": ids, "tmp": tmp_path}


def quiet(_: str) -> None:
    pass


def chunks(variant: str = "exclude") -> list[dict]:
    return read_chunks(config.corpus_paths("v2", variant).chunks)


def test_chunk_ids_order_and_counts(env: dict[str, Path]) -> None:
    manifest = build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    records = chunks()
    assert [r["doc_id"] for r in records if r["chunk_index"] == 0] == [d[0] for d in DOCS]  # ids-file order
    for r in records:
        assert r["chunk_id"] == f"{r['doc_id']}_c{r['chunk_index']:03d}"
        assert r["n_chunks"] == sum(x["doc_id"] == r["doc_id"] for x in records)
    assert manifest["variants"]["exclude"]["rows"] == len(records)
    assert manifest["variants"]["include"]["rows"] == len(chunks("include")) > len(records) - 1


def test_byte_identical_and_order_independent(env: dict[str, Path]) -> None:
    files1, m1 = build_v2.compute(env["work"], env["ids"])
    lines = (env["work"] / "candidates.jsonl").read_text(encoding="utf-8").splitlines()
    (env["work"] / "candidates.jsonl").write_text("\n".join(reversed(lines)), encoding="utf-8")
    files2, m2 = build_v2.compute(env["work"], env["ids"])
    assert files1 == files2 and m1 == m2
    for data in files1.values():
        assert b"\r" not in data and data.endswith(b"\n")
        first = json.loads(data.splitlines()[0])
        assert list(first) == sorted(first)


def test_headnote_variants(env: dict[str, Path]) -> None:
    build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    body_only, with_head = chunks("exclude"), chunks("include")
    assert all("UNIQUE-HEADNOTE-PHRASE" not in r["text"] for r in body_only)
    firsts = [r for r in with_head if r["chunk_index"] == 0]
    assert all(r["text"].startswith("STATE OF KARNA") and "UNIQUE-HEADNOTE-PHRASE" in r["text"] for r in firsts)
    assert {r["headnote"] for r in body_only} == {"exclude"} and {r["headnote"] for r in with_head} == {"include"}


def test_cleaned_text_and_policy(env: dict[str, Path]) -> None:
    manifest = build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    first = chunks()[0]["text"]
    assert "Exhibit A was seized." in first and "seized. C" not in first
    assert "raw extracted text" in manifest["text_policy"] and "not rejoined" in manifest["text_policy"]
    assert manifest["cleaner"] == "clean_v1" and {r["cleaning"] for r in chunks()} == {"clean_v1"}


def test_metadata_case_names_and_fallbacks(env: dict[str, Path]) -> None:
    manifest = build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    by_doc = {r["doc_id"]: r for r in chunks() if r["chunk_index"] == 0}
    a, b = by_doc["2005_1_10_20"], by_doc["2006_2_30_40"]
    assert a["title"] == b["title"] == "SAME TITLE versus STATE"  # duplicate title...
    assert a["case_name"] == "SAME TITLE versus STATE [2005] 0 S.C.R. 0" != b["case_name"]  # ...unique name
    fb = by_doc["S_1990_3_50_60"]
    assert fb["title"] == "STATE OF KARNA versus RAMU" and fb["citation"] == "[1990] SUPP. 3 S.C.R. 50"
    assert fb["year"] == 1990 and fb["decision_date"] == ""
    assert manifest["fallbacks"] == {"citation:doc_id": 1, "citation:metadata": 4,
                                     "title:headnote": 1, "title:metadata": 4}
    d = by_doc["1995_1_70_80"]
    assert d["ipc_sections"] == [] and d["groups"] == [] and d["type"] == "distractor"
    assert a["ipc_sections"] == ["302"] and a["groups"] == ["302"] and a["court"] == "Supreme Court of India"
    assert by_doc["2025_4_90_99"]["bns_sections"] == ["103"]
    judgments = [json.loads(x) for x in (env["data"] / "corpora/v2/judgments.jsonl").read_text("utf-8").splitlines()]
    assert len(judgments) == 5 and {"case_name", "court", "year", "ipc_sections", "full_text"} <= set(judgments[0])


def test_v1_untouched_and_no_overwrite(env: dict[str, Path]) -> None:
    before = build_v2.v1_hashes()
    manifest = build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    assert build_v2.v1_hashes() == before == manifest["v1_sha256_before"] == manifest["v1_sha256_after"]
    assert set(before) == {"judgments.jsonl", "chroma_db", "chroma_db_bge"} and None not in before.values()
    root = env["data"] / "corpora" / "v2"
    snapshot = {p.name: p.read_bytes() for p in root.iterdir()}
    with pytest.raises(build_v2.BuildError, match="refusing to overwrite"):
        build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    assert {p.name: p.read_bytes() for p in root.iterdir()} == snapshot


def test_guard_refuses_v1_and_outside_paths(env: dict[str, Path]) -> None:
    for target in (env["data"] / "judgments.jsonl", env["data"] / "chroma_db" / "x", env["tmp"] / "elsewhere.jsonl"):
        with pytest.raises(build_v2.BuildError, match="refusing"):
            build_v2.guard_target(target)
    assert build_v2.guard_target(env["data"] / "corpora" / "v2" / "chunks.jsonl").name == "chunks.jsonl"


def test_v1_change_is_detected(env: dict[str, Path]) -> None:
    before = build_v2.v1_hashes()
    (env["data"] / "chroma_db" / "chroma.sqlite3").write_bytes(b"changed")
    with pytest.raises(build_v2.BuildError, match="v1 files changed"):
        build_v2.check_v1_unchanged(before)


def test_verify_passes_then_detects_tampering(env: dict[str, Path]) -> None:
    build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    build_v2.verify(env["work"], env["ids"], out=quiet)
    path = env["data"] / "corpora" / "v2" / "chunks.jsonl"
    path.write_bytes(path.read_bytes().replace(b"evidence", b"evidenze", 1))
    with pytest.raises(build_v2.BuildError, match="chunks.jsonl: on-disk SHA-256"):
        build_v2.verify(env["work"], env["ids"], out=quiet)


def test_bm25_reads_the_v2_chunk_file(env: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    import bm25_search

    build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    monkeypatch.setattr(config, "SETTINGS", config.load_settings({"CORPUS_VERSION": "v2"}))
    bm25_search._build_bm25_index.cache_clear()
    try:
        index = bm25_search.get_bm25_index()
        assert len(index.documents) == len(chunks())
        assert index.metadatas[0]["chunk_id"] == "2005_1_10_20_c000"
        assert json.loads(index.metadatas[0]["ipc_sections"]) == ["302"]
        assert bm25_search.bm25_search("tenancy lease", 1)[0]["case_name"].startswith("PARTY 3 versus STATE")
    finally:
        bm25_search._build_bm25_index.cache_clear()


def test_corpus_setting_defaults_to_v1() -> None:
    assert config.load_settings({}).corpus_version == "v1"
    assert config.DEFAULT_CORPUS_VERSION == "v1"
    v1 = config.corpus_paths("v1")
    assert v1.chunks is None and v1.judgments.name == "judgments.jsonl" and v1.minilm_collection == "judgment_chunks"
    assert config.corpus_paths("v2", "include").chunks.name == "chunks_headnote.jsonl"
