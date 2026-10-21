# desk-buddies

Small desktop companions for your Mac. Claude Code installs them and connects them to your own files.

| Plugin | What it does |
|---|---|
| `todo-buddy` | A walking avocado comes in at the bottom-left of the screen at set times (10:00, 14:00 and 18:00 by default) and reads out the open items in your markdown todo list. It floats over every app without taking focus. |

## Install

In Claude Code:

```
/plugin marketplace add stupendiff/desk-buddies
/plugin install todo-buddy@desk-buddies
```

Then run `/todo-buddy:setup`. It checks your Mac, asks where your todo list is and when the avocado should come, installs the schedule and shows it to you once.

## Requirements

- macOS (it uses launchd and a macOS webview)
- Python 3 with [pywebview](https://pywebview.flowrl.com/); setup offers to install it
- A markdown todo file with `- [ ]` items (a plain `TODO.md`, an Obsidian note, …)

## Where things go

| Path | What |
|---|---|
| `~/Library/Application Support/todo-buddy/` | The app and `config.json` |
| `~/Library/LaunchAgents/com.stupendiff.todo-buddy.plist` | The schedule |
| `~/Library/Logs/todo-buddy/` | Logs |

To remove everything, ask Claude to turn the avocado off, or run `python3 setup.py uninstall --all` from the plugin's `skills/setup/scripts/` folder.

## Credits

- Walking avocado animation: [LottieFiles](https://lottiefiles.com/free-animation/walking-avocado-87kT93kVjf), free animation
- [lottie-web](https://github.com/airbnb/lottie-web) 5.12.2, MIT licence, bundled so it works offline
