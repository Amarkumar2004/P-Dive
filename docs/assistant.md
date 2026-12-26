# How P-Dive works

P-Dive reads one window you choose, proposes one small task, asks, does it once and checks the result. By default everything runs on this PC and no key or network client is loaded.

## With an AI key

The **AI** switch (gear button) lets a model work through a goal: look at one window, plan up to 12 steps, do them, look again. A goal ends after 40 calls or 15 minutes at the latest. The first press of the round microphone button, or the first typed task, asks for consent once and turns this on. The yes is kept in `storage/agreed.txt` as a hash of that text: a changed text or another service asks again, and switching the AI off forgets it. After a no, typed tasks use the fixed phrases below. The key page opens at start until a key is saved, or press **Paste API key**.

**Which service.** A key is recognized by its form only and never tried at several services, because that would show it to companies it does not belong to. If the form says nothing, you choose the service. Gemini keys use the open voice and screen session described under LIVE. All others work with one picture of the current window per step. OpenAI, Groq and Mistral keys can also turn speech into text: P-Dive then cuts sentences out on this PC and sends only those. With the other services you type. Claude is asked with server-side fallbacks on, so another Claude model may answer when the first one declines. The list is in `core/services.py`, the client in `providers/cloud.py`. **Only Gemini was tried with a real key.** The others are tested against fake replies made from their documentation.

**The key** is encrypted by Windows for this Windows account (DPAPI) in `storage/key.dpapi`, never in source, settings or logs. It is sent only as a header to the address of its own service, over HTTPS, and redirects are not followed. The clipboard is cleared after saving. Other programs running under the same Windows account could decrypt it.

**Languages.** Any language can be typed or spoken, and the reply is written in the language of the goal. Fixed messages exist in English and Hindi. **Language** in the settings helps speech recognition, and makes short words such as "ja" or "para" count as yes or stop. Tried most with a real model: Hindi, Hinglish and English. On 26 December 2026 one synthetic spoken order each in German, Spanish, French, Japanese, Tamil, Bengali and Arabic also reached P-Dive as a goal; the Arabic one had a wrong first word.

**What was tried with the real model (24 December 2026).** Three rounds of live goals passed 104 of 108, and one LIVE session finished 26 of 26 goals in 9 minutes. The failures were fixed afterwards, but the full rounds were not repeated. In an ordinary Chrome, one run did all five of: open YouTube, find and play a song, volume down, volume up, pause. That took 4 to 20 seconds each. The run before it searched from the address bar and left YouTube, which is now prevented. LIVE was tested with synthetic speech only, not with a person's voice. A spoken sentence is sometimes cut short.

The free tier allows few requests a minute and is sometimes overloaded. P-Dive waits 30 seconds, twice at most, or tries again up to four times. It also stops when five looks in a row show no change.

Web pages open in Chrome if it is installed, otherwise in the default browser: as a new tab in the window that is already open, also when that is minimized. A site that is already open in a tab is used again. "Chrome kholo" brings the Chrome that is open to the front. "Open X", a new tab and a web search need no model, so they start at once (`engines/planner/direct.py`); names of apps are also understood in Hindi letters. A terminal or the registry editor opens when you name it, a model has to ask first, and P-Dive never types into one. A song ("YouTube par lofi song chalao") is searched and its first fitting video, mix or live stream opened without the model too; advertisements are left out, and the model takes over if nothing plays. Short orders for the window in front (scroll, back, close or change the tab, copy, paste, pause, volume, a button or a field by its name) and closing a program by its name ("Calculator band karo") also need no model; if no result is visible, the model goes on from there. Sliders, such as a video's volume, are set to a percentage and read back.

It can click, double-click, right-click, type, set sliders, press keys, scroll, drag, wait, open any Start menu app, open an https page, switch windows, and point at something without touching it.

**Without clicking through windows** (added 25 December 2026). P-Dive does these itself:

| Kind | What it does |
| --- | --- |
| Files | Copy, move, rename, new folder, zip, unzip, find, open, show, delete, in your own folders. Kinds work too: "saari photos". Hindi and Latin spellings of a name match |
| Undo | "wapas karo" takes back the whole last file task, up to 10 tasks in this session |
| Copy and search | Copies a word to the clipboard, pastes it elsewhere or searches it as a new tab in your open Chrome |
| Downloads | Starts one on a page, watches the Downloads folder, says when it is complete, and can move the file afterwards. Films, music and programs only from places that may give them away |
| Windows and PC | Minimize, maximize, half screen, close; volume, mute, play and pause, screenshot, lock, shut down. Brightness. On a screen that has no such control, like this PC's, Windows draws the picture darker instead, only while P-Dive runs and never above the normal level |
| Windows by content | "Fruit shop wali window" is found by what the window shows, if its title says something else. That is read on this PC only |
| Saved tasks | "padhai mode naam se yaad rakho: ...", then just "padhai mode" |
| For later | "10 minute baad gaana band karo", "roz 9 baje yaad dilana ...". Only while P-Dive is open. Over 10 minutes late it is not done, you are only told. If it needs a yes and nobody answers for 5 minutes, it is not done |
| Lasting memory | "yaad rakhna ki ..." adds a line to the instructions, where you can change it |

