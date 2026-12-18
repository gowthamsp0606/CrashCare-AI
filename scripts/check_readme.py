"""Validate README.md hackathon compliance: required 8 sections, local links/images, secrets, and optional TODO gate."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README_PATH = ROOT / "README.md"

REQUIRED_HEADINGS = [
    "1. Theme and Problem",
    "2. Solution Overview",
    "3. How It Works",
    "4. Setup and Run",
    "5. Data or Components",
    "6. Results",
    "7. Demo and Pitch Links",
    "8. Team",
]

LINK_PATTERN = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
TODO_PATTERN = re.compile(r"<!--\s*TODO\(human\):.*?-->|TODO\(human\)", re.IGNORECASE | re.DOTALL)
SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
]


def parse_sections(text: str) -> list[tuple[str, str]]:
    matches = list(re.finditer(r"^##\s+(.+?)\s*$", text, flags=re.MULTILINE))
    sections: list[tuple[str, str]] = []
    for idx, match in enumerate(matches):
        title = match.group(1).strip()
        start = match.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        sections.append((title, body))
    return sections


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate CrashCare AI README.md compliance.")
    parser.add_argument(
        "--final",
        action="store_true",
        help="Fail if any TODO(human) placeholder markers remain in README.md",
    )
    args = parser.parse_args()

    if not README_PATH.exists():
        print("[FAIL] README.md does not exist.", file=sys.stderr)
        return 1

    text = README_PATH.read_text(encoding="utf-8")
    errors: list[str] = []

    sections = parse_sections(text)
    section_titles = [title for title, _ in sections]
    section_map = dict(sections)

    last_index = -1
    for required in REQUIRED_HEADINGS:
        if required not in section_map:
            errors.append(f"Missing required heading: '## {required}'")
            continue
        idx = section_titles.index(required)
        if idx < last_index:
            errors.append(f"Heading out of required order: '## {required}'")
        last_index = idx
        if len(section_map[required]) < 40:
            errors.append(f"Section '## {required}' appears empty or too short.")

    # Validate local relative links and image paths
    for match in LINK_PATTERN.finditer(text):
        raw_target = match.group(1).strip()
        # Strip optional markdown link title e.g. (path "title")
        target = raw_target.split()[0]
        if target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        clean_rel = target.split("#", 1)[0].split("?", 1)[0]
        if not clean_rel:
            continue
        target_path = (ROOT / clean_rel).resolve()
        if not target_path.exists():
            errors.append(f"Broken local link/image in README.md: {target}")

    for pat in SECRET_PATTERNS:
        if pat.search(text):
            errors.append("Potential secret pattern detected in README.md.")

    todos = TODO_PATTERN.findall(text)
    if args.final and todos:
        errors.append(f"{len(todos)} unresolved TODO(human) marker(s) remain in README.md (--final mode).")

    if errors:
        print("[FAIL] README validation failed:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    todo_note = f" ({len(todos)} TODO(human) markers remaining; pass --final before submission)" if todos else ""
    print(f"[PASS] README.md structure, order, and local links verified{todo_note}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
