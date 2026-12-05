"""Judgment export (feat/judgment-reader P5): GET /judgments/export, a whole judgment or chosen
blocks as a Word (.docx) or plain-text (.txt) file. No Gemini: the file is built from the reader's
own paragraphs and pinpoints (judgment_reader.reader_payload), so labels match the reader exactly.

Display only: the corpus is read through the app's loaders and never written. Text from the next
case in the law report (an ``other_report`` block) is never exported and cannot be selected.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

import config
import judgment_reader as jr
from auth import CurrentUser, get_current_user

router = APIRouter()

# The most blocks in one corpus v2 judgment is 154 (2020_10_27_134), so a full selection fits.
MAX_EXPORT_KEYS = 300
KEYS_MAX_CHARS = 4000  # 300 keys of up to 12 characters ("op2-para-12") and their commas
DOC_ID_PATTERN = r"^[A-Za-z0-9_]{1,64}$"
_KEY = re.compile(r"^[a-z0-9-]{1,20}$")

HEADNOTE_HEADING = "Law reporter’s summary (headnote), not the court’s words"
PARA_1_NOTE = "Paragraph 1 is not marked in this text."
PARTS_NOTE = ("The court’s paragraph numbers are not marked in this text, so LexBridge splits it into parts. "
              "Part numbers are ours, not the court’s, so a citation gives the page where it is known, "
              "or else the citation alone.")
OTHER_REPORT_NOTE = ("Text printed after this judgment in the law report was left out: it belongs to "
                     "another judgment.")
PUBLIC_NOTE = "Party names are left out of this heading. They appear in the judgment text."
OPENING_LABEL = "Opening of the judgment"

MEDIA_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
}

# XML 1.0 refuses these; python-docx raises on them. None are in corpus v2 today.
_XML_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿\ud800-\udfff]")


def _clean(text: str | None) -> str:
    return _XML_BAD.sub("", text or "")


@dataclass
class Line:
    """One piece of the export, in order. ``kind``: title, meta, note, heading, label, cite, text,
    headnote, foot."""

    kind: str
    text: str


def block_label(paragraph: dict[str, Any], opinions: int) -> str:
    """The reader's label (frontend utils/reader.js blockLabel), or "Opening of the judgment"."""
    label = paragraph.get("label") or ""
    if not label:
        return OPENING_LABEL
    if opinions > 1 and paragraph.get("opinion", 1) > 1 and paragraph.get("kind") == "court":
        return f"opinion {paragraph['opinion']}, {label}"
    return label


def export_title(payload: dict[str, Any], role: str) -> str:
    """Public: no party names (as the reader's header). Others: the title as the law report prints it."""
    year = payload.get("year")
    if role == "public":
        return f"A Supreme Court judgment, decided {year}" if year else "A Supreme Court judgment"
    return (payload.get("title") or payload.get("case_name") or "Supreme Court judgment").strip()


