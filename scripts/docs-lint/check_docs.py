#!/usr/bin/env python3
"""Check Markdown files in a repository against Simple English (ste_lint.py)."""

import argparse
import fnmatch
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import ste_lint  # noqa: E402

SKIP_DIRS = {
    ".git",
    "node_modules",
    "dist",
    "build",
    "target",
    ".astro",
    ".cache",
    ".venv",
    "venv",
    "__pycache__",
    ".suite-sources",
    ".next",
    ".turbo",
    ".pnpm-store",
    "coverage",
    ".gemini",
    ".claude",
}
SKIP_NAMES = {"CHANGELOG.md", "THIRD_PARTY_NOTICES.md", "LICENSE.md"}


def strip_frontmatter(text: str) -> str:
    """Strip leading YAML frontmatter while keeping exact line numbers."""
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            prefix = text[: end + 5]
            return "\n" * prefix.count("\n") + text[end + 5 :]
    return text


def discover_markdown(root: pathlib.Path) -> list[pathlib.Path]:
    """List Markdown files under root, respecting .gitignore when inside git."""
    try:
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "ls-files",
                "--cached",
                "--others",
                "--exclude-standard",
                "-z",
                "--",
                "*.md",
            ],
            check=True,
            capture_output=True,
        )
        entries = [
            item.decode("utf-8", errors="surrogateescape")
            for item in proc.stdout.split(b"\x00")
            if item
        ]
        return sorted(
            {pathlib.Path(entry) for entry in entries if (root / entry).is_file()}
        )
    except (OSError, subprocess.CalledProcessError):
        return sorted(
            p.relative_to(root) for p in root.rglob("*.md") if p.is_file()
        )


def is_skipped(rel_path: pathlib.Path, exclude_globs: list[str]) -> bool:
    """Return True if a file belongs to an ignored directory, name, or glob."""
    if any(part in SKIP_DIRS for part in rel_path.parts):
        return True
    if rel_path.name in SKIP_NAMES:
        return True
    rel_posix = rel_path.as_posix()
    return any(fnmatch.fnmatch(rel_posix, pat) for pat in exclude_globs)


def escape_gha(value: str) -> str:
    """Escape workflow command data for GitHub Actions annotations."""
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "root",
        nargs="?",
        default=".",
        help="Repository root directory to scan (default: .)",
    )
    parser.add_argument(
        "--mode",
        choices=("descriptive", "procedural"),
        default="descriptive",
        help="STE lint mode (default: descriptive)",
    )
    parser.add_argument(
        "--exclude",
        default="",
        help="Comma-separated relative path globs to skip",
    )
    args = parser.parse_args()

    root = pathlib.Path(args.root).resolve()
    if not root.is_dir():
        print(f"Root directory not found: {root}", file=sys.stderr)
        return 2

    exclude_globs = [p.strip() for p in args.exclude.split(",") if p.strip()]
    files = [
        rel
        for rel in discover_markdown(root)
        if not is_skipped(rel, exclude_globs)
    ]

    in_gha = os.environ.get("GITHUB_ACTIONS") == "true"
    total_violations = 0

    for rel in files:
        rel_posix = rel.as_posix()
        text = strip_frontmatter((root / rel).read_text(encoding="utf-8"))
        report = ste_lint.lint(text, args.mode)
        count = report["violations_total"]
        if not count:
            continue
        total_violations += count
        for hit in ste_lint.lint_detail(text, args.mode):
            line = hit["line"]
            category = hit["category"]
            snippet = hit["text"]
            print(f"{rel_posix}:{line}: [{category}] {snippet}")
            if in_gha:
                msg = escape_gha(f"[{category}] {snippet}")
                print(
                    f"::error file={rel_posix},line={line},"
                    f"title=Simple English ({category})::{msg}"
                )

    print(
        f"Checked {len(files)} Markdown files (mode={args.mode}): "
        f"{total_violations} violations."
    )
    return 1 if total_violations else 0


if __name__ == "__main__":
    sys.exit(main())
