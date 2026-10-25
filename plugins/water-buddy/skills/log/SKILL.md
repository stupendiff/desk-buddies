---
name: log
description: Log water you drank, from chat, against your water-buddy goal, or take back the last one. Use when "I had a glass of water", "log 500 ml", "drank half my bottle", "I just finished my bottle", "add two glasses of water", "undo that water", "/water-buddy:log". Works before setup too.
---

# water-buddy log

Below, `WATER` means `python3 "${CLAUDE_SKILL_DIR}/../../scripts/water.py"`.

1. Turn what they said into ml. If they named a glass or a bottle without a size, run `WATER check` and use `config.vessel_ml` for their vessel. Without a config, a glass is 250 ml and a bottle is 750 ml.
   - "a glass" is 1 × the glass size. "two glasses" is 2 ×. "half my bottle" is ½ × the bottle size.
   - "500 ml" is 500. "a litre" is 1000.
   - A cup of tea, coffee or juice counts, but ask before logging soda or alcohol.
   - If you can't tell the amount, ask once, with the likely answer first.
2. Run `WATER log <ml>`. To log several drinks, run it once per drink.
3. Relay the line it prints, which gives the day so far against the goal.

**Undo:** for "that was wrong" or "take that back", run `WATER log --undo`. It removes today's last drink only.
