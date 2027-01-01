#!/usr/bin/env python3
"""Verify a generated self-learning-guide against its host repository.

Uses only the Python standard library. Checks:
1. Source-excerpt markers (<!-- source: path:start-end -->) match actual file lines.
2. Internal relative Markdown links inside the guide resolve to existing files.
3. Lesson files follow the standard six-part section structure (warnings only).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SOURCE_MARKER = re.compile(
    r"<!--\s*source:\s*(?P<file>[^:\s]+?):(?P<start>\d+)-(?P<end>\d+)\s*-->\s*\n"
    r"```[^\n]*\n(?P<code>.*?)\n```",
    re.DOTALL,
)

MD_LINK = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]*)?\)")
LESSON_FILE = re.compile(r"^\d{2}-.+\.md$")
HEADING_RE = re.compile(r"^#{1,3}\s+(.+?)\s*$", re.MULTILINE)

REQUIRED_SECTIONS = (
    "read",
    "do",
    "check",
    "line by line",
    "if it didn't work",
    "quiz",
)

IGNORED_LINK_PREFIXES = ("http://", "https://", "mailto:", "file://")


def check_source_blocks(guide_dir: Path, project_root: Path) -> tuple[int, list[str]]:
    checked = 0
    errors: list[str] = []
    for md_file in sorted(guide_dir.rglob("*.md")):
        text = md_file.read_text(encoding="utf-8")
        rel_md = md_file.relative_to(guide_dir)
        for match in SOURCE_MARKER.finditer(text):
            checked += 1
            src_rel = match.group("file")
            start = int(match.group("start"))
            end = int(match.group("end"))
            expected = match.group("code")
            src_path = (project_root / src_rel).resolve()
            label = f"{rel_md} -> {src_rel}:{start}-{end}"
            if not src_path.is_file():
                errors.append(f"SOURCE MISSING: {label}")
                continue
            if start < 1 or end < start:
                errors.append(f"INVALID RANGE: {label}")
                continue
            lines = src_path.read_text(encoding="utf-8").splitlines()
            if end > len(lines):
                errors.append(f"RANGE OUT OF BOUNDS: {label} (file has {len(lines)} lines)")
                continue
            actual = "\n".join(lines[start - 1 : end])
            if actual != expected:
                errors.append(f"CONTENT MISMATCH: {label}")
    return checked, errors


def check_links(guide_dir: Path) -> tuple[int, list[str]]:
    checked = 0
    errors: list[str] = []
    for md_file in sorted(guide_dir.rglob("*.md")):
        text = md_file.read_text(encoding="utf-8")
        rel_md = md_file.relative_to(guide_dir)
        # Skip fenced code blocks so sample markdown syntax is not treated as a link.
        stripped = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
        for match in MD_LINK.finditer(stripped):
            target = match.group(1).strip()
            if not target or target.startswith(IGNORED_LINK_PREFIXES):
                continue
            checked += 1
            resolved = (md_file.parent / target).resolve()
            if not resolved.exists():
                errors.append(f"BROKEN LINK: {rel_md} -> {target}")
    return checked, errors


def check_lesson_sections(guide_dir: Path) -> tuple[int, list[str]]:
    checked = 0
    warnings: list[str] = []
    for md_file in sorted(guide_dir.rglob("*.md")):
        if not LESSON_FILE.match(md_file.name):
            continue
        checked += 1
        text = md_file.read_text(encoding="utf-8")
        headings = {h.strip().lower() for h in HEADING_RE.findall(text)}
        missing = [sec for sec in REQUIRED_SECTIONS if sec not in headings]
        if missing:
            rel_md = md_file.relative_to(guide_dir)
            warnings.append(f"SECTION NOTICE: {rel_md} missing headings: {', '.join(missing)}")
    return checked, warnings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate source excerpts, internal links, and lesson sections in a self-learning guide."
    )
    parser.add_argument(
        "--guide",
        type=Path,
        default=None,
        help="Path to self-learning-guide directory (defaults to parent of this script).",
    )
    parser.add_argument(
        "--project",
        type=Path,
        default=None,
        help="Path to repository root (defaults to parent of --guide).",
    )
    args = parser.parse_args()

    guide_dir = (args.guide or Path(__file__).resolve().parent.parent).resolve()
    project_root = (args.project or guide_dir.parent).resolve()

    if not guide_dir.is_dir():
        print(f"ERROR: Guide directory not found: {guide_dir}")
        return 2

    src_count, src_errors = check_source_blocks(guide_dir, project_root)
    link_count, link_errors = check_links(guide_dir)
    lesson_count, section_warnings = check_lesson_sections(guide_dir)

    for err in src_errors + link_errors:
        print(err)
    for warn in section_warnings:
        print(warn)

    print(
        f"Checked {src_count} source block(s), {link_count} internal link(s), "
        f"and {lesson_count} lesson file(s). "
        f"Errors: {len(src_errors) + len(link_errors)}, Warnings: {len(section_warnings)}."
    )
    return 1 if (src_errors or link_errors) else 0


if __name__ == "__main__":
    sys.exit(main())
