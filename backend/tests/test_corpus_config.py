"""CORPUS_VERSION / CORPUS_HEADNOTE settings and corpus_paths()."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402

DATA = BACKEND_DIR / "data"


def test_corpus_settings_default_to_v2_body_only() -> None:
    settings = config.load_settings({})
    assert settings.corpus_version == "v2"
    assert settings.corpus_headnote == "exclude"
    # Positional construction used elsewhere still compares equal.
    assert settings == config.Settings("bm25", 0.0)
    assert config.load_settings({"CORPUS_VERSION": "v1"}).corpus_version == "v1"  # v1 stays selectable


def test_corpus_settings_parse_case_insensitively() -> None:
    settings = config.load_settings({"CORPUS_VERSION": " V2 ", "CORPUS_HEADNOTE": "Include"})
    assert (settings.corpus_version, settings.corpus_headnote) == ("v2", "include")


@pytest.mark.parametrize(
    "environ, message",
    [
        ({"CORPUS_VERSION": "v3"}, "CORPUS_VERSION must be one of v1, v2"),
        ({"CORPUS_HEADNOTE": "maybe"}, "CORPUS_HEADNOTE must be one of exclude, include"),
        ({"CORPUS_VERSION": "v1", "CORPUS_HEADNOTE": "include"}, "needs CORPUS_VERSION=v2"),
    ],
)
def test_corpus_settings_reject_invalid_values(environ: dict[str, str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        config.load_settings(environ)


def test_v1_paths_are_the_original_locations() -> None:
    paths = config.corpus_paths("v1")
    assert paths.judgments == DATA / "judgments.jsonl"
    assert (paths.minilm_db, paths.minilm_collection) == (DATA / "chroma_db", "judgment_chunks")
    assert (paths.bge_db, paths.bge_collection) == (DATA / "chroma_db_bge", "judgments_bge_m3")


def test_v1_paths_match_the_existing_constants() -> None:
    import embeddings

    paths = config.corpus_paths("v1")
    assert paths.minilm_db == embeddings.CHROMA_DB_PATH
    assert paths.minilm_collection == embeddings.COLLECTION_NAME
    assert paths.bge_db == embeddings.BGE_CHROMA_DB_PATH
    assert paths.bge_collection == embeddings.BGE_COLLECTION_NAME


def test_v2_paths_are_separate_per_headnote_variant() -> None:
    body = config.corpus_paths("v2", "exclude")
    with_headnote = config.corpus_paths("v2", "include")
    root = DATA / "corpora" / "v2"
    assert body.judgments == with_headnote.judgments == root / "judgments.jsonl"
    assert (body.minilm_db, body.minilm_collection) == (root / "chroma_minilm", "judgment_chunks_v2")
    assert (body.bge_db, body.bge_collection) == (root / "chroma_bge", "judgments_bge_m3_v2")
    assert (with_headnote.minilm_db, with_headnote.minilm_collection) == (
        root / "chroma_minilm_headnote",
        "judgment_chunks_v2_headnote",
    )
    assert with_headnote.bge_collection == "judgments_bge_m3_v2_headnote"
    v1 = config.corpus_paths("v1")
    assert not {body.minilm_db, with_headnote.minilm_db, body.bge_db} & {v1.minilm_db, v1.bge_db}


def test_corpus_paths_defaults_follow_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "SETTINGS", config.load_settings({"CORPUS_VERSION": "v2"}))
    assert config.corpus_paths().version == "v2"
    assert config.corpus_paths().headnote == "exclude"


def test_corpus_paths_reject_bad_arguments() -> None:
    with pytest.raises(ValueError, match="v1 has no headnotes"):
        config.corpus_paths("v1", "include")
    with pytest.raises(ValueError, match="unknown corpus version"):
        config.corpus_paths("v9")


# --- Consumers follow corpus_paths() ------------------------------------------

import os  # noqa: E402

os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")


@pytest.fixture(params=["v1", "v2"])
def corpus(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> config.CorpusPaths:
    monkeypatch.setattr(config, "SETTINGS", config.load_settings({"CORPUS_VERSION": request.param}))
    return config.corpus_paths()


def test_search_opens_the_active_corpus_collections(corpus: config.CorpusPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    import search

    opened: list[tuple[str, str]] = []

    class FakeClient:
        def __init__(self, path: str) -> None:
            self.path = path

        def get_collection(self, name: str, embedding_function: object) -> str:
            opened.append((self.path, name))
            return "collection"

    monkeypatch.setattr(search.chromadb, "PersistentClient", FakeClient)
    monkeypatch.setattr(search, "get_embedding_function", lambda: None)
    monkeypatch.setattr(search, "get_bge_embedding_function", lambda: None)

    search.get_judgment_collection()
    search.get_bge_judgment_collection()

    assert opened == [
        (str(corpus.minilm_db), corpus.minilm_collection),
        (str(corpus.bge_db), corpus.bge_collection),
    ]


def test_bm25_index_defaults_to_the_active_corpus(corpus: config.CorpusPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    import bm25_search

    built: list[tuple[Path, bool]] = []
    monkeypatch.setattr(bm25_search, "_build_bm25_index",
                        lambda path, chunk_file=False: built.append((path, chunk_file)) or "index")

    assert bm25_search.get_bm25_index() == "index"
    bm25_search.get_bm25_index(Path("explicit.jsonl"))
    # v1 chunks judgments.jsonl as before; v2 reads its chunk file (same ids as the dense indexes).
    expected = (corpus.judgments, False) if corpus.version == "v1" else (corpus.chunks, True)
    assert built == [expected, (Path("explicit.jsonl"), False)]


def test_documents_reads_the_active_corpus_judgments(corpus: config.CorpusPaths) -> None:
    for module in ("docx", "pytesseract", "pdfplumber", "PIL"):
        pytest.importorskip(module)
    import documents

    assert documents._judgments_file() == corpus.judgments


@pytest.mark.parametrize("script", ["build_embeddings", "build_embeddings_bge"])
def test_build_scripts_keep_v1_defaults_and_target_v2_folders(script: str) -> None:
    import importlib

    sys.path.insert(0, str(BACKEND_DIR / "scripts"))
    module = importlib.import_module(script)
    minilm = script == "build_embeddings"
    v1 = config.corpus_paths("v1")
    v2 = config.corpus_paths("v2")

    # v1: exactly the destinations the scripts used before CORPUS_VERSION existed.
    assert module.resolve_targets(module.parse_args(["--corpus", "v1"])) == (
        DATA / "judgments.jsonl",
        module.DEFAULT_CHROMA_PATH,
        v1.minilm_collection if minilm else v1.bge_collection,
    )
    assert module.resolve_targets(module.parse_args(["--corpus", "v2"])) == (
        v2.judgments,
        v2.minilm_db if minilm else v2.bge_db,
        v2.minilm_collection if minilm else v2.bge_collection,
    )
    overridden = module.resolve_targets(
        module.parse_args(["--corpus", "v2", "--input", "in.jsonl", "--chroma-path", "db"])
    )
    assert overridden[:2] == (Path("in.jsonl"), Path("db"))


def _built(tmp_path: Path, headnote: str = "exclude", skip: str = "") -> config.CorpusPaths:
    """v2 paths under tmp_path, with every required file present except ``skip``."""
    suffix = "_headnote" if headnote == "include" else ""
    paths = config.CorpusPaths(
        version="v2", headnote=headnote, judgments=tmp_path / "judgments.jsonl",
        minilm_db=tmp_path / f"chroma_minilm{suffix}", minilm_collection="c", bge_db=tmp_path / "chroma_bge",
        bge_collection="b", chunks=tmp_path / f"chunks{suffix}.jsonl")
    for p in (paths.judgments, paths.chunks):
        if p.name != skip:
            p.write_text("{}\n", encoding="utf-8")
    if paths.minilm_db.name != skip:
        paths.minilm_db.mkdir()
    return paths


def test_check_corpus_built_passes_when_v2_files_exist(tmp_path: Path) -> None:
    config.check_corpus_built(_built(tmp_path))  # BGE-M3 is not required


@pytest.mark.parametrize("skip", ["chunks.jsonl", "judgments.jsonl", "chroma_minilm"])
def test_check_corpus_built_names_missing_v2_files(tmp_path: Path, skip: str) -> None:
    with pytest.raises(config.CorpusNotBuiltError) as error:
        config.check_corpus_built(_built(tmp_path, skip=skip))
    message = str(error.value)
    assert skip in message
    assert "python backend/corpus/build_v2.py chunks" in message
    assert "minilm --variant exclude" in message and "CORPUS_VERSION=v1" in message


def test_check_corpus_built_uses_the_headnote_variant(tmp_path: Path) -> None:
    with pytest.raises(config.CorpusNotBuiltError, match="minilm --variant include"):
        config.check_corpus_built(_built(tmp_path, "include", skip="chunks_headnote.jsonl"))


def test_check_corpus_built_skips_v1(tmp_path: Path) -> None:
    v1 = config.CorpusPaths(version="v1", headnote="exclude", judgments=tmp_path / "missing.jsonl",
                            minilm_db=tmp_path / "missing", minilm_collection="c", bge_db=tmp_path / "x",
                            bge_collection="b")
    config.check_corpus_built(v1)