def selectable(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """The blocks that can be exported: everything but text from another report."""
    return [p for p in payload["paragraphs"] if p["kind"] != "other_report"]


def parse_keys(raw: str | None, payload: dict[str, Any]) -> list[str] | None:
    """The chosen block keys in the judgment's order, or None for the whole judgment. Raises a 422
    naming the first bad key; text from another report cannot be chosen."""
    if raw is None:
        return None
    keys = [k.strip() for k in raw.split(",")]
    if not keys or any(not k for k in keys):
        raise HTTPException(status_code=422, detail="keys must be block keys separated by commas, e.g. para-3,para-4.")
    if len(keys) > MAX_EXPORT_KEYS:
        raise HTTPException(status_code=422, detail=f"Choose at most {MAX_EXPORT_KEYS} blocks.")
    if len(set(keys)) != len(keys):
        raise HTTPException(status_code=422, detail="A block was chosen twice.")
    kinds = {p["key"]: p["kind"] for p in payload["paragraphs"]}
    for key in keys:
        if not _KEY.match(key) or key not in kinds:
            raise HTTPException(status_code=422, detail=f"There is no block {key[:20]!r} in this judgment.")
        if kinds[key] == "other_report":
            raise HTTPException(status_code=422,
                                detail="That text belongs to another judgment in the law report and is not exported.")
    chosen = set(keys)
    return [p["key"] for p in payload["paragraphs"] if p["key"] in chosen]


def export_lines(payload: dict[str, Any], role: str, keys: list[str] | None = None) -> list[Line]:
    """Everything the file says, in order (see the module docstring and the P5 plan)."""
    opinions = payload.get("opinions") or 1
    blocks = selectable(payload)
    if keys is not None:
        chosen = set(keys)
        blocks = [p for p in blocks if p["key"] in chosen]
    lines = [Line("title", export_title(payload, role))]
    if role == "public":
        lines.append(Line("note", PUBLIC_NOTE))
    if payload.get("citation"):
        lines.append(Line("meta", f"Citation: {payload['citation']}"))
    if payload.get("court"):
        lines.append(Line("meta", f"Court: {payload['court']}"))
    if payload.get("year"):
        lines.append(Line("meta", f"Decided: {payload['year']}"))
    if keys is not None:
        lines.append(Line("meta", f"Selected passages: {len(blocks)} of {len(selectable(payload))}"))

    if keys is None and payload.get("headnote"):
        lines.append(Line("heading", HEADNOTE_HEADING))
        lines.append(Line("headnote", payload["headnote"]))

    if payload.get("numbering") == "parts":
        lines.append(Line("note", PARTS_NOTE))
    if payload.get("para_1_marked") is False:
        lines.append(Line("note", PARA_1_NOTE))

    lines.append(Line("heading", "Judgment" if keys is None else "Selected passages"))
    previous_opinion = None
    for p in blocks:
        if opinions > 1 and p["opinion"] > 1 and p["opinion"] != previous_opinion:
            lines.append(Line("heading", f"Opinion {p['opinion']}"))
        previous_opinion = p["opinion"]
        lines.append(Line("label", block_label(p, opinions)))
        if p.get("pinpoint"):
            lines.append(Line("cite", f"Cite as: {p['pinpoint']}"))
        lines.append(Line("text", p["text"]))

    if payload.get("has_other_report"):
        lines.append(Line("note", OTHER_REPORT_NOTE))
    lines.append(Line("foot", payload.get("attribution") or jr.ATTRIBUTION))
    lines.append(Line("foot", f"Paragraphs as LexBridge reads them ({payload['splitter_version']})."))
    return [Line(line.kind, _clean(line.text)) for line in lines]


def render_txt(lines: list[Line]) -> bytes:
    """UTF-8, one paragraph per line, a blank line between blocks."""
    out: list[str] = []
    in_foot = False
    for line in lines:
        if line.kind == "title":
            out += [line.text, "=" * min(len(line.text), 72), ""]
        elif line.kind == "heading":
            out += ["", line.text, "-" * min(len(line.text), 72), ""]
        elif line.kind == "label":
            out += [f"[{line.text}]"]
        elif line.kind in ("text", "headnote"):
            out += [line.text, ""]
        elif line.kind == "foot" and not in_foot:
            in_foot = True
            out += ["", line.text]
        elif line.kind == "note":
            out += ([""] if out and out[-1] != "" else []) + [line.text]
        else:
            out += [line.text]
    return ("\n".join(out).rstrip("\n") + "\n").encode("utf-8")


def render_docx(lines: list[Line], doc_title: str) -> bytes:
    from docx import Document  # imported here, as documents.py does
    from docx.shared import Pt

    document = Document()
    props = document.core_properties
    props.title = doc_title  # public: the heading without party names
    props.author = "LexBridge"
    props.last_modified_by = "LexBridge"
    props.comments = ""
    props.keywords = ""
    props.subject = ""
    for line in lines:
        if line.kind == "title":
            document.add_heading(line.text, level=1)
        elif line.kind == "heading":
            document.add_heading(line.text, level=2)
        elif line.kind == "label":
            document.add_heading(line.text, level=3)
        elif line.kind == "cite":
            run = document.add_paragraph().add_run(line.text)
            run.italic = True
            run.font.size = Pt(9)
        elif line.kind == "headnote":
            # As the reader shows it (white-space: pre-line): one Word paragraph per block of
            # lines, the law report's line breaks kept inside it.
            for block in re.split(r"\n\s*\n", line.text):
                rows = [row.strip() for row in block.split("\n") if row.strip()]
                if not rows:
                    continue
                run = document.add_paragraph().add_run(rows[0])
                for row in rows[1:]:
                    run.add_break()
                    run.add_text(row)
        elif line.kind in ("note", "foot"):
            run = document.add_paragraph().add_run(line.text)
            run.font.size = Pt(9)
        else:
            document.add_paragraph(line.text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def file_name(doc_id: str, fmt: str, selected: bool) -> str:
    """"1983_2_690_698.docx", or "..._selected.txt" for chosen blocks (doc_id is [A-Za-z0-9_])."""
    return f"{doc_id}{'_selected' if selected else ''}.{fmt}"


@router.get("/judgments/export")
def export_judgment(
    doc_id: str = Query(..., pattern=DOC_ID_PATTERN),
    format: Literal["docx", "txt"] = Query("docx"),  # noqa: A002 - the API's parameter name
    keys: str | None = Query(None, max_length=KEYS_MAX_CHARS, description="block keys, e.g. para-3,para-4"),
    user: CurrentUser = Depends(get_current_user),  # any signed-in role; no Gemini, so no Gemini limits
) -> Response:
    """The judgment (or the chosen blocks) as a file. Built from the reader's split; never Gemini."""
    if config.corpus_paths().version != "v2":
        raise HTTPException(status_code=404, detail=jr.NOT_V2)
    import documents

    try:
        record, split, _ = jr._parsed(str(jr._judgments_path()), doc_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=documents.NO_SUCH_JUDGMENT) from None
    payload = jr.reader_payload(record, split)
    chosen = parse_keys(keys, payload)
    lines = export_lines(payload, user.role, chosen)
    if format == "docx":
        body = render_docx(lines, lines[0].text)
    else:
        body = render_txt(lines)
    name = file_name(doc_id, format, chosen is not None)
    return Response(content=body, media_type=MEDIA_TYPES[format], headers={
        "Content-Disposition": f'attachment; filename="{name}"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })
