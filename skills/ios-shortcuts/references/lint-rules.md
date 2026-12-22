# What the checker reports

`validate_shortcut.py` prints one line for each finding, with a code, the number and name of the action, and what to
do. This page explains the codes. The numbers of the actions count from 0, as in `inspect_shortcut.py`.

- **Error**: part of the shortcut will not work on the device. `sign_shortcut.py` stops at errors.
- **Warning**: probably a mistake. Look at it, and keep it only when you know why it is right.
- **Note**: good to know.

Fix what you find in the spec and build again. Without a spec, [edit the file](file-format.md#editing-a-file).

- [Options](#options)
- [Fields and values](#fields-and-values)
- [Ifs, menus and loops](#ifs-menus-and-loops)
- [Variables and results](#variables-and-results)
- [Devices and versions](#devices-and-versions)
- [The whole shortcut](#the-whole-shortcut)
- [What it cannot see](#what-it-cannot-see)
- [What the repair script does](#what-the-repair-script-does)

## Options

- `--target ios` is the default and stands for iPhone and iPad. `--target macos` is for a shortcut that only runs on a
  Mac, `--target both` checks one after the other.
- `--min-os 18`: the shortcut also has to run on iOS 18. Without it, newer actions are only a warning.
- `--json`: `errors`, `warnings`, `info` and a `summary`. Each finding has `code`, `message`, `actionIndex` and
  `actionId`. With `--target both` there is one such report under `ios` and one under `macos`.
- `--fail-on-warning`: exit code 1 for warnings too.

**An error only with `ios`, not with `macos`**, is a Mac action in a shortcut for the iPhone. Everything else is wrong
on both.

## Fields and values

| Code | What is wrong | What to do |
|---|---|---|
| `E_UNKNOWN_ACTION` | Shortcuts has no action with this identifier | Look it up with `find_action.py` |
| `E_INPUT_KEY` | A field the action needs is missing, and another one is unknown: usually the wrong name | Take the name from `find_action.py` |
| `E_MISSING_FIELD` | A field the action needs is missing | Fill it |
| `W_MISSING_FIELD` | A field is missing that shortcuts made in the app nearly always fill, such as the picture to convert | Fill it, or tell the person what to choose in the action |
| `E_FIELD_SHAPE` | The value has a shape the app drops, so the field is empty on the device | The message says what the field takes |
| `E_EMPTY_LOCATION` | A place is blank | Give it a variable that holds a location |
| `E_MATH_OP` | `/` or `*` as a sign, which the app reads as `+` | Write `÷` or `×` |
| `E_TOKEN_RANGE` | The variables of a text are listed at the wrong places | Count the [offsets](file-format.md#variables) again, in UTF-16 |
| `E_TOKEN_NESTED` | A variable in a text is wrapped twice | List the bare `{"Type": …}` |
| `W_FIELD_SHAPE` | A shape that no shortcut from the app has in this field | Use the shape the message names |
| `W_UNKNOWN_FIELD` | The app ignores this field | Correct the name, or remove it |
| `W_UNKNOWN_CHOICE` | The app does not offer this choice | Use one of the words in the message |
| `W_EMPTY_FIELD` | A field the action needs holds an empty text | Fill it |
| `W_NO_INPUT` | Set Variable or Add to Variable without an input | Right only for emptying a variable |
| `W_LITERAL_PLACEHOLDER` | The text shows `{name}` itself, not a value | Name the result of an earlier action with `as`, or write `{{name}}` when the braces belong there |

## Ifs, menus and loops

| Code | What is wrong | What to do |
|---|---|---|
| `E_COND_NO_INPUT` | An If without anything to test | Give it an `input` |
| `E_COND_INPUT` | The input of an If lacks its wrapper, so the If has no input | Write it as in [Conditions](file-format.md#conditions) |
| `E_COND_CODE` | The condition is not a number | The message has the number |
| `E_COND_LITERAL` | The value to compare with is missing | Add it in the field the message names |
| `W_COND_NO_VALUE` | "is" or "is not" without a value | For "is empty", use "does not have any value" |
| `W_UNKNOWN_CONDITION` | A comparison this checker does not know | Test it on the device |
| `E_MODE_TYPE` | `WFControlFlowMode` is not the number 0, 1 or 2 | Correct it |
| `E_GROUPING_ID` | A part of a block without `GroupingIdentifier` | Give all parts of the block the same one |
| `E_ORPHAN_BRANCH`, `E_ORPHAN_END` | The middle or the end of a block that never opened | Add its start, or remove it |
| `E_UNCLOSED_GROUP` | A block without an end | Add its end |
| `E_GROUP_NESTING` | An outer block ends before the inner one | Close the inner one first |
| `E_GROUP_ID_MISMATCH` | Two different kinds of block share a `GroupingIdentifier` | Give each block its own |
| `E_MENU_ITEM_NO_CASE` | A menu item without a case of exactly that title | Make the titles equal |
| `W_MENU_CASE_UNUSED` | A case that the menu never shows | Add the item, or remove the case |
| `W_LOOP_VARIABLE` | `Repeat Item` or `Repeat Index` outside of a loop, or of the wrong depth | Use it inside; the second depth is `Repeat Item 2` |

## Variables and results

| Code | What is wrong | What to do |
|---|---|---|
| `E_DANGLING_REF` | An action uses a result that no action in the shortcut makes | Point it to the `UUID` of an action that is there |
| `E_BAD_UUID` | A `UUID` that is not one | Generate one |
| `W_DUPLICATE_UUID` | Two actions have the same `UUID` | Generate a new one for the second |
| `W_PLACEHOLDER_UUID` | A `UUID` that looks made up | Generate one |
| `W_FORWARD_REF` | A result is used before its action runs | Change the order |
| `W_OUTPUT_NAME` | A result is called by another name than its action gives it | Check that it is the result you mean |
| `W_UNSET_VARIABLE` | No action fills this variable | Correct the name, or add Set Variable |
| `I_UNUSED_OUTPUT` | Nobody uses a result that has a name | Fine, or a hint that you forgot it |

## Devices and versions

| Code | What it means | What to do |
|---|---|---|
| `E_MACOS_ONLY` | The action only exists on the Mac | Take another way, or check with `--target macos` when it is for a Mac |
| `W_MACOS_ONLY` | The same, but the shortcut looks at the device first | Make sure the iPhone never gets there |
| `E_NEWER_ACTION` | The action came with a newer version than `--min-os` | Take another way |
| `W_NEWER_ACTION` | The action needs version 27, the newest one | Tell the person, or give `--min-os` |
| `W_AI_DEVICE` | The action needs Apple Intelligence, which came with version 26 | Ask which device they have |
| `I_APP_ACTION` | The action belongs to an app or a part of the system | The app has to be installed. Its fields are not checked |

## The whole shortcut

| Code | What is wrong | What to do |
|---|---|---|
| `E_ROOT`, `E_NO_ACTIONS` | The file is not a shortcut | Get the right file |
| `E_BAD_ACTION`, `E_NO_IDENTIFIER`, `E_BAD_PARAMS` | An action is damaged | Write it again |
| `W_EMPTY` | No actions | Add some |
| `W_NO_VISIBLE_OUTPUT` | It ends without showing anything | End with `show`, `notification` or `speak`, unless another shortcut uses the result |
| `W_IMPORT_QUESTION` | A question at installation fills a field that its action does not have | Correct `ActionIndex`; it moves when you add an action above |
| `I_NOT_IN_SHARE_SHEET` | It uses the Shortcut Input, but is not in the Share Sheet | Add `"ActionExtension"` to `types`, unless something else gives it the input |
| `W_UNKNOWN_TYPE`, `W_ROOT_LIST` | `WFWorkflowTypes` or `WFWorkflowInputContentItemClasses` holds something the app does not know | Use the words from [Settings](file-format.md#settings) |
| `W_NO_CLIENT_VERSION` | The version of the app that wrote the file is missing | Build it with the script, or copy the value from another shortcut |
| `W_NO_ICON`, `W_ICON_GLYPH`, `W_ICON_COLOR`, `W_ICON_KEYS` | The icon is missing or incomplete | Set `icon` in the spec |

## What it cannot see

A shortcut without errors has the right form. Whether it does what the person wants shows only on the device:

- answers of websites and APIs, and whether a key is in them
- whether an app is installed, signed in and allowed to be used
- fields of other apps' actions
- fields of shortcuts from before iOS 13, which have older names

## What the repair script does

`fix_shortcut.py "Broken.shortcut" -o "Repaired.unsigned.shortcut"` makes the repairs that have only one answer: math
signs, a number written as text, a variable wrapped twice, the one variable of a text that sits in the wrong place, and
a missing icon colour. It writes the file only when no error is left. Otherwise it lists what needs a decision.
