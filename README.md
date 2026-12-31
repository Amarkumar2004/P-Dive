![P-Dive](docs/images/cover.png)

# P-Dive

**Say or type what you want, and P-Dive does it on your Windows PC.** It looks at the screen, moves its own cursor, clicks, types and checks the result. It listens, works and writes. It does not talk back.

### [Download P-Dive-Setup.exe](https://github.com/Amarkumar2004/P-Dive/raw/download/P-Dive-Setup.exe)

Windows 10 or 11, 64-bit. Install it, paste your own API key, and start.

You bring your own API key. There is no P-Dive account and no P-Dive server.

[![60 second film: choose a pet, teach it its name, and it does what you say](docs/images/demo.gif)](docs/images/demo.mp4)

This 60 second film is an animation, without sound. The real speed depends on your AI service. [Sharper version (MP4)](docs/images/demo.mp4)

> Early version. It can make mistakes. Watch it while it works, and keep private things closed.

![P-Dive: start page, a question before a risky step, and the settings](docs/images/p-dive.png)

## Contents

- [What you can say](#what-you-can-say)
- [Install](#install)
- [API keys](#api-keys)
- [Use](#use)
- [How it works](#how-it-works)
- [What is in this repository](#what-is-in-this-repository)
- [Build it yourself](#build-it-yourself)
- [Limits](#limits)
- [Privacy and security](#privacy-and-security)
- [Licence](#licence)

## What you can say

| | |
| --- | --- |
| Web | "Play a song on YouTube", "open a new tab and search for train times" |
| Apps | "Open Notepad and write a shopping list", "turn the volume down to 20" |
| Screen | "What is on my screen?", "Where is the export button?" |
| Files | "Move all photos from Downloads to Pictures", "undo that" |
| Later | "Remind me at 9 every day to ...", "remember as study mode: ..." |

Any language works: "YouTube par gaana chalao", "Abre el Bloc de notas". Hindi, Hinglish and English were tried most. One spoken order each in German, Spanish, French, Japanese, Tamil, Bengali and Arabic was understood with a Gemini key and a computer-made voice, not with people.

## Install

1. Download [P-Dive-Setup.exe](https://github.com/Amarkumar2004/P-Dive/raw/download/P-Dive-Setup.exe) (97 MB) and open it. Windows 10 or 11, 64-bit, 300 MB, no administrator rights.
2. The file is not signed, so Windows SmartScreen warns about an unknown publisher. Compare the file with the published [.sha256](https://github.com/Amarkumar2004/P-Dive/blob/download/P-Dive-Setup.exe.sha256) before you continue:
   ```powershell
   Get-FileHash .\P-Dive-Setup.exe -Algorithm SHA256
   ```
3. Open P-Dive, choose a [pet](#your-pet) or press **Not now**, then press **Paste API key**, paste your key and press **Save**. It is kept encrypted on your PC only.
4. Speak or type what you want done.

## API keys

Paste a key and press **Save**. P-Dive recognizes most keys by their form, asks that service whether the key works, and picks a fitting model. If it cannot tell whose key it is, choose the service in the list. It never tries a key at several companies.

| Key | Works on the PC | Voice | Watches the screen all the time |
| --- | --- | --- | --- |
| Google Gemini | yes | yes | yes |
| OpenAI, Groq, Mistral | yes | yes, sentence by sentence | no, one picture per step |
| Anthropic Claude, OpenRouter, xAI, DeepSeek, NVIDIA, Cerebras, Together AI, Fireworks AI | yes | no, type instead | no, one picture per step |
| Other: any OpenAI-compatible address, also a program on your own PC | yes | no, type instead | no, one picture per step |

**Only Gemini was tried with a real key so far.** The others were tested against simulated replies. Please open an issue if one does not work. A model that cannot see pictures works from the names of buttons and fields only. Your provider may charge you, so watch your usage there. Gemini has a [free tier](https://aistudio.google.com/apikey).

**Where the key is kept:** encrypted by Windows on your PC, for your Windows account. It is not in this repository, not in the setup file and not in the logs, and it is sent only to the service it belongs to. **Paste API key > Remove key** deletes it. See [PRIVACY.md](PRIVACY.md).

## Use

| | |
| --- | --- |
| Ctrl+Shift+Space | Open the bar and talk, or close it |
| Esc twice | Stop the task |
| Ctrl+Alt+X | Stop everything, also listening |
| Your mouse or keyboard | P-Dive pauses until your hands rest |
| Another order while it works | It is done right after the running task. "No, write Ravi" corrects the running one |

### Your pet

A puppy, kitten, bunny, fox, panda or penguin sits above the taskbar. Each comes in five colours and can wear glasses, a cap, headphones, a bow, a crown or a flower. Give it a name and say "Hey Cherry", or whatever it is called, five times. From then on it wakes up when you call it.

![The six pets in their five colours](docs/images/pets.png)

| The pet | Means |
| --- | --- |
| sleeps | The microphone is off. Click it to wake it |
| sits and looks around | It listens for its name only, on this PC |
| pricks up its ears, blue waves | LIVE is on: it hears your order |
| types on a laptop | It works. Clicks go through it |
| shows a question mark | It needs a yes or no |

Click it for the bar, double-click for the window, right-click for more, or drag it along the taskbar. A minute without a word ends LIVE again if its name started it. Names that rhyme with its own, such as "Hey Jerry", can wake it too. The recognition was tried with two computer-made voices, not yet with people.

P-Dive asks before risky steps such as sending, deleting, paying, installing and signing in. Say "yes" or press the button. It does not type into password fields or terminals.

## How it works

### From your words to a finished task

```mermaid
flowchart TD
    A([You speak or type]) --> B{Can this PC do it<br/>without the AI?}
    B -- "yes: open an app, new tab, scroll" --> F
    B -- no --> C[Look at the window:<br/>buttons, fields, picture]
    C --> D[The AI service of your key<br/>proposes the next steps]
    D --> E{Valid reply?}
    E -- no --> D
    E -- yes --> F{Risky step?<br/>send, delete, pay, sign in}
    F -- no --> G[Check the window again,<br/>then click or type]
    F -- yes --> H{You say yes?}
    H -- no --> Z([Not done])
    H -- yes --> G
    G --> I{Finished?}
    I -- no --> C
    I -- yes --> J([Shows the result])
    J -. you asked for something else meanwhile .-> B
    X([Esc twice or Ctrl+Alt+X]) -. stops at any point .-> Z
```

What counts as risky is decided by code on your PC, not by the AI.

### Where your key goes

```mermaid
flowchart LR
    A[You paste a key] --> B{Whose key is it?<br/>checked by its form, on this PC}
    B -- known --> D[Ask only that service<br/>whether it works]
    B -- not clear --> C[You choose the service] --> D
    D -- works --> E[(Encrypted by Windows<br/>storage/key.dpapi)]
    D -- refused --> A
    E --> F[Used only for requests<br/>to that service]
```

### Talking to it

```mermaid
flowchart LR
    M[Microphone] --> K{Which key?}
    K -- Gemini --> L[One open session:<br/>hears you and sees the screen]
    K -- "OpenAI, Groq, Mistral" --> S[Sentences are cut out on this PC,<br/>then turned into text]
    K -- others --> T[No voice: type instead]
    L --> O{Meant for P-Dive?}
    S --> O
    O -- yes --> P([Task starts])
    O -- no --> Q([Ignored])
```

More detail, and what was tested: [docs/assistant.md](docs/assistant.md)

## What is in this repository

```text
P-Dive/
|- core/        settings, messages, the key store, the list of AI services
|- desktop/     the window, the small bar, and what connects them to the work
|- engines/     everything that sees, hears, plans, checks and acts
|- providers/   the connections to the AI services
|- config/      model names and time limits
|- tools/       the installer, the launcher and small checks
|- tests/       automatic tests. They contact no service
|- docs/        how it works in detail
|- storage/     empty here. On your PC: your encrypted key, saved tasks, logs
`- .github/     runs the tests and builds the setup file on GitHub
```

| To change ... | Look at |
| --- | --- |
| The pets and their first page | `desktop/pets.py`, `desktop/adopt.py` |
| How a pet knows its name | `engines/voice/wake.py` |
| The windows and buttons | `desktop/app.py`, `desktop/pill.py`, `desktop/ui.py` |
| How a task runs from start to end | `desktop/controller.py`, `engines/orchestrator/pilot.py` |
| What the AI is told and what it may answer | `engines/planner/brain.py` |
| Orders that need no AI | `engines/planner/direct.py` |
| Yes, no and stop words of a language | `engines/planner/language.py` |
| Which steps must ask first | `engines/security/risk.py` |
| Mouse, keyboard and reading windows | `engines/input/Control.cs` |
| Listening all the time | `engines/voice/live.py` (Gemini), `engines/voice/turns.py` (others) |
| Copying, moving, zipping and undo | `engines/files/user.py` |
| Saved tasks and reminders | `engines/memory/__init__.py` |
| Supported AI services | `core/services.py`, `providers/cloud.py`, `providers/gemini/` |
| How the key is stored | `core/keystore.py` |
| The setup file | `tools/build_setup.py`, `tools/Setup.cs` |
| The icon and the cover picture | `tools/make_icon.py` |
| The film and the animation | `tools/make_demo.py` |

Written in Python 3.11, with small Windows helpers in C#.

## Build it yourself

Needs Windows and Python 3.11 (64-bit) from python.org.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m core app
```

Tests and the setup file:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe tools\build_setup.py
```

The second command writes `dist\P-Dive-Setup.exe` and its checksum. On GitHub, pushing a tag such as `v1.0.0` builds both, checks that the setup installs and starts, and publishes them as a release.

## Limits

- Windows only. Programs that run as administrator cannot be controlled.
- Banking, password and private windows are recognized by their title only, so one can be missed.
- Not measured against other agents.

## Privacy and security

- [PRIVACY.md](PRIVACY.md): what is sent, to whom, and what stays on your PC
- [SECURITY.md](SECURITY.md): how to report a weakness
- [CONTRIBUTING.md](CONTRIBUTING.md): how to help. **Never commit a key**

## Licence

[MIT](LICENSE). The setup file also contains Python and open-source libraries under their own licences, which are included in it. P-Dive is an independent project and is not connected to OpenAI, Google, Anthropic or any other company named here.
