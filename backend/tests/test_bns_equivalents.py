"""mapping.bns_equivalents(): BNS equivalents of the IPC sections a judgment cites (read-only CSV)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import mapping  # noqa: E402


def by_ipc(sections) -> dict[str, dict]:
    return {e["ipc"]: e for e in mapping.bns_equivalents(sections)}


def test_mapped_unchanged_section() -> None:
    assert mapping.bns_equivalents(["299"]) == [{
        "ipc": "299", "bns": "100", "title": "Culpable homicide (definition)",
        "changed": False, "note": "Wording retained"}]


@pytest.mark.parametrize("ipc, bns, fragment", [
    ("303", "104", "textual change"),
    ("304", "105", "textual change"),
    ("304A", "106(1)", "hit-and-run"),
    ("103", "41", "mischief by fire"),
    ("105", "43", "after sunset and before sunrise"),
])
def test_real_changes_are_flagged_with_their_note(ipc: str, bns: str, fragment: str) -> None:
    entry = by_ipc([ipc])[ipc]
    assert entry["bns"] == bns and entry["changed"] is True and fragment in entry["note"]


def test_ipc_302_is_not_a_change_but_keeps_its_note_about_103_2() -> None:
    # Override: 103(1) keeps 302's punishment; the note is about the separate new 103(2).
    entry = by_ipc(["302"])["302"]
    assert entry["bns"] == "103(1)" and entry["changed"] is False
    assert "mob lynching" in entry["note"]


def test_ipc_300_clauses_relabelled_is_not_a_change_but_keeps_its_note() -> None:
    entry = by_ipc(["300"])["300"]
    assert entry["bns"] == "101" and entry["changed"] is False
    assert "substance unchanged" in entry["note"]


def test_changed_flags_over_the_whole_table() -> None:
    entries = by_ipc([*range(96, 107), *range(299, 305), "304A", "34", "149"])
    changed = sorted(ipc for ipc, e in entries.items() if e["changed"])
    assert changed == sorted(["103", "105", "303", "304", "304A"])


@pytest.mark.parametrize("ipc, bns", [("34", "3(5)"), ("149", "190")])
def test_confirmed_extras_have_no_change_information(ipc: str, bns: str) -> None:
    assert by_ipc([ipc])[ipc] == {"ipc": ipc, "bns": bns, "title": by_ipc([ipc])[ipc]["title"],
                                  "changed": False, "note": None}
    assert by_ipc([ipc])[ipc]["title"]


@pytest.mark.parametrize("value", ["511", "307", "Part II", "abc"])
def test_unmapped_sections_get_nothing_invented(value: str) -> None:
    [entry] = mapping.bns_equivalents([value])
    assert entry == {"ipc": value.upper() if value[0].isdigit() else value, "bns": None, "title": None,
                     "changed": False, "note": None}


def test_ranges_expand_to_each_section() -> None:
    for value in ("96-106", "96 to 106", "96–106"):
        assert [e["ipc"] for e in mapping.bns_equivalents([value])] == [str(n) for n in range(96, 107)]
        assert all(e["bns"] for e in mapping.bns_equivalents([value]))


def test_absurd_range_is_unmapped_not_expanded() -> None:
    assert mapping.bns_equivalents(["1-500"]) == [
        {"ipc": "1-500", "bns": None, "title": None, "changed": False, "note": None}]


@pytest.mark.parametrize("value", ["302", " 302 ", "IPC 302", "s. 302", "Section 302 IPC", "302 of the IPC"])
def test_section_spellings_normalise(value: str) -> None:
    assert [e["bns"] for e in mapping.bns_equivalents([value])] == ["103(1)"]


def test_order_is_kept_and_duplicates_dropped() -> None:
    assert [e["ipc"] for e in mapping.bns_equivalents(["304", "302", "304 Part II", "302", "96-97", "97"])] == [
        "304", "302", "96", "97"]


def test_string_input_and_empty_input() -> None:
    assert [e["ipc"] for e in mapping.bns_equivalents("302, 304")] == ["302", "304"]
    assert mapping.bns_equivalents([]) == [] and mapping.bns_equivalents(None) == []


def test_returned_entries_are_copies() -> None:
    mapping.bns_equivalents(["302"])[0]["bns"] = "tampered"
    assert mapping.bns_equivalents(["302"])[0]["bns"] == "103(1)"
