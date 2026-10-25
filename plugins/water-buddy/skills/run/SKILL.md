---
name: run
description: Show the water-buddy glass right now, outside its schedule, with today's water so far and buttons to log a drink. Use when "show the water buddy", "show my water now", "bring up the glass", "/water-buddy:run".
---

# water-buddy run

```bash
python3 "${CLAUDE_SKILL_DIR}/../../scripts/water.py" run
```

It pops up at the bottom-right of the screen any time, even with the schedule paused or the goal already met. Relay the one line it prints.

- **"isn't set up on this Mac yet":** offer `/water-buddy:setup`.
- **"Mac-only":** the glass can't show here. Offer `/water-buddy:today` instead.
