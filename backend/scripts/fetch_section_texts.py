"""Download the official IPC and BNS section texts for the mapping page into
backend/reference/section_texts.json. Needs network; run once (no Gemini).

    python backend/scripts/fetch_section_texts.py [--pdf PATH_TO_A1860-45.pdf]

Sources (India Code moved from indiacode.nic.in to indiacode.gov.in in 2026):
- BNS: each section is its own India Code record (DSpace REST API, metadata field
  dc.identifier.section_page_note holds the official text as HTML).
- IPC: India Code has no per-section records for the repealed Act, only the official consolidated
  PDF on the record "The Indian Penal Code, 45 of 1860 (Rep., Act 45 of 2023)" (amended up to 2019).
  The PDF is parsed by font size: 11 pt body, 9 pt Illustrations and footnotes (footnotes sit below
  a short horizontal rule), 7 pt footnote markers, 27-37 pt "India Code" watermark letters.

Which sections: every IPC and BNS section in the mapping table (CSV + confirmed extras) and, for each
of those numbers, the section with the same number in the other code (for collision warnings).
Sub-section mappings (BNS 3(5), 103(1), 106(1)) are stored as extracts besides the whole section.

Nothing here is typed by hand: every text comes from the downloaded source. Parsing doubts are
recorded per section in "uncertain" (check those first, scripts/check_section_texts.py prints them).
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import mapping  # noqa: E402

OUTPUT = BACKEND_DIR / "reference" / "section_texts.json"
SITE = "https://indiacode.gov.in"
SEARCH_API = f"{SITE}/server/api/discover/search/objects"
IPC_RECORD_URL = f"{SITE}/handle/123456789/488475"
IPC_PDF_URL = f"{SITE}/server/api/core/bitstreams/337c7a03-60c6-4953-8dd6-90e65c343629/content"
BNS_ACT_NAME = "The Bharatiya Nyaya Sanhita, 2023"
USER_AGENT = "Mozilla/5.0 (legal-research-project section text fetch)"

IPC_SOURCE_NOTE = ("Official consolidated text of the Indian Penal Code, 1860 (Act 45 of 1860) as amended "
                   "up to 2019, from the India Code record of the repealed Act (PDF A1860-45.pdf).")
BNS_SOURCE_NOTE = "Official text of the Bharatiya Nyaya Sanhita, 2023 (Act 45 of 2023), India Code section record."
NORMALISATION = [
    "IPC: footnote markers (7 pt superscripts), footnotes and the India Code watermark letters are "
    "removed; wrapped lines are joined with a space; amendment brackets [ ] are kept as printed.",
    "IPC: STATE AMENDMENTS blocks printed after a section are not part of the central text and are left out.",
    "BNS: HTML tags removed, '---' written as an em dash.",
    "Both: Illustrations are stored separately from the text (shown collapsed); Explanations, "
    "Exceptions and provisos stay in the text.",
]

_SUB_SECTION = re.compile(r"^(\d+[A-Z]*)\((\d+)\)$")
_PLAIN_NUMBER = re.compile(r"^(\d+)([A-Z]*)$")


# --- which sections -------------------------------------------------------------------------

def wanted_sections(rows: list[dict[str, str]]) -> dict[str, list[str]]:
    """{"IPC": [...], "BNS": [...]}: every mapped section, its base number, and the same number
    in the other code. BNS sub-sections ("103(1)") are kept as extracts besides the base ("103")."""
    ipc, bns = set(), set()
    for row in rows:
        ipc.add(row["ipc_section"].upper())
        bns.add(row["bns_section"].upper())
    bases = {_base(s) for s in ipc | bns}
    ipc |= bases
    bns |= bases
    return {"IPC": sorted(ipc, key=section_sort_key), "BNS": sorted(bns, key=section_sort_key)}


def _base(section: str) -> str:
    match = _SUB_SECTION.match(section)
    return match.group(1) if match else section


def section_sort_key(section: str) -> tuple:
    match = re.match(r"^(\d+)([A-Z]*)(?:\((\d+)\))?$", section)
    if not match:
        return (10**6, section)
    return (int(match.group(1)), match.group(2), int(match.group(3) or 0))


# --- BNS: India Code section records --------------------------------------------------------

_PARA_BREAK = re.compile(r"<br\s*/?>\s*<hr[^>]*/?>", re.IGNORECASE)
_CENTER = re.compile(r"<center[^>]*>(.*?)</center>", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]+>")
_ILLUSTRATION_HEADING = re.compile(r"^Illustrations?\.?$", re.IGNORECASE)
# A paragraph that ends an Illustrations block: Explanation, Exception, proviso, numbered sub-section.
_ENDS_ILLUSTRATIONS = re.compile(r"^(?:Explanations?\b|Exceptions?\b|Provided\b|\(\d+\)\s)")


def _clean(text: str) -> str:
    text = html.unescape(_TAG.sub("", text)).replace(" ", " ")
    text = text.replace("---", "—")
    return re.sub(r"\s+", " ", text).strip()


def bns_paragraphs(note_html: str) -> list[dict[str, object]]:
    """Paragraphs of a BNS section_page_note: [{"text", "heading"}]; heading True for a <center> line."""
    paragraphs = []
    for raw in _PARA_BREAK.split(note_html):
        center = _CENTER.search(raw)
        text = _clean(center.group(1) if center else raw)
        if text:
            paragraphs.append({"text": text, "heading": bool(center)})
    return paragraphs


def split_illustrations(paragraphs: list[dict[str, object]]) -> tuple[list[str], list[dict], list[str]]:
    """(text paragraphs, illustration blocks, doubts). An "Illustration(s)." heading starts a block
    that runs until an Explanation/Exception/proviso/numbered sub-section paragraph or another heading.
    Each block is {"after": <start of the text paragraph it follows>, "items": [...]}."""
    text, blocks, doubts = [], [], []
    current = None
    for para in paragraphs:
        body = str(para["text"])
        if _ILLUSTRATION_HEADING.match(body):  # usually a <center> heading, sometimes a plain paragraph
            current = {"after": _lead(text[-1]) if text else "", "items": []}
            blocks.append(current)
            continue
        if current is not None and (para["heading"] or _ENDS_ILLUSTRATIONS.match(body)):
            current = None
        if current is not None:
            current["items"].append(body)
        else:
            text.append(body)
    if any(not block["items"] for block in blocks):
        doubts.append("an Illustrations heading with no items")
    return text, blocks, doubts


def _lead(paragraph: str, words: int = 8) -> str:
    parts = paragraph.split()
    return " ".join(parts[:words]) + (" ..." if len(parts) > words else "")


def extract_sub_section(paragraphs: list[str], number: str) -> list[str] | None:
    """The paragraphs of sub-section (number): from the one starting "(number)" up to the next "(n)"
    sub-section paragraph. None when the sub-section is not found."""
    start = next((i for i, p in enumerate(paragraphs) if p.startswith(f"({number})")), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(paragraphs))
                if re.match(r"^\(\d+\)\s", paragraphs[i])), len(paragraphs))
    return paragraphs[start:end]


def _get_json(url: str, params: dict[str, str]) -> dict:
    request = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}",
                                     headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def fetch_bns_record(number: str) -> dict | None:
    """The India Code record of BNS section `number` (exact act name and section number)."""
    query = f'dc.identifier.act_name:"{BNS_ACT_NAME}" AND dc.identifier.section_number:{number}'
    data = _get_json(SEARCH_API, {"query": query, "size": "10"})
    for obj in data["_embedded"]["searchResult"]["_embedded"]["objects"]:
        item = obj["_embedded"]["indexableObject"]
        meta = item["metadata"]

        def value(key: str) -> str | None:
            values = meta.get(key) or []
            return values[0]["value"] if values else None

        if (value("dc.identifier.act_name") == BNS_ACT_NAME and value("dc.identifier.section_number") == number
                and value("dc.identifier.collection") == "SECTION"):
            return {"title": value("dc.title") or "", "html": value("dc.identifier.section_page_note") or "",
                    "url": f"{SITE}/handle/{item['handle']}"}
    return None


def bns_entry(number: str, record: dict, retrieved_on: str) -> dict:
    paragraphs, illustrations, doubts = split_illustrations(bns_paragraphs(record["html"]))
    return {
        "code": "BNS", "section": number, "title": _strip_title(record["title"]),
        "text": "\n".join(paragraphs), "illustrations": illustrations,
        "source_url": record["url"], "source_note": BNS_SOURCE_NOTE, "retrieved_on": retrieved_on,
        "uncertain": doubts,
    }


def _strip_title(title: str) -> str:
    return re.sub(r"\s+", " ", title).strip().rstrip(".").strip()


def sub_section_entry(whole: dict, section: str) -> dict | None:
    """An extract entry ("103(1)") built from the whole section's entry, or None if not found."""
    number = _SUB_SECTION.match(section).group(2)
    paragraphs = extract_sub_section(whole["text"].split("\n"), number)
    if paragraphs is None:
        return None
    first = paragraphs[0]
    entry = dict(whole, section=section, text="\n".join(paragraphs), extract_of=whole["section"],
                 uncertain=list(whole["uncertain"]))
    # Illustrations belong to the sub-section when they follow one of its paragraphs.
    entry["illustrations"] = [b for b in whole["illustrations"]
                              if any(_lead(p) == b["after"] for p in paragraphs)]
    entry["source_note"] = f"{whole['source_note']} Extract: sub-section ({number}) of section {whole['section']}."
    if not first.startswith(f"({number})"):
        entry["uncertain"].append("sub-section start not found cleanly")
    return entry


