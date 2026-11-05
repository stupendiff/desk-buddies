"""Todo buddy's commands: the todo list, and the avocado that reads it out. Driven by the skills.

The list (works without setup, on any OS):
  python3 todo.py init                                   # create ~/TODO.md if it's missing
  python3 todo.py list [--json]                          # open items, then parked ones, numbered
  python3 todo.py add "TEXT" ["TEXT" ...] [--park]       # add under the heading (or park it)
  python3 todo.py done "WORDS or NUMBER" [--undo]        # tick one item; cleared at the next popup
  python3 todo.py drop "WORDS or NUMBER"                 # take one item off the list outright
  python3 todo.py board                                  # the whole list on a localhost page

The avocado (macOS):
  python3 todo.py check                                  # macOS? installed? config, todo files found
  python3 todo.py preview --todo-file F [--section S]    # the items the avocado would read
  python3 todo.py install --todo-file F [--section S] [--times 10:00,14:00,18:00]
                          [--weekends] [--snooze 30] [--character avocado|PATH.json]
                          [--review "thu 18:30"|off] [--dry-run]
  python3 todo.py schedule on|off                        # pause or resume; keeps everything
  python3 todo.py run                                    # show the avocado now
  python3 todo.py uninstall [--all]                      # --all also deletes config.json
  python3 todo.py sync [--quiet]                         # bring the installed avocado up to this version

Every command first syncs: after a plugin update, the copy of the app the schedule runs is
refreshed from the plugin, so the popup never lags the plugin. The plugin's SessionStart hook
runs `sync --quiet` too, for people who update and never run a command.

Install makes a venv with pywebview in it, and the schedule runs the avocado with that venv's
Python, so this script itself needs only the standard library.

For tests: TODO_BUDDY_HOME, TODO_BUDDY_PLIST and TODO_BUDDY_LOGS move everything it writes.
"""
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_APP = os.path.normpath(os.path.join(HERE, "..", "app"))
sys.path.insert(0, SRC_APP)

import todolist  # noqa: E402

PLUGIN_JSON = os.path.normpath(os.path.join(HERE, "..", ".claude-plugin", "plugin.json"))

HOME_DIR = todolist.HOME_DIR
APP_DIR = os.path.join(HOME_DIR, "app")
VENV = os.path.join(HOME_DIR, "venv")
CONFIG = todolist.CONFIG_FILE
PLIST = os.environ.get("TODO_BUDDY_PLIST") or os.path.expanduser(
    "~/Library/LaunchAgents/com.stupendiff.todo-buddy.plist")
LABEL = os.path.basename(PLIST)[: -len(".plist")]
LOGS = os.environ.get("TODO_BUDDY_LOGS") or os.path.expanduser("~/Library/Logs/todo-buddy")
# The plugin cache path changes with every version, so the app is copied out of it.
APP_FILES = ["buddy.py", "todolist.py", "board.py", "avocado.json", "lottie_light.min.js"]
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

SLOT_TEXT = {
    "morning":   {"title": "Your day looks like",            "show": 5},
    "afternoon": {"title": "Important things to close",      "show": 3},
    "evening":   {"title": "Open today — to close tomorrow", "show": 6, "carry": True},
}


def domain():
    return f"gui/{os.getuid()}"


