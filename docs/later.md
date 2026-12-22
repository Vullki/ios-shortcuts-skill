# Later: the list for 2.0.1

Known points that 2.0.0 leaves open, collected in two reviews before the release. Nobody has reproduced all of them
yet, so confirm each one with a failing test before changing anything.

## First

- **The same `as` in both parts of an If or menu.** A later `{name}` points only to the last one, so it is empty when
  the other part ran, and nothing warns. The guide says how to avoid it; the builder should refuse it.
- **Text from someone else's file is printed as it is.** Line breaks and control characters in names can imitate lines of
  `inspect_shortcut.py`, `validate_shortcut.py` and the question before signing. Escape them.
- **`fix_shortcut.py` can swap two variables** when a text was edited and the positions of its variables were not.
- **Triggers inside a file (iOS 27)** are not shown by `inspect_shortcut.py` or before signing.

## Signing

- Compare what Apple's tool returns on a Mac as well, and test signing on a real Mac.
- Compare name, icon and the other settings too, not only actions, questions and input.
- On a Mac, `--server` without `--backend hosted` is ignored.
- A plain http `--server` can go through a system proxy.
- An output folder on a drive that does not exist makes the script wait forever.
- A QR code that cannot be saved is reported as "Not signed", although the shortcut is signed.
- A longer approval code.
- Recognize more private data: spaced card numbers, short passwords, more header names, PEM keys.

## Reading, building and checking

- A menu row with a variable in its title opened on an iPhone, but nobody has tapped it there yet to see its steps run.
- Signing on a real Mac is only tested with a simulated Mac.
- `inspect_shortcut.py`: number the action that a value comes from; show every setting, repeated dictionary keys, the
  suggested answers of import questions, and "Otherwise If" from iOS 27.
- `--extract` and `--json`: keep Windows line breaks, bytes and dates.
- Do not replace existing files without `--force` when building or repairing.
- Refuse more specs that cannot work: `{name.part}`, raw identifiers without a dot, two `else`, a repeated case.
- Clear messages instead of tracebacks for files and specs in an unexpected shape.
- `--min-os` only knows a few versions, and files in the old format skip the field checks without saying so.

## Guides

- What to offer when the person says no to the upload.
- "Could not reach the service" (blocked internet) and "the service answered 403" (try again later) are different.
- The website names its file `Say Hello — Signed.shortcut`; rename it before opening it.
- Installing for a person with Windows and an iPhone: where to get Python, global installs with `npx skills`.
- Current names and settings pages of the agents in both tables, and the exact number of actions.
- How to change the answer to an import question later.