# --- IPC: official consolidated PDF ---------------------------------------------------------

BODY_SIZE, SMALL_SIZE = 11.0, 9.0
_MARKER_MAX, _WATERMARK_MIN = 8.0, 20.0
_HEADING = re.compile(r"^\[?(\d{1,3}[A-Z]{0,2})\.\s+(.*)$")
_FOOTNOTE = re.compile(r"^(\d{1,2})\.\s+(.*)$")


def pdf_lines(pdf_bytes: bytes) -> list[dict]:
    """Every text line of the PDF in reading order: {page, top, x0, size, text, markers, footnote}.
    `markers` are the footnote marker numbers printed on the line; `footnote` is True for lines
    below the page's footnote rule. Watermark letters and markers are not in `text`."""
    import pdfplumber

    lines: list[dict] = []
    with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            rules = [r["top"] for r in page.rects
                     if r["height"] < 2 and 100 < r["x1"] - r["x0"] < 250 and r["top"] > page.height / 3]
            footnote_top = min(rules) if rules else page.height
            body = page.filter(lambda o: o.get("object_type") != "char"
                               or _MARKER_MAX <= o.get("size", 0) < _WATERMARK_MIN)
            marker_chars = [c for c in page.chars if c.get("size", 0) < _MARKER_MAX and c["text"].strip()]
            for line in body.extract_text_lines():
                sizes = [round(c["size"], 1) for c in line["chars"] if c["text"].strip()]
                if not sizes:
                    continue
                size = max(set(sizes), key=sizes.count)
                markers = _markers_on_line(marker_chars, line)
                lines.append({"page": page_number, "top": line["top"], "x0": line["x0"], "size": size,
                              "text": line["text"].strip(), "markers": markers,
                              "footnote": line["top"] >= footnote_top - 1})
    return lines