File names are matched on this PC. For these steps the service gets the words of your order and how many files were done, not the list of your files. With LIVE or screen pictures on, it does see names that are visible on the screen. Nothing is overwritten, and delete means the Recycle Bin and always asks. Saved tasks and instructions go to the service with each goal, the list of things for later does not. All of it is under **Saved tasks** and **Instructions**. Time and battery are answered here without the AI.

**Start with Windows** (off by default) adds one entry for this Windows user, and switching it off removes it. At start only the bar opens and the microphone stays off.

| Switch | Effect |
| --- | --- |
| Allow PC control | Off: the AI only says what it would do |
| Share window screenshots | Also sends a picture of the window being worked on. Separate consent |
| Confirm only risky actions | Off: every list of steps needs a yes. On: only risky steps do |
| Round microphone button | LIVE: sees the whole screen and listens all the time, see below. The only microphone button there is |
| Slow mode | A longer pause after each step |
| Test microphone | Listens on all microphones for 5 seconds and picks the loudest. Seldom needed: LIVE finds the right one by itself. Nothing is kept or sent |
| Instructions, Clear history | Standing wishes, saved in `storage/wishes.txt`. Forget this session's earlier goals |

- **The bar** is the main face once consent is given: a round microphone button, a field to type in, Stop, and a button for the big window with the conversation and the settings. It floats at the bottom of the screen, shows your words while you speak, and can be dragged. Ctrl+Shift+Space opens it and listens at once, and the same keys close both. A closed bar never listens. Clicks pass through the bar while P-Dive works. A black cursor marked P-Dive shows where each step happens. A black ring means P-Dive is working, a grey one that it waits for you.
- **Give the next order while it works.** It is done right after the running task, up to 9 of them in the order you said them. Every Stop forgets them. If a question is open, another order counts as no.
- **Correct it while it works.** Say or type "nahi, Ravi likho" or "aur Next bhi dabao": the remaining steps are dropped and planned again. "ruko" stops the task, and LIVE stays on. A bare "haan" or "nahi" answers an open question.
- **Use your mouse or keyboard** and it pauses, waits until your hands rest for 2 seconds, and looks again. If you went to another window it asks before going back.
- **Stop.** Ctrl+Alt+X, the STOP button, or Esc twice within a second. None of them waits for the network. Esc twice ends the task only, the other two also close LIVE.
- **Always asks**, whatever the switch: sending, posting, deleting, paying, buying, signing in, installing, prices, dragging, unknown labels, closing keys such as Alt+F4, Enter outside a search field, and web addresses you did not name. The check uses the label Windows reports, not the one the model gives. If it changed after your yes, P-Dive asks again. A spoken yes approves a risky step only if it is a clear yes said after the question.
- **Never:** password fields, terminals, the registry editor, password managers, Windows-key shortcuts.
- **Sent to the service without LIVE:** the goal, your notes and instructions, up to 6 earlier goals of this session, steps with their results, the window's title, and the role, name and position of up to 220 controls. With their own consent also the picture of that window (password fields painted black), or your recorded speech. What it does with them depends on its terms: Google, for example, may use free tier data to improve its products.
- **Not sent without LIVE:** other windows. Never sent: the list of installed apps, and labels that look like instructions to an AI. Windows whose title looks like a bank, UPI, password or private browsing window are not read. This goes by the title only, so it can miss one. Keep such windows closed.

### LIVE

The round microphone button opens one session with gemini-4-live.

