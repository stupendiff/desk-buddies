---
name: setup
description: Set up, change or remove todo-buddy, the walking avocado that reads out your open todos at set times on your Mac. Connects it to your todo file, picks the heading it reads, sets the times, and shows it once. Use when "set up todo buddy", "install the avocado", "change when the avocado comes", "point it at a different todo file", "turn the avocado off". Re-runnable: it shows what's installed first.
---

# todo-buddy setup

The avocado walks in at the bottom-left of the screen at set times, reads the open items from one markdown file, and walks off. It only reads the file, never writes to it.

All the work is done by `scripts/setup.py` in this skill's folder. Run it with the same Python every time: the schedule uses whichever Python ran `install`. Below, `SETUP` means `python3 <this skill's folder>/scripts/setup.py`.

Ask one question at a time. Keep it short: most people want the defaults.

## 1. Check the machine

Run `SETUP check`.

- Not macOS: stop. The avocado is Mac-only for now (it uses launchd and a macOS webview).
- `pywebview: false`: show the `install_with` command and ask before running it. If pip refuses (an "externally managed" Python), suggest a Python from python.org or `brew install python`, then use that Python for every later step.
- `installed: true`: show the current config in one or two lines (file, heading, times) and ask what to change. Then go only to the steps that change.

## 2. Where the todos live

Ask where their todo list is. It has to be a markdown file with checkbox items (`- [ ] buy milk`). That covers a plain `TODO.md`, an Obsidian or Logseq note, or a note in any folder that syncs.

- If they don't know, offer to look. With a yes, search their home folder for files named like `todo*.md` / `TODO*.md` (skip `node_modules`, `Library` and hidden folders) and list the candidates.
- If they don't have one, offer to create `~/TODO.md` with a `## Today` heading and one example item.
- Apple Reminders, Things, Todoist and Notion aren't supported yet. Say so plainly and offer a markdown file instead.

## 3. Which part of the file

Run `SETUP preview --todo-file <path> --section Today`.

- Show the items it would read and ask if that's right.
- If it found none, the output lists the file's `## ` headings. Ask which one holds today's items, or use `--section ""` to read every open item in the file.
- Only top-level `- [ ]` / `* [ ]` lines count. Indented sub-items and ticked items are skipped. Text after ` — ` is dropped so the bubble stays short.

## 4. When it comes

The defaults are 10:00 (your day), 14:00 (things to close) and 18:00 (carry to tomorrow), weekdays only, with a 30-minute snooze. Offer the defaults first. Change them only if they ask.

- The times are local and 24-hour, comma-separated (e.g. `--times 09:30,13:00,17:30`).
- Add `--weekends` to come every day.
- Use `--snooze N` for a different snooze.

## 5. Install and show it

1. Run `SETUP install ... --dry-run` with their answers. Summarise it in one line, not the whole plist.
2. With a yes, run it again without `--dry-run`.
3. Run `SETUP test` so they see the avocado now. **Got it** sends it away; **Snooze** brings it back later.

To change the message titles or how many items each slot shows, edit `slots` in `~/Library/Application Support/todo-buddy/config.json`. A re-install keeps those edits for any time that hasn't changed.

## Turning it off

Use `SETUP uninstall`, which keeps the config, or `SETUP uninstall --all`. Ask before running either.

## If it doesn't show up

- Check `~/Library/Logs/todo-buddy/err.log`. A WKWebView "deprecated" line there is normal.
- A scheduled run on a weekend does nothing when `weekdays_only` is on.
- The Mac has to be awake at the time. launchd runs a missed slot when the Mac wakes up.