def _markers_on_line(marker_chars: list[dict], line: dict) -> list[str]:
    on_line = sorted((c for c in marker_chars if line["top"] - 6 <= c["top"] <= line["bottom"]),
                     key=lambda c: c["x0"])
    markers, current, last_x1 = [], "", None
    for char in on_line:
        if current and last_x1 is not None and char["x0"] - last_x1 > 1.5:
            markers.append(current)
            current = ""
        current += char["text"]
        last_x1 = char["x1"]
    if current:
        markers.append(current)
    return [m for m in markers if m.isdigit()]


def _is_page_number(line: dict) -> bool:
    return line["text"].isdigit() and line["x0"] > 200


def parse_ipc_sections(lines: list[dict]) -> dict[str, dict]:
    """Section number -> {title, paragraphs, illustrations, pages, markers, doubts} from pdf_lines().

    A section starts at an indented line "N. Title.—text" (optionally "[" first) whose number is
    above the previous section's, so the arrangement-of-sections pages and cross references never
    start one. A centred line (CHAPTER headings, sub-headings, "STATE AMENDMENTS") ends the text;
    after "STATE AMENDMENTS" every line is skipped until the next section starts."""
    footnotes: dict[tuple[int, str], str] = {}
    sections: dict[str, dict] = {}
    current: dict | None = None
    last_key = (-1, "")
    in_state_amendment = False
    stopped = False  # a centred heading ended the current section's text
    prev_line: dict | None = None
    last_footnote: tuple[int, str] | None = None

    for line in lines:
        text = line["text"]
        if _is_page_number(line):
            continue
        if line["footnote"]:
            match = _FOOTNOTE.match(text)
            if match:
                last_footnote = (line["page"], match.group(1))
                footnotes[last_footnote] = match.group(2)
            elif last_footnote:
                footnotes[last_footnote] += " " + text
            continue

        heading = _HEADING.match(text) if 80 <= line["x0"] <= 100 and line["size"] == BODY_SIZE else None
        if heading and "—" in text or (heading and _title_continues(text)):
            key = _section_key(heading.group(1))
            if key > last_key:
                last_key = key
                current = {"number": heading.group(1), "head": heading.group(2), "paragraphs": [],
                           "illustrations": [], "pages": {line["page"]}, "markers": [],
                           "doubts": [], "bracketed": text.startswith("[")}
                current["markers"] += [(line["page"], m) for m in line["markers"]]
                sections[current["number"]] = current
                in_state_amendment = stopped = False
                prev_line = line
                current["paragraphs"].append(text.lstrip("["))
                continue

        if current is None:
            continue
        centred = line["x0"] > 140 and not text.startswith("(")
        if text.upper() == "STATE AMENDMENTS" or text.upper().startswith("STATE AMENDMENT"):
            in_state_amendment = True
            current["doubts"].append("state amendments printed after this section were left out")
            continue
        if in_state_amendment or stopped:
            continue
        if re.match(r"^Illustrations?\.?$", text):
            current["illustrations"].append({"after": _lead(current["paragraphs"][-1]), "items": []})
            prev_line = line
            continue
        if centred:
            stopped = True
            continue

        current["pages"].add(line["page"])
        current["markers"] += [(line["page"], m) for m in line["markers"]]
        small = line["size"] == SMALL_SIZE
        new_paragraph = (line["x0"] > 80 or prev_line is None or line["page"] != prev_line["page"]
                         and _starts_paragraph(text) or line["top"] - prev_line["top"] > 18
                         and line["page"] == prev_line["page"])
        if small:
            if not current["illustrations"]:
                current["illustrations"].append({"after": _lead(current["paragraphs"][-1]), "items": []})
                current["doubts"].append("small-type text with no Illustrations heading")
            items = current["illustrations"][-1]["items"]
            if new_paragraph or not items or (prev_line and prev_line["size"] != SMALL_SIZE):
                items.append(text)
            else:
                items[-1] = _join(items[-1], text, current)
        else:
            if prev_line is not None and prev_line["size"] == SMALL_SIZE and current["illustrations"]:
                # body text after illustrations: the next Illustrations heading opens a new block
                pass
            if new_paragraph:
                current["paragraphs"].append(text)
            else:
                current["paragraphs"][-1] = _join(current["paragraphs"][-1], text, current)
        prev_line = line

    for section in sections.values():
        section["footnotes"] = [footnotes[key] for key in dict.fromkeys(section["markers"]) if key in footnotes]
        missing = [m for p, m in dict.fromkeys(section["markers"]) if (p, m) not in footnotes]
        if missing:
            section["doubts"].append(f"footnote marker(s) {', '.join(missing)} without a footnote on the page")
        if len(section["pages"]) > 1:
            section["doubts"].append(f"text spans a page break (PDF pages {min(section['pages'])}-{max(section['pages'])})")
        if section["markers"]:
            section["doubts"].append("amended text: footnote markers removed, brackets kept")
        for block in section["illustrations"]:
            if not block["items"]:
                section["doubts"].append("an Illustrations heading with no items")
    return sections


