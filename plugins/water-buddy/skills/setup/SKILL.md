---
name: setup
description: Set up or change water-buddy, the glass and alarm clock that pop up on your Mac through the day to get you drinking, with a tap to log each drink. Works out a daily goal from your weight and activity, asks whether you drink from glasses or a bottle, and sets the hours, interval, sound and snooze. Use when "set up water buddy", "water reminder", "remind me to drink water", "change my water goal", "remind me every 45 minutes", "change the water sound", "pause the water reminders". Re-runnable: it shows what's installed first. To take it away for good, that's /water-buddy:remove.
---

# water-buddy setup

The glass pops up at the bottom-right of the screen every so often during the day. Each time it shows the day so far against a goal, and has a button per amount ("Drank 1 glass", "+½", "+2"). A tap logs the drink and it goes away. It stays away once the goal is met, after "Done for today", outside the hours, while the screen is locked, and if a drink was logged in the last half interval.

Drinks go to a log on this Mac only (`~/Library/Application Support/water-buddy/log.jsonl`). Say so once.

Everything goes through one script. Below, `WATER` means:

```bash
python3 "${CLAUDE_SKILL_DIR}/../../scripts/water.py"
```

Ask one question at a time, and keep each one short. Most people want the defaults, so offer them first.

## 1. Check the machine

Run `WATER check`.

- **Not macOS:** the glass is Mac-only for now. Logging still works with `/water-buddy:log` and `/water-buddy:today`. Say that, then stop.
- **`installed: true`:** show the current setup in two lines (goal, glass or bottle, hours and interval, sound, `paused`) and ask what to change. Then go only to the step for that change, and install with only the flags that changed. Install keeps everything else.

| They want | Do |
|---|---|
| Pause or resume | `WATER schedule off` / `WATER schedule on`. Nothing is lost. |
| A new goal | Step 2 |
| Glass or bottle, or its size | Step 3 |
| Hours, interval, days, snooze | Step 4 |
| Sound | Step 5 |
| Never see it again | That's `/water-buddy:remove` |

## 2. The goal

Work it out together rather than using 8 glasses for everyone. Ask these in turn:

1. **Weight in kg.** This counts most. If they'd rather not say, skip it and ask whether to use the female or male standard amount, or neither.
2. **Activity:** `low` (mostly at a desk), `some` (a workout or about an hour on their feet most days), or `lots` (daily hard training, or physical work).
3. **Anything that changes it:** pregnant, breastfeeding, or a doctor's fluid limit. Offer "none" as the first answer. Ask this lightly, once.

Run `WATER goal --weight 72 --activity some` (only the flags you have) and show them the working it prints. Ask if the number feels right. If they want a different number, use `--goal-ml` with it.

- **A doctor's fluid limit** (common with heart or kidney conditions): use their number as `--goal-ml`, and never suggest more than it. Say the buddy only reminds them, and their doctor's advice comes first.
- The weight-based formula is a rule of thumb (33 ml per kg, plus activity), kept between 1.5 and 4 L. Food covers the rest of the day's water. Don't present it as medical advice.
- Hot weather and location aren't used yet. If asked, say that's planned.

## 3. How they drink

Ask: **glasses or a bottle?**

- **Glasses:** 250 ml unless they say otherwise (`--vessel glass --vessel-ml 300`). The popup offers 1 glass, ½ and 2.
- **A bottle:** ask its size, usually 500, 750 or 1000 ml (`--vessel bottle --vessel-ml 750`). The popup offers ¼, ½ and 1 bottle.

Re-run `WATER goal ... --vessel ... --vessel-ml ...` and tell them the goal in their units, for example "about 3½ of your 750 ml bottles".

## 4. When it comes

The defaults are every 60 minutes from 09:00 to 19:00, every day, with a 15-minute snooze.

- `--every N` takes minutes, 15 or more. `--start` and `--end` take 24-hour times.
- `--weekdays-only` skips weekends. `--every-day` brings them back.
- `--snooze N` changes the snooze.

## 5. The sound

The default is `Glass`. `WATER sounds` lists the macOS sounds, and `WATER sounds --play Purr` plays one so they can hear it. Offer to play two or three. Their own audio file works too: pass its path. `--sound none` makes it silent.

## 6. Install and show it

1. Run `WATER install [flags] --dry-run`. Sum it up in one line: the goal, the vessel and the run times.
2. On a yes, run it again without `--dry-run`. The first time takes a minute: it creates a venv in `~/Library/Application Support/water-buddy/venv` and installs `pywebview` into it, which needs the internet.
3. Run `WATER run` so they see it now:
   - Tap an amount to log it.
   - **Snooze** brings it back later.
   - **Skip** lets this one go.
   - **Done for today** stops it until tomorrow.
   - If nobody answers, it leaves after 10 minutes on its own.

They can also log from chat at any time, for example "I just had two glasses" (`/water-buddy:log`).

A Lottie `.json` of their own swaps the character: `--character /path/to/it.json`.

## If it doesn't show up

- `~/Library/Logs/water-buddy/out.log` says why it skipped a run (`not now: goal reached`, `outside hours`, `screen locked`, …). A WKWebView "deprecated" line in `err.log` is normal.
- `WATER run` shows it whatever the time or the day so far.
- The Mac has to be awake. launchd runs one missed check when it wakes, and the glass skips it if that falls outside the hours.
- If pywebview failed to install, the error is in the install output. Usually the internet was off, or the Python is very old. Python 3.9 or newer works.
