# Signing, installing and debugging

- [What signing does](#what-signing-does)
- [Agents without internet access](#agents-without-internet-access)
- [Getting it onto the iPhone](#getting-it-onto-the-iphone)
- [Ways to start it](#ways-to-start-it)
- [Automations](#automations)
- [Permissions](#permissions)
- [Finding out what is wrong](#finding-out-what-is-wrong)
- [On a Mac](#on-a-mac)
- [Sources](#sources)

## What signing does

iPhone, iPad and Mac only open shortcut files that carry a signature from Apple. Signing wraps the file and
adds a certificate. The actions stay the same. When a service signs, `sign_shortcut.py` opens the signed file,
compares its actions, questions and input settings with the original, and throws it away if they differ. What
Apple's own tool signs on a Mac is not compared.

| Who signs | Where | Good to know |
|---|---|---|
| Shortcuty's service (`--backend hosted`) | Any computer with internet access to `sign.shortcuty.app` | Free, no account, up to 25 MB. Needs the person's yes to the upload |
| The same service, by hand | https://sign.shortcuty.app in any browser, or the free Shortcuty app on the iPhone | For agents without internet access |
| Apple's own tool (`--backend native`) | A Mac that is signed in to iCloud | The shortcut goes to Apple only. Needs the person's yes too |
| Another service (`--server URL`) | Any computer | It has to answer like [Shortcuty's API](https://github.com/Shortcuty/Signing-Server-API-Documentation) |

**A signed shortcut is public.** Whoever signs it, Apple keeps a readable copy on iCloud, and the link to it
is what `sign_shortcut.py` prints. Anyone with the file or the link can read every text in the shortcut, so
phone numbers, addresses, passwords and API keys belong in an `importQuestion` with an empty `text`. When a shortcut is already
signed with a key in it, tell the person to replace that key.

**The name.** The iPhone takes the name from the file: `Say Hello.shortcut` becomes "Say Hello". Keep the file
name when you move, upload or send it.

**The certificate** lasts about 13 months. Sign a file again before sharing one that is older than a year.

**Only for people I know.** `--mode people-who-know-me` needs a Mac. The file opens only for people who have
the signer in their contacts, it holds the signer's contact details, and the receiver has to turn on
**Private Sharing** in the settings of the Shortcuts app.

**When it fails**, the message of the script names the reason and the next step. It repeats a failed request by
itself. On a Mac, Apple's tool also fails inside a sandbox and on build servers, because they have no iCloud.

## Agents without internet access

Some agents work in a closed environment. The script then reports that it cannot reach the service, or gets
"403" back. Where the person can allow `sign.shortcuty.app`:

| Agent | Where |
|---|---|
| Claude Code, Codex, Cursor, Copilot, Gemini CLI, Antigravity and others on the person's computer | Approve the command when the agent asks |
| Codex with the network turned off | `~/.codex/config.toml`: `network_access = true` under `[sandbox_workspace_write]` |
| Cursor with a network policy | `networkPolicy.allow` in `~/.cursor/sandbox.json` |
| Claude Code on the web | Environment > Network access > Limited > Allowed domains |
| Claude apps and claude.ai | Settings > Capabilities > Allowed websites (paid plans; for teams, an owner does it) |
| ChatGPT with work tools | Settings > Data controls > Work network access |
| Copilot cloud agent | Repository Settings > Copilot > Internet access > Custom allowlist |
| Claude API code execution, ChatGPT data analysis, claude.ai Free | Not possible, so the person signs by hand |

**Signing by hand** takes a minute and works on the iPhone alone:

1. Give the person the unsigned file and let them save it. On an iPhone it lands in the Files app.
2. They open https://sign.shortcuty.app, choose that file, sign it, and download the result.
3. They check the name: `Say Hello.shortcut`, without ".unsigned". Then they open it.

Or, when they have a computer with Python and this skill, give them one command:
`python scripts/sign_shortcut.py "Say Hello.unsigned.shortcut"`.

## Getting it onto the iPhone

From the easiest to the last resort:

1. **The link or its QR code.** Signing prints an iCloud link and draws it as `Say Hello.qr.png`. On the iPhone,
   tap the link, or point the camera at the QR code and tap what appears. Then tap **Get Shortcut**. If the
   shortcut is called "input" there, tap **⋯** on it, tap the arrow next to the name, then **Rename**.
2. **iCloud Drive.** On the computer, open https://www.icloud.com/iclouddrive, sign in, and upload the file. On
   the iPhone, open **Files > Browse > iCloud Drive** and tap it. The iCloud app for Windows does the same from
   File Explorer.
3. **Email.** The person sends the file to themselves and taps the attachment in the Mail app. In another mail
   app: touch and hold it, **Save to Files**, then tap it in Files.
4. **A download link.** Put the file on any https address and open that in Safari: **Download**, then tap the
   file in the downloads. GitHub releases replace the spaces in a file name with dots, which changes the name of
   the shortcut; a file inside a repository keeps its name.
5. **AirDrop**, from a Mac, iPhone or iPad.
6. **A chat with themselves**, such as WhatsApp or Telegram: touch and hold the file, **Share > Shortcuts**.

Every file ends in the same place: Shortcuts opens, describes what it does, and offers **Add Shortcut**. With
import questions it is **Set Up Shortcut**, and the iPhone asks them one by one. When a preview opens instead,
tap **Share > Shortcuts**.

Send the file as it is: not zipped, with its name and its ending. After installing a new version, delete the
old one if it is still there, and connect its automation and Home Screen icon to the new one.

## Ways to start it

| Start | How the person sets it up |
|---|---|
| Siri | Nothing to set up: say the name of the shortcut |
| Home Screen | **⋯** on the shortcut, **ⓘ**, **Add to Home Screen** |
| Share Sheet | Works when the spec has `"types": ["ActionExtension"]`. By hand: **⋯**, **ⓘ**, **Show in Share Sheet** |
| Widget, Control Center | Add the control or widget of the Shortcuts app and choose the shortcut |
| Action button | Settings > Action Button > Shortcut |
| Tap on the back of the iPhone | Settings > Accessibility > Touch > Back Tap |
| By itself | [Automations](#automations) |
| A web link or another app | `shortcuts://run-shortcut?name=Say%20Hello&input=text&text=Hi` |

Inside a shortcut, start another one with the **Run Shortcut** action. `shortcuts://import-shortcut` links only
accept iCloud addresses on recent versions, so share the iCloud link itself.

## Automations

"Every morning", "when I arrive", "when I connect to the car": the person adds that trigger on their iPhone,
after the shortcut is installed and has run once by hand. An automation belongs to one device; on other devices
it arrives turned off.

**iOS 27 and later**: open the shortcut, **Edit**, **Automation**, and choose the trigger. To let it run by
itself, turn off **Confirm Before Run**, and under **ⓘ > Privacy** turn on **Allow Running When Locked**.

**iOS 17 to 26**: open the **Automation** tab, tap **+**, choose the trigger, choose **Run Immediately**, tap
**Next**, and pick the shortcut. In older versions, turn off **Ask Before Running** instead.

These can run without asking: time of day, alarm, sleep, arrive, leave, CarPlay, email, message, transaction,
Wi-Fi, Bluetooth, Apple Watch workout, NFC, app, airplane mode, Do Not Disturb, Low Power Mode, battery level,
charger, sound recognition.

Build it for a locked iPhone with nobody looking: no questions, menus or alerts, no opening of apps, and a
notification at the end. Make a second run harmless, because the same trigger can come again.

## Permissions

- **The first run asks** for each thing the shortcut touches: contacts, location, photos, a website, another
  app. Let the person run it once by hand and choose **Always Allow** before an automation relies on it.
- **Refused by mistake**: **⋯** on the shortcut, **ⓘ**, **Privacy**.
- **Scripts**: Run JavaScript on Web Page and Run Script over SSH need **Allow Running Scripts** under
  Settings > Apps > Shortcuts > Advanced. Before iOS 18 it is Settings > Shortcuts > Advanced, on a Mac it is
  Shortcuts > Settings > Advanced.
- **Many files or photos at once** need **Allow Sharing Large Amounts of Data** in the same place.

## Finding out what is wrong

1. **Ask** for the exact message or a screenshot, the iOS version, how it was started, and with what.
2. **Look at the installed shortcut**, since the person may have changed it: ask for its link (**Share**, then
   **Copy iCloud Link**) and run `python scripts/inspect_shortcut.py <link>`. The link is public, so first let them
   take out anything secret.
3. **Check it**: `python scripts/validate_shortcut.py <file or link>`. [lint-rules.md](lint-rules.md) explains the
   codes. For "it works on my Mac but not on my iPhone", run it with `--target macos` and with `--target ios`:
   what appears only for `ios` is the reason. `--min-os 18` does the same for an older iOS.
4. **Probe it**: put a `show` after the action you suspect, such as `"Step 3: [{result}]"`. The brackets make an
   empty value visible. The first wrong value names the broken action.
5. **Fix the spec**, build, sign and install again.

| What the person sees | What it usually is |
|---|---|
| "Importing unsigned shortcut files is not supported" or "Shortcut Cannot Be Opened" | The file is not signed |
| A preview or text instead of the Shortcuts app | **Share > Shortcuts** opens it |
| A field is empty in the editor | Wrong field name or shape: `E_INPUT_KEY`, `E_FIELD_SHAPE`, `E_MISSING_FIELD` |
| The text shows `{name}` | The variable was never inserted: `W_LITERAL_PLACEHOLDER` |
| A value is missing in the result | It comes from an action that has not run, or from the other side of an If: `E_DANGLING_REF`, `W_FORWARD_REF`, `W_UNSET_VARIABLE` |
| "Please choose a value for each parameter in this action" | An If without a value, or one that checks "is today". For dates, compare the texts of two Format Date actions |
| An If always goes the same way | No input, or a comparison of the wrong kind: `E_COND_INPUT`, `E_COND_CODE`, `E_COND_LITERAL`. Show both values with a probe |
| It adds instead of dividing | The sign has to be `÷`: `E_MATH_OP` |
| Nothing happens at the end | It ends on an action that shows nothing: `W_NO_VISIBLE_OUTPUT`. For a notification: notifications of the Shortcuts app are off, or a Focus hides them |
| It stops at one action | A permission was refused, or the action needs a Mac, a newer iOS or Apple Intelligence |
| An API returns nothing useful | Show the whole answer of `download` first, then take values out of it with `getdict` |
| It is missing from the Share Sheet | `ActionExtension` is missing, or its `inputClasses` do not fit what is shared |
| An automation does not run | It is turned off, waits for confirmation, or asks something on a locked iPhone |
| An old version keeps running | Two shortcuts have the same name. Delete the old one |

## On a Mac

Only macOS has a command line for Shortcuts; an iPhone has none.

```bash
shortcuts list                                  # names of all shortcuts
shortcuts run "Say Hello" -i in.txt -o out.txt  # run one with an input file
shortcuts view "Say Hello"                      # open it in the editor
open "Say Hello.shortcut"                       # install a signed file
```

A shortcut with the same name can make the Mac skip the installation without a word, so remove the old one
first.

## Sources

- Apple's Shortcuts User Guide: [sharing](https://support.apple.com/guide/shortcuts/share-shortcuts-apdf01f8c054/ios),
  [automations](https://support.apple.com/guide/shortcuts/create-a-new-personal-automation-apdfbdbd7123/ios),
  [privacy](https://support.apple.com/guide/shortcuts/adjust-privacy-settings-apd961a4fc65/ios),
  [scripts](https://support.apple.com/guide/shortcuts/advanced-shortcuts-settings-apdfeb05586f/ios),
  [running from another app](https://support.apple.com/guide/shortcuts/run-a-shortcut-from-another-app-apd163eb9f95/ios),
  [links](https://support.apple.com/guide/shortcuts/run-a-shortcut-from-a-url-apd624386f42/ios),
  [command line](https://support.apple.com/guide/shortcuts-mac/run-shortcuts-from-the-command-line-apd455c82f02/mac).
- The iCloud copy, the certificate and the comparison of signed files: checked on files signed by Apple's tool
  and by Shortcuty in December 2026.
