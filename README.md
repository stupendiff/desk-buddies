# desk-buddies

Small desktop companions for your Mac. Claude Code installs them and connects them to your own files.

| Plugin | What it does |
|---|---|
| `todo-buddy` | Keeps your `TODO.md`, and sends a walking avocado to the bottom-left of the screen at set times (10:00, 14:00 and 18:00 by default) to read out the open items. Tick them off right in the popup. |
| `water-buddy` | A glass and its alarm clock pop up at the bottom-right every hour (09:00 to 19:00 by default) with your water so far against a daily goal fitted to you. One tap logs a drink. It stays away once you've hit the goal. |

Each buddy floats over every app, full-screen ones included, without taking focus.

## Install

In Claude Code:

```
/plugin marketplace add stupendiff/desk-buddies
/plugin install todo-buddy@desk-buddies
/plugin install water-buddy@desk-buddies
```

Install one or both. Then run its setup: `/todo-buddy:setup` or `/water-buddy:setup`.

## todo-buddy

Setup checks your Mac, finds or creates your `TODO.md`, asks when the avocado should come, installs the schedule and shows it to you once.

| Command | What it does | Or just say |
|---|---|---|
| `/todo-buddy:setup` | Set it up. Later: change the times, pause or resume the popups, pick another file or character | "change when the avocado comes" |
| `/todo-buddy:run` | Show the avocado now | "show my todos now" |
| `/todo-buddy:add` | Add an item to `TODO.md` (works before setup too) | "add call the bank to my todo" |
| `/todo-buddy:done` | Tick an item off | "mark the bank call done" |
| `/todo-buddy:remove` | Stop the popups for good. `TODO.md` stays | "I don't want to be reminded anymore" |

### How ticking works

Each item in the popup has a checkbox. Ticking one changes its line to `- [x]` in `TODO.md` straight away, and unticking it puts it back. The avocado's next walk-in clears the ticked items, along with their indented sub-items. It only clears them under the heading it reads (`## Today` by default). Ticked items anywhere else in the file are left alone.

So, unlike most reminders, **the avocado edits your todo file**. It only ever changes the checkbox on a line, removes ticked items, or adds the items you ask for. Every other line stays byte for byte.

## water-buddy

Setup works out your daily goal with you instead of assuming 8 glasses. It asks your weight, how active you are, and anything that changes it, and shows the working. Then it asks whether you drink from glasses or a bottle (and its size), the hours, how often, and the sound. You can preview any macOS sound, use your own file, or turn the sound off.

| Command | What it does | Or just say |
|---|---|---|
| `/water-buddy:setup` | Set it up. Later: change the goal, vessel, hours, interval or sound, or pause it | "remind me every 45 minutes" |
| `/water-buddy:run` | Show the glass now | "show my water now" |
| `/water-buddy:log` | Log a drink from chat, or take the last one back (works before setup too) | "I just finished my bottle" |
| `/water-buddy:today` | Today against the goal, or the last week | "how's my water this week?" |
| `/water-buddy:remove` | Stop the reminders for good. The goal and log stay unless you ask | "stop the water reminders" |

### How the popup works

- **Drank 1 glass / +½ / +2** (or **Drank ¼ bottle / +½ / +1 bottle**): logs it, fills the bar and leaves.
- **Snooze** brings it back in 15 minutes. **Skip** lets this one go. **Done for today** stops it until tomorrow.
- It leaves on its own after 10 minutes without an answer, and logs that as missed.
- It doesn't come outside your hours, while the screen is locked, once you've hit the goal, or if you logged a drink in the last half interval.

### The goal

33 ml per kg of body weight, plus 350 ml for some activity or 700 ml for a lot, plus 300 ml when pregnant or 700 ml when breastfeeding. It stays between 1.5 and 4 L, rounded to 100 ml. If you'd rather not give a weight, it uses the everyday adequate intake: 2.0 L for women, 2.5 L for men, or 2.2 L. Food covers the rest of your day's water. If a doctor has set you a fluid limit, setup uses theirs. This is a rule of thumb, not medical advice.

## Requirements

- macOS for the popups (they use launchd and a macOS webview). The commands for the list and the log work anywhere.
- Python 3.9+. Setup puts [pywebview](https://pywebview.flowrl.com/) in a venv of its own for each buddy, so your Python stays untouched.
- todo-buddy: a markdown todo file with `- [ ]` items, such as a plain `TODO.md` or an Obsidian note. Setup makes `~/TODO.md` if you don't have one.

## Where things go

| Path | What |
|---|---|
| `~/TODO.md` (or the file you chose) | Your todo list |
| `~/Library/Application Support/<buddy>/` | The app, its venv and `config.json`. water-buddy's drink log is `log.jsonl` here |
| `~/Library/LaunchAgents/com.stupendiff.<buddy>.plist` | The schedule |
| `~/Library/Logs/<buddy>/` | Logs, including why a scheduled run was skipped |

To remove a buddy, run its `remove` command, or `python3 scripts/<todo|water>.py uninstall --all` from the plugin folder. Your `TODO.md` is never deleted.

## Development

```
python3 -m unittest discover plugins/todo-buddy/tests
python3 -m unittest discover plugins/water-buddy/tests
```

## Credits

- Walking avocado animation: [LottieFiles](https://lottiefiles.com/free-animation/walking-avocado-87kT93kVjf), free animation
- Water glass with alarm animation: [LottieFiles](https://lottiefiles.com/free-animation/water-glass-with-alarm-animation-ikxifBZhmo), free animation
- [lottie-web](https://github.com/airbnb/lottie-web) 5.12.2, MIT licence, bundled so it works offline
