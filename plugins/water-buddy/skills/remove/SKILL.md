---
name: remove
description: Remove the water-buddy reminders from this Mac for good: the schedule, the app and its venv. The goal and the drink log stay unless you ask. Use when "remove water buddy", "stop the water reminders", "uninstall water buddy", "I don't want water reminders anymore".
---

# water-buddy remove

Below, `WATER` means `python3 "${CLAUDE_SKILL_DIR}/../../scripts/water.py"`.

1. If they only want a break, offer `WATER schedule off` instead. It pauses the reminders, and `WATER schedule on` brings them back with nothing to reinstall. Ask once, and don't push.
2. Confirm in one line: *"That removes the water reminders' schedule, app and venv from this Mac. Your goal and drink log stay. Go ahead?"*
3. On a yes, run `WATER uninstall`. If they want the goal and the log gone too, run `WATER uninstall --all`, after a second yes, because the log can't be brought back.
4. Relay what it printed, and say `/water-buddy:setup` brings it back.
