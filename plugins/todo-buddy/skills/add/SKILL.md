---
name: add
description: Add an item to your TODO.md, the list the todo-buddy avocado reads out, or park something that isn't for today. Use whenever someone asks to put something on their todo or task list, e.g. "add this to my todo", "add to my task list", "put X on my list", "add a todo to call the bank", "note that as a todo", "park this", "not for today, but I don't want to lose it". Works before todo-buddy is set up: it creates ~/TODO.md.
---

# todo-buddy add

```bash
python3 "${CLAUDE_SKILL_DIR}/../../scripts/todo.py" add "<item>" ["<item>" ...]
```

1. **Write each item as a short task line:** start with a verb, keep their words, and tidy only the grammar. Add any detail after ` — ` (the bubble shows only the part before it): `Call the bank — ask about the card fee`. One argument per item.
2. **Run it.** Items go under the heading the avocado reads (`## Today` by default), after the last item there. It creates the file, or the heading, if either is missing. If the item is already open, it's skipped.
3. **Reply in one line:** what was added and where. Don't print the file back.

## Park it instead

Some things aren't for today but shouldn't be lost: an idea, a someday task, something to come back to. Those go under `## Parked` with `--park`:

```bash
python3 "${CLAUDE_SKILL_DIR}/../../scripts/todo.py" add "<item>" --park
```

Parked items are plain bullets, with no checkbox. The avocado leaves them out of its daily walk-ins. If a weekly review is set, it brings them back once a week. The board (`/todo-buddy:board`) shows them beside the list, and that's where they get picked back up.

Park only when they say so ("park this", "not for today", "someday"). When in doubt, it's a normal add.

If you can't tell what the task is, ask one short question. Don't guess. Add only what they asked for.
