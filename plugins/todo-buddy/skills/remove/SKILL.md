---
name: remove
description: Remove the todo-buddy avocado popups from this Mac for good: the schedule, the app and its venv. Your TODO.md stays exactly as it is. Use when "remove todo popup", "remove todo buddy", "I don't want to be reminded anymore", "stop the avocado", "uninstall todo buddy".
---

# todo-buddy remove

Below, `TODO` means `python3 "${CLAUDE_SKILL_DIR}/../../scripts/todo.py"`.

1. If they only want a break, offer `TODO schedule off` instead. It pauses the popups, and `TODO schedule on` brings them back with nothing to reinstall. Ask once, and don't push.
2. Confirm in one line: *"That removes the avocado's schedule, app and venv from this Mac. Your TODO.md stays as it is. Go ahead?"*
3. On a yes, run `TODO uninstall`. It keeps the settings in `config.json`, so a later setup remembers the times. If they want those gone too, run `TODO uninstall --all`.
4. Relay what it printed, and say `/todo-buddy:setup` brings it back.

Never delete or edit TODO.md as part of this.
