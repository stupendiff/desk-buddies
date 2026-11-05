---
name: done
description: Mark an item in your TODO.md as done (ticks it - [x]; the todo-buddy avocado clears it at its next walk-in). Use when "mark X done", "tick off X", "I finished X", "X is done, take it off my todo", "cross out X". Also undoes a tick.
---

# todo-buddy done

Below, `TODO` means `python3 "${CLAUDE_SKILL_DIR}/../../scripts/todo.py"`.

1. Run `TODO done "<a few distinctive words from the item>"`. The number from `TODO list` works too.
2. Read the result:
   - **`Ticked: …`:** relay it in one line. The avocado clears the item, with its sub-items, at its next walk-in. Until then, `TODO done "<words>" --undo` reverses it.
   - **Several items match (exit 2):** show the ones it listed and ask which. **Never pick one yourself.** Then run it again with more of that item's words, or with its number from `TODO list`.
   - **Nothing matches:** run `TODO list` and ask which one they meant.
3. For several items, run it once for each.

If they're not doing it rather than done with it, that's `/todo-buddy:drop`, which deletes it straight away. Parked items have no tick: drop them, or pick them back up on the board.
