"""corpus/selection.py: pre-registered corpus v2 selection (synthetic pools only)."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from corpus import selection as sel  # noqa: E402
from corpus.ipc_detect import detect, normalise  # noqa: E402
from corpus.prefilter import era  # noqa: E402

CLEAN = "jurisdiction+delivered"
E0, E1, E2, E3 = sel.ERA_LABELS

# Bodies that pass the primary rule (two explicit body mentions) for the named sections.
TEXT = {
    "302": "The appellant was convicted under section 302 IPC. The conviction under section 302 IPC stands.",
    "pd": "He claimed the right of private defence under section 100 IPC. Section 100 IPC applies to private defence.",
    "303": "He was sentenced under section 303 IPC. Section 303 IPC was struck down.",
    "300": "Exception 1 to section 300 IPC applies. The case falls within section 300 IPC.",
    "304": "He was convicted under section 304 Part II IPC. The sentence under section 304 Part II IPC is reduced.",
    "304b": "She died a dowry death under section 304B IPC. The conviction under section 304B IPC is upheld.",
    "bns": "The accused is charged under Section 103 of the BNS, 2023 for murder.",
    "none": "The appeal concerns a land dispute under section 9 of the Act. The tenancy was not proved.",
}


def body(*parts: str) -> str:
    return " ".join(TEXT[p] for p in parts) + " " + "filler words " * 300


def feat(doc_id: str, groups: list[str], year: int = 2005, clean: bool = True, passes: bool = True,
         bns: list[str] | None = None) -> dict:
    return {"doc_id": doc_id, "year": year, "era": era(year), "split_method": CLEAN if clean else "jurisdiction",
            "clean": clean, "passes": passes, "groups": groups, "bns_sections": bns or [], "est_chunks_words": 3}


def distractor(doc_id: str, year: int) -> dict:
    return {"doc_id": doc_id, "year": year, "era": era(year), "groups": [], "est_chunks_words": 2}


def small_pool() -> list[dict]:
    pool = [feat(f"pd_{i}", ["private_defence", "302"]) for i in range(3)]
    pool += [feat("r303", ["303", "302"]), feat("pd_299", ["private_defence", "299-301", "302"])]
    pool += [feat(f"t299_{i:02d}", ["299-301", "302"]) for i in range(10)]
    pool += [feat(f"t304_{i:02d}", ["304", "302"]) for i in range(10)]
    pool += [feat(f"m302_{i:02d}", ["302"]) for i in range(30)]
    return pool


def params(**kw) -> sel.Params:
    base = dict(in_scope=20, target_299_301=4, target_304=3, distractors=0, bns_max=20, shortfall_limit=5)
    return sel.Params(**(base | kw))


# --- constants and detection helpers ---------------------------------------------

def test_pre_registered_constants() -> None:
    assert sel.SEED == 20261132
    assert (sel.IN_SCOPE_TARGET, sel.TARGET_299_301, sel.TARGET_304) == (430, 80, 120)
    assert (sel.DISTRACTOR_TARGET, sel.BNS_MAX, sel.SHORTFALL_LIMIT) == (50, 20, 5)
    assert sel.CLEAN_SPLITS == ("jurisdiction+delivered", "jurisdiction+heading", "jurisdiction+digital_heading")
    assert sel.SECTION_PRECISION["302"]["precision"] == 0.9268
    assert sel.SECTION_PRECISION["private_defence"]["precision"] == 0.6154


@pytest.mark.parametrize("text, plain", [
    ("convicted under section 304 Part II IPC", True),
    ("convicted under ss. 300 to 306 IPC", True),
    ("under sections 304B and 304 IPC", True),
    ("convicted under Section 304A IPC", False),
    ("convicted under sections 304-B IPC", False),
    ("convicted under Section 304 B of the IPC", False),
    ("convicted u/s 304(B) IPC", False),
])
def test_plain_304_reference(text: str, plain: bool) -> None:
    mentions = [m for m in detect(text).mentions if m.section == "304"]
    assert len(mentions) == 1
    assert sel.reference_has_plain_304(normalise(text), mentions[0].start) is plain


def test_features_record_304ab_and_never_label_it_304() -> None:
    record = lambda b: {"doc_id": "x", "split_method": CLEAN, "headnote": "", "body": b}  # noqa: E731
    only_ab = sel.features(record(body("304b")), 2005)
    assert only_ab["passes"] and only_ab["groups"] == ["304AB"]  # in the pool, no stage group
    with_302 = sel.features(record(body("304b", "302")), 2005)
    assert with_302["groups"] == ["302", "304AB"]
    plain = sel.features(record(body("304", "304b")), 2005)
    assert plain["groups"] == ["304"]


@pytest.mark.parametrize("text, sections", [
    ("convicted under Section 103 of the BNS, 2023", ["103"]),
    ("Bharatiya Nyaya Sanhita, 2023 – s. 101 – murder", ["101"]),
    ("Section 103(1) of the Bharatiya Nyaya Sanhita", ["103"]),
    ("bail under Section 106 BNSS", []),
    ("convicted under Section 103 IPC", []),
    ("convicted under Section 302 of the BNS", []),
])
def test_bns_sections(text: str, sections: list[str]) -> None:
    assert sel.bns_sections(text) == sections


def test_bns_ignored_before_2024() -> None:
    record = {"doc_id": "x", "split_method": CLEAN, "headnote": "", "body": body("bns")}
    assert sel.features(record, 2023)["bns_sections"] == []
    assert sel.features(record, 2024)["bns_sections"] == ["103"]


# --- stages ---------------------------------------------------------------------

def test_all_rare_taken_stage_order_and_targets() -> None:
    result = sel.select(small_pool(), [], set(), params())
    tiers = {r["doc_id"]: r["tier"] for r in result.rows}
    rare = ["pd_0", "pd_1", "pd_2", "r303", "pd_299"]
    assert all(tiers[d] == "stage1_rare" for d in rare)
    st = result.stages
    assert st["stage1_rare"]["added"] == 5 and st["stage1_rare"]["fraction"] == 1.0
    # pd_299 already passes 299-301: stage 2 adds exactly 3 to reach 4, then stops.
    assert st["stage2_299-301"]["added"] == 3 and st["stage2_299-301"]["groups_after"]["299-301"] == 4
    assert st["stage3_304"]["added"] == 3 and st["stage3_304"]["groups_after"]["304"] == 3
    assert st["stage4_302"]["added"] == 20 - 11
    stage4 = [r for r in result.rows if r["tier"] == "stage4_302"]
    assert len(stage4) == 9 and all("302" in r["groups"] for r in stage4)
    assert len([r for r in result.rows if r["type"] == "in_scope"]) == 20
    assert st["stage2_299-301"]["population"] == 10 and st["stage2_299-301"]["fraction"] == 0.3


def test_stage3_counts_documents_already_selected() -> None:
    pool = [feat("pd", ["private_defence", "304", "302"])]
    pool += [feat(f"both_{i}", ["299-301", "304", "302"]) for i in range(5)]
    pool += [feat(f"t304_{i}", ["304", "302"]) for i in range(5)] + [feat(f"m{i}", ["302"]) for i in range(20)]
    result = sel.select(pool, [], set(), params(in_scope=12, target_299_301=2, target_304=3))
    assert result.stages["stage2_299-301"]["added"] == 2
    assert result.stages["stage3_304"]["added"] == 0  # 1 + 2 already pass plain 304


def test_304ab_neither_counts_nor_is_drawn_in_stage3() -> None:
    pool = [feat("pd", ["private_defence", "302"])]
    pool += [feat(f"t304_{i}", ["304", "302"]) for i in range(2)]
    pool += [feat(f"ab_{i}", ["302", "304AB"]) for i in range(10)] + [feat("abonly", ["304AB"])]
    pool += [feat(f"m{i}", ["302"]) for i in range(10)]
    result = sel.select(pool, [], set(), params(in_scope=8, target_299_301=0, target_304=2))
    stage3 = [r["doc_id"] for r in result.rows if r["tier"] == "stage3_304"]
    assert sorted(stage3) == ["t304_0", "t304_1"]
    assert "abonly" not in {r["doc_id"] for r in result.rows}
    with pytest.raises(sel.SelectionStop, match="stage3_304"):
        sel.select(pool, [], set(), params(in_scope=8, target_299_301=0, target_304=3))


def test_overflow_stops_instead_of_trimming() -> None:
    pool = [feat(f"pd_{i}", ["private_defence", "302"]) for i in range(6)] + small_pool()[5:]
    with pytest.raises(sel.SelectionStop, match="exceed"):
        sel.select(pool, [], set(), params(in_scope=5))
    with pytest.raises(sel.SelectionStop, match="exceed"):
        sel.select(small_pool(), [], set(), params(in_scope=10, target_299_301=4, target_304=3))


def test_short_group_stops() -> None:
    with pytest.raises(sel.SelectionStop, match="stage2_299-301"):
        sel.select(small_pool(), [], set(), params(target_299_301=50))
    with pytest.raises(sel.SelectionStop, match="stage4_302"):
        sel.select(small_pool(), [], set(), params(in_scope=100))


def test_deterministic_and_order_independent() -> None:
    pool, survivors = small_pool(), [distractor(f"d{i:02d}", 2005) for i in range(10)]
    a = sel.csv_bytes(sel.select(pool, survivors, set(), params(distractors=4)).rows)
    b = sel.csv_bytes(sel.select(list(reversed(pool)), list(reversed(survivors)), set(), params(distractors=4)).rows)
    assert a == b
    other = sel.csv_bytes(sel.select(pool, survivors, set(), params(distractors=4, seed=1)).rows)
    assert other != a


def test_dev_documents_excluded_everywhere() -> None:
    pool = small_pool() + [feat("dev_pd", ["private_defence", "302"]), feat("dev_bns", ["302"], 2025, bns=["103"])]
    survivors = [distractor(f"d{i}", 2005) for i in range(5)] + [distractor("dev_d", 2005)]
    dev = {"dev_pd", "dev_bns", "dev_d", "m302_00", "t299_00"}
    with pytest.raises(sel.SelectionStop, match="shortfall"):  # dev_d is not a usable sixth distractor
        sel.select(pool, survivors, dev, params(distractors=6, shortfall_limit=0))
    result = sel.select(pool, survivors, dev, params(distractors=5, shortfall_limit=0))
    assert not dev & {r["doc_id"] for r in result.rows}
    assert result.stages["bns_era"]["added"] == 0


def test_bns_era_takes_precedence_and_cap_is_seeded() -> None:
    pool = small_pool() + [feat("bns_pd", ["private_defence", "302"], 2025, bns=["101", "103"]),
                           feat("bns_weak", ["302"], 2025, clean=False, bns=["103"]),
                           feat("bns_fail", ["302"], 2025, passes=False, bns=["103"])]
    result = sel.select(pool, [], set(), params())
    types = {r["doc_id"]: r["type"] for r in result.rows}
    assert types["bns_pd"] == "bns_era" and types["bns_fail"] == "bns_era"
    assert "bns_weak" not in types
    assert result.stages["stage1_rare"]["added"] == 5  # bns_pd left the in-scope pool
    many = small_pool() + [feat(f"b{i:02d}", ["302"], 2025, bns=["103"]) for i in range(8)]
    one = sel.select(many, [], set(), params(bns_max=3))
    two = sel.select(list(reversed(many)), [], set(), params(bns_max=3))
    picked = [r["doc_id"] for r in one.rows if r["type"] == "bns_era"]
    assert len(picked) == 3 and picked == [r["doc_id"] for r in two.rows if r["type"] == "bns_era"]
    assert one.stages["bns_era"]["population"] == 8


# --- distractors ------------------------------------------------------------------

def test_era_targets_largest_remainder() -> None:
    docs = [feat(f"a{i}", [], 1960) for i in range(1)] + [feat(f"b{i}", [], 1990) for i in range(3)]
    docs += [feat(f"c{i}", [], 2005) for i in range(8)] + [feat(f"d{i}", [], 2015) for i in range(8)]
    assert sel.era_targets(docs, 10) == {E0: 1, E1: 1, E2: 4, E3: 4}  # 0.5, 1.5, 4, 4: ties to earlier era
    assert sum(sel.era_targets(docs, 50).values()) == 50


def test_era_matched_distractors() -> None:
    pool = [f | {"year": y, "era": era(y)} for f, y in zip(small_pool(), [1960, 1990, 2005, 2015] * 20)]
    survivors = [distractor(f"d{e}_{i}", y) for e, y in enumerate((1960, 1990, 2005, 2015)) for i in range(10)]
    result = sel.select(pool, survivors, set(), params(distractors=8))
    in_scope = [r for r in result.rows if r["type"] == "in_scope"]
    targets = sel.era_targets(in_scope, 8)
    got = {e: sum(r["era"] == e for r in result.rows if r["type"] == "distractor") for e in sel.ERA_LABELS}
    assert got == targets
    assert all(result.distractor_eras[e]["actual"] == targets[e] for e in sel.ERA_LABELS)


def test_short_era_filled_from_nearest_more_recent_era() -> None:
    survivors = [distractor(f"a{i}", 1960) for i in range(5)] + [distractor("b0", 1990)]
    survivors += [distractor(f"c{i}", 2005) for i in range(5)] + [distractor(f"d{i}", 2015) for i in range(5)]
    targets = {E0: 2, E1: 3, E2: 2, E3: 2}
    picked, report = sel.pick_distractors(survivors, targets, sel.SEED, shortfall_limit=5)
    eras = [d["era"] for d in picked]
    assert len(picked) == 9
    assert (eras.count(E0), eras.count(E1), eras.count(E2), eras.count(E3)) == (2, 1, 4, 2)  # tie E0/E2 -> E2
    assert report[E1] == {"target": 3, "survivors": 1, "actual": 1, "shortfall": 2, "lent_to_short_eras": {}}
    assert report[E2]["lent_to_short_eras"] == {E1: 2}


def test_shortfall_above_limit_stops() -> None:
    survivors = [distractor(f"a{i}", 1960) for i in range(20)]
    with pytest.raises(sel.SelectionStop, match="shortfall 6 > 5"):
        sel.pick_distractors(survivors, {E0: 2, E1: 0, E2: 0, E3: 6}, sel.SEED, 5)
    picked, _ = sel.pick_distractors(survivors, {E0: 2, E1: 0, E2: 0, E3: 5}, sel.SEED, 5)
    assert len(picked) == 7


def test_fill_runs_out_stops() -> None:
    survivors = [distractor("a0", 1960), distractor("d0", 2015)]
    with pytest.raises(sel.SelectionStop, match="ran out"):
        sel.pick_distractors(survivors, {E0: 1, E1: 0, E2: 0, E3: 3}, sel.SEED, 5)


# --- files: pool rules, screening, run_select, export_ids --------------------------

def write_text(work: Path, doc_id: str, split: str, text: str, error: str | None = None) -> None:
    path = work / "text" / f"{doc_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"doc_id": doc_id, "error": error, "split_method": split, "headnote": "",
                                "proceedings": "", "body": text}), encoding="utf-8")


def make_work(tmp_path: Path) -> tuple[Path, Path, Path]:
    work = tmp_path / "work"
    docs = [(f"2005_pd_{i}", CLEAN, body("pd", "302")) for i in range(2)]
    docs += [("2005_r303", "jurisdiction+heading", body("303", "302"))]
    docs += [(f"2005_t299_{i}", CLEAN, body("300", "302")) for i in range(4)]
    docs += [(f"2005_t304_{i}", "jurisdiction+digital_heading", body("304", "302")) for i in range(4)]
    docs += [("2005_ab_only", CLEAN, body("304b"))]
    docs += [(f"2005_m302_{i:02d}", CLEAN, body("302")) for i in range(10)]
    docs += [("2025_bns", "jurisdiction+digital_heading", body("bns", "302"))]
    docs += [("2005_weak_j", "jurisdiction", body("pd")), ("2005_weak_d", "delivered", body("pd")),
             ("2005_weak_n", "none", body("pd")), ("2005_dev", CLEAN, body("pd")), ("2005_failed", CLEAN, body("pd"))]
    for doc_id, split, text in docs:
        write_text(work, doc_id, split, text)
    write_text(work, "2005_error", CLEAN, body("pd"), error="data loss")
    ids = [d for d, _, _ in docs] + ["2005_error", "2005_no_text"]
    (work / "candidates.jsonl").write_text("\n".join(json.dumps({"doc_id": d, "year": int(d[:4])}) for d in ids),
                                           encoding="utf-8")
    (work / "pdf_manifest.jsonl").write_text(json.dumps({"doc_id": "2005_failed", "status": "failed"}) + "\n",
                                             encoding="utf-8")
    nc = [("2003_nc_ok_0", CLEAN, "none"), ("2004_nc_ok_1", CLEAN, "none"), ("2006_nc_ok_2", CLEAN, "none"),
          ("2007_nc_ok_3", CLEAN, "none"), ("2008_nc_ok_4", CLEAN, "none"), ("2005_nc_flag", CLEAN, "302"),
          ("2005_nc_weak", "jurisdiction", "none"), ("2005_nc_dev", CLEAN, "none")]
    for doc_id, split, kind in nc:
        write_text(work, doc_id, split, body(kind))
    sample = work / "noncandidate_sample_criminal_seed1_n9.json"
    sample.write_text(json.dumps({"pool": "criminal", "seed": 1, "n": 9, "pool_size": 99, "documents": [
        {"doc_id": d, "year": int(d[:4])} for d in [n[0] for n in nc] + ["2005_nc_missing"]]}), encoding="utf-8")
    dev = tmp_path / "dev.json"
    dev.write_text(json.dumps({"documents": [{"doc_id": "2005_dev"}, {"doc_id": "2005_nc_dev"}]}), encoding="utf-8")
    return work, dev, sample


SMALL = dict(in_scope=12, target_299_301=3, target_304=3, distractors=4, bns_max=20, shortfall_limit=5)
GIT = {"head": "h", "spec_commit": "s", "selection_py_commit": "m", "spec_and_module_uncommitted": False,
       "working_tree_clean": True}


def test_pool_rules_and_count(tmp_path: Path) -> None:
    work, dev, sample = make_work(tmp_path)
    out = sel.count(work, [sample], dev)
    assert out["load"] == {"candidates": 30, "failed_pdf": 1, "no_text_or_error": 2, "extracted": 27}
    # Clean and passing: 2 pd + 303 + 4 + 4 + ab_only + 10 + bns = 23, plus 2005_dev = 24; weak splits excluded.
    assert out["pool"]["pool_with_dev"] == 24 and out["pool"]["pool"] == 23
    assert out["pool"]["passes_only_through_304ab"] == 1
    assert out["pool"]["passes_only_through_304ab_with_a_stage_group"] == 0
    assert out["bns_era"]["eligible"] == 1
    assert out["stage1"]["documents"] == 3


def test_distractor_screening(tmp_path: Path) -> None:
    work, dev, sample = make_work(tmp_path)
    docs = json.loads(sample.read_text(encoding="utf-8"))["documents"]
    survivors, stats = sel.screen_noncandidates(work, docs, sel.load_dev_ids(dev))
    assert sorted(d["doc_id"] for d in survivors) == ["2003_nc_ok_0", "2004_nc_ok_1", "2006_nc_ok_2",
                                                      "2007_nc_ok_3", "2008_nc_ok_4"]
    assert stats[E2] == {"sampled": 9, "survivors": 5, "flagged": 1, "weak_split": 1, "dev": 1,
                         "no_text_or_error": 1}


def test_run_select_writes_once_and_is_deterministic(tmp_path: Path) -> None:
    work, dev, sample = make_work(tmp_path)
    git = lambda: GIT  # noqa: E731
    out1, out2 = tmp_path / "out1", tmp_path / "out2"
    summary = sel.run_select(work, out1, [sample], dev, sel.Params(**SMALL), git=git, out=lambda _: None)
    sel.run_select(work, out2, [sample], dev, sel.Params(**SMALL), git=git, out=lambda _: None)
    data = (out1 / sel.OUT_CSV).read_bytes()
    assert data == (out2 / sel.OUT_CSV).read_bytes()
    rows = list(csv.DictReader(data.decode("utf-8").splitlines()))
    assert list(rows[0]) == list(sel.CSV_COLUMNS)
    types = [r["type"] for r in rows]
    assert types.count("in_scope") == 12 and types.count("distractor") == 4 and types.count("bns_era") == 1
    ids = {r["doc_id"] for r in rows}
    assert not ids & {"2005_dev", "2005_weak_j", "2005_weak_d", "2005_weak_n", "2005_failed", "2005_error",
                      "2005_ab_only", "2005_nc_flag", "2005_nc_weak", "2005_nc_dev"}
    s = json.loads((out1 / sel.OUT_SUMMARY).read_text(encoding="utf-8"))
    assert s["git"] == GIT and s["seed"] == 20261132
    assert {"population", "added", "fraction"} <= set(s["stages"]["stage2_299-301"])
    assert s["stages"]["distractor"]["population"] == 5
    assert s["pool"]["passes_only_through_304ab"] == 1
    assert summary["selected_500_csv_sha256"] == s["selected_500_csv_sha256"]
    # No overwrite: the files stay unchanged.
    before = (out1 / sel.OUT_SUMMARY).read_bytes()
    with pytest.raises(ValueError, match="refusing to overwrite"):
        sel.run_select(work, out1, [sample], dev, sel.Params(**SMALL), git=git, out=lambda _: None)
    assert (out1 / sel.OUT_SUMMARY).read_bytes() == before and (out1 / sel.OUT_CSV).read_bytes() == data


def test_outputs_are_platform_independent(tmp_path: Path) -> None:
    work, dev, sample = make_work(tmp_path)
    outs = [tmp_path / "a", tmp_path / "b"]
    for o in outs:
        sel.run_select(work, o, [sample], dev, sel.Params(**SMALL), git=lambda: GIT, out=lambda _: None)
    for name in (sel.OUT_CSV, sel.OUT_SUMMARY):
        data = (outs[0] / name).read_bytes()
        assert data == (outs[1] / name).read_bytes()  # no timestamps
        assert b"\r" not in data and data.endswith(b"\n")
        text = data.decode("ascii")
        for leak in (str(tmp_path), tmp_path.as_posix(), str(Path.home()), Path.home().as_posix(),
                     Path.home().name):
            assert leak not in text
    raw = (outs[0] / sel.OUT_SUMMARY).read_bytes()
    assert raw == sel.summary_bytes(json.loads(raw))  # sorted keys, indent 1
    assert "created_at" not in json.loads(raw)


def test_run_select_refuses_repo_dir_and_uncommitted_code(tmp_path: Path) -> None:
    work, dev, sample = make_work(tmp_path)
    with pytest.raises(ValueError, match="outside the repository"):
        sel.run_select(work, sel.REPO_DIR / "backend" / "tmp_out", [sample], dev, sel.Params(**SMALL),
                       git=lambda: GIT, out=lambda _: None)
    assert not (sel.REPO_DIR / "backend" / "tmp_out").exists()
    dirty = GIT | {"spec_and_module_uncommitted": True}
    with pytest.raises(ValueError, match="uncommitted"):
        sel.run_select(work, tmp_path / "out", [sample], dev, sel.Params(**SMALL), git=lambda: dirty,
                       out=lambda _: None)
    assert not (tmp_path / "out").exists()


def test_stop_writes_nothing(tmp_path: Path) -> None:
    work, dev, sample = make_work(tmp_path)
    with pytest.raises(sel.SelectionStop):
        sel.run_select(work, tmp_path / "out", [sample], dev, sel.Params(**(SMALL | {"in_scope": 2})),
                       git=lambda: GIT, out=lambda _: None)
    assert not (tmp_path / "out" / sel.OUT_CSV).exists() and not (tmp_path / "out" / sel.OUT_SUMMARY).exists()


def test_groups_column_writes_304ab_not_304(tmp_path: Path) -> None:
    record = {"doc_id": "x", "split_method": CLEAN, "headnote": "", "body": body("304b", "302")}
    row = sel.features(record, 2005) | {"tier": "stage4_302", "type": "in_scope"}
    lines = sel.csv_bytes([row]).decode("utf-8").splitlines()
    assert lines[1] == "x,stage4_302,302;304AB,2005,2,in_scope"  # about 630 body words -> 2


def test_export_ids_columns_and_no_overwrite(tmp_path: Path) -> None:
    source = tmp_path / "selected_500.csv"
    source.write_text("doc_id,tier,groups,year,est_chunks_words,type\n"
                      "a,stage1_rare,private_defence;302,2005,3,in_scope\nb,distractor,,1990,2,distractor\n",
                      encoding="utf-8")
    target = tmp_path / "ids" / "selected_500_ids.csv"
    assert sel.export_ids(source, target, out=lambda _: None) == 2
    assert target.read_text(encoding="utf-8") == "doc_id,type,tier\na,in_scope,stage1_rare\nb,distractor,distractor\n"
    with pytest.raises(ValueError, match="refusing to overwrite"):
        sel.export_ids(source, target, out=lambda _: None)
