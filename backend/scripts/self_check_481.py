"""481-name self-check of the citation checker (qa.py), read-only and offline.

Each corpus v2 case name is cited in a one-line answer and checked twice with the checker's own
functions: against itself as the only source (it must verify: no unverified citation, matched as a
source, listed by extract_cited_cases) and against a different case (the next name in sorted order;
it must be flagged unverified). The per-name results are hashed, so any change in the checker's
matching shows up as a different hash even when the counts stay the same.

Run from the repository root (no Gemini, no network, writes nothing):
    backend/venv/Scripts/python.exe backend/scripts/self_check_481.py
    backend/venv/Scripts/python.exe backend/scripts/self_check_481.py --backend OTHER/backend --judgments PATH

--backend runs the same check against another checkout's qa.py (for example a worktree of main);
--judgments reads the names from that judgments.jsonl (default: the active corpus, through
documents.py's loader). Exit 1 unless every name self-verifies and is flagged against another.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

ANSWER = "In {name}, the Court held that the accused was guilty of murder."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--backend", type=Path, default=Path(__file__).resolve().parents[1],
                        help="backend folder whose qa.py is checked (default: this checkout)")
    parser.add_argument("--judgments", type=Path, default=None,
                        help="judgments.jsonl to read the names from (default: the active corpus)")
    args = parser.parse_args()

    sys.path.insert(0, str(args.backend.resolve()))
    # qa.py and auth.py need these at import; the check never calls Gemini or signs a token.
    os.environ.setdefault("JWT_SECRET_KEY", "self-check-only-not-a-secret")
    os.environ.setdefault("GEMINI_API_KEY", "self-check-not-used")
    import documents  # noqa: E402 - the app's loader
    import qa  # noqa: E402

    index = (documents._load_judgments_index_for(args.judgments) if args.judgments
             else documents._load_judgments_index())
    names = sorted(index)
    results, self_ok, flagged = [], 0, 0
    for i, name in enumerate(names):
        other = names[(i + 1) % len(names)]
        answer = ANSWER.format(name=name)
        own = qa.classify_citations(answer, [name])
        own_mentions = qa.citation_mentions(answer, [name])
        own_cited = qa.extract_cited_cases(answer, [name])
        against = qa.classify_citations(answer, [other])
        verified = (not own["unverified_citations"] and own_cited == [name]
                    and any(m.get("case_name") == name for m in own_mentions))
        self_ok += verified
        flagged += bool(against["unverified_citations"])
        results.append({"name": name, "own": own, "own_mentions": own_mentions, "own_cited": own_cited,
                        "other": other, "against": against})
    digest = hashlib.sha256(json.dumps(results, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    print(f"names {len(names)}")
    print(f"{self_ok}/{len(names)} self-verified")
    print(f"{flagged}/{len(names)} flagged against another source")
    print(f"output sha256 {digest}")
    return 0 if names and self_ok == flagged == len(names) else 1


if __name__ == "__main__":
    raise SystemExit(main())
