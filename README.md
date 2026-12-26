# P-Dive

**Say or type what you want, and P-Dive does it on your Windows PC.** It looks at the screen, moves its own cursor, clicks, types and checks the result. It listens, works and writes. It does not talk back.

You bring your own API key. There is no P-Dive account and no P-Dive server.

> Early version. It can make mistakes. Watch it while it works, and keep private things closed.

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

1. Download `P-Dive-Setup.exe` from **Releases** and open it. Windows 10 or 11, 64-bit, 300 MB, no administrator rights.
2. The file is not signed, so Windows SmartScreen warns about an unknown publisher. Compare the file with the published `.sha256` before you continue:
   ```powershell
   Get-FileHash .\P-Dive-Setup.exe -Algorithm SHA256
   ```
3. Open P-Dive and paste your API key.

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

P-Dive asks before risky steps such as sending, deleting, paying, installing and signing in. Say "yes" or press the button. It does not type into password fields or terminals.

## Limits

- Windows only. Programs that run as administrator cannot be controlled.
- Banking, password and private windows are recognized by their title only, so one can be missed.
- Not measured against other agents.

[How it works, and what was tested](docs/assistant.md)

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

The second command writes `dist\P-Dive-Setup.exe` and its checksum. On GitHub, pushing a tag such as `v1.0.0` builds both and puts them into a draft release, which you check and publish.

## Licence

[MIT](LICENSE). The setup file also contains Python and open-source libraries under their own licences, which are included in it. P-Dive is an independent project and is not connected to OpenAI, Google, Anthropic or any other company named here.
