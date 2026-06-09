#!/usr/bin/env python3
#################################################################################
# Copyright (c) 2026 ARENA2036 e.V.
# Copyright (c) 2026 Contributors to the Eclipse Foundation
#
# See the NOTICE file(s) distributed with this work for additional
# information regarding copyright ownership.
#
# This program and the accompanying materials are made available under the
# terms of the Apache License, Version 2.0 which is available at
# https://www.apache.org/licenses/LICENSE-2.0.
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.
#
# SPDX-License-Identifier: Apache-2.0
#################################################################################

"""Validate and normalize copyright headers for supported files."""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import re
import subprocess
import sys
from pathlib import Path
from typing import Final, Literal


HeaderStyle = Literal["java", "python", "hash", "html", "puml", "mmd"]

EXIT_SUCCESS: Final = 0
EXIT_NON_COMPLIANT: Final = 1
EXIT_USAGE_ERROR: Final = 2

HEADER_START: Final = "/********************************************************************************"
HEADER_END: Final = " ********************************************************************************/"
HEADER_BORDER: Final = "********************************************************************************"
ARENA_COMPANY: Final = "ARENA2036 e.V."
ECLIPSE_COMPANY: Final = "Contributors to the Eclipse Foundation"
DEFAULT_SUFFIXES: Final = (
    ".java",
    ".py",
    ".html",
    ".js",
    ".ts",
    ".yaml",
    ".yml",
    ".tsx",
    ".jsx",
)
OPTIONAL_SUFFIXES: Final = (".puml", ".mmd")
SUPPORTED_SUFFIXES: Final = DEFAULT_SUFFIXES + OPTIONAL_SUFFIXES
COLOR_GREEN: Final = "\033[32m"
COLOR_RED: Final = "\033[31m"
COLOR_CYAN: Final = "\033[36m"
COLOR_RESET: Final = "\033[0m"
YEAR_RE: Final = re.compile(r"^\d{4}(,\d{4})*$")
COPYRIGHT_RE: Final = re.compile(
    r"^\s*(?:(?:%%|\*|#|')\s+|-\s+)?Copyright \(c\) "
    r"(?P<years>\d{4}(?:\s*,\s*\d{4})*) (?P<company>.+?)\s*$"
)
BLOCK_COMMENT_RE: Final = re.compile(r"\A(/\*.*?\*/\s*)", re.DOTALL)
HTML_COMMENT_RE: Final = re.compile(r"\A(<!--.*?-->\s*)", re.DOTALL)
PYTHON_ENCODING_RE: Final = re.compile(r"^#.*coding[:=]\s*[-\w.]+")

NOTICE_TEXT = [
    "",
    "See the NOTICE file(s) distributed with this work for additional",
    "information regarding copyright ownership.",
    "",
    "This program and the accompanying materials are made available under the",
    "terms of the Apache License, Version 2.0 which is available at",
    "https://www.apache.org/licenses/LICENSE-2.0.",
    "",
    "Unless required by applicable law or agreed to in writing, software",
    'distributed under the License is distributed on an "AS IS" BASIS, WITHOUT',
    "WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the",
    "License for the specific language governing permissions and limitations",
    "under the License.",
    "",
    "SPDX-License-Identifier: Apache-2.0",
]

STYLE_BY_SUFFIX: Final[dict[str, HeaderStyle]] = {
    ".java": "java",
    ".py": "python",
    ".html": "html",
    ".js": "java",
    ".ts": "java",
    ".yaml": "hash",
    ".yml": "hash",
    ".tsx": "java",
    ".jsx": "java",
    ".puml": "puml",
    ".mmd": "mmd",
}

COMMENT_PREFIX_BY_STYLE: Final[dict[HeaderStyle, str]] = {
    "java": " *",
    "python": "#",
    "hash": "#",
    "puml": "'",
    "mmd": "%%",
}


def run_git(args: list[str], cwd: Path) -> list[str]:
    result = run_git_command(args, cwd, check=True)
    return [line for line in result.stdout.splitlines() if line]


def run_git_text(args: list[str], cwd: Path) -> str:
    return run_git_command(args, cwd, check=True).stdout.strip()


