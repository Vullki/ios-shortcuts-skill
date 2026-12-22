# Security

## Report a vulnerability

Please report it privately: **Security > Advisories > Report a vulnerability** in
[this repository](https://github.com/Vullki/ios-shortcuts-skill/security/advisories/new), or by email to
contact@vullki.com. Tell us which script it is about, and what someone could do with it. A small file that shows the
problem helps the most.

## Good to know

- **Signing makes a shortcut public.** Apple keeps a readable copy on iCloud, and anyone with the file or its link can
  open it. Keep passwords, keys, phone numbers and addresses out of it and let the iPhone ask for them
  (`importQuestion`, with an empty `text`). If a key was in a signed shortcut, replace that key.
- **Nothing is uploaded without a yes.** Only `sign_shortcut.py` sends a shortcut anywhere: to the signing service, or on
  a Mac to Apple, after the person approved that shortcut and that way. The list of private data it shows is a help, not a guarantee.
- **Shortcuty**, which signs by default on Windows and Linux, is an independent service and not run by us.
- **Shortcuts from other people** can read your data and send it away. Let your agent explain one before you install it.
  The scripts only read such files and never run what is inside.
