#!/usr/bin/env python3
#################################################################################
# Copyright (c) 2026 ARENA2036 e.V.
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

"""Tests for eclipse_copyright.py helper behavior."""

from __future__ import annotations

import contextlib
import io
import subprocess
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

import eclipse_copyright as copyright_validator


class VerboseDiffTest(unittest.TestCase):
    def test_print_verbose_diff_uses_git_style_headers_hunks_and_colors(self) -> None:
        original = "package example;\n\nclass Demo {}\n"
        normalized = copyright_validator.normalized_content(original)
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            copyright_validator.print_verbose_diff(Path("src/Demo.java"), original, normalized)

        diff = output.getvalue()
        self.assertIn("--- a/src/Demo.java\n", diff)
        self.assertIn("+++ b/src/Demo.java\n", diff)
        self.assertIn("\033[36m@@", diff)
        self.assertIn("\033[32m+ * Copyright", diff)
        self.assertIn("\033[0m", diff)


class BaseArgumentTest(unittest.TestCase):
    def test_parse_args_accepts_base_short_alias(self) -> None:
        args = copyright_validator.parse_args(["-b", "origin/main"])

        self.assertEqual("origin/main", args.base)
        self.assertFalse(args.base_current)

    def test_parse_args_rejects_base_and_base_current_together(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                copyright_validator.parse_args(["--base", "main", "--base-current"])

    def test_resolve_base_uses_current_branch_when_requested(self) -> None:
        args = Namespace(base=None, base_current=True)

        with mock.patch.object(copyright_validator, "current_branch", return_value="feature/local"):
            self.assertEqual("feature/local", copyright_validator.resolve_base(Path("."), args))

    def test_resolve_base_defaults_to_main(self) -> None:
        args = Namespace(base=None, base_current=False)

        self.assertEqual("main", copyright_validator.resolve_base(Path("."), args))


class IncludeArgumentTest(unittest.TestCase):
    def test_parse_args_accepts_include(self) -> None:
        args = copyright_validator.parse_args(["--include", "puml,mmd"])

        self.assertEqual("puml,mmd", args.include)

    def test_parse_include_suffixes_defaults_to_java_and_python(self) -> None:
        self.assertEqual(copyright_validator.DEFAULT_SUFFIXES, copyright_validator.parse_include_suffixes(None))

    def test_parse_include_suffixes_adds_optional_types(self) -> None:
        self.assertEqual(
            (*copyright_validator.DEFAULT_SUFFIXES, ".puml", ".mmd"),
            copyright_validator.parse_include_suffixes("puml,mmd"),
        )

    def test_parse_include_suffixes_accepts_dot_prefix_and_ignores_default_duplicates(self) -> None:
        self.assertEqual(
            (*copyright_validator.DEFAULT_SUFFIXES, ".mmd"),
            copyright_validator.parse_include_suffixes(".java,py,.mmd,mmd"),
        )

    def test_parse_include_suffixes_rejects_unsupported_types(self) -> None:
        with self.assertRaises(ValueError):
            copyright_validator.parse_include_suffixes("md")

    def test_changed_supported_files_uses_requested_suffix_patterns(self) -> None:
        calls: list[list[str]] = []

        def fake_run_git(args: list[str], _cwd: Path) -> list[str]:
            calls.append(args)
            return []

        with mock.patch.object(copyright_validator, "run_git", side_effect=fake_run_git):
            copyright_validator.changed_supported_files(Path("."), "main", (".java", ".py"))

        self.assertIn(["diff", "--name-only", "--diff-filter=ACMRT", "main", "--", "*.java", "*.py"], calls)
        self.assertIn(["ls-files", "--others", "--exclude-standard", "--", "*.java", "*.py"], calls)


class BlameTest(unittest.TestCase):
    def test_parse_args_accepts_blame(self) -> None:
        args = copyright_validator.parse_args(["--blame"])

        self.assertTrue(args.blame)

    def test_blame_authors_returns_unique_authors_with_email_addresses(self) -> None:
        blame_output = "\n".join(
            [
                "author Ada Lovelace",
                "author-mail <ada@example.org>",
                "author Grace Hopper",
                "author-mail <grace@example.org>",
                "author Ada Lovelace",
                "author-mail <ada@example.org>",
            ]
        )
        completed = subprocess.CompletedProcess(
            args=["git", "blame"],
            returncode=0,
            stdout=blame_output,
            stderr="",
        )

        with mock.patch.object(copyright_validator.subprocess, "run", return_value=completed):
            authors = copyright_validator.blame_authors(Path("."), Path("Demo.java"))

        self.assertEqual(
            ["Ada Lovelace <ada@example.org>", "Grace Hopper <grace@example.org>"],
            authors,
        )

    def test_process_file_prints_blame_authors_when_blame_is_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            path = Path("Demo.java")
            (root / path).write_text("package example;\n\nclass Demo {}\n", encoding="utf-8")
            output = io.StringIO()

            with mock.patch.object(
                copyright_validator,
                "blame_authors",
                return_value=["Ada Lovelace <ada@example.org>"],
            ):
                with contextlib.redirect_stdout(output):
                    changed = copyright_validator.process_file(
                        root,
                        path,
                        check_only=True,
                        verbose=False,
                        blame=True,
                    )

        self.assertTrue(changed)
        text = output.getvalue()
        self.assertIn("Demo.java", text)
        self.assertIn("Authors:", text)
        self.assertIn("Ada Lovelace <ada@example.org>", text)

    def test_process_file_prints_blame_authors_when_verbose_is_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            path = Path("Demo.java")
            (root / path).write_text("package example;\n\nclass Demo {}\n", encoding="utf-8")
            output = io.StringIO()

            with mock.patch.object(copyright_validator, "print_verbose_diff"):
                with mock.patch.object(
                    copyright_validator,
                    "blame_authors",
                    return_value=["Grace Hopper <grace@example.org>"],
                ):
                    with contextlib.redirect_stdout(output):
                        changed = copyright_validator.process_file(
                            root,
                            path,
                            check_only=True,
                            verbose=True,
                            blame=False,
                        )

        self.assertTrue(changed)
        text = output.getvalue()
        self.assertIn("Authors:", text)
        self.assertIn("Grace Hopper <grace@example.org>", text)


class ArenaCopyrightRuleTest(unittest.TestCase):
    def test_normalized_content_omits_arena_when_include_arena_is_false(self) -> None:
        content = copyright_validator.normalized_content("package example;\n", include_arena=True)

        normalized = copyright_validator.normalized_content(content, include_arena=False)

        self.assertNotIn("ARENA2036 e.V.", normalized)
        self.assertIn("Contributors to the Eclipse Foundation", normalized)

    def test_should_include_arena_for_arena_email_address(self) -> None:
        authors = ["Devaji Patil <devaji.patil@arena2036.de>"]

        self.assertTrue(copyright_validator.should_include_arena(Path("."), Path("Demo.java"), authors))

    def test_should_include_arena_for_uncommitted_blame_author(self) -> None:
        authors = ["Not Committed Yet <not.committed.yet>"]

        self.assertTrue(copyright_validator.should_include_arena(Path("."), Path("Demo.java"), authors))

    def test_should_include_arena_for_untracked_file(self) -> None:
        authors = ["Ada Lovelace <ada@example.org>"]

        with mock.patch.object(copyright_validator, "has_uncommitted_file_change", return_value=True):
            self.assertTrue(copyright_validator.should_include_arena(Path("."), Path("Demo.java"), authors))

    def test_should_not_include_arena_for_tracked_file_without_arena_or_uncommitted_author(self) -> None:
        authors = ["Ada Lovelace <ada@example.org>"]

        with mock.patch.object(copyright_validator, "has_uncommitted_file_change", return_value=False):
            self.assertFalse(copyright_validator.should_include_arena(Path("."), Path("Demo.java"), authors))

    def test_process_file_removes_existing_arena_header_when_rule_does_not_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            path = Path("Demo.java")
            content = copyright_validator.normalized_content("package example;\n", include_arena=True)
            (root / path).write_text(content, encoding="utf-8")

            with mock.patch.object(
                copyright_validator,
                "blame_authors",
                return_value=["Ada Lovelace <ada@example.org>"],
            ):
                with mock.patch.object(copyright_validator, "has_uncommitted_file_change", return_value=False):
                    with contextlib.redirect_stdout(io.StringIO()):
                        changed = copyright_validator.process_file(
                            root,
                            path,
                            check_only=False,
                            verbose=False,
                            blame=False,
                        )

            updated = (root / path).read_text(encoding="utf-8")

        self.assertTrue(changed)
        self.assertNotIn("ARENA2036 e.V.", updated)
        self.assertIn("Contributors to the Eclipse Foundation", updated)


class ContributorsCopyrightRuleTest(unittest.TestCase):
    def test_build_header_adds_current_year_to_existing_contributors_years(self) -> None:
        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            header = copyright_validator.build_header(
                [("2022,2024", "T-Systems International GmbH")],
                "2026",
                "2022,2024",
            )

        self.assertIn(" * Copyright (c) 2022,2024 T-Systems International GmbH", header)
        self.assertIn(" * Copyright (c) 2026 ARENA2036 e.V.", header)
        self.assertIn(
            " * Copyright (c) 2022,2024,2026 Contributors to the Eclipse Foundation",
            header,
        )

    def test_build_header_does_not_duplicate_current_contributors_year(self) -> None:
        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            header = copyright_validator.build_header([], None, "2022,2024,2026")

        self.assertEqual(
            1,
            header.count(" * Copyright (c) 2022,2024,2026 Contributors to the Eclipse Foundation"),
        )

    def test_normalized_content_updates_existing_contributors_years(self) -> None:
        content = "\n".join(
            [
                "/********************************************************************************",
                " * Copyright (c) 2022,2024 T-Systems International GmbH",
                " * Copyright (c) 2026 ARENA2036 e.V.",
                " * Copyright (c) 2022,2024 Contributors to the Eclipse Foundation",
                " ********************************************************************************/",
                "",
                "package example;",
                "",
            ]
        )

        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(content, include_arena=True)

        self.assertIn(
            " * Copyright (c) 2022,2024,2026 Contributors to the Eclipse Foundation",
            normalized,
        )

    def test_normalized_content_adds_current_year_to_arena_and_contributors(self) -> None:
        content = "\n".join(
            [
                "/********************************************************************************",
                " * Copyright (c) 2024 T-Systems International GmbH",
                " * Copyright (c) 2024 Contributors to the Eclipse Foundation",
                " * Copyright (c) 2025 ARENA2036 e.V.",
                " ********************************************************************************/",
                "",
                "export const theme = {};",
                "",
            ]
        )

        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(content, include_arena=True)

        self.assertIn(" * Copyright (c) 2024 T-Systems International GmbH", normalized)
        self.assertIn(" * Copyright (c) 2025,2026 ARENA2036 e.V.", normalized)
        self.assertIn(
            " * Copyright (c) 2024,2025,2026 Contributors to the Eclipse Foundation",
            normalized,
        )


class SupportedFileTypeTest(unittest.TestCase):
    def test_default_suffixes_include_web_and_yaml_file_types(self) -> None:
        self.assertEqual(
            (".java", ".py", ".html", ".js", ".ts", ".yaml", ".yml", ".tsx", ".jsx"),
            copyright_validator.DEFAULT_SUFFIXES,
        )

    def test_header_style_for_path_maps_default_file_types(self) -> None:
        self.assertEqual("html", copyright_validator.header_style_for_path(Path("index.html")))
        self.assertEqual("java", copyright_validator.header_style_for_path(Path("app.js")))
        self.assertEqual("java", copyright_validator.header_style_for_path(Path("app.ts")))
        self.assertEqual("java", copyright_validator.header_style_for_path(Path("View.jsx")))
        self.assertEqual("java", copyright_validator.header_style_for_path(Path("View.tsx")))
        self.assertEqual("hash", copyright_validator.header_style_for_path(Path("workflow.yaml")))
        self.assertEqual("hash", copyright_validator.header_style_for_path(Path("workflow.yml")))

    def test_header_border_for_style_replaces_each_border_character_with_comment_prefix(self) -> None:
        self.assertEqual("#" * len(copyright_validator.HEADER_BORDER), copyright_validator.header_border_for_style("python"))
        self.assertEqual("#" * len(copyright_validator.HEADER_BORDER), copyright_validator.header_border_for_style("hash"))
        self.assertEqual("'" * len(copyright_validator.HEADER_BORDER), copyright_validator.header_border_for_style("puml"))
        self.assertEqual("%" * len(copyright_validator.HEADER_BORDER), copyright_validator.header_border_for_style("mmd"))

    def test_header_border_for_style_always_matches_header_border_length(self) -> None:
        for style in ("java", "python", "hash", "puml", "mmd"):
            self.assertEqual(
                len(copyright_validator.HEADER_BORDER),
                len(copyright_validator.header_border_for_style(style)),
            )

    def test_format_border_line_adds_space_after_comment_prefix_only_for_mmd(self) -> None:
        self.assertEqual(
            f"#{copyright_validator.header_border_for_style('python')}",
            copyright_validator.format_border_line("python"),
        )
        self.assertEqual(
            f"'{copyright_validator.header_border_for_style('puml')}",
            copyright_validator.format_border_line("puml"),
        )
        self.assertEqual(
            f"%% {copyright_validator.header_border_for_style('mmd')}",
            copyright_validator.format_border_line("mmd"),
        )

    def test_python_header_uses_hash_comments_and_preserves_shebang(self) -> None:
        content = "#!/usr/bin/env python3\nprint('hello')\n"
        border = copyright_validator.header_border_for_style("python")

        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(
                content,
                include_arena=True,
                style="python",
            )

        self.assertTrue(
            normalized.startswith(
                f"#!/usr/bin/env python3\n#{border}\n"
                "# Copyright (c) 2026 ARENA2036 e.V."
            )
        )
        self.assertIn("# SPDX-License-Identifier: Apache-2.0", normalized)
        self.assertIn(f"#{border}\n\nprint('hello')", normalized)
        self.assertIn("\nprint('hello')\n", normalized)

    def test_puml_header_uses_apostrophe_comments(self) -> None:
        border = copyright_validator.header_border_for_style("puml")

        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(
                "@startuml\nAlice -> Bob\n@enduml\n",
                include_arena=False,
                style="puml",
            )

        self.assertTrue(
            normalized.startswith(
                f"'{border}\n"
                "' Copyright (c) 2026 Contributors to the Eclipse Foundation"
            )
        )
        self.assertIn("' SPDX-License-Identifier: Apache-2.0", normalized)
        self.assertIn(f"'{border}\n\n@startuml", normalized)
        self.assertIn("@startuml\n", normalized)

    def test_mmd_header_uses_mermaid_comments(self) -> None:
        border = copyright_validator.header_border_for_style("mmd")

        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(
                "flowchart TD\nA --> B\n",
                include_arena=False,
                style="mmd",
            )

        self.assertTrue(
            normalized.startswith(
                f"%% {border}\n"
                "%% Copyright (c) 2026 Contributors to the Eclipse Foundation"
            )
        )
        self.assertIn("%% SPDX-License-Identifier: Apache-2.0", normalized)
        self.assertIn(f"%% {border}\n\nflowchart TD", normalized)
        self.assertIn("flowchart TD\n", normalized)

    def test_mmd_header_comment_lines_always_have_space_after_percent_prefix(self) -> None:
        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(
                "flowchart TD\nA --> B\n",
                include_arena=False,
                style="mmd",
            )

        header = normalized.split("\n\n", 1)[0]
        for line in header.splitlines():
            self.assertTrue(line.startswith("%% "), line)

    def test_mmd_header_split_keeps_following_mermaid_comment(self) -> None:
        border = copyright_validator.header_border_for_style("mmd")
        content = "\n".join(
            [
                "%% Copyright (c) 2026 Contributors to the Eclipse Foundation",
                "%%",
                "%% SPDX-License-Identifier: Apache-2.0",
                "%% ********************************************************************************",
                "%%{init: {'theme': 'base'}}%%",
                "flowchart TD",
                "",
            ]
        )

        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(
                content,
                include_arena=False,
                style="mmd",
            )

        self.assertIn("%%{init: {'theme': 'base'}}%%", normalized)
        self.assertIn("flowchart TD\n", normalized)
        self.assertIn(f"%% {border}", normalized)

    def test_html_header_uses_html_comments(self) -> None:
        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(
                "<!doctype html>\n<html></html>\n",
                include_arena=False,
                style="html",
            )

        self.assertTrue(
            normalized.startswith(
                "<!--\n"
                "- Copyright (c) 2026 Contributors to the Eclipse Foundation"
            )
        )
        self.assertIn("- SPDX-License-Identifier: Apache-2.0", normalized)
        self.assertIn("-->\n\n<!doctype html>", normalized)

    def test_html_header_preserves_existing_third_party_copyrights(self) -> None:
        content = "\n".join(
            [
                "<!--",
                "- Copyright (c) 2021,2022 FEV Consulting GmbH",
                "- Copyright (c) 2021,2024 T-Systems International GmbH",
                "- Copyright (c) 2021,2022,2024 Contributors to the Eclipse Foundation",
                "-->",
                "<!doctype html>",
                "",
            ]
        )

        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(
                content,
                include_arena=True,
                style="html",
            )

        self.assertIn("- Copyright (c) 2021,2022 FEV Consulting GmbH", normalized)
        self.assertIn("- Copyright (c) 2021,2024 T-Systems International GmbH", normalized)
        self.assertIn("- Copyright (c) 2026 ARENA2036 e.V.", normalized)
        self.assertIn(
            "- Copyright (c) 2021,2022,2024,2026 Contributors to the Eclipse Foundation",
            normalized,
        )
        self.assertIn("- SPDX-License-Identifier: Apache-2.0", normalized)
        self.assertIn("-->\n\n<!doctype html>", normalized)

    def test_javascript_header_uses_block_comments(self) -> None:
        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(
                "console.log('hello');\n",
                include_arena=False,
                style="java",
            )

        self.assertTrue(
            normalized.startswith("/********************************************************************************\n")
        )
        self.assertIn(" * SPDX-License-Identifier: Apache-2.0", normalized)
        self.assertIn(
            " ********************************************************************************/\n\nconsole.log('hello');",
            normalized,
        )

    def test_yaml_header_uses_hash_comments(self) -> None:
        border = copyright_validator.header_border_for_style("hash")

        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(
                "name: CI\n",
                include_arena=False,
                style="hash",
            )

        self.assertTrue(
            normalized.startswith(
                f"#{border}\n"
                "# Copyright (c) 2026 Contributors to the Eclipse Foundation"
            )
        )
        self.assertIn("# SPDX-License-Identifier: Apache-2.0", normalized)
        self.assertIn(f"#{border}\n\nname: CI", normalized)

    def test_yaml_header_does_not_preserve_python_encoding_prolog(self) -> None:
        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(
                "# coding: utf-8\nname: CI\n",
                include_arena=False,
                style="hash",
            )

        self.assertTrue(normalized.startswith("#" + copyright_validator.header_border_for_style("hash")))
        self.assertIn("\n\n# coding: utf-8\nname: CI\n", normalized)

    def test_html_split_keeps_non_header_leading_comment(self) -> None:
        with mock.patch.object(copyright_validator, "current_year", return_value="2026"):
            normalized = copyright_validator.normalized_content(
                "<!-- app shell marker -->\n<!doctype html>\n",
                include_arena=False,
                style="html",
            )

        self.assertIn("<!-- app shell marker -->\n<!doctype html>\n", normalized)


class HelpTextTest(unittest.TestCase):
    def test_help_text_documents(self) -> None:
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            with self.assertRaises(SystemExit) as error:
                copyright_validator.parse_args(["--help"])

        self.assertEqual(0, error.exception.code)
        help_text = output.getvalue()
        self.assertIn("Supported file types:", help_text)
        self.assertIn("Always checked: .java, .py, .html, .js, .ts, .yaml, .yml, .tsx, .jsx", help_text)
        self.assertIn("Optional .puml, .mmd via --include puml,mmd", help_text)
        self.assertIn("Exit codes:", help_text)
        self.assertIn("--blame", help_text)
        self.assertIn("--include", help_text)
        self.assertIn("0  All checked files are compliant", help_text)
        self.assertIn("1  --check found one or more non-compliant files", help_text)
        self.assertIn("2  Invalid command line arguments", help_text)


if __name__ == "__main__":
    unittest.main()
