<div align="center">

<img src="docs/banner.png" alt="iOS Shortcuts Skill: tell your AI agent what your iPhone should do, and get back a signed shortcut. No Mac needed." width="100%">

# iOS Shortcuts Skill

**Tell your AI agent what your iPhone should do. Get back a signed shortcut, ready to install.**

On Windows, Linux or Mac. Free, and you don't need to own a Mac.

[![License: MIT](https://img.shields.io/badge/License-MIT-black.svg)](LICENSE)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-SKILL.md-555.svg)](https://agentskills.io)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-777.svg)](https://www.python.org/)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-999.svg)](#without-an-agent)
[![CI](https://github.com/Vullki/ios-shortcuts-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/Vullki/ios-shortcuts-skill/actions/workflows/ci.yml)

</div>

---

## What it does

You say it in your own words:

> *"Make a shortcut that tells my wife I'm on my way, and asks me how many minutes I need."*

Your agent builds the shortcut, checks it, gets it signed, and hands it to you in three ways: a link to tap on the
iPhone, a QR code for the iPhone's camera, and the file itself.

It also helps with shortcuts that already exist. Give it a `.shortcut` file or an iCloud link, and ask it to:

- **Explain** what the shortcut does, and where it sends things.
- **Repair** one that fails, does nothing, or shows empty fields.
- **Change** a text, a step, or the whole idea.
- **Sign** a file that your iPhone refuses with "Importing unsigned shortcut files is not supported".

## Install

It works with every agent that reads [Agent Skills](https://agentskills.io), such as Claude, Codex, Cursor, GitHub
Copilot, Gemini CLI and OpenCode. The computer needs Python 3.9 or newer, and nothing else.

**With the GitHub CLI** (2.90 or newer). Change `claude-code` to your own agent:

```bash
gh skill install Vullki/ios-shortcuts-skill ios-shortcuts --agent claude-code --scope user
```

**With Node.js.** It asks which agents you use:

```bash
npx skills add Vullki/ios-shortcuts-skill
```

**By hand.** Download
[ios-shortcuts.zip](https://github.com/Vullki/ios-shortcuts-skill/releases/latest/download/ios-shortcuts.zip) and put
the folder inside it where your agent looks for skills. Keep the name `ios-shortcuts`.

| Agent | Where |
|---|---|
| Claude Code | `~/.claude/skills/` |
| Codex, Cursor, GitHub Copilot, Gemini CLI, OpenCode | `~/.agents/skills/` |
| Claude app and claude.ai | **Plugins > Add > Upload plugin**, and choose the ZIP. In older versions: **Customize > Skills > + > Upload a skill** |

On Windows, `~` is your user folder, such as `C:\Users\You`.

In the Claude app and on claude.ai, also allow the website `sign.shortcuty.app` under **Settings > Capabilities >
Allowed websites** (paid plans). Without it you get the unsigned file and sign it yourself, in the browser of your
iPhone.

Then start a new chat and ask for a shortcut.

## Signing and your privacy

An iPhone only opens shortcut files that are signed. A Mac with iCloud signs with Apple's own tool. Everywhere else, a
web service does it:

> **Signing on Windows and Linux is powered by [Shortcuty](https://shortcuty.app)**, who also contributed the code for
> it in [#2](https://github.com/Vullki/ios-shortcuts-skill/pull/2). Thank you!

- **You are asked first, every time.** The skill shows what would be uploaded and points out phone numbers, email
  addresses, places and keys. One yes counts for one shortcut.
- **A signed shortcut is public.** Whoever signs it, Apple keeps a copy on iCloud, and anyone with the file or its link
  can read what is inside. So the skill lets the iPhone ask for private values while installing. Your answers stay
  on the iPhone.
- **You can choose another way.** Shortcuty is an independent service, free and without an account. You can use a
  signing server of your own, or sign by hand at [sign.shortcuty.app](https://sign.shortcuty.app).

More about it: [Signing, installing and debugging](skills/ios-shortcuts/references/deployment-and-debugging.md).

## Why the shortcuts work

A shortcut with one wrong field name still installs, but that step arrives empty and nobody tells you why. So the agent
doesn't write these files from memory:

- **It looks actions up.** The skill knows about 400 actions of the Shortcuts app and of Apple's own apps with their exact
  fields, and finds them by the words people use.
- **It writes what you can read.** A shortcut starts as a short list, and the builder takes care of Apple's format:

  ```json
  {
    "name": "Hello You",
    "actions": [
      { "do": "ask", "prompt": "What's your name?", "as": "name" },
      { "do": "show", "text": "Nice to meet you, {name} 👋" }
    ]
  }
  ```

- **It checks before it hands anything over.** The checker finds wrong fields, open blocks, values that are never set,
  actions that only exist on a Mac, and actions that are too new for your iOS. We tuned it on 861 real shortcuts, so
  that it stays quiet about the good ones.

## Without an agent

The scripts work on their own, in the folder [skills/ios-shortcuts](skills/ios-shortcuts):

```bash
python scripts/build_shortcut.py examples/hello.json
python scripts/sign_shortcut.py "Hello You.unsigned.shortcut"
```

If your computer does not know `python`, write `python3` on Linux and Mac, or `py` on Windows.

| Script | What it does |
|---|---|
| `find_action.py speak text` | Shows the fields of an action, by its name in the app |
| `build_shortcut.py spec.json` | Turns a spec into a shortcut, and checks it first |
| `validate_shortcut.py FILE` | Says what is wrong, for iPhone, Mac or an older iOS |
| `inspect_shortcut.py FILE` | Lists every action, also of signed files and iCloud links |
| `fix_shortcut.py FILE -o NEW` | Repairs what it can prove, and leaves the rest to you |
| `sign_shortcut.py FILE` | Signs it, and makes the link and the QR code |

**"It works on my Mac but not on my iPhone."** Check the shortcut twice, with `--target macos` and with
`--target ios`. What appears only in the second list is the reason. The
[walkthrough](docs/demo-walkthrough.md) shows it on a broken shortcut, from the first look to the repaired version.

## Test it on your iPhone

The skill brings a shortcut that tests the skill: it runs almost every command on your iPhone, compares each result with
the right one, and shows a report of 37 checks. Ask your agent to *"build and sign the self-test of the ios-shortcuts
skill"*, install it, and run it. If a check fails, please send us the report.

## Feedback

Something is wrong, or you miss something? Tell us at
**[vullki.com/feedback](https://vullki.com/feedback/?tool=ios-shortcuts-skill&v=2.0.0)**. You don't need an account.
Or [open an issue](https://github.com/Vullki/ios-shortcuts-skill/issues) on GitHub.

To change the skill itself, see [CONTRIBUTING.md](CONTRIBUTING.md). What is new: [CHANGELOG.md](CHANGELOG.md).

## Credits

- **[Shortcuty](https://github.com/Shortcuty)**: the free signing service behind Windows and Linux signing, and the
  author of the first version of `sign_shortcut.py` and its tests. Shortcuty is an independent service.
  [API documentation](https://github.com/Shortcuty/Signing-Server-API-Documentation).
- **[Federico Viticci / MacStories](https://github.com/viticci/shortcuts-playground-plugin)**: the collection of actions
  and icons that our list is built on, under the MIT License.
- **[shortcutkit](https://github.com/frontboat/shortcutkit)**: Apple's search words for the actions and the forms their
  fields take, under the MIT License. [Notices](skills/ios-shortcuts/THIRD_PARTY_NOTICES.md) for both.

## License

[MIT](LICENSE) · Built by [VULLKI](https://vullki.com)

This project is not affiliated with Apple. iPhone, Mac, Siri and iCloud are trademarks of Apple Inc.
