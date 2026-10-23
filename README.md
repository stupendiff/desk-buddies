# desk-buddies

Small desktop companions for your Mac. Claude Code installs them and connects them to your own files.

| Plugin | What it does |
|---|---|
| `todo-buddy` | Keeps your `TODO.md`, and sends a walking avocado to the bottom-left of the screen at set times (10:00, 14:00 and 18:00 by default) to read out the open items. Tick them off right in the popup. It floats over every app without taking focus. |

## Install

In Claude Code:

```
/plugin marketplace add stupendiff/desk-buddies
/plugin install todo-buddy@desk-buddies
```

Then run `/todo-buddy:setup`. It checks your Mac, finds or creates your `TODO.md`, asks when the avocado should come, installs the schedule and shows it to you once.

## Commands

| Command | What it does | Or just say |
|---|---|---|
| `/todo-buddy:setup` | Set it up. Later: change the times, pause or resume the popups, pick another file or character | "change when the avocado comes" |
| `/todo-buddy:run` | Show the avocado now | "show my todos now" |
| `/todo-buddy:add` | Add an item to `TODO.md` (works before setup too) | "add call the bank to my todo" |
| `/todo-buddy:done` | Tick an item off | "mark the bank call done" |
| `/todo-buddy:remove` | Stop the popups for good. `TODO.md` stays | "I don't want to be reminded anymore" |

## How ticking works

Each item in the popup has a checkbox. Ticking one changes its line to `- [x]` in `TODO.md` straight away, and unticking it puts it back. The avocado's next walk-in clears the ticked items, along with their indented sub-items. It only clears them under the heading it reads (`## Today` by default). Ticked items anywhere else in the file are left alone.

So, unlike most reminders, **the avocado edits your todo file**. It only ever changes the checkbox on a line, removes ticked items, or adds the items you ask for. Every other line stays byte for byte.

## Requirements

- macOS for the avocado (it uses launchd and a macOS webview). The list commands work anywhere.
- Python 3.9+. Setup puts [pywebview](https://pywebview.flowrl.com/) in a venv of its own, so your Python stays untouched.
- A markdown todo file with `- [ ]` items: a plain `TODO.md`, an Obsidian note, … Setup makes `~/TODO.md` if you don't have one.

## Where things go

| Path | What |
|---|---|
| `~/TODO.md` (or the file you chose) | Your list |
| `~/Library/Application Support/todo-buddy/` | The app, its venv and `config.json` |
| `~/Library/LaunchAgents/com.stupendiff.todo-buddy.plist` | The schedule |
| `~/Library/Logs/todo-buddy/` | Logs |

To remove the avocado, run `/todo-buddy:remove`, or `python3 scripts/todo.py uninstall --all` from the plugin folder. Your `TODO.md` is never deleted.

## Development

```
python3 -m unittest discover plugins/todo-buddy/tests
```

## Credits

- Walking avocado animation: [LottieFiles](https://lottiefiles.com/free-animation/walking-avocado-87kT93kVjf), free animation
- [lottie-web](https://github.com/airbnb/lottie-web) 5.12.2, MIT licence, bundled so it works offline
