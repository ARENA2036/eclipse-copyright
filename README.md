# Eclipse Copyright Helper

`copyright` validates and normalizes Eclipse/Apache-2.0 copyright
headers for files changed in the current Git working tree compared with a base
reference. It is intended for local maintenance and CI-style checks before a
change is submitted.

## Installation

Install the tool from this repository:

```sh
python3 -m pip install -e .
```

After installation, run it from any Git repository with:

```sh
copyright --help
```

## What It Checks

By default, the script checks changed and untracked files with these suffixes:

- `.java`
- `.py`
- `.html`
- `.js`
- `.ts`
- `.yaml`
- `.yml`
- `.tsx`
- `.jsx`

Optional file types can be included with `--include`:

- `.puml`
- `.mmd`

The script only considers files that are either:

- changed compared with the selected base ref, using `git diff --name-only`
- untracked and not ignored, using `git ls-files --others --exclude-standard`

Deleted files are ignored. The Git diff filter is `ACMRT`, so added, copied,
modified, renamed, and type-changed files are included.

## Basic Usage

Run a check against `main`:

```sh
copyright --check
```

Fix non-compliant headers in place:

```sh
copyright
```

Check against another base branch or ref:

```sh
copyright --check --base origin/main
```

Use the current branch as the base ref:

```sh
copyright --check --base-current
```

Include PlantUML and Mermaid files:

```sh
copyright --check --include puml,mmd
```

Print a colored unified diff for each required change:

```sh
copyright --check --verbose
```

Print Git blame authors for non-compliant files:

```sh
copyright --check --blame
```

## Header Normalization

For each supported file, the script reads the file, detects the comment style
from the file suffix, removes an existing leading copyright/license header if
one is present, and builds a normalized replacement header.

The generated header contains:

- preserved third-party copyright lines found in the existing header
- an ARENA2036 copyright line when the file was touched by ARENA2036 or has
  uncommitted local changes
- a Contributors to the Eclipse Foundation copyright line
- the standard NOTICE text
- the Apache-2.0 license URL
- `SPDX-License-Identifier: Apache-2.0`

The Contributors to the Eclipse Foundation line always includes the current
calendar year. Existing years are preserved and the current year is appended
when missing.

The ARENA2036 line is included when at least one of these conditions is true:

- `git blame` reports an author email containing `arena2036.de`
- `git blame` reports Git's uncommitted pseudo-author
  `Not Committed Yet <not.committed.yet>`
- `git status --porcelain` shows an uncommitted change for the file

If none of those conditions are true, an existing ARENA2036 line is removed
during normalization.

## Comment Styles

The script maps file suffixes to header styles:

| Suffix | Style | Comment syntax |
| --- | --- | --- |
| `.java` | Java block comment | `/* ... */` with `*` body lines |
| `.py` | Python line comments | `#` |
| `.html` | HTML block comment | `<!-- ... -->` with `-` body lines |
| `.js` | JavaScript block comment | `/* ... */` with `*` body lines |
| `.ts` | TypeScript block comment | `/* ... */` with `*` body lines |
| `.yaml` | YAML line comments | `#` |
| `.yml` | YAML line comments | `#` |
| `.tsx` | TSX block comment | `/* ... */` with `*` body lines |
| `.jsx` | JSX block comment | `/* ... */` with `*` body lines |
| `.puml` | PlantUML line comments | `'` |
| `.mmd` | Mermaid line comments | `%%` |

Python shebang and encoding lines are preserved before the generated header.
For Java, JavaScript, TypeScript, JSX, and TSX files, only the first leading
block comment is treated as a possible header. For HTML files, only a leading
HTML comment containing copyright or SPDX header content is replaced. For
Python, YAML, PlantUML, and Mermaid files, the script consumes only leading
lines that match known header content, so non-header content remains in the file
body.

## Check Mode vs Fix Mode

With `--check`, the script does not modify files. It prints each file that would
be updated and exits with code `1` when at least one file is non-compliant.

Without `--check`, the script writes the normalized content back to each
non-compliant file and exits with code `0` after successful updates.

## Exit Codes

| Code | Meaning |
| --- | --- |
| `0` | All checked files are compliant, or files were updated successfully. |
| `1` | `--check` found one or more non-compliant files. |
| `2` | Invalid command-line arguments, such as an unsupported `--include` value. |

## Implementation Flow

The main execution path is:

1. Parse command-line arguments.
2. Resolve the repository root with `git rev-parse --show-toplevel`.
3. Resolve the base ref. The default is `main`, unless `--base` or
   `--base-current` is used.
4. Resolve the checked suffix list from the default suffixes and optional
   `--include` values.
5. Collect changed and untracked supported files.
6. For each file:
   - detect the header style from the suffix
   - read the UTF-8 file content
   - collect unique Git blame authors
   - decide whether the ARENA2036 copyright line is required
   - build normalized content
   - print the path, diff, or blame information when requested
   - write the file unless `--check` is active
7. Print a final summary and return the appropriate exit code.

## Important Constraints

- The script must be run inside a Git repository.
- The selected base ref must exist locally.
- Files are read and written as UTF-8.
- `--base` and `--base-current` are mutually exclusive.
- `--include` only accepts optional suffixes supported by the script.
- The script does not inspect every file in the repository, only changed and
  untracked supported files.
