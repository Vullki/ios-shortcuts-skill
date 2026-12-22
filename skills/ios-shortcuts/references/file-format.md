# The file format

A spec needs only two sections of this guide: [Find actions](#find-actions) and [Other apps' actions](#other-apps-actions).
The rest is for editing a file, because the builder writes all of these shapes by itself.

- [What a shortcut file is](#what-a-shortcut-file-is)
- [Editing a file](#editing-a-file)
- [Settings](#settings)
- [Values](#values)
- [Variables](#variables)
- [Details of a variable](#details-of-a-variable)
- [Blocks](#blocks)
- [Conditions](#conditions)
- [Find actions](#find-actions)
- [Other apps' actions](#other-apps-actions)
- [Easy to get wrong](#easy-to-get-wrong)
- [Sources](#sources)

## What a shortcut file is

An unsigned `.shortcut` file is a property list, binary or XML: a few settings and the list of actions.

A signed file starts with the letters `AEA1`. Inside is the same property list, compressed, behind a signature
and a certificate. It is signed, not encrypted: `inspect_shortcut.py` and `validate_shortcut.py` open it on any
computer. Any change breaks the signature, so work on an unsigned copy and sign that.

Shortcuts made before iOS 13 (`WFWorkflowClientVersion` below 1000) use older field names. The app and Apple's
signing tool update them by themselves.

## Editing a file

1. **Copy it as text**, in a new folder and under its own name, because the name of the file is the name of the
   shortcut: `python scripts/inspect_shortcut.py "Old/Water.shortcut" --extract "New/Water.unsigned.shortcut"`
2. **Find the action.** The numbers in the list of `inspect_shortcut.py` count from 0, in the order of
   `WFWorkflowActions`.
3. **Edit it**, and keep the parts together that belong together:
   - `UUID`: later actions find a result through it. Keep it when you change an action.
   - `attachmentsByRange`: when the text in front of a variable changes, correct the [offset](#variables).
   - `GroupingIdentifier`: the parts of a [block](#blocks) share it. Add or remove all of them.
   - `ActionIndex` in `WFWorkflowImportQuestions` is the number of the action that gets the answer. Correct it when
     you add or remove an action above.
4. **New actions**: write them as a small spec, build it with `--xml`, and copy their `<dict>` elements over. They
   arrive in the right shape with new UUIDs. Where they use a result of the old shortcut, copy the reference to it.
5. **Check**: `validate_shortcut.py` until it reports no errors, `inspect_shortcut.py` to read the result, then sign.

For more than a few edits, use Python. `load_shortcut` opens signed files, unsigned files and iCloud links:

```python
import plistlib, sys
sys.path.insert(0, "/path/to/ios-shortcuts/scripts")
from shortcut_lib import load_shortcut

shortcut = load_shortcut("Old/Water.shortcut")
for action in shortcut["WFWorkflowActions"]:
    if action["WFWorkflowActionIdentifier"] == "is.workflow.actions.delay":
        action["WFWorkflowActionParameters"]["WFDelayTime"] = 5
with open("New/Water.unsigned.shortcut", "wb") as file:
    plistlib.dump(shortcut, file)
```

## Settings

| Key | What it holds |
|---|---|
| `WFWorkflowActions` | The actions, in order. Each has `WFWorkflowActionIdentifier` and `WFWorkflowActionParameters` |
| `WFWorkflowIcon` | `WFWorkflowIconGlyphNumber` and `WFWorkflowIconStartColor`. `assets/icons.json` has the numbers |
| `WFWorkflowTypes` | Where it appears: `ActionExtension` (Share Sheet), `NCWidget`, `Watch`, `MenuBar`, `QuickActions`, `Sleep`, `WFWorkflowTypeShowInSearch` |
| `WFWorkflowInputContentItemClasses` | What the Share Sheet may hand over, such as `WFURLContentItem` |
| `WFWorkflowNoInputBehavior` | What happens without input, such as `{"Name": "WFWorkflowNoInputBehaviorGetClipboard", "Parameters": {}}` |
| `WFWorkflowImportQuestions` | What the iPhone asks while installing: `ActionIndex`, `ParameterKey`, `Text` (the question), `DefaultValue`, and `Category`, which is always `Parameter` |
| `WFWorkflowHasShortcutInputVariables` | `true` when an action uses the Shortcut Input |
| `WFWorkflowClientVersion` | The version of the app that wrote the file |
| `WFWorkflowMinimumClientVersion` | The oldest version of the app that can run it |

A `WFWorkflowName` may be there, but signing removes it: the file name counts.

## Values

What a field takes is part of the action; `find_action.py` prints it. A field that gets the wrong shape stays empty
on the iPhone, without any message.

| Kind | In the file |
|---|---|
| Text | `"Hello"`, or a [text with variables](#variables) |
| Variable | One [reference](#variables), nothing around it |
| Number | `5` or `"5"`. `WFDelayTime` and `WFRepeatCount` only take the number `5`. A variable also fits |
| Switch | `true` or `false`, never a text |
| Choice | The English word from the app, such as `"Latest First"` |
| Amount | `{"Value": {"Magnitude": "5", "Unit": "min"}, "WFSerializationType": "WFQuantityFieldValue"}` |
| Contact | `{"Value": {"WFContactFieldValues": [...]}, "WFSerializationType": "WFContactFieldValue"}`. An entry is `{"EntryType": 1, "SerializedEntry": {"link.contentkit.phonenumber": "+15555550100"}}`, or `2` with `link.contentkit.emailaddress` |
| List | `["one", "two"]`. An item with a variable is `{"WFItemType": 0, "WFValue": <text>}` |
| Dictionary | See below |

```json
{
  "Value": {
    "WFDictionaryFieldValueItems": [
      {
        "WFItemType": 0,
        "WFKey": { "Value": { "string": "city" }, "WFSerializationType": "WFTextTokenString" },
        "WFValue": { "Value": { "string": "Rome" }, "WFSerializationType": "WFTextTokenString" }
      }
    ]
  },
  "WFSerializationType": "WFDictionaryFieldValue"
}
```

`WFItemType` is 0 for a text, 1 dictionary, 2 list, 3 number (written as a text), 4 true or false, 5 file.

## Variables

A field that takes a variable holds one reference:

```json
{
  "Value": { "Type": "ActionOutput", "OutputUUID": "7F3A4E91-C2D8-4B56-BE5A-0242AC120002", "OutputName": "Clipboard" },
  "WFSerializationType": "WFTextTokenAttachment"
}
```

A text marks the place of each variable with the character U+FFFC, and says which variable belongs there:

```json
{
  "Value": {
    "string": "Clipboard: \ufffc",
    "attachmentsByRange": {
      "{11, 1}": { "Type": "ActionOutput", "OutputUUID": "7F3A4E91-C2D8-4B56-BE5A-0242AC120002", "OutputName": "Clipboard" }
    }
  },
  "WFSerializationType": "WFTextTokenString"
}
```

In `{11, 1}`, 11 is the place of the character, counted from 0 in UTF-16: an emoji counts as 2. The reference stands
there directly, without the `Value` and `WFSerializationType` around it.

| `Type` | What it is | Also needs |
|---|---|---|
| `ActionOutput` | The result of an earlier action | `OutputUUID`, the `UUID` of that action, and `OutputName` |
| `Variable` | A variable from Set Variable or Add to Variable, or `Repeat Item`, `Repeat Index` | `VariableName` |
| `ExtensionInput` | The Shortcut Input | |
| `CurrentDate` | The current date and time | |
| `Clipboard` | The clipboard | |
| `Ask` | Asks each time | `Prompt`, if you want |
| `DeviceDetails` | The device, always with a detail | |

## Details of a variable

`Aggrandizements` in a reference take something out of the variable, one after the other:

```json
{
  "Type": "Variable",
  "VariableName": "Place",
  "Aggrandizements": [{ "Type": "WFPropertyVariableAggrandizement", "PropertyName": "City" }]
}
```

| What it does | Entry |
|---|---|
| Takes a detail | `{"Type": "WFPropertyVariableAggrandizement", "PropertyName": "City"}` |
| Treats it as another kind | `{"Type": "WFCoercionVariableAggrandizement", "CoercionItemClass": "WFNumberContentItem"}` |
| Takes the value of a key | `{"Type": "WFDictionaryValueVariableAggrandizement", "DictionaryKey": "user.name"}`, after treating it as a `WFDictionaryContentItem` |
| Formats a date | `{"Type": "WFDateFormatVariableAggrandizement", "WFDateFormatStyle": "Custom", "WFDateFormat": "yyyy-MM-dd", "WFISO8601IncludeTime": false}` |

In a spec, an action does the same and is easier to read. The phone number of a contact:

```json
{ "do": "raw", "identifier": "is.workflow.actions.properties.contacts", "as": "phone",
  "parameters": { "WFInput": "{person}", "WFContentItemPropertyName": "Phone Numbers" } }
```

The others are "Get Details of …" for each kind of thing, Get Numbers from Input, `getdict`, and Format Date.

## Blocks

If, Choose from Menu and both Repeats are several actions with the same identifier and the same
`GroupingIdentifier`. `WFControlFlowMode` says which part it is:

| Block | 0 opens | 1 in the middle | 2 closes |
|---|---|---|---|
| `is.workflow.actions.conditional` | If, with `WFInput` and `WFCondition` | Otherwise | End If |
| `is.workflow.actions.choosefrommenu` | `WFMenuPrompt`, `WFMenuItems` | One for each item, with its `WFMenuItemTitle` | End Menu |
| `is.workflow.actions.repeat.count` | `WFRepeatCount` | | End Repeat |
| `is.workflow.actions.repeat.each` | `WFInput`, the list | | End Repeat |

- The result of a block belongs to its closing action: `If Result`, `Menu Result`, `Repeat Results`.
- In a loop, `Repeat Item` and `Repeat Index` are variables. In a loop inside a loop they are `Repeat Item 2` and
  `Repeat Index 2`.
- A menu title with a variable is written twice: `WFMenuItemAttributedTitle` has the variable,
  `WFMenuItemTitle` the plain words. The entry in `WFMenuItems` is `{"WFItemType": 0, "WFValue": <text>}`.
- "Both have to be true": put one If inside the other. "One is enough": two Ifs that set the same variable. The app
  can also hold several conditions in one If (`WFConditions`), which the scripts read and keep.

## Conditions

`WFInput` of an If has one more wrapper than other fields: `{"Type": "Variable", "Variable": <reference>}`.

| `WFCondition` | Meaning | Compares with |
|---|---|---|
| 4, 5 | is, is not | `WFConditionalActionString`; for numbers `WFNumberValue` |
| 99, 999 | contains, does not contain | `WFConditionalActionString` |
| 8, 9 | begins with, ends with | `WFConditionalActionString` |
| 100, 101 | has any value, does not have any value | |
| 0, 1, 2, 3 | less than, less than or equal, greater than, greater than or equal | `WFNumberValue`; for dates `WFDate` |
| 1003 | is between | `WFNumberValue` and `WFAnotherNumber`; for dates `WFDate` and `WFAnotherDate` |
| 1002 | is today | Only in Find actions. In an If it can stop the shortcut on iOS 18 and later, so compare two dates written as text |
| 1000, 1001 | is in the next, is in the last | `WFDuration`, an amount |

## Find actions

Find Reminders, Find Photos and the others take a list of conditions. All of them have to be true, or with
`{"any": [...]}` around the list, one is enough:

```json
{ "do": "raw", "identifier": "is.workflow.actions.filter.reminders", "as": "todo",
  "parameters": {
    "WFContentItemFilter": [["Is Completed", "is", false], ["List", "is", "Groceries"], ["Due Date", "is today"]],
    "WFContentItemSortProperty": "Due Date", "WFContentItemSortOrder": "Oldest First",
    "WFContentItemLimitEnabled": true, "WFContentItemLimitNumber": 5
  } }
```

A condition is a property, one of the comparisons of an If, and a value:

- a text, a number, `true` or `false`, or a variable;
- a period: `["Creation Date", "is in the last", [2, "weeks"]]`, with seconds, minutes, hours, days, weeks, months or years;
- a date, always as a variable: `["Due Date", "is before", "{now}"]`, `["Due Date", "is between", ["{start}", "{end}"]]`.

| Find | Properties, in English as the app shows them |
|---|---|
| `filter.reminders` | Title, Notes, List, Priority, Due Date, Creation Date, Completion Date, Is Completed, Is Flagged |
| `filter.calendarevents` | Start Date first, with a period or `is today`. Then Title, Notes, Calendar, End Date |
| `filter.photos` | Media Type (`Image`, `Video`, `Live Photo`), Is a Screenshot, Is a Screen Recording, Is Favorite, Creation Date, Date Taken, Width, Height |
| `filter.files` | Name, File Extension, Creation Date, Last Modified Date |
| `filter.notes` | Name and Body, both with `contains`, Creation Date, Last Modified Date |
| `filter.contacts` | First Name, Last Name, Name, Company |
| `filter.music` | Title, Artist, Album, Genre, Media Kind (`Music`), Play Count, Skip Count, Date Added, Last Played Date |
| `filter.health.quantity` | Type first (`Steps`, `Heart Rate`, …), then Start Date with a period or `is today`. Then Source |

`WFContentItemInputParameter` with a variable searches only that list, instead of everything.

For a property that is not in this table, let the person build the search once in the app and send its iCloud link.
`inspect_shortcut.py <link> --json` prints it, and the whole value fits into the spec.

## Other apps' actions

**A link is the easy way.** Many apps open the right screen from a web address, which works with `openurl`:

- WhatsApp: `https://wa.me/<number>?text=<message>`, the number with country code and only digits
- Maps: `https://maps.apple.com/directions?destination=<address>&mode=driving`, from iOS 18.4
- Phone, mail: `tel:<number>`, `mailto:<address>?subject=<subject>`

Put texts through URL Encode first, as `examples/whatsapp-message.json` does.

**WhatsApp without opening it**: `sendmessage` with `"app": "WhatsApp"` sends to fixed numbers by itself.

**Everything else** has its own identifier, such as `com.openai.chat.AskIntent`, and fields that only the app knows.
Let the person add the action to a new shortcut and send its iCloud link. Then `inspect_shortcut.py <link> --json`
shows it: copy the identifier and all of its parameters, `AppIntentDescriptor` or `IntentAppDefinition` included,
into a `raw` action.

## Easy to get wrong

- **Math**: the signs are `+`, `-`, `×` and `÷`. With `/` or `*` the app adds instead.
- **Get Dictionary Value**: lists count from 1 (`items.1.title`). An answer from an API may lack a key, so check the
  value with an If before you use it.
- **JSON for an API**: use the `json` of `download`. In JSON written as a text, a variable with a quote or a line
  break in it breaks the request.
- **Inside a text**, a dictionary turns into JSON and a list into one line for each item.
- **Field names differ between similar actions**: Replace Text takes `WFInput`, but Change Case, Split Text and Combine
  Text take `text`. Look each one up.
- **Names change, identifiers stay**: Show Result is called Show Content since iOS 26, and is still
  `is.workflow.actions.showresult`.
- **Not everywhere**: shell scripts, AppleScript, windows and the Finder are only on the Mac. Use Model, the writing
  tools and Create Image need a [device with Apple Intelligence](https://support.apple.com/en-us/121115).
  `find_action.py` and the checker name such limits.

## Sources

- Measured on 861 shortcuts that people exported or shared, and on files signed by Apple's tool and by Shortcuty,
  December 2026.
- The actions and their fields: Apple's Shortcuts databases of iOS 27 and macOS 27, published by Federico Viticci
  (MacStories) and by shortcutkit; see [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).
- [WhatsApp's links](https://faq.whatsapp.com/5913398998672934) and
  [Apple's map links](https://developer.apple.com/documentation/mapkit/unified-map-urls).
