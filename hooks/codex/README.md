# Windows Codex hooks

This directory mirrors the layout of the Codex profile. Copy
`hooks/queue-vault-review.py` into the profile's `hooks` directory.
Replace `<REVIEW_THREAD_ID>` in the copy with the scheduled review's thread ID
so it skips its own sessions. The hook writes one marker per session end
under the profile's `vault-review-queue` directory.

In a copy of `hooks.json.template`, replace `<CODEX_HOME>` with the absolute
profile directory and `<VAULT_PYTHON>` with the vault virtual environment's
Python executable. Escape backslashes as `\\` in JSON. Agent orchestration
requires no additional startup hook.

Merge the event arrays into the profile's `hooks.json`, keeping existing
entries and avoiding duplicates. Enable hooks in Codex and review the
commands locally. Keep trust records and queue contents out of Git.
