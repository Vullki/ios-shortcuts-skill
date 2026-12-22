# Walkthrough: why does this shortcut fail?

This shortcut should take the copied text, make it lower case, remove a leading "posted:" and send the rest as
a message. It does none of that. Here is how the skill finds out why, on any computer and without opening the
Shortcuts app.

An agent with this skill takes these steps by itself. The commands are here for everyone who wants to watch, or
to do it by hand. Run them in the folder of this repository. If your computer does not know `python`, write
`python3` on Linux and Mac, or `py` on Windows.

## 1. Look inside

```bash
python skills/ios-shortcuts/scripts/inspect_shortcut.py docs/broken-post-clipboard.shortcut
```

```text
Name: broken-post-clipboard (from the file name)
Signed: no, so an iPhone refuses the file until sign_shortcut.py has signed it
Share sheet: no
Icon: glyph 59511, colour 431817727
Made with: Shortcuts 2700.0.4
Actions: 7

  0. Get Clipboard (getclipboard) -> clip
  1. Run Shell Script (runshellscript) -> lower
       WFScript = 'printf \'%s\' "$1" | tr \'[:upper:]\' \'[:lower:]\''
  2. If (conditional)
       WFCondition = 99 (contains)
  3.   Text (gettext) -> draft
         WFTextActionText = '<clip>'
  4.   Replace Text (text.replace) -> body
         WFReplaceTextFind = '^posted\\s*:?\\s*'
         WFReplaceTextReplace = ''
         WFReplaceTextRegularExpression = True
         text = 'placeholder'
  5.   Calculate (math) -> math
         WFMathOperation = '/'
         WFMathOperand = 10
  6.   Copy to Clipboard (setclipboard)
         WFInput = <clip>
```

The list already looks suspicious: a shell script in an iPhone shortcut, an If with nothing to test, and no
End If.

## 2. Check it

```bash
python skills/ios-shortcuts/scripts/validate_shortcut.py docs/broken-post-clipboard.shortcut
```

```text
docs/broken-post-clipboard.shortcut (not signed yet), checked for iPhone and iPad
  ERROR E_MACOS_ONLY action[1] Run Shell Script: This action only works on a Mac; on iPhone and iPad the shortcut stops here.
  ERROR E_INPUT_KEY action[1] Run Shell Script: Run Shell Script has no field 'WFScript', and its 'Script' is missing, so the action arrives empty.
  ERROR E_COND_NO_INPUT action[2] If: This If has no input (WFInput), so there is nothing to test.
  ERROR E_COND_LITERAL action[2] If: This If checks "contains", but the value to compare with is missing: WFConditionalActionString.
  ERROR E_INPUT_KEY action[4] Replace Text: Replace Text has no field 'text', and its 'WFInput' is missing, so the action arrives empty.
  ERROR E_MISSING_FIELD action[5] Calculate: Calculate needs 'WFInput'.
  ERROR E_MATH_OP action[5] Calculate: Shortcuts does not know the sign '/' and adds instead. Write '÷'.
  ERROR E_UNCLOSED_GROUP action[2] If: This block is never closed. Add its end action with the same GroupingIdentifier.
  INFO I_UNUSED_OUTPUT action[1] Run Shell Script: Nothing uses the output 'lower'.
  INFO I_UNUSED_OUTPUT action[3] Text: Nothing uses the output 'draft'.
  INFO I_UNUSED_OUTPUT action[4] Replace Text: Nothing uses the output 'body'.
  INFO I_UNUSED_OUTPUT action[5] Calculate: Nothing uses the output 'math'.
  FAILED: 8 error(s), 0 warning(s)
```

Every line names the broken action and says what is wrong with it.
[lint-rules.md](../skills/ios-shortcuts/references/lint-rules.md) explains each code.

**"But it works on my Mac."** Add `--target macos` and compare the two lists. Seven of the eight errors stay, so
those are mistakes on every device. Only `E_MACOS_ONLY` disappears, and that is what separates the Mac from the
iPhone. `--min-os 18` compares iOS versions in the same way.

## 3. Let the repair script try

```bash
python skills/ios-shortcuts/scripts/fix_shortcut.py docs/broken-post-clipboard.shortcut -o fixed.shortcut
```

```text
Nothing written. 1 of 8 error(s) repaired; these need a decision:
  ERROR E_MACOS_ONLY action[1] Run Shell Script: This action only works on a Mac; on iPhone and iPad the shortcut stops here.
  ERROR E_INPUT_KEY action[1] Run Shell Script: Run Shell Script has no field 'WFScript', and its 'Script' is missing, so the action arrives empty.
  ERROR E_COND_NO_INPUT action[2] If: This If has no input (WFInput), so there is nothing to test.
  ERROR E_COND_LITERAL action[2] If: This If checks "contains", but the value to compare with is missing: WFConditionalActionString.
  ERROR E_INPUT_KEY action[4] Replace Text: Replace Text has no field 'text', and its 'WFInput' is missing, so the action arrives empty.
  ERROR E_MISSING_FIELD action[5] Calculate: Calculate needs 'WFInput'.
  ERROR E_UNCLOSED_GROUP action[2] If: This block is never closed. Add its end action with the same GroupingIdentifier.
```

It made the one repair it can prove, `/` to `÷`. The others need a decision: what should the If test, and what
takes the place of the shell script? The script does not guess, so it writes no file.

## 4. Decide, and write it again

| Broken | Repaired |
|---|---|
| Run Shell Script makes the text lower case, which only a Mac can do | `changecase` does the same on every device |
| The If tests nothing | It tests the cleaned text: `"input": "{body}", "condition": "has any value"` |
| Replace Text gets its text in a field that belongs to Change Case | `replace` writes the right field by itself |
| A Calculate that nothing needs | Gone |
| The If never ends | `else` and `endif` |
| It ends without telling you anything | It shows what was sent, or says that the clipboard is empty |

The new version also asks for the phone number on the iPhone, so the number is never in the file. This is the
whole spec: [post-clipboard.json](../skills/ios-shortcuts/examples/post-clipboard.json).

## 5. Build it and sign it

```bash
python skills/ios-shortcuts/scripts/build_shortcut.py skills/ios-shortcuts/examples/post-clipboard.json --target both
python skills/ios-shortcuts/scripts/sign_shortcut.py "Post Clipboard.unsigned.shortcut"
```

The first command checks the result for iPhone and Mac before it writes a file. The second one signs it: a Mac
does that by itself, and on every other computer [Shortcuty](https://shortcuty.app) does it, after you agreed to
the upload. You get the file for your iPhone, a link, and a QR code to scan.
