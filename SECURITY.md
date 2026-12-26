# Security

P-Dive controls a mouse and keyboard, so please report weaknesses in private: on GitHub open **Security > Report a vulnerability**. Do not put keys, screenshots or personal data into a public issue.

Worth reporting, for example:

- a risky step (sending, deleting, paying, signing in, installing) that runs without a clear yes
- text on the screen that P-Dive follows as if it were your order
- a way to make P-Dive type into a password field or a terminal
- an API key that shows up in a log, a message, a file in plain text, or at an address it does not belong to
- Stop (Ctrl+Alt+X, Esc twice) that does not stop

How it is meant to work: model replies are untrusted and checked against a fixed format (`engines/planner/brain.py`). What needs a yes is decided by code, not by the model (`engines/security/risk.py`). The Windows helper checks window, control and your hands again before every input (`engines/input/Control.cs`).

If you ever published a key by accident, revoke it at its service first. Deleting the file is not enough.