def run_git_command(args: list[str], cwd: Path, check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=check,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def repo_root() -> Path:
    return Path(run_git_text(["rev-parse", "--show-toplevel"], Path.cwd()))


def current_branch(root: Path) -> str:
    return run_git_text(["rev-parse", "--abbrev-ref", "HEAD"], root)


def changed_supported_files(root: Path, base: str, suffixes: tuple[str, ...]) -> list[Path]:
    run_git(["rev-parse", "--verify", f"{base}^{{commit}}"], root)
    patterns = [f"*{suffix}" for suffix in suffixes]

    changed = run_git(
        ["diff", "--name-only", "--diff-filter=ACMRT", base, "--", *patterns],
        root,
    )
    untracked = run_git(
        ["ls-files", "--others", "--exclude-standard", "--", *patterns],
        root,
    )

    files = sorted({Path(path) for path in changed + untracked})
    return [path for path in files if (root / path).is_file()]


def parse_include_suffixes(include: str | None) -> tuple[str, ...]:
    suffixes = list(DEFAULT_SUFFIXES)
    if not include:
        return tuple(suffixes)

    for raw_item in include.split(","):
        item = raw_item.strip().lower()
        if not item:
            continue
        suffix = normalize_suffix(item)
        if suffix in DEFAULT_SUFFIXES:
            continue
        if suffix not in OPTIONAL_SUFFIXES:
            raise ValueError(
                f"unsupported include value '{item}'. "
                f"Allowed optional values: {allowed_optional_suffixes()}"
            )
        if suffix not in suffixes:
            suffixes.append(suffix)

    return tuple(suffixes)


def normalize_suffix(value: str) -> str:
    return value if value.startswith(".") else f".{value}"


def allowed_optional_suffixes() -> str:
    return ", ".join(suffix.removeprefix(".") for suffix in OPTIONAL_SUFFIXES)


def header_style_for_path(path: Path) -> HeaderStyle:
    suffix = path.suffix.lower()
    if suffix in STYLE_BY_SUFFIX:
        return STYLE_BY_SUFFIX[suffix]
    raise ValueError(f"Unsupported file type: {path}")


def normalize_years(years: str) -> str:
    return ",".join(part.strip() for part in years.split(","))


def parse_existing_copyrights(header: str) -> tuple[list[tuple[str, str]], str | None, str | None]:
    companies: list[tuple[str, str]] = []
    arena_years: str | None = None
    eclipse_years: str | None = None

    for line in header.splitlines():
        match = COPYRIGHT_RE.match(line)
        if not match:
            continue

        years = normalize_years(match.group("years"))
        company = match.group("company")
        if not YEAR_RE.match(years):
            continue

        if company == ARENA_COMPANY:
            arena_years = years
        elif company == ECLIPSE_COMPANY:
            eclipse_years = years
        else:
            companies.append((years, company))

    return unique_preserving_order(companies), arena_years, eclipse_years


def unique_preserving_order(items: list[tuple[str, str]]) -> list[tuple[str, str]]:
    seen: set[tuple[str, str]] = set()
    result: list[tuple[str, str]] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def current_year() -> str:
    return str(dt.date.today().year)


def years_with_current_year(years: str | None) -> str:
    year = current_year()
    if not years:
        return year

    parts = [part.strip() for part in years.split(",") if part.strip()]
    if year not in parts:
        parts.append(year)
    return ",".join(parts)


def merged_years_with_current_year(*year_groups: str | None) -> str:
    parts: list[str] = []
    for years in year_groups:
        if not years:
            continue
        for part in years.split(","):
            year = part.strip()
            if year and year not in parts:
                parts.append(year)

    current = current_year()
    if current not in parts:
        parts.append(current)
    return ",".join(parts)


def format_header_line(style: HeaderStyle, text: str) -> str:
    if style == "html":
        if not text:
            return "-"
        return f"- {text}"
    prefix = COMMENT_PREFIX_BY_STYLE[style]
    if style == "mmd":
        return f"{prefix} {text}"
    if not text:
        return prefix
    return f"{prefix} {text}"


def header_border_for_style(style: HeaderStyle) -> str:
    if style == "java":
        return HEADER_BORDER
    prefix = COMMENT_PREFIX_BY_STYLE[style]
    repeated = prefix * ((len(HEADER_BORDER) // len(prefix)) + 1)
    return repeated[: len(HEADER_BORDER)]


def format_border_line(style: HeaderStyle) -> str:
    prefix = COMMENT_PREFIX_BY_STYLE[style]
    separator = " " if style == "mmd" else ""
    return f"{prefix}{separator}{header_border_for_style(style)}"


def build_header(
    companies: list[tuple[str, str]],
    arena_years: str | None,
    eclipse_years: str | None,
    include_arena: bool = True,
    style: HeaderStyle = "java",
) -> str:
    lines = [header_start_line(style)]

    for years, company in companies:
        lines.append(format_header_line(style, f"Copyright (c) {years} {company}"))

    if include_arena:
        lines.append(format_header_line(style, f"Copyright (c) {years_with_current_year(arena_years)} {ARENA_COMPANY}"))
    contributor_years = merged_years_with_current_year(eclipse_years, arena_years if include_arena else None)
    lines.append(format_header_line(style, f"Copyright (c) {contributor_years} {ECLIPSE_COMPANY}"))
    lines.extend(format_header_line(style, text) for text in NOTICE_TEXT)

    lines.append(header_end_line(style))
    return "\n".join(lines) + "\n"


def header_start_line(style: HeaderStyle) -> str:
    if style == "html":
        return "<!--"
    return HEADER_START if style == "java" else format_border_line(style)


def header_end_line(style: HeaderStyle) -> str:
    if style == "html":
        return "-->"
    return HEADER_END if style == "java" else format_border_line(style)


def split_leading_comment(content: str) -> tuple[str | None, str]:
    match = BLOCK_COMMENT_RE.match(content)
    if not match:
        return None, content
    return match.group(1), content[match.end():]


def split_leading_html_comment(content: str) -> tuple[str | None, str]:
    match = HTML_COMMENT_RE.match(content)
    if not match:
        return None, content
    header = match.group(1)
    if "Copyright (c)" not in header and "SPDX-License-Identifier" not in header:
        return None, content
    return header, content[match.end():]


def split_python_prolog(content: str) -> tuple[str, str]:
    lines = content.splitlines(keepends=True)
    index = 0
    if lines and lines[0].startswith("#!"):
        index = 1
    if index < len(lines) and PYTHON_ENCODING_RE.match(lines[index]):
        index += 1
    return "".join(lines[:index]), "".join(lines[index:])


def is_style_comment_line(style: HeaderStyle, line: str) -> bool:
    stripped = line.lstrip()
    if style == "mmd":
        return stripped == "%%" or stripped.startswith("%% ")
    prefix = COMMENT_PREFIX_BY_STYLE[style]
    return stripped.startswith(prefix)


def header_comment_text(style: HeaderStyle, line: str) -> str | None:
    if not is_style_comment_line(style, line):
        return None
    stripped = line.lstrip()
    if style == "mmd":
        if stripped == "%%":
            return ""
        return stripped.removeprefix("%% ").strip()
    prefix = COMMENT_PREFIX_BY_STYLE[style]
    return stripped.removeprefix(prefix).strip()


def is_header_comment_line(style: HeaderStyle, line: str) -> bool:
    text = header_comment_text(style, line)
    if text is None:
        return False
    return (
        text == ""
        or text == HEADER_BORDER
        or text == header_border_for_style(style)
        or text.startswith("Copyright (c)")
        or text in NOTICE_TEXT
    )


def split_leading_line_comment_header(content: str, style: HeaderStyle) -> tuple[str, str | None, str]:
    prolog = ""
    body = content
    if style == "python":
        prolog, body = split_python_prolog(content)

    lines = body.splitlines(keepends=True)
    index = 0
    while index < len(lines) and is_header_comment_line(style, lines[index]):
        index += 1

    header = "".join(lines[:index])
    if "Copyright (c)" not in header and "SPDX-License-Identifier" not in header:
        return prolog, None, body

    return prolog, header, "".join(lines[index:])


def split_leading_header(content: str, style: HeaderStyle) -> tuple[str, str | None, str]:
    if style == "java":
        header, body = split_leading_comment(content)
        return "", header, body
    if style == "html":
        header, body = split_leading_html_comment(content)
        return "", header, body
    return split_leading_line_comment_header(content, style)


def normalized_content(content: str, include_arena: bool = True, style: HeaderStyle = "java") -> str:
    prolog, existing_header, body = split_leading_header(content, style)
    companies, arena_years, eclipse_years = parse_existing_copyrights(existing_header or "")
    header = build_header(companies, arena_years, eclipse_years, include_arena, style)

    body = body.lstrip("\ufeff")
    if body.startswith("\n"):
        body = body.lstrip("\n")

    return prolog + header + "\n" + body


def colorize_diff_line(line: str) -> str:
    if line.startswith("+") and not line.startswith("+++"):
        return f"{COLOR_GREEN}{line}{COLOR_RESET}"
    if line.startswith("-") and not line.startswith("---"):
        return f"{COLOR_RED}{line}{COLOR_RESET}"
    if line.startswith("@@"):
        return f"{COLOR_CYAN}{line}{COLOR_RESET}"
    return line


def print_verbose_diff(path: Path, original: str, normalized: str) -> None:
    diff = difflib.unified_diff(
        original.splitlines(),
        normalized.splitlines(),
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
        lineterm="",
    )
    for line in diff:
        print(colorize_diff_line(line))


def blame_authors(root: Path, path: Path) -> list[str]:
    result = run_git_command(["blame", "--line-porcelain", "--", str(path)], root)
    if result.returncode != 0:
        return []

    authors: list[str] = []
    seen: set[str] = set()
    current_author: str | None = None
    for line in result.stdout.splitlines():
        if line.startswith("author "):
            current_author = line.removeprefix("author ")
            continue
        if line.startswith("author-mail ") and current_author:
            email = line.removeprefix("author-mail ")
            author = f"{current_author} {email}"
            if author not in seen:
                seen.add(author)
                authors.append(author)
            current_author = None

    return authors


def author_email(author: str) -> str:
    match = re.search(r"<(?P<email>[^>]+)>$", author)
    if not match:
        return ""
    return match.group("email")


def has_arena_author(authors: list[str]) -> bool:
    return any("arena2036.de" in author_email(author).lower() for author in authors)


def has_uncommitted_author(authors: list[str]) -> bool:
    return any(author_email(author).lower() == "not.committed.yet" for author in authors)


def has_uncommitted_file_change(root: Path, path: Path) -> bool:
    result = run_git_command(["status", "--porcelain", "--", str(path)], root)
    return result.returncode == 0 and bool(result.stdout.strip())


def should_include_arena(root: Path, path: Path, authors: list[str]) -> bool:
    return has_arena_author(authors) or has_uncommitted_author(authors) or has_uncommitted_file_change(root, path)


def print_blame_authors(authors: list[str]) -> None:
    print("Authors:")
    if not authors:
        print("  No git blame information available.")
        return

    for author in authors:
        print(f"  {author}")


def process_file(root: Path, path: Path, check_only: bool, verbose: bool, blame: bool) -> bool:
    full_path = root / path
    style = header_style_for_path(path)
    content = full_path.read_text(encoding="utf-8")
    authors = blame_authors(root, path)
    normalized = normalized_content(
        content,
        include_arena=should_include_arena(root, path, authors),
        style=style,
    )

    if content == normalized:
        return False

    if verbose:
        print_verbose_diff(path, content, normalized)
    else:
        print(path)
    if verbose or blame:
        print_blame_authors(authors)

    if not check_only:
        full_path.write_text(normalized, encoding="utf-8")
    return True


def resolve_base(root: Path, args: argparse.Namespace) -> str:
    if args.base_current:
        return current_branch(root)
    return args.base or "main"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Validate and fix copyright headers for supported files changed vs a base branch."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Supported file types:\n"
            "  Always checked: .java, .py, .html, .js, .ts, .yaml, .yml, .tsx, .jsx\n"
            "  Optional .puml, .mmd via --include puml,mmd \n"
            "\n"
            "Exit codes:\n"
            "  0  All checked files are compliant, or files were updated successfully.\n"
            "  1  --check found one or more non-compliant files.\n"
            "  2  Invalid command line arguments, for example combining --base with --base-current.\n"
        ),
    )
    base_group = parser.add_mutually_exclusive_group()
    base_group.add_argument(
        "-b",
        "--base",
        default=None,
        help="Base branch or ref to compare against. Default: main",
    )
    base_group.add_argument(
        "--base-current",
        action="store_true",
        help="Use the currently checked-out branch as the base ref. Cannot be combined with -b/--base.",
    )
    parser.add_argument(
        "-c",
        "--check",
        action="store_true",
        help="Only print non-compliant files and exit non-zero if any are found.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Print a colored unified diff and git blame authors for each non-compliant file.",
    )
    parser.add_argument(
        "--blame",
        action="store_true",
        help="Print git blame authors with email addresses for each non-compliant file.",
    )
    parser.add_argument(
        "-i",
        "--include",
        help="Comma-separated optional file types to include in addition to the defaults. Allowed: puml,mmd",
    )
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = build_parser()
    return parser.parse_args(argv)


def main() -> int:
    args = parse_args()
    root = repo_root()
    base = resolve_base(root, args)
    try:
        suffixes = parse_include_suffixes(args.include)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_USAGE_ERROR
    files = changed_supported_files(root, base, suffixes)

    non_compliant = 0
    for path in files:
        if process_file(root, path, args.check, args.verbose, args.blame):
            non_compliant += 1

    if non_compliant:
        action = "would be updated" if args.check else "updated"
        print(f"{non_compliant} supported file(s) {action}.")
        return EXIT_NON_COMPLIANT if args.check else EXIT_SUCCESS

    print("All changed supported files have compliant copyright headers.")
    return EXIT_SUCCESS


if __name__ == "__main__":
    sys.exit(main())
