<div align="center">

<img src="docs/banner.png" alt="iOS Shortcuts Skill — build, lint, debug and ship Apple Shortcuts from any agent, on any OS" width="100%">

# iOS Shortcuts Skill

**Build, lint, debug, and ship Apple Shortcuts from any AI agent — on any OS, including Windows.**

[![License: MIT](https://img.shields.io/badge/License-MIT-black.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies: none](https://img.shields.io/badge/dependencies-zero-brightgreen.svg)](#quick-start)
[![Lint tests](https://img.shields.io/badge/lint%20tests-49%2F49-blue.svg)](#testing)
[![CI](https://github.com/Vullki/ios-shortcuts-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/Vullki/ios-shortcuts-skill/actions/workflows/ci.yml)

*Stop hand-editing plists. Stop shipping shortcuts that silently do nothing.*

</div>

---

<div align="center">
  <sub>Built by <a href="https://github.com/Vullki">Vullki</a> · Published as an <a href="https://agentskills.io">Agent Skill</a></sub>
</div>


Most shortcut generators hand you a `.shortcut` file and wish you luck. This skill does the opposite: it **lints before it ships**, explains *why* a shortcut fails in coded, actionable findings, and is honest about the one step that truly needs a Mac — signing.

## Why this skill?

| Problem | What usually happens | What this skill does |
|---|---|---|
| Wrong parameter key | Imports fine, field shows empty on device | `E_INPUT_KEY` catches it before shipping |
| macOS-only action on iPhone | "Works on my Mac, not my phone" mystery | Target-diff: lint `--target ios` vs `--target macos`, the diff *is* the diagnosis |
| Bad token offset | Variable renders as literal `￼` or empty | Builder computes UTF-16 offsets for you; linter verifies them |
| ASCII `/` instead of `÷` | Division silently becomes addition | `E_MATH_OP` + safe auto-fix |
| No Mac available | Tools promise an importable file anyway | User-approved hosted signing; no Mac required on the client |
| Unclosed If block | Everything after it corrupts | `E_UNCLOSED_GROUP` with the exact group |

## Highlights

- **Zero dependencies** — Python 3 standard library only. No `pip install`, no Node, no Xcode.
- **Runs anywhere** — Windows, macOS, Linux. Build, lint, and sign on Windows, Linux, and macOS.
- **Coded lint findings** — stable `E_*` / `W_*` / `I_*` codes with `--json` output for agents and CI.
- **Target- and OS-aware** — `--target ios|macos|both`, `--min-os 26|27` gating for platform- and version-only actions.
- **Conservative fixer** — repairs only provably safe issues (math operators, unambiguous token offsets, icon colour), never re-binds variables, and *refuses to write* while design errors remain.
- **Spec builder** — author shortcuts as readable JSON, never as hand-placed binary plists.

## Quick start

```bash
# 1. Build from a spec (auto-lints; refuses to emit errors)
py scripts/build_shortcut.py examples/post-clipboard.json -o "Post Clipboard.shortcut"

# 2. Lint for your real target
py scripts/validate_shortcut.py "Post Clipboard.shortcut" --target ios --min-os 26

# 3. Read it back before shipping
py scripts/inspect_shortcut.py "Post Clipboard.shortcut"

# 4. Sign after linting, then deliver the signed file
python scripts/sign_shortcut.py "Post Clipboard.shortcut" -o "Post Clipboard signed.shortcut"
```

> On macOS/Linux, replace `py` with `python3`.

See [Signing](#signing) for the hosted upload and privacy details.

## The flagship trick: target-diff debugging

When a shortcut *"works on my Mac but not on my iPhone"*:

```bash
py scripts/validate_shortcut.py broken.shortcut --target macos --min-os 26
py scripts/validate_shortcut.py broken.shortcut --target ios   --min-os 26
```

Errors that appear **only in the iOS run** are platform bugs by definition. You don't read 30 actions by hand — the diff points at the culprit. Same trick with `--min-os 26` vs `--min-os 27` for version gating.

Full worked example: [docs/demo-walkthrough.md](docs/demo-walkthrough.md) — a deliberately broken shortcut, diagnosed and fixed step by step.

## Tools

| Script | Purpose |
|---|---|
| `scripts/build_shortcut.py` | JSON spec → unsigned `.shortcut` (binary or `--xml`). Auto-lints, refuses errors. `--seed` for reproducible builds. |
| `scripts/validate_shortcut.py` | Target/OS-aware linter. Coded findings, `--json`, `--fail-on-warning`, stable exit codes. |
| `scripts/inspect_shortcut.py` | Human-readable numbered action dump; `--json` for the raw plist. |
| `scripts/fix_shortcut.py` | Provably-safe repairs only. Never re-binds variables; refuses to write while design errors remain. |
| `scripts/test_lint.py` | 49 checks proving the linter catches every failure mode it claims. |
| `scripts/check_encoding.py` | Verifies every text file is clean UTF-8 with LF endings — catches double-encoded files that render as mojibake. |
| `scripts/make_fixture.py` | Regenerates the deliberately broken demo fixture (byte-identical every run). |
| `scripts/shortcut_lib.py` | Spec engine: token strings, control flow, typed convenience actions. |

## Write a spec, not a plist

```json
{
  "name": "Post Clipboard",
  "actions": [
    { "do": "getclipboard", "as": "clip" },
    { "do": "changecase", "input": "{clip}", "case": "lowercase", "as": "lower" },
    { "do": "if", "group": "g1", "input": "{lower}", "condition": 100 },
    { "do": "show", "text": "Clipboard: {lower}" },
    { "do": "endif", "group": "g1" }
  ]
}
```

`{name}` placeholders become real `WFTextTokenString` attachments with correct UTF-16 offsets — including the emoji-counts-as-2 trap — computed by the builder. Schema: [`assets/spec.schema.json`](assets/spec.schema.json). Working specs: [`examples/`](examples/).

## Signing

> **Signing on Windows and Linux is powered by [Shortcuty](https://shortcuty.app)**, who also contributed the code for it in [#2](https://github.com/Vullki/ios-shortcuts-skill/pull/2). Thank you!

Use `python scripts/sign_shortcut.py INPUT.shortcut -o OUTPUT.shortcut`.
The command lints before signing. It uses native signing on macOS and
the [public Shortcuty Signing API](https://github.com/Shortcuty/Signing-Server-API-Documentation)
otherwise. macOS can also fall back to Shortcuty if native signing reports an
Apple Account sign-in error.

Hosted signing sends the complete unsigned workflow to Shortcuty. On first use,
review the file for private data and explicitly accept the upload. The choice
is saved on the computer. It can be reset by deleting
`ios-shortcuts-skill/hosted-signing-consent` under the local config directory
(`%LOCALAPPDATA%` on Windows, `$XDG_CONFIG_HOME` or `~/.config` elsewhere).
On macOS, use `--backend native` to require local signing. Hosted signing
supports `anyone` only. A successful signature is not a substitute for an
on-device import and runtime test.

## Examples

| Spec | What it does |
|---|---|
| [`assets/example-hello.json`](assets/example-hello.json) | Ask for a name → notification → on-screen greeting |
| [`assets/example-api-guard.json`](assets/example-api-guard.json) | Fetch an API, branch on its `status` key, alert or show the message |
| [`examples/post-clipboard.json`](examples/post-clipboard.json) | Lowercase the clipboard, strip a `posted:` marker, send it — with an empty-clipboard guard |
| [`examples/open-first-url.json`](examples/open-first-url.json) | Open the first URL found in the clipboard |
| [`examples/broken-post-clipboard.json`](examples/broken-post-clipboard.json) | Deliberately broken twin of Post Clipboard — the debugging demo fixture |

## Repository layout

```
.
├── SKILL.md                  # the agent skill itself (start here if you are an agent)
├── README.md
├── assets/                   # spec schema + starter specs
├── examples/                 # working specs + the broken demo fixture
├── scripts/                  # builder, linter, inspector, fixer, tests (stdlib only)
├── references/               # file format, lint rules, deployment & debugging
├── docs/                     # banner + broken → diagnosed → fixed walkthrough
└── evals/                    # evaluation prompts for agent behaviour
```

**Using this as an agent skill?** Drop the folder where your agent loads skills from and point it at `SKILL.md`. It follows the [Agent Skills](https://agentskills.io) `SKILL.md` format.

## Testing

```bash
py scripts/test_lint.py
# 49/49 passed

py scripts/check_encoding.py
# OK: 26 text file(s) are clean UTF-8 with LF endings.

# Rebuild every shipped example and lint it clean
py scripts/build_shortcut.py assets/example-hello.json -o "output/Hello You.shortcut"
py scripts/build_shortcut.py examples/post-clipboard.json -o "output/Post Clipboard.shortcut"
py scripts/validate_shortcut.py "output/Post Clipboard.shortcut" --target ios --min-os 26
```

On-device import and signing still need real Apple hardware — see the release checklist in [`references/deployment-and-debugging.md`](references/deployment-and-debugging.md).

## References

- [`references/file-format.md`](references/file-format.md) — containers, token strings, control flow, the full condition-code table, input keys, platform gating
- [`references/lint-rules.md`](references/lint-rules.md) — every lint code, typical fixes, known false positives
- [`references/deployment-and-debugging.md`](references/deployment-and-debugging.md) — signing gate, delivery channels, permissions, symptom → cause → fix table

## Contributing

Issues and PRs welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). If you add a lint rule, add its test in `scripts/test_lint.py` in the same change.

## Credits

- **[Shortcuty](https://github.com/Shortcuty)** — the free signing service behind Windows and Linux signing, and the author of `scripts/sign_shortcut.py` and its tests. Shortcuty is an independent service. [API documentation](https://github.com/Shortcuty/Signing-Server-API-Documentation).

## License

[MIT](LICENSE)

## Project files

- [CHANGELOG.md](CHANGELOG.md) — release history
- [SECURITY.md](SECURITY.md) — reporting a vulnerability, and how to handle untrusted shortcuts
- [evals/evals.json](evals/evals.json) — evaluation prompts for agent behaviour
