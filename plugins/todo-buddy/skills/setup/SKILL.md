---
name: setup
description: Set up or change todo-buddy, the walking avocado that reads out your TODO.md at set times on your Mac and lets you tick items off. Creates the TODO.md, sets the times, turns the popups on or off, and shows it once. Use when "set up todo buddy", "install the avocado", "change when the avocado comes", "pause the todo popup", "point it at a different todo file", "change the character". Re-runnable: it shows what's installed first. To take it away for good, that's /todo-buddy:remove.
---

# todo-buddy setup

The avocado walks in at the bottom-left of the screen at set times and reads the open items from one markdown file, `TODO.md`. Each item has a checkbox. Ticking one marks the line `- [x]` in the file, and the next walk-in clears ticked items, along with their sub-items. So the avocado **edits the file**. Say so once during setup.

Everything goes through one script. Below, `TODO` means:

```bash
python3 "${CLAUDE_SKILL_DIR}/../../scripts/todo.py"
```

Ask one question at a time. Keep it short: most people want the defaults.

## 1. Check the machine

Run `TODO check`.

- **Not macOS:** the avocado is Mac-only for now. The list still works: `/todo-buddy:add` and `/todo-buddy:done`. Say that, then stop.
- **`installed: true`:** show the current config in one or two lines (file, heading, times, `paused`) and ask what to change. Then go only to the steps for that change:

| They want | Do |
|---|---|
| Pause or resume the popups | `TODO schedule off` / `TODO schedule on`. The app, venv and config stay. |
| Different times, file, heading, character or weekly review | Steps 2 to 5, passing the current values for everything else |
| Never see it again | That's `/todo-buddy:remove` |

## 2. The TODO.md

`check` lists `todo_files_found`.

- **None found:** say you'll create `~/TODO.md`, with a `## Today` heading, and use that. `TODO init` creates it.
- **One or more found:** offer them, plus a fresh `~/TODO.md`. The file needs checkbox items (`- [ ] buy milk`). Plain notes, Obsidian and Logseq files all work.
- Apple Reminders, Things, Todoist and Notion aren't supported. Say so plainly if asked.

## 3. Which part of the file

Run `TODO preview --todo-file <path> --section Today`.

- Show the items it would read, and ask if that's right.
- If it found none, the output lists the file's `## ` headings. Ask which one holds today's items, or use `--section ""` to read every open item in the file.
- Only top-level `- [ ]` / `* [ ]` lines count. Text after ` — ` is dropped so the bubble stays short.
- Ticked items are cleared only under this heading. Anywhere else in the file they're left alone.

## 4. When it comes, and who comes

The defaults are 10:00 (your day), 14:00 (things to close) and 18:00 (carry to tomorrow), weekdays only, with a 30-minute snooze. Offer the defaults first, and change them only if asked.

- Times are local and 24-hour, comma-separated (`--times 09:30,13:00,17:30`).
- `--weekends` makes it come every day. `--snooze N` sets a different snooze.
- `--character` is `avocado` by default. Their own Lottie animation works too: pass the path to its `.json`.
- **Weekly review: off by default.** Things that aren't for today can be parked under `## Parked` (`/todo-buddy:add` with "park this", or the board). If they want the avocado to bring those back once a week, pass `--review "thu 18:30"` (any day and time). Mention it in one line; don't push it. `--review off` turns it off again.

## 5. Install and show it

1. Run `TODO install --todo-file <path> --section <heading> [...] --dry-run`. Summarise it in one line, not the whole plist.
2. On a yes, run it again without `--dry-run`. The first time takes a minute: it creates a venv in `~/Library/Application Support/todo-buddy/venv` and installs `pywebview` into it, which needs the internet.
3. Run `TODO run` so they see it now:
   - Tick a box to mark an item done.
   - **+ N more** shows more of the list; **Open the full list** opens the board, where the order is changed.
   - **Got it** sends it away.
   - **Snooze** brings it back later.

To change a message title, or how many items a slot shows, edit `slots` in `~/Library/Application Support/todo-buddy/config.json`. A re-install keeps those edits for any time that didn't change. `parked` there names the parked heading (`Parked` by default; `""` turns parking off).

## Updates

The schedule runs a copy of the app, not the plugin itself. After a plugin update, every todo-buddy command, and the plugin's start-of-session hook, refreshes that copy, so nobody has to re-run setup. If a command prints *"Updated the installed avocado…"*, relay it in one line.

New versions of the plugin itself only arrive if auto-update is on for the marketplace, and for desk-buddies it's off unless they turn it on. At the end of a first setup, say it once: *"To get new versions automatically: `/plugin` → Marketplaces → desk-buddies → Enable auto-update."*

## If it doesn't show up

- Check `~/Library/Logs/todo-buddy/err.log`. A WKWebView "deprecated" line there is normal.
- A scheduled run on a weekend does nothing when weekdays only is on. `TODO run` shows it any day.
- The Mac has to be awake at that time. launchd runs a missed slot when the Mac wakes.
- If pywebview failed to install, the error is in the install output. Usually the internet was off, or the Python is very old. Python 3.9 or newer works.
