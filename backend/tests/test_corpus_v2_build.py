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


# --- dense indexes (stub embedding functions; no model downloads) -----------------------------

import hashlib  # noqa: E402

import numpy as np  # noqa: E402
from chromadb import EmbeddingFunction  # noqa: E402
from chromadb.utils.embedding_functions import register_embedding_function  # noqa: E402

sys.path.insert(0, str(BACKEND_DIR / "scripts"))
import colab_embed_bge_v2 as colab  # noqa: E402

DIM = 16


def stub_vector(text: str, salt: str = "") -> np.ndarray:
    raw = hashlib.sha256((salt + text).encode("utf-8")).digest()[:DIM]
    return (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) + 1.0) / 256.0


@register_embedding_function
class StubEF(EmbeddingFunction):
    def __init__(self, salt: str = "") -> None:
        self.salt = salt
        self.model_name = "stub-model"

    def __call__(self, input):  # noqa: A002 - the name Chroma's protocol uses
        return [stub_vector(t, self.salt) for t in input]

    @classmethod
    def name(cls) -> str:
        return "test-stub-ef"

    def get_config(self) -> dict:
        return {"salt": self.salt}

    @classmethod
    def build_from_config(cls, config: dict) -> "StubEF":
        return cls(config.get("salt", ""))


class StubModel:
    def encode(self, texts, batch_size, show_progress_bar, convert_to_numpy):
        assert (batch_size, show_progress_bar, convert_to_numpy) == (32, False, True)
        return np.stack([stub_vector(t) for t in texts])


def test_minilm_build_reopen_checks_and_vector_hash(env: dict[str, Path]) -> None:
    build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    before = build_v2.v1_hashes()
    result = build_v2.build_minilm("exclude", ef=StubEF(), out=quiet)
    assert all(v["ok"] for v in result["checks"].values())
    assert result["checks"]["embedding_function"]["configuration"] == "test-stub-ef"
    assert result["checks"]["embedding_function"]["sqlite"] == "test-stub-ef"
    expected = np.stack([stub_vector(r["text"]) for r in chunks()]).astype(np.float32)
    assert result["vector_sha256"] == hashlib.sha256(expected.tobytes()).hexdigest()  # exact vectors, JSONL order
    assert build_v2.v1_hashes() == before
    assert build_v2.read_manifest()["indexes"]["minilm_exclude"]["count"] == len(chunks())
    build_v2.verify(env["work"], env["ids"], out=quiet)  # also checks the index via read-only sqlite


def test_minilm_refuses_overwrite_and_changed_chunks(env: dict[str, Path]) -> None:
    build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    build_v2.build_minilm("exclude", ef=StubEF(), out=quiet)
    with pytest.raises(build_v2.BuildError, match="refusing to overwrite"):
        build_v2.build_minilm("exclude", ef=StubEF(), out=quiet)
    path = config.corpus_paths("v2", "include").chunks
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(build_v2.BuildError, match="differs from MANIFEST"):
        build_v2.build_minilm("include", ef=StubEF(), out=quiet)
    assert not config.corpus_paths("v2", "include").minilm_db.exists()


def colab_outputs(env: dict[str, Path], variant: str = "exclude") -> dict[str, Path]:
    chunk_file = config.corpus_paths("v2", variant).chunks
    out = env["tmp"] / "colab"
    meta = colab.run(chunk_file, build_v2.sha256_file(chunk_file), variant, out, model=StubModel(), log=quiet)
    assert meta["timing"]["chunks"] == min(100, meta["rows"]) and meta["dimension"] == DIM
    return {"vectors": out / f"bge_vectors_{variant}.npy", "ids": out / f"bge_chunk_ids_{variant}.json",
            "meta": out / f"bge_meta_{variant}.json"}


def test_colab_script_outputs_and_refusals(env: dict[str, Path]) -> None:
    build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    files = colab_outputs(env)
    meta = json.loads(files["meta"].read_text(encoding="utf-8"))
    assert meta["vectors_sha256"] == build_v2.sha256_file(files["vectors"])
    assert meta["ids_sha256"] == build_v2.sha256_file(files["ids"])
    assert json.loads(files["ids"].read_text(encoding="utf-8")) == [r["chunk_id"] for r in chunks()]
    assert meta["model"] == "BAAI/bge-m3" and meta["model_revision"] is None and meta["dtype"] == "float32"
    chunk_file = config.corpus_paths("v2", "exclude").chunks
    with pytest.raises(SystemExit, match="refusing to overwrite"):
        colab.run(chunk_file, meta["input_sha256"], "exclude", files["meta"].parent, model=StubModel(), log=quiet)
    with pytest.raises(SystemExit, match="SHA-256"):
        colab.run(chunk_file, "0" * 64, "exclude", env["tmp"] / "other", model=StubModel(), log=quiet)


