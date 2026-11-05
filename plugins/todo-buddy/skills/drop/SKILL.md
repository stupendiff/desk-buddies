---
name: drop
description: Take an item off your TODO.md for good, without ticking it: it's deleted, sub-items and all. Works on open and parked items. Use when "drop X from my todo", "delete X from my list", "remove X, I'm not doing it", "forget about X", "that's not happening, take it off".
---

# todo-buddy drop

Below, `TODO` means `python3 "${CLAUDE_SKILL_DIR}/../../scripts/todo.py"`.

Dropping isn't finishing. If they did the thing, that's `/todo-buddy:done`. If they're unsure, ask once: *"Done, or not doing it?"*

1. Run `TODO drop "<a few distinctive words from the item>"`. The number from `TODO list` works too.
2. Read the result:
   - **`Dropped: …`:** relay it in one line. There's no undo from here. If they want it back, add it again with `/todo-buddy:add`.
   - **Several items match (exit 2):** show the ones it listed and ask which. **Never pick one yourself.** Then run it again with more of that item's words, or its number.
   - **Nothing matches:** run `TODO list` and ask which one they meant.

To drop several at once, or to see what you're dropping first, the board (`/todo-buddy:board`) has × with Undo.
