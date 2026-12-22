# Changelog

All notable changes to this project are documented here. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [SemVer](https://semver.org/).

## [2.0.0] — 2026-12-22

**You don't need a Mac.** Version 1 told agents that only a Mac can sign a shortcut. That was wrong. People without a
Mac were left with a file that no iPhone opens. Version 2 is rebuilt around the whole way, on any computer: from what
you say to a shortcut on your iPhone.

### Added

- **Signing on Windows and Linux**, contributed by [Shortcuty](https://github.com/Shortcuty) in
  [#2](https://github.com/Vullki/ios-shortcuts-skill/pull/2). Nobody needs to own a Mac to get a signed shortcut
  anymore. The skill shows what would be uploaded, points out private data, and asks for every single shortcut. A
  file signed by the service is compared with the original before you get it. `--server` takes a signing server of your own.
- **A link and a QR code for every signed shortcut.** Tap the link on the iPhone, or point its camera at the code.
- **Signed files and iCloud links open on every computer**, to explain, check or change them. `inspect_shortcut.py
  --extract` writes a copy that can be edited.
- **387 actions of the Shortcuts app** with their fields and choices, and `find_action.py` to look them up.
- **Questions while installing** (`importQuestion`), so that phone numbers, addresses and keys stay on the iPhone.
- **More that a spec can say**: conditions in words, `headers`, `json` and `form` for web requests, WhatsApp messages,
  the conditions of Find actions, the current time as `{now}`, and icons by name.
- **A self-test for your iPhone**: 37 checks of almost every command, with a report at the end.
- **New examples**: save a link from the Share Sheet, write a WhatsApp message, look something up on Wikipedia, send a
  note to your own web service.
- **A way to tell us**: [feedback without an account](https://vullki.com/feedback/?tool=ios-shortcuts-skill&v=2.0.0).

### Changed

- **The checker was tuned on 861 real shortcuts.** Version 1 reported errors in 366 of them. Now it is 35, and those
  are real: actions that only a Mac has, and results that no longer exist.
- **The builder writes every field the way the app does.** Version 1 wrote some in a shape that the iPhone drops, such as
  waiting times, and the default answers of number, link and date questions. An If can now compare values from the web
  and from dictionaries. It also closes blocks by itself, and says in
  one sentence what to change in a spec.
- **The guides are new**: signing, every way onto the iPhone, automations, permissions, what to do when an agent has no
  internet, and a table of symptoms and causes.
- **The skill now lives in `skills/ios-shortcuts/`**, where `gh skill install` and other installers find it. The tests
  are no longer part of what gets installed.
- Python 3.9 is tested on `ubuntu-24.04`, because `ubuntu-latest` no longer has it.
- The GitHub organization is now called Vullki. Old `DVRK-ORG` links still lead here.

### Coming from version 1

- **Did you clone version 1 into your skills folder?** Delete that folder and [install again](README.md#install). After
  a `git pull` alone, your agent no longer finds the skill, because it moved into a subfolder.
- Your specs still build. `condition` still takes numbers, and `endblock` still works, but `endrepeat` reads better.
- `build_shortcut.py` now names its file `<name>.unsigned.shortcut`, so that nobody mistakes it for the signed one.
- Some codes of the checker are new, gone, or milder. `E_ICON_KEYS`, `E_DUPLICATE_UUID` and `E_PLACEHOLDER_UUID` start
  with `W_` now, and `E_TOKEN_REF` is now `W_OUTPUT_NAME`.
  [All codes](skills/ios-shortcuts/references/lint-rules.md).

## [1.0.2] — 2026-10-30

The README was double-encoded and rendered as mojibake on GitHub.

### Fixed

- **README rendered as mojibake.** Every non-ASCII character was corrupted — an em dash showed as `â€"`, the repository-tree box-drawing characters broke, and the `￼` and `÷` examples were mangled. The cause was an edit that read a BOM-less UTF-8 file as Windows-1252 and wrote it back as UTF-8. The file imported fine, linted fine, passed every test and showed a clean diff; only the rendered page exposed the damage.

### Added

- `scripts/check_encoding.py` — verifies every text file is valid UTF-8, has no BOM, uses LF endings, and is not double-encoded. Detection is a round trip: if the text encodes to cp1252 and that byte sequence decodes as UTF-8 into *different* text, the file is double-encoded. A naive "no U+FFFD" check cannot catch this, because double-encoding produces no replacement character at all.
- A CI job running that check on every push, and a note in `CONTRIBUTING.md`.

## [1.0.1] — 2026-10-30

Five defects found in a review of `v1.0.0`. All are fixed, each with a regression test.

### Fixed

- **The fixer could swap variables and report success.** `fix_shortcut.py` re-bound token attachments to placeholders *positionally*. Because a plist may list its `attachmentsByRange` keys in any order, this swapped two variables: the file imported cleanly, linted clean, and every value landed in the wrong field. The fixer now keeps every attachment bound to the placeholder it already sits on, and only moves an attachment whose offset is not a placeholder at all — and only when exactly one placeholder is left unclaimed, so the mapping is forced and provable. Ambiguous cases are left untouched and stay flagged.
- **Invalid block nesting passed validation.** Control flow was checked by counting openers and closers per group, which cannot see crossing blocks. The linter now walks a stack of open blocks: `E_GROUP_NESTING` for crossing blocks, `E_ORPHAN_BRANCH` for an Otherwise/menu case with no open block.
- **`{input}` failed inside text fields.** The builder only resolved `{input}` in whole-value inputs; a text field raised `unknown placeholder`. `{input}` now resolves to the Shortcut Input in text fields too.
- **Download request bodies kept placeholders as literal text.** `download(..., extra=...)` merged extra parameters verbatim. Extra parameters are now resolved recursively, and the `{"Value": "text"}` shape is promoted to a real `WFTextTokenString`, so a request body carries an attachment instead of literal braces.
- **Custom icons used incorrect output keys.** A spec written as `{"icon": {"glyph": …, "color": …}}` emitted those keys verbatim into the plist; the shortcut imported with a generic icon and only a warning to explain it. The builder now normalises friendly *and* raw keys to `WFWorkflowIconGlyphNumber` / `WFWorkflowIconStartColor`, and `E_ICON_KEYS` reports unknown icon keys as an error.

### Added

- `E_TOKEN_REF` — an attachment that names a different output than the action it points at produces.
- `E_ICON_KEYS` — `WFWorkflowIcon` containing keys that are not real plist keys.
- `E_GROUP_NESTING`, `E_ORPHAN_BRANCH` — control-flow structure checks.
- `W_LITERAL_PLACEHOLDER` — a `{name}` left as literal text in a field that interpolates.
- The lint test suite grew from 30 to **49 checks**, including a regression for each defect above.

## [1.0.0] — 2026-10-30

First public release — a hybrid skill combining a deep, target-aware linter, a JSON spec builder, and field debugging guidance in one dependency-free Python toolchain.

### Added

- **Spec builder** (`scripts/build_shortcut.py` + `scripts/shortcut_lib.py`): JSON spec → unsigned `.shortcut`, with token-string UTF-16 offsets computed automatically and an auto-lint gate that refuses to emit errors. Typed verbs for clipboard, link detection, first-item, case change, regex replace, calculation, and Send Message. `--seed` makes a build byte-reproducible.
- **Target/OS-aware linter** (`scripts/validate_shortcut.py`): coded findings (`E_*`, `W_*`, `I_*`), `--target ios|macos|both`, `--min-os`, `--json`, `--fail-on-warning`, stable exit codes. Catches platform gating (macOS-only, OS 27, Apple Intelligence), condition-literal mismatches, wrong input keys, ASCII math operators, token-range errors, dangling/forward references, and unbalanced control flow.
- **Conservative fixer** (`scripts/fix_shortcut.py`): repairs only provable issues (math operators, token offsets, icon colour) and refuses to write while design errors remain.
- **Inspector** (`scripts/inspect_shortcut.py`): numbered, human-readable action dumps.
- **Lint test suite** (`scripts/test_lint.py`): 30 checks covering every claimed failure mode, including the iOS/macOS target diff and reproducible-build guarantees.
- **Demo fixture + walkthrough**: a deliberately broken shortcut (`examples/broken-post-clipboard.*`) diagnosed and fixed end-to-end in `docs/demo-walkthrough.md`.
- **References**: file format with the verified condition-code table, the full lint-rule catalogue, and a deployment/debugging guide with a symptom → cause → fix table.
- **Examples**: Hello You, API Guard, Post Clipboard, Open First URL in Clipboard.

### Notes

- Corrected condition-code map (verified against real exports): `0` is less-than, `4` is string-equals, `5` is not-equals, `99` contains, `100` has-any-value. Several published guides document these incorrectly; the builder defaults to `100` and the linter requires the literal field each code needs.
- The demo fixture is generated with a fixed UUID seed, so `py scripts/make_fixture.py` reproduces the committed file byte-for-byte and never dirties the working tree.
- `.gitattributes` pins LF line endings for text files and marks binary assets (including the fixture plist) as non-text, so clones are identical across Windows, macOS, and Linux.
- On-device import and signing require Apple hardware (macOS `shortcuts sign`) and are covered by the release checklist rather than automated tests.