def test_bge_import_round_trip(env: dict[str, Path]) -> None:
    build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    files = colab_outputs(env)
    section = build_v2.import_bge("exclude", files["vectors"], files["ids"], files["meta"], ef=StubEF(),
                                  dimension=DIM, out=quiet)
    assert all(section["reopen_checks"].values())
    assert section["embedding_function"] == "test-stub-ef" and section["count"] == len(chunks())
    assert all(s["cosine"] == 1.0 for s in section["spot_check"])
    assert section["vector_sha256"] == hashlib.sha256(np.load(files["vectors"]).tobytes()).hexdigest()


def _rewrite(files: dict[str, Path], vectors: np.ndarray | None = None, ids: list | None = None,
             **meta_changes) -> None:
    """Tamper with the Colab output and keep the meta file's SHA-256 values consistent."""
    if vectors is not None:
        files["vectors"].unlink()
        np.save(files["vectors"], vectors, allow_pickle=False)
    if ids is not None:
        files["ids"].write_bytes((json.dumps(ids) + "\n").encode("utf-8"))
    meta = json.loads(files["meta"].read_text(encoding="utf-8"))
    meta.update(vectors_sha256=build_v2.sha256_file(files["vectors"]), ids_sha256=build_v2.sha256_file(files["ids"]))
    meta.update(meta_changes)
    files["meta"].write_text(json.dumps(meta), encoding="utf-8")


@pytest.mark.parametrize("case, message", [
    ("count", "vector count"), ("dimension", "dimension"), ("order", "chunk_id list differs"),
    ("short_ids", "length"), ("nan", "NaN"), ("zero", "all-zero"), ("model", "model"),
    ("input_sha", "input_sha256"), ("vectors_sha", "vectors file SHA-256"), ("dtype", "float32"),
])
def test_bge_import_rejects_bad_files(env: dict[str, Path], case: str, message: str) -> None:
    build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    files = colab_outputs(env)
    vectors = np.load(files["vectors"])
    ids = json.loads(files["ids"].read_text(encoding="utf-8"))
    if case == "count":
        _rewrite(files, vectors=vectors[:-1])
    elif case == "dimension":
        _rewrite(files, vectors=np.hstack([vectors, vectors[:, :1]]), dimension=DIM + 1)
    elif case == "order":
        _rewrite(files, ids=[ids[1], ids[0], *ids[2:]])
    elif case == "short_ids":
        _rewrite(files, ids=ids[:-1])
    elif case == "nan":
        bad = vectors.copy()
        bad[1, 2] = np.nan
        _rewrite(files, vectors=bad)
    elif case == "zero":
        bad = vectors.copy()
        bad[0] = 0.0
        _rewrite(files, vectors=bad)
    elif case == "model":
        _rewrite(files, model="BAAI/bge-small")
    elif case == "input_sha":
        _rewrite(files, input_sha256="0" * 64)
    elif case == "vectors_sha":
        np.save(files["vectors"], vectors * 2, allow_pickle=False)  # meta not updated
    elif case == "dtype":
        _rewrite(files, vectors=vectors.astype(np.float64))
    with pytest.raises(build_v2.BuildError, match=message):
        build_v2.import_bge("exclude", files["vectors"], files["ids"], files["meta"], ef=StubEF(),
                            dimension=DIM, out=quiet)
    assert not config.corpus_paths("v2", "exclude").bge_db.exists()
    assert "bge_exclude" not in build_v2.read_manifest()["indexes"]


@pytest.mark.parametrize("script", ["build_embeddings", "build_embeddings_bge"])
def test_v1_build_scripts_refuse_v2(script: str, monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    module = importlib.import_module(script)
    monkeypatch.setattr(module, "rebuild_collection", lambda *a, **k: pytest.fail("must not rebuild"))
    monkeypatch.setattr(module, "build_chunk_records", lambda *a, **k: pytest.fail("must not read"))
    with pytest.raises(SystemExit, match="build_v2.py"):
        module.main(["--corpus", "v2"])
    monkeypatch.setattr(config, "SETTINGS", config.load_settings({"CORPUS_VERSION": "v2"}))
    with pytest.raises(SystemExit, match="build_v2.py"):
        module.main([])
    module.refuse_v2(module.parse_args(["--corpus", "v1"]))  # an explicit v1 build is still allowed


def test_bge_spot_check_catches_a_different_model(env: dict[str, Path]) -> None:
    build_v2.build_chunks(env["work"], env["ids"], out=quiet)
    files = colab_outputs(env)
    with pytest.raises(build_v2.BuildError, match="spot check failed"):
        build_v2.import_bge("exclude", files["vectors"], files["ids"], files["meta"], ef=StubEF(salt="other"),
                            dimension=DIM, out=quiet)
    assert not config.corpus_paths("v2", "exclude").bge_db.exists()