def launchctl(*args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def venv_python():
    return os.path.join(VENV, "bin", "python3")


def load_config():
    return todolist.load_config()


def save_config(cfg):
    os.makedirs(HOME_DIR, exist_ok=True)
    with open(CONFIG, "w") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


# ── The list ───────────────────────────────────────────────────────────────────


def cmd_init(_):
    path = todolist.todo_path()
    print(("Created %s" if todolist.init(path) else "Already there: %s") % path)


def cmd_list(a):
    path = todolist.todo_path()
    found = todolist.listed(path)
    if a.json:
        print(json.dumps({"todo_file": path, "section": todolist.section(),
                          "parked": todolist.parked(), "items": [
            {"n": it["n"], "text": it["full"], "section": it["section"],
             "parked": it.get("parked", False)} for it in found]},
            indent=2, ensure_ascii=False))
        return
    if not os.path.exists(path):
        print(f"No todo file at {path} yet. `add` or `init` creates it.")
        return
    if not found:
        print(f"Nothing open in {path}.")
    current = None
    for it in found:
        if it["section"] != current:
            current = it["section"]
            print((current or "(no heading)") + (" (parked, not for today)" if it.get("parked") else ""))
        print(f"  {it['n']}. {it['full']}")


def cmd_add(a):
    path = todolist.todo_path()
    if a.park:
        name = todolist.parked()
        if not name:
            sys.exit("Parking is off (\"parked\" is empty in config.json). Nothing added.")
        added, skipped = todolist.park(path, a.text, name)
        for t in added:
            print(f"Parked under ## {name} in {path}: {t}")
        for t in skipped:
            print(f"Already parked: {t}")
        if not added and not skipped:
            sys.exit("Nothing to add.")
        return
    name = todolist.section()
    added, skipped = todolist.add(path, a.text, name)
    where = f"under ## {name}" if name else "at the end"
    for t in added:
        print(f"Added {where} in {path}: {t}")
    for t in skipped:
        print(f"Already on the list: {t}")
    if not added and not skipped:
        sys.exit("Nothing to add.")


def cmd_done(a):
    path = todolist.todo_path()
    found = todolist.find(todolist.items(path, ticked=a.undo, exclude=todolist.parked()), a.query)
    state = "ticked" if a.undo else "open"
    if not found:
        print(f"No {state} item matches {a.query!r}. Nothing changed.")
        sys.exit(2)
    if len(found) > 1:
        print(f"{len(found)} {state} items match {a.query!r}. Nothing changed; say which:")
        for it in found:
            print(f"  - {it['full']}")
        sys.exit(2)
    it = found[0]
    if not todolist.set_done(path, it["line"], it["raw"], not a.undo):
        sys.exit("The file changed while reading it. Nothing changed; try again.")
    if a.undo:
        print(f"Unticked: {it['full']}")
    elif it["section"] == todolist.section() or not todolist.section():
        print(f"Ticked: {it['full']}. The avocado clears it at its next walk-in.")
    else:
        print(f"Ticked: {it['full']}. It's under ## {it['section']}, which the avocado doesn't "
              f"read, so it stays there ticked.")


def cmd_drop(a):
    path = todolist.todo_path()
    found = todolist.find(todolist.listed(path), a.query)
    if not found:
        print(f"No open or parked item matches {a.query!r}. Nothing changed.")
        sys.exit(2)
    if len(found) > 1:
        print(f"{len(found)} items match {a.query!r}. Nothing changed; say which:")
        for it in found:
            print(f"  {it['n']}. {it['full']}")
        sys.exit(2)
    it = found[0]
    if not todolist.drop(path, it):
        sys.exit("The file changed while reading it. Nothing changed; try again.")
    print(f"Dropped: {it['full']}. It's off the list, sub-items and all.")


def cmd_board(_):
    import board
    path = todolist.todo_path()
    todolist.init(path)
    try:
        url = board.launch(path, open_browser=platform.system() == "Darwin" or bool(os.environ.get("DISPLAY")))
    except RuntimeError as e:
        sys.exit(str(e))
    print(f"The board is open in your browser: {url}\n"
          f"It stops itself after {board.IDLE_MINUTES} minutes unused. Every change saves as it's made.")


# ── The avocado ────────────────────────────────────────────────────────────────


def todo_candidates():
    """TODO.md-like files in the home folder and up to 3 levels into ~/Documents."""
    home = os.path.expanduser("~")
    found = [os.path.join(home, n) for n in ("TODO.md", "todo.md") if
             os.path.isfile(os.path.join(home, n))]
    docs = os.path.join(home, "Documents")
    for root, dirs, files in os.walk(docs):
        depth = root[len(docs):].count(os.sep)
        dirs[:] = [] if depth >= 3 else [d for d in dirs
                                          if not d.startswith(".") and d != "node_modules"]
        found += [os.path.join(root, f) for f in files if f.lower() == "todo.md"]
    return sorted(set(os.path.realpath(p) for p in found))


def is_installed():
    return os.path.exists(PLIST) and os.path.exists(os.path.join(APP_DIR, "buddy.py"))


def cmd_check(_):
    out = {"macos": platform.system() == "Darwin", "macos_version": platform.mac_ver()[0],
           "python": sys.executable, "venv": os.path.exists(venv_python()),
           "installed": is_installed(), "plugin_version": plugin_version()}
    if out["installed"]:
        out["installed_version"] = installed_version()
    if out["installed"]:
        out["schedule_loaded"] = launchctl("print", f"{domain()}/{LABEL}").returncode == 0
    if os.path.exists(CONFIG):
        out["config"] = load_config()
    out["todo_file"] = todolist.todo_path()
    out["todo_file_exists"] = os.path.exists(out["todo_file"])
    out["todo_files_found"] = todo_candidates()
    print(json.dumps(out, indent=2, ensure_ascii=False))


def cmd_preview(a):
    path = os.path.expanduser(a.todo_file)
    if not os.path.exists(path):
        print(f"No file at {path}")
        return
    found = todolist.open_items(path, a.section)
    where = f"under '## {a.section}'" if a.section else "in the whole file"
    print(f"{len(found)} open items {where}:")
    for it in found:
        print(f"  - {it['text']}")
    if not found:
        print("Headings in the file:", ", ".join(todolist.headings(path)) or "none")


def parse_times(raw):
    times = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(\d{1,2}):(\d{2})$", part)
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            raise ValueError(f"Not a time: {part!r} (use HH:MM, 24-hour)")
        times.append(f"{int(m.group(1)):02d}:{int(m.group(2)):02d}")
    if not times:
        raise ValueError("At least one time is needed.")
    return sorted(set(times))


def build_slots(times, old_slots):
    old = {s["time"]: s for s in old_slots}
    slots, used = [], set()
    for t in sorted(times):
        if t in old:
            slots.append(old[t])
            used.add(old[t]["name"])
            continue
        hour = int(t.split(":")[0])
        base = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
        name, n = base, 2
        while name in used:
            name, n = f"{base}-{n}", n + 1
        used.add(name)
        slots.append({"name": name, "time": t, **SLOT_TEXT[base]})
    return slots


def parse_review(raw):
    """"thu 18:30" -> ("thu", "18:30"); "off" -> None. ValueError otherwise."""
    raw = " ".join(str(raw or "").lower().split())
    if raw in ("", "off", "none"):
        return None
    parts = raw.split(" ")
    if len(parts) != 2 or parts[0][:3] not in DAYS:
        raise ValueError(f'Not a review time: {raw!r} (a day and a time, like "thu 18:30", or off)')
    return parts[0][:3], parse_times(parts[1])[0]


def plist_xml(python, times, review=None):
    intervals = "\n".join(
        f"    <dict><key>Hour</key><integer>{int(t[:2])}</integer>"
        f"<key>Minute</key><integer>{int(t[3:])}</integer></dict>" for t in times)
    if review:
        # launchd counts weekdays from Sunday = 0.
        intervals += (f"\n    <dict><key>Weekday</key><integer>{(DAYS.index(review[0]) + 1) % 7}"
                      f"</integer><key>Hour</key><integer>{int(review[1][:2])}</integer>"
                      f"<key>Minute</key><integer>{int(review[1][3:])}</integer></dict>")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{python}</string>
    <string>{APP_DIR}/buddy.py</string>
  </array>
  <key>WorkingDirectory</key><string>{APP_DIR}</string>
  <key>StartCalendarInterval</key>
  <array>
{intervals}
  </array>
  <key>StandardOutPath</key><string>{LOGS}/out.log</string>
  <key>StandardErrorPath</key><string>{LOGS}/err.log</string>
</dict>
</plist>
"""


def character_ok(name):
    return name == "avocado" or (name.endswith(".json") and os.path.isfile(os.path.expanduser(name)))


def ensure_venv():
    """Create the venv and put pywebview in it. Returns an error message, or None."""
    if not os.path.exists(venv_python()):
        r = subprocess.run([sys.executable, "-m", "venv", VENV], capture_output=True, text=True)
        if r.returncode:
            return f"Could not create the venv at {VENV}:\n{(r.stdout + r.stderr).strip()}"
    if subprocess.run([venv_python(), "-c", "import webview"], capture_output=True).returncode:
        r = subprocess.run([venv_python(), "-m", "pip", "install", "--quiet", "pywebview"],
                           capture_output=True, text=True)
        if r.returncode:
            return ("Could not install pywebview into the venv (is the internet on?):\n"
                    + (r.stdout + r.stderr).strip()[-800:])
    return None


def cmd_install(a):
    if platform.system() != "Darwin":
        sys.exit("The avocado is Mac-only for now. The todo list itself still works.")
    old = load_config() if os.path.exists(CONFIG) else {}
    try:
        times = parse_times(a.times)
        review_raw = a.review if a.review is not None else old.get("review", "off")
        review = parse_review(review_raw)
    except ValueError as e:
        sys.exit(str(e))
    character = a.character or old.get("character", "avocado")
    if not character_ok(character):
        sys.exit(f"No character {character!r}. Use avocado, or the path to a Lottie .json file.")
    config = dict(old)
    config.update({
        "todo_file": a.todo_file,
        "section": a.section,
        "weekdays_only": not a.weekends,
        "snooze_minutes": a.snooze,
        "character": character,
        "slots": build_slots(times, old.get("slots", [])),
        "parked": old.get("parked", todolist.DEFAULT_PARKED),
        "review": f"{review[0]} {review[1]}" if review else "off",
        "paused": False,
    })
    plist = plist_xml(venv_python(), times, review)
    if a.dry_run:
        print(f"Would write {CONFIG}:\n{json.dumps(config, indent=2, ensure_ascii=False)}\n")
        print(f"Would {'reuse' if os.path.exists(venv_python()) else 'create'} the venv {VENV}"
              f" (with pywebview)")
        print(f"Would copy {SRC_APP} -> {APP_DIR}\nWould write {PLIST}:\n{plist}")
        return
    err = ensure_venv()
    if err:
        sys.exit(err)
    todolist.init(os.path.expanduser(a.todo_file))
    os.makedirs(APP_DIR, exist_ok=True)
    os.makedirs(LOGS, exist_ok=True)
    copy_app()
    save_config(config)
    os.makedirs(os.path.dirname(PLIST), exist_ok=True)
    with open(PLIST, "w") as f:
        f.write(plist)
    launchctl("bootout", f"{domain()}/{LABEL}")
    launchctl("enable", f"{domain()}/{LABEL}")
    r = launchctl("bootstrap", domain(), PLIST)
    if r.returncode:
        sys.exit(f"launchctl bootstrap failed: {r.stderr.strip()}")
    print(f"Installed. Runs at {', '.join(times)}"
          f"{' on weekdays' if config['weekdays_only'] else ' every day'}"
          + (f", and shows what's parked on {review[0].title()} at {review[1]}" if review else "")
          + f".\nConfig: {CONFIG}")


def cmd_schedule(a):
    if not is_installed():
        sys.exit("Not installed yet. Run install first.")
    cfg = load_config()
    if a.state == "off":
        launchctl("bootout", f"{domain()}/{LABEL}")
        launchctl("disable", f"{domain()}/{LABEL}")   # stays off after a restart too
        print("Schedule off. `run` still shows the avocado; `schedule on` brings the times back.")
    else:
        launchctl("enable", f"{domain()}/{LABEL}")
        launchctl("bootout", f"{domain()}/{LABEL}")
        r = launchctl("bootstrap", domain(), PLIST)
        if r.returncode:
            sys.exit(f"launchctl bootstrap failed: {r.stderr.strip()}")
        times = ", ".join(s["time"] for s in cfg.get("slots", []))
        print(f"Schedule on: {times}.")
    cfg["paused"] = a.state == "off"
    save_config(cfg)


def cmd_run(a):
    if platform.system() != "Darwin":
        sys.exit("The avocado is Mac-only for now. The todo list itself still works.")
    if not (os.path.exists(os.path.join(APP_DIR, "buddy.py")) and os.path.exists(venv_python())):
        sys.exit("The avocado isn't set up on this Mac yet. Run setup first.")
    if a.review and not todolist.parked_items(todolist.todo_path(), todolist.parked()):
        sys.exit("Nothing is parked, so there's nothing to review.")
    os.makedirs(LOGS, exist_ok=True)
    log = open(os.path.join(LOGS, "out.log"), "a")
    subprocess.Popen([venv_python(), os.path.join(APP_DIR, "buddy.py"),
                      "--review" if a.review else "--now"], cwd=APP_DIR,
                     stdout=log, stderr=log, start_new_session=True)
    print("The avocado is walking in at the bottom-left of the screen"
          + (" with what's parked." if a.review else "."))


# ── Keeping the installed copy current ─────────────────────────────────────────


def plugin_version():
    try:
        with open(PLUGIN_JSON) as f:
            return json.load(f).get("version", "")
    except (OSError, ValueError):
        return ""


def installed_version():
    try:
        with open(os.path.join(APP_DIR, "VERSION")) as f:
            return f.read().strip()
    except OSError:
        return ""


def copy_app():
    os.makedirs(APP_DIR, exist_ok=True)
    for name in APP_FILES:
        shutil.copy2(os.path.join(SRC_APP, name), os.path.join(APP_DIR, name))
    with open(os.path.join(APP_DIR, "VERSION"), "w") as f:
        f.write(plugin_version() + "\n")


def _newer(a, b):
    """Is version a newer than b? A missing b counts as older."""
    def key(v):
        return [int(x) if x.isdigit() else 0 for x in re.split(r"[.\-+]", v)]
    return bool(a) and (not b or key(a) > key(b))


def sync():
    """Bring the installed app up to this plugin's version. Returns a line to print, or "".

    Only ever moves forward, so an older copy of the plugin still in the cache can't undo a
    newer install. The schedule file is rewritten only when it would read differently, and the
    venv is left alone (it holds only pywebview).
    """
    if not is_installed():
        return ""
    have, mine = installed_version(), plugin_version()
    if not _newer(mine, have):
        return ""
    copy_app()
    cfg = load_config()
    try:
        times = [s["time"] for s in cfg.get("slots", [])] or ["10:00", "14:00", "18:00"]
        review = parse_review(cfg.get("review", "off"))
    except ValueError:
        review = None
    plist = plist_xml(venv_python(), times, review)
    try:
        with open(PLIST) as f:
            same = f.read() == plist
    except OSError:
        same = False
    if not same:
        with open(PLIST, "w") as f:
            f.write(plist)
        if not cfg.get("paused"):
            launchctl("bootout", f"{domain()}/{LABEL}")
            launchctl("bootstrap", domain(), PLIST)
    return f"Updated the installed avocado from {have or 'an older version'} to {mine}."


def cmd_sync(a):
    try:
        line = sync()
    except Exception as e:      # the hook must never get in the way of a session
        line = "" if a.quiet else f"Couldn't update the installed avocado: {e!r}"
    if line or not a.quiet:
        print(line or f"The installed avocado is current ({installed_version() or 'not installed'}).")


def cmd_uninstall(a):
    launchctl("bootout", f"{domain()}/{LABEL}")
    if load_config().get("paused"):
        launchctl("enable", f"{domain()}/{LABEL}")   # don't leave a 'disabled' entry behind
    if os.path.exists(PLIST):
        os.remove(PLIST)
    shutil.rmtree(APP_DIR, ignore_errors=True)
    shutil.rmtree(VENV, ignore_errors=True)
    if a.all:
        shutil.rmtree(HOME_DIR, ignore_errors=True)
    print("Removed the schedule, the app and its venv."
          + (" Config deleted too." if a.all else f" Config kept at {CONFIG}.")
          + " Your todo file stays as it is.")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init").set_defaults(fn=cmd_init)
    s = sub.add_parser("list")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_list)
    s = sub.add_parser("add")
    s.add_argument("text", nargs="+")
    s.add_argument("--park", action="store_true", help="set it down under the parked heading")
    s.set_defaults(fn=cmd_add)
    s = sub.add_parser("done")
    s.add_argument("query", help="the number from `list`, or words from the item")
    s.add_argument("--undo", action="store_true")
    s.set_defaults(fn=cmd_done)
    s = sub.add_parser("drop")
    s.add_argument("query", help="the number from `list`, or words from the item")
    s.set_defaults(fn=cmd_drop)
    sub.add_parser("board").set_defaults(fn=cmd_board)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    for name, fn in [("preview", cmd_preview), ("install", cmd_install)]:
        s = sub.add_parser(name)
        s.add_argument("--todo-file", required=True)
        s.add_argument("--section", default="Today")
        s.set_defaults(fn=fn)
        if name == "install":
            s.add_argument("--times", default="10:00,14:00,18:00")
            s.add_argument("--weekends", action="store_true")
            s.add_argument("--snooze", type=int, default=30)
            s.add_argument("--character", default=None)
            s.add_argument("--review", default=None, help='"thu 18:30", or off')
            s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("schedule")
    s.add_argument("state", choices=["on", "off"])
    s.set_defaults(fn=cmd_schedule)
    s = sub.add_parser("run")
    s.add_argument("--review", action="store_true", help="the weekly look at what's parked")
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("uninstall")
    s.add_argument("--all", action="store_true")
    s.set_defaults(fn=cmd_uninstall)
    s = sub.add_parser("sync")
    s.add_argument("--quiet", action="store_true", help="say nothing unless it updated")
    s.set_defaults(fn=cmd_sync)
    a = p.parse_args()
    if a.cmd not in ("sync", "uninstall", "install"):
        try:
            line = sync()
            if line:
                print(line, file=sys.stderr)    # stderr: `check` and `list --json` stay JSON
        except Exception:
            pass
    a.fn(a)


if __name__ == "__main__":
    main()
