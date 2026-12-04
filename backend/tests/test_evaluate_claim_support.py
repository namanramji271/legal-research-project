"""evaluate_claim_support.py: score mode on fixture answers (retrieval and the cache hook faked; no Gemini,
no corpus), the blind CSV, refusals, and the agreement maths against hand-computed values."""
from __future__ import annotations

import csv
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("GEMINI_API_KEY", "test-key-not-used")

import qa  # noqa: E402
from eval import evaluate_claim_support as ecs  # noqa: E402

MITHU = "MITHU, ETC., ETC. versus STATE OF PUNJAB ETC. ETC. [1983] 2 S.C.R. 690"
REPORTED = ("While upholding the validity of the death sentence as a punishment for murder, a Constitution "
            "Bench of this Court ruled in Bachan Singh(') that death sentence can be imposed in a very "
            "exceptional class of cases - \"the rarest of rare cases\". The normal sentence for murder is life "
            "imprisonment.")
CHUNKS = [{"case_name": MITHU, "court": "Supreme Court of India", "year": 1983, "ipc_sections": ["302"],
           "snippet": REPORTED[:200], "chunk_text": REPORTED, "score": 20.0}]
B1_ANSWER = (f"* The normal sentence for murder is life imprisonment (Case: `{MITHU}`).\n"
             f"* Courts can impose a sentence of death only in a very exceptional class of cases, the "
             f"rarest of rare cases (Case: `{MITHU}`).\n")
OTHER_ANSWER = "Input tax credit is claimed through returns filed on the common portal.\n"


def questions() -> list[dict]:
    counts = {"in_scope": 8, "bns": 4, "out_of_scope": 5, "trap": 3}
    qs = []
    for category, n in counts.items():
        for i in range(n):
            qid = "B1" if (category, i) == ("bns", 0) else f"{category}{i}"
            entry = {"id": qid, "category": category, "question": f"Question {qid} about murder?"}
            if category == "trap":
                entry["refusal_required"] = True
            qs.append(entry)
    return qs


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(qa, "retrieve_cases", lambda query, n_cases, **_k: [dict(c) for c in CHUNKS])
    missing: set[str] = set()

    def hook_factory(_cache_dir):
        def hook(prompt: str):
            qid = prompt.rsplit("Question ", 1)[1].split(" ", 1)[0]
            if qid in missing:
                raise ecs.UncachedPrompt(qid)
            return SimpleNamespace(text=B1_ANSWER if qid == "B1" else OTHER_ANSWER)
        return hook

    monkeypatch.setattr(ecs, "_cache_only_hook", hook_factory)
    return missing


def read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_score_writes_full_and_blind_csv_and_passes_b1(fake, tmp_path: Path) -> None:
    lines: list[str] = []
    report = ecs.score(questions(), tmp_path, out=lines.append)
    assert report["b1_check"]["ok"], report["b1_check"]
    assert report["answers"] == 20 and report["claims"] == 2 + 19
    assert any(l.startswith("Thresholds: supported >= ") and "frozen in commit" in l for l in lines)
    assert any("attributed to Bachan Singh" in l for l in lines)
    full = read(tmp_path / "claims.csv")
    assert list(full[0]) == ecs.CSV_COLUMNS
    rarest = next(r for r in full if "rarest" in r["claim_text"])
    assert (rarest["label"], rarest["reason"], rarest["attributed_to"]) == (
        "weak", "reported_from_other_case", "Bachan Singh")
    blind = read(tmp_path / "claims_blind.csv")
    assert list(blind[0]) == ecs.BLIND_COLUMNS
    assert not {"label", "reason", "score", "attributed_to"} & set(blind[0])
    assert blind[1]["excerpt"].startswith(f"[{MITHU}") and REPORTED in blind[1]["excerpt"]
    assert all(r["human_label"] == "" for r in blind)


def test_score_refuses_out_dir_inside_repo(fake) -> None:
    with pytest.raises(ValueError, match="outside the repository"):
        ecs.score(questions(), BACKEND_DIR / "eval" / "scratch")


def test_score_stops_on_uncached_prompt_and_writes_nothing(fake, tmp_path: Path) -> None:
    fake.add("trap0")
    with pytest.raises(RuntimeError, match="uncached prompt"):
        ecs.score(questions(), tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_cli_requires_cache_only(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        ecs.main(["score", "--out-dir", str(tmp_path)])


# --- agreement maths --------------------------------------------------------------------------

def test_kappa_and_prf_hand_computed() -> None:
    # po = 0.75; pe = (2*1 + 2*3) / 16 = 0.5 -> kappa 0.5
    assert ecs.cohen_kappa(["supported", "supported", "unsupported", "unsupported"],
                           ["supported", "unsupported", "unsupported", "unsupported"]) == pytest.approx(0.5)
    m = ecs.prf(["unsupported", "unsupported", "supported", "weak"],
                ["unsupported", "supported", "unsupported", "weak"], {"unsupported"})
    assert (m["tp"], m["fp"], m["fn"]) == (1, 1, 1)
    assert m["precision"] == m["recall"] == m["f1"] == pytest.approx(0.5)
    assert ecs.cohen_kappa([], []) is None


def _labels(path: Path, rows: list[dict], labels: list[str]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ecs.BLIND_COLUMNS)
        writer.writeheader()
        for row, label in zip(rows, labels):
            writer.writerow({**{k: row[k] for k in ecs.BLIND_COLUMNS if k in row}, "human_label": label})
    return path


def test_agree_two_files(fake, tmp_path: Path) -> None:
    ecs.score(questions(), tmp_path, out=lambda _l: None)
    rows = read(tmp_path / "claims_blind.csv")
    tool = [r["label"] for r in read(tmp_path / "claims.csv")]
    a = _labels(tmp_path / "a.csv", rows, tool)
    b_labels = list(tool)
    b_labels[0] = "unsupported" if tool[0] != "unsupported" else "supported"
    b = _labels(tmp_path / "b.csv", rows, b_labels)
    lines: list[str] = []
    report = ecs.agree(tmp_path, [a, b], out=lines.append)
    names = [c["name"] for c in report["comparisons"]]
    assert names == ["a vs b (human vs human)", "a vs tool", "b vs tool", "agreed labels vs tool"]
    assert report["comparisons"][1]["agreement"] == 1.0
    assert report["comparisons"][3]["n"] == len(rows) - 1
    assert report["disagreements"] == 1 and len(read(tmp_path / "disagreements.csv")) == 1


def test_agree_refuses_changed_claims_and_unknown_labels(fake, tmp_path: Path) -> None:
    ecs.score(questions(), tmp_path, out=lambda _l: None)
    rows = read(tmp_path / "claims_blind.csv")
    bad = _labels(tmp_path / "bad.csv", rows, ["maybe"] + [""] * (len(rows) - 1))
    with pytest.raises(ValueError, match="use one of"):
        ecs.agree(tmp_path, [bad])
    rows[0]["claim_sha"] = "000000000000"
    stale = _labels(tmp_path / "stale.csv", rows, ["weak"] * len(rows))
    with pytest.raises(ValueError, match="claim_sha differs"):
        ecs.agree(tmp_path, [stale])