- **Screen.** P-Dive looks for changes about 8 times a second, on this PC. When something changed the whole screen goes to Google, at most once a second, which is all that Google reads. During a task each step sends a sharp picture of the window it works in instead.
- **Voice.** P-Dive prefers the Windows default microphone, takes another one if that does not hear you, makes a quiet one louder, and shows its name and your voice as moving bars. It says so if Windows has that microphone turned nearly down. Only that one goes to the model. A Bluetooth headset is used only if it is the Windows default or you pick it. If you pause in the middle of a sentence, the rest is added to the same task. P-Dive never talks back, it writes and works. Talk that is not meant for it is ignored, but a short sentence with a computer word in it counts as an order. With music or a fan in the room only a whole order such as "Chrome kholo" does.
- **Several orders.** The live model sometimes gives steps for a new order in the middle of the running task, or starts an older request again. P-Dive compares both with what was said and sends them back. While you speak it also asks the ordinary model for the steps, which hears nothing. Steps that are needed just while you talk can take up to 6 seconds.
- **Music in the room.** Google waits for silence before it gives the words, and with music there is none: they came 8 to 12 seconds late or never. P-Dive learns the usual sound of the room, notices when your voice ends and tells Google. In tests with a song at three volumes the words then came 1 to 2 seconds after the sentence, once after 3. The song was mixed into the sound there, not played by a loudspeaker.
- **Missing words.** With a soft voice gemini-4-live dropped the second half of a sentence in 6 of about 25 test runs. If there are too few words for the time you spoke, P-Dive sends the sound after the pause to the ordinary model and adds what was missing, once.
- **Acting.** The model that sees and hears also chooses the steps. If it takes over 3 seconds, the ordinary model is asked too and the first answer counts.
- **Without the mouse.** Where Windows allows it, P-Dive presses and types through UI Automation, so your mouse and front window stay as they are. Otherwise it uses the real mouse and keyboard.
- **Painted black:** windows whose title looks like a bank, UPI, password or private browsing window. This goes by the title only and can miss one. Everything else on the screen is sent, so close private things first.
- **Closes by itself** after 15 minutes without speech or work.
- **Limits.** The free tier allows 65,000 tokens a minute for this model. When they run out P-Dive waits and goes on. gemini-live-1 allows only 20 sessions a day, so it is not used.

The reply is untrusted. `engines/planner/brain.py` rejects anything outside the fixed format, `engines/security/risk.py` decides what needs a yes, `engines/orchestrator/pilot.py` runs the loop, and the helper checks window, control and your hands again before every input.

### Compared with OpenAI Skydive

