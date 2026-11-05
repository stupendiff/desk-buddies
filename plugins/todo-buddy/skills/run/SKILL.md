---
name: run
description: Show the todo-buddy avocado right now, outside its schedule, with your open todos and checkboxes to tick them off, or with what you've parked. Use when "show the avocado", "show my todos now", "bring up todo buddy", "show me what I parked", "/todo-buddy:run".
---

# todo-buddy run

```bash
python3 "${CLAUDE_SKILL_DIR}/../../scripts/todo.py" run
```

It walks in at the bottom-left of the screen, any day, even with the schedule paused. Ticked items from the last walk-in are cleared first. Relay the one line it prints.

- **"+ N more"** in the bubble opens the list in place, up to 10 items. **Open the full list** opens the board in the browser.
- To see the weekly look at what's parked now, run it with `--review`.

- **"isn't set up on this Mac yet":** offer `/todo-buddy:setup`.
- **"Mac-only":** the avocado can't show here. Offer to list the open items instead, with `todo.py list`.
