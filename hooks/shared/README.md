# Shared Windows profile hooks

Codex and Claude use the same hook template and queue script. Install them
into each profile separately, so each one keeps its own review queue.

| Placeholder | Codex | Claude |
| --- | --- | --- |
| `<PROFILE_HOME>` | Absolute path to `.codex` | Absolute path to `.claude` |
| Merge the template into | `hooks.json` | `settings.json` |

1. Copy `queue-vault-review.py` into the profile's `hooks` directory. If the
   scheduled review always runs in the same thread, replace
   `<REVIEW_THREAD_ID>` in the copy with that thread's ID so it skips its own
   sessions. Otherwise, leave the placeholder; the review must skip its own
   earlier runs.
2. In a copy of `hooks.json.template`, replace `<PROFILE_HOME>` and
   `<VAULT_PYTHON>`, the vault virtual environment's Python executable. Use
   absolute paths with forward slashes.
3. Merge the event arrays under `hooks` into the profile's file. Keep existing
   entries and other settings, and avoid duplicates.
4. Codex only: enable hooks and review the commands. Changed commands may
   need review again.

The queue script writes one marker per session end under the profile's
`vault-review-queue` directory. Each profile needs a scheduled review that
reads its queue. Keep trust records and queue contents out of Git.