def _title_continues(text: str) -> bool:
    """A heading line whose title wraps onto the next line (no em dash yet, no full stop at the end)."""
    return not text.rstrip().endswith(".") and len(text) > 60


def _starts_paragraph(text: str) -> bool:
    return bool(re.match(r"^(?:\(\w{1,4}\)|Explanation|Exception|Illustration|Provided|First|Second|Third|Fourth|Fifth|Sixth|Seventh|\d+(?:st|nd|rd|th)ly)", text))


def _join(previous: str, text: str, section: dict) -> str:
    if previous.endswith("-") and not previous.endswith(" -"):
        section["doubts"].append(f"line ends with a hyphen, joined without a space: '{previous.split()[-1]}{text.split()[0]}'")
        return previous + text
    return f"{previous} {text}"


def _section_key(number: str) -> tuple[int, str]:
    match = _PLAIN_NUMBER.match(number)
    return (int(match.group(1)), match.group(2)) if match else (-1, number)


def ipc_entry(parsed: dict, retrieved_on: str) -> dict:
    """The JSON entry for one parsed IPC section: the heading "N. Title.—" is split off the text."""
    paragraphs = list(parsed["paragraphs"])
    head = paragraphs[0]
    match = re.match(r"^\d{1,3}[A-Z]{0,2}\.\s+(.*?)—(.*)$", head)
    doubts = list(parsed["doubts"])
    if match:
        title, first = match.group(1), match.group(2).strip()
        paragraphs = ([first] if first else []) + paragraphs[1:]
    else:
        title = re.sub(r"^\d{1,3}[A-Z]{0,2}\.\s+", "", head)
        paragraphs = paragraphs[1:]
        doubts.append("title not followed by an em dash")
    # An Illustrations block that follows the heading paragraph follows the first text paragraph.
    illustrations = [dict(block, after=_lead(paragraphs[0]) if paragraphs and block["after"] == _lead(head)
                          else block["after"]) for block in parsed["illustrations"]]
    text = "\n".join(paragraphs)
    if parsed["bracketed"] and text.endswith("]") and text.count("[") < text.count("]"):
        text = text[:-1].rstrip()  # the closing bracket of an inserted/substituted whole section
    return {
        "code": "IPC", "section": parsed["number"], "title": _strip_title(title),
        "text": text, "illustrations": illustrations,
        "source_url": IPC_RECORD_URL, "source_file_url": IPC_PDF_URL,
        "pdf_pages": sorted(parsed["pages"]), "source_note": IPC_SOURCE_NOTE, "retrieved_on": retrieved_on,
        "amendment_footnotes": parsed["footnotes"], "uncertain": doubts,
    }


