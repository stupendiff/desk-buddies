---
name: board
description: Open your whole TODO.md as a board in the browser, to reorder it, park things that aren't for today, edit, tick or drop items. Use when "reprioritise my todo", "reorder my list", "move X up", "show me the whole list", "open the todo board", "/todo-buddy:board". Works before the avocado is set up.
---

# todo-buddy board

```bash
python3 "${CLAUDE_SKILL_DIR}/../../scripts/todo.py" board
```

It opens a local page (127.0.0.1 only) with your list and, beside it, **Parked**: the things you've set down that aren't for today. Relay the address it prints in one line, then say what can be done there:

- **Reorder:** drag a row, or use its arrows. The top of the list is what the avocado shows.
- **Park or pick up:** drag between the list and Parked, or use ↷ / →.
- **Edit:** click an item's words. Shift+Return adds a sub-item, Return saves, Esc cancels.
- **Tick** to finish. **×** drops an item for good, and the page offers Undo.

Every change saves to the file as it's made. **Close board** just stops the page; it also stops by itself after 15 minutes unused.

The board is the only way to reorder. If they ask to move an item up during a session, open the board rather than rewriting the file.
