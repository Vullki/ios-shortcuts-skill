# Contributing

Thank you for helping people make shortcuts. Ideas, bug reports and pull requests are all welcome.

## Tell us about a problem

Use the [feedback form](https://vullki.com/feedback/?tool=ios-shortcuts-skill&v=2.0.0) (no account needed) or
[open an issue](https://github.com/Vullki/ios-shortcuts-skill/issues). The most helpful report has:

- what you asked for, and which agent you used,
- the command and its full output, or the exact message on the iPhone with the iOS version,
- the spec or the shortcut, without phone numbers, addresses or keys.

## Change something

```bash
git clone https://github.com/Vullki/ios-shortcuts-skill
cd ios-shortcuts-skill
python -m unittest discover -s tests
```

`skills/ios-shortcuts/` is what people install. Everything else, such as the tests, is only here.

- **Python's standard library is enough.** The skill has to run on a computer where nothing can be installed, with every
  Python from 3.9 on.
- **Write the test first** and see it fail. It shows that the test can find the mistake.
- **What the guides say has to be true on an iPhone.** Test it on a device, or name the source. That only a Mac can sign
  stood in version 1 because nobody had checked it.
- **The checker follows real shortcuts.** When it complains about a shortcut that works, the checker is wrong. A new
  code also needs its line in
  [lint-rules.md](skills/ios-shortcuts/references/lint-rules.md).
- **The repair script only makes repairs with one right answer.** Everything else belongs in a message.
- **`SKILL.md` stays short**, because an agent reads all of it every time. Details go into `references/`.

The tests also read the guides: every link, script, option and example in them has to work, and the outputs in the
[walkthrough](docs/demo-walkthrough.md) have to be what the scripts print. When you change
`docs/broken-post-clipboard.json`, run `python tests/make_fixture.py` to build its file again.

Then open a pull request that says what was wrong and how you checked that it is right now.
