# Privacy

P-Dive has no server, no account and no telemetry. Data goes from your PC straight to the AI service whose key you entered, and only after you agreed. The question names that service, and it is asked again if you change to another one.

## What is sent to that service

| When | What |
| --- | --- |
| You give a task | Your words, up to 6 earlier tasks of this session, your instructions and saved tasks |
| While it works | The window's title, the names and positions of its buttons and fields, the steps and their results, and a picture of that window |
| LIVE with a Gemini key | Your **whole screen**, at most once a second, and everything the microphone hears |
| Listening with an OpenAI, Groq or Mistral key | Each sentence the microphone hears. Silence stays on the PC |

What the service does with this data depends on its terms. On free plans it may be used to improve its products.

Password fields are painted black. Windows that look like banking, payment, password or private browsing are left out or painted black. That goes by their title only and **can miss one**, so keep private things closed.

## What stays on your PC

Everything is in the `storage` folder beside the program:

- `key.dpapi`: your API key, encrypted by Windows (DPAPI) for your Windows account. Another Windows user or another PC cannot read it. A harmful program that runs under your own account could.
- `wishes.txt`, saved tasks and work for later.
- `logs`: kind of operation, result code, time and duration. No text, names, pictures, sound or keys.

Pictures and sound are not stored. The clipboard is cleared after you save a key from it. If Windows clipboard history (Win+V) is on, the key can still be listed there: delete it there too.

## Delete it

**Paste API key > Remove key** deletes the key. Uninstall P-Dive with "Also delete the saved API key, instructions and tasks" ticked to delete everything. To make a key useless everywhere, revoke it at its service.
