---
name: today
description: How much water you've had today against your water-buddy goal, or your last week. Use when "how much water have I had", "am I on track with water", "my water this week", "did I hit my water goal", "/water-buddy:today".
---

# water-buddy today

Below, `WATER` means `python3 "${CLAUDE_SKILL_DIR}/../../scripts/water.py"`.

- **Today:** run `WATER today`. Relay it in one or two lines: drank against the goal, and whether they're on pace.
- **A week, or "lately":** run `WATER today --days 7`, and show the bars it prints as they are. Then add one line on the pattern, for example the days they missed or the reminders they skipped.

Keep it encouraging. A missed day is just a day, so don't lecture.
