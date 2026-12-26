# Contributing

Set up the project as described under "Build it yourself" in the [README](README.md), then run the tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

They never contact a service, record sound or send input. Close P-Dive first, or the hotkey test is skipped.

- **Never commit a key.** `storage/` and `.env` are ignored by Git. Keep it that way.
- Another AI service: add a line to `core/services.py`, and its differences to `providers/cloud.py`. Give the form of its keys only if no other service uses the same.
- Another language: its yes, no and stop words belong in `engines/planner/language.py`, its name in `engines/voice/languages.py`.
- Anything that can send, delete, buy or install must ask first. Add a test that shows it does.
- Say in the pull request what you tried with a real key and what you did not.