# --- main -----------------------------------------------------------------------------------

def _download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=600) as response:
        return response.read()


def build(pdf_bytes: bytes, retrieved_on: str, fetch_bns=fetch_bns_record) -> dict:
    wanted = wanted_sections(mapping.load_mapping_rows())
    entries, missing = [], []

    parsed = parse_ipc_sections(pdf_lines(pdf_bytes))
    for section in wanted["IPC"]:
        if section in parsed:
            entries.append(ipc_entry(parsed[section], retrieved_on))
        else:
            missing.append(f"IPC {section}")

    whole: dict[str, dict] = {}
    for section in wanted["BNS"]:
        if _SUB_SECTION.match(section):
            continue
        record = fetch_bns(section)
        if record is None:
            missing.append(f"BNS {section}")
            continue
        whole[section] = bns_entry(section, record, retrieved_on)
        entries.append(whole[section])
    for section in wanted["BNS"]:
        if not _SUB_SECTION.match(section):
            continue
        base = whole.get(_base(section))
        extract = sub_section_entry(base, section) if base else None
        if extract is None:
            missing.append(f"BNS {section}")
        else:
            entries.append(extract)

    entries.sort(key=lambda e: (e["code"], section_sort_key(e["section"])))
    return {
        "description": "Official IPC and BNS section texts for the mapping page. Generated by "
                       "backend/scripts/fetch_section_texts.py; do not edit by hand.",
        "sources": {
            "IPC": {"note": IPC_SOURCE_NOTE, "record_url": IPC_RECORD_URL, "file_url": IPC_PDF_URL,
                    "consolidated_up_to": "2019"},
            "BNS": {"note": BNS_SOURCE_NOTE, "search_api": SEARCH_API},
        },
        "copyright": "Text of Acts reproduced under the Copyright Act, 1957, s. 52(1)(q).",
        "normalisation": NORMALISATION,
        "retrieved_on": retrieved_on,
        "not_found": missing,
        "sections": entries,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", type=Path, help="use a local copy of the IPC PDF (A1860-45.pdf)")
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args()

    retrieved_on = dt.date.today().isoformat()
    pdf_bytes = args.pdf.read_bytes() if args.pdf else _download(IPC_PDF_URL)
    data = build(pdf_bytes, retrieved_on)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    flagged = [f"{e['code']} {e['section']}" for e in data["sections"] if e["uncertain"]]
    print(f"wrote {args.out} ({len(data['sections'])} sections; not found: {data['not_found'] or 'none'})")
    print(f"flagged uncertain ({len(flagged)}): {', '.join(flagged) or 'none'}")


if __name__ == "__main__":
    main()