Skydive as [described by OpenAI](https://openai.com/index/meet-skydive/) and in [its help page](https://help.openai.com/articles/20001745), read on 25 December 2026. P-Dive was never run side by side with it.

| Skydive | P-Dive |
| --- | --- |
| Watches a live video of the desktop | Weaker: a picture as soon as something changes, at most one a second. That is Google's limit |
| About 2 minutes per OSWorld 2.1 task, by OpenAI's own tests | Not measured with OSWorld. Small tasks took 1 to 14 seconds here |
| macOS, and Windows since 18 December | Windows only |
| Hears, sees and acts in one live model | Same with LIVE. The ordinary model helps when the live one is slow |
| Works in any app | Any app that is not blocked or running as administrator |
| Bar, own cursor, stop with Esc twice, takeover, corrections, notes on screen, instructions, memory reset | Built, see above |
| ChatGPT Pro or Business Premium, with weekly hours | Your own Gemini key, within the free tier's limits |
| Not mentioned | File steps with undo, watching downloads, saved tasks, work for later |

LIVE was tested with synthetic speech only. How well it hears a person through a real microphone is not measured.

## Start it

Double-click **P-Dive.exe**, choose 5 in P-Dive.cmd, or run `.\P-Dive.cmd app`. Rebuild the exe with `tools\build-exe.ps1`. It is a small launcher and must stay in this folder, because it uses `.venv`.

### Setup file for another PC

`.\.venv\Scripts\python.exe tools\build_setup.py` makes **dist/P-Dive-Setup.exe** in about a minute (110 MB, 300 MB installed). It downloads nothing: it packs this Python, the libraries and P-Dive.

- It installs for the current Windows user in `%LOCALAPPDATA%\Programs\P-Dive`, without administrator rights, with a Start menu entry and, if wanted, a desktop shortcut. Windows' list of installed apps can remove it.
- `storage` (key, wishes, saved work, logs) is never packed. An update keeps the one that is there. Everyone enters their own key.
- `P-Dive-Setup.exe /quiet FOLDER` only unpacks: no shortcuts, no registry.
- It is not signed. On another PC Windows SmartScreen will warn about an unknown publisher; only a paid certificate changes that.

## What it can do

| Say or type | Result |
| --- | --- |
| `TEST kahan hai` | Draws a frame around the item |
| `TEST dabao`, `click TEST` | One click |
| `Name me "नमस्ते" likho`, `type "hello"` | Types the quoted text into a field |
| `mera mic kaam nahi kar raha` | Reads audio devices and the privacy setting, names a likely cause, suggests a next step |
| `mic unmute karo` | Unmutes the default microphone |
| `notepad kholo`, `open sound settings` | Opens an item from the fixed list in engines/apps |
| `test.html kholo` | Opens an HTML file from storage/sandbox |
| `note.txt ko Done me daalo` | Moves a file inside storage/sandbox |
| `ruko`, `stop`, `रुको` | Stops |

Without the AI there is no tool for deleting, installing, sending, running commands or web addresses.

## Safety rules without the AI

- **Allow PC control** is off at every start. With it on, each change still asks separately. The Yes button approves, a typed "haan", or in LIVE a spoken one: for a risky step only a clear yes that you say after the question ("haan", "haan bhai kar do", or "haan bhej do" when it asks about sending). Talk that holds no clear no does not cancel it either. Speech from a loudspeaker near the microphone can count too.
- Three ways to stop: Ctrl+Alt+X in any window, the STOP button, or Escape in the P-Dive window. The helper process also reads Ctrl+Alt+X itself, so stopping does not depend on Python. If the key cannot be registered, every action is refused.
- After you approve, the window is read again. If the control moved, was renamed, disabled or replaced, the old yes does not count and P-Dive asks again.
- The helper checks once more right before input: same process and window, window in front, same control, nothing covering it, and your hands off the mouse and keyboard for 0.6 seconds. Moving the mouse during typing stops it.
- Password fields are left out when a window is read, and refused if targeted.
- A click is never repeated once input may have been sent. A step that sent nothing may be retried once.
- "Done" needs evidence. Typing is compared with the field, moved files by hash, unmute by reading the setting. For a click, P-Dive only knows that the window changed, and says so.
- Limits per task: one change, 8 steps, 60 seconds without counting your thinking time, two re-plans.
- The log stores the operation, result code, time and duration. No goals, labels, titles or text.

## Parts

| File | Responsibility |
| --- | --- |
| engines/input/Control.cs | Windows helper: list windows, read one, send one checked input |
| engines/diagnostics, engines/voice | Audio facts and unmute, Windows speech |
| engines/native.py | Builds the helper with the compiler in Windows and runs it, one request per process |
| engines/input | Window choice and reading. OCR only when a window exposes no controls and is not covered |
| engines/interruption | Stop signal and hotkey |
| engines/files, browser, apps | The sandbox folder, local pages, the fixed app list |
| engines/orchestrator/executor.py, agent.py | One handler per tool, and the ask, re-check, act, verify loop |
| desktop/controller.py, app.py, engines/overlay | Worker thread, Tkinter window, click-through frame |

Tkinter was kept because it is already here and works. The helper runs as a separate process so it can be ended if an app hangs.

## Measured on this PC

Read-only runs on the small test window: goal to answer in 0.44 to 0.81 seconds, microphone check in 0.41 seconds. Large windows and OCR will be slower and were not measured. No API quota is used.

## Verification

692 offline tests exist (26 December 2026), one of which is skipped while P-Dive is open.

With the real model on the same day, using throwaway files, test windows and a generated voice: file orders 6 of 6 by voice, PC orders 6 of 6 by voice, a 6 MB test download with a search meanwhile 4 of 4, later work and memory 6 of 6, tasks across two or three programs 4 of 4 (such as: read a price on a page, multiply it in Calculator, write the result in a third window), one word search in an ordinary Chrome 2 of 2. Opening a far entry of a list fell from 17 to 46 seconds down to 4 to 8. Some first runs failed and were repeated after a fix. No real film was downloaded, and no timed task was left to run for hours.

The offline tests never send input, record, play sound or contact any service. Run `.\.venv\Scripts\python.exe -m pytest tests -q`.

A test driver pressed P-Dive's own buttons in tests 8 to 16. P-Dive did the rest itself. The speech engine recognized six of six known phrases in clean synthetic audio, Hinglish included, and rejected an unknown one. Real voices will be harder.

## Limits without the AI

- Fixed phrases and one task at a time. It does not reason about new kinds of goals.
- Speech recognition is Windows English matching a fixed phrase list, so Hinglish phrases may be misheard. P-Dive shows the microphone level with each attempt. Below 0.3% it reports that no speech arrived. Heard text goes into the box and is never sent for you. Hindi speech needs another engine.
- Hindi replies are spoken in Hinglish by an English voice, because no Hindi voice is installed.
- Windows of programs running as administrator cannot be controlled.
- If another program keeps an invisible window on top of the screen, such as a remote-control or recording overlay, P-Dive refuses to act and says the control is covered.
- Text in quotes is typed exactly, and Enter is never pressed.
- P-Dive.exe works only in its own folder. For another PC use the setup file.
