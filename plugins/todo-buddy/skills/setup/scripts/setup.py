"""Install, change or remove todo-buddy on this Mac. Driven by the setup skill.

  python3 setup.py check                              # macOS? pywebview importable? what's installed?
  python3 setup.py preview --todo-file F [--section S] # the items the avocado would read
  python3 setup.py install --todo-file F [--section S] [--times 10:00,14:00,18:00]
                           [--weekends] [--snooze 30] [--dry-run]
  python3 setup.py test [slot]                        # show the avocado now
  python3 setup.py uninstall [--all]                  # --all also deletes config.json

Run it with the Python that has pywebview: the schedule uses that same interpreter.
"""
import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile

LABEL = "com.stupendiff.todo-buddy"
HOME_DIR = os.path.expanduser("~/Library/Application Support/todo-buddy")
APP_DIR = os.path.join(HOME_DIR, "app")
CONFIG = os.path.join(HOME_DIR, "config.json")
PLIST = os.path.expanduser(f"~/Library/LaunchAgents/{LABEL}.plist")
LOGS = os.path.expanduser("~/Library/Logs/todo-buddy")
# The plugin cache path changes with every version, so the app is copied out of it.
SRC_APP = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "app"))
APP_FILES = ["buddy.py", "avocado.json", "lottie_light.min.js"]

SLOT_TEXT = {
    "morning":   {"title": "Your day looks like",            "show": 5},
    "afternoon": {"title": "Important things to close",      "show": 3},
    "evening":   {"title": "Open today — to close tomorrow", "show": 6, "carry": True},
}


def domain():
    return f"gui/{os.getuid()}"


def load_buddy(config_path):
    os.environ["TODO_BUDDY_CONFIG"] = config_path
    spec = importlib.util.spec_from_file_location("buddy", os.path.join(SRC_APP, "buddy.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cmd_check(_):
    out = {"macos": platform.system() == "Darwin", "macos_version": platform.mac_ver()[0],
           "python": sys.executable}
    try:
        import webview  # noqa: F401
        out["pywebview"] = True
    except ImportError:
        out["pywebview"] = False
        out["install_with"] = f"{sys.executable} -m pip install pywebview"
    out["installed"] = os.path.exists(PLIST)
    if os.path.exists(CONFIG):
        with open(CONFIG) as f:
            out["config"] = json.load(f)
    print(json.dumps(out, indent=2, ensure_ascii=False))


def cmd_preview(a):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"todo_file": a.todo_file, "section": a.section}, f)
    items = load_buddy(f.name).read_todos()
    os.unlink(f.name)
    path = os.path.expanduser(a.todo_file)
    if not os.path.exists(path):
        print(f"No file at {path}")
        return
    where = f"under '## {a.section}'" if a.section else "in the whole file"
    print(f"{len(items)} open items {where}:")
    for t in items:
        print(f"  - {t}")
    if not items:
        headings = [l[3:].strip() for l in open(path).read().splitlines() if l.startswith("## ")]
        print("Headings in the file:", ", ".join(headings) or "none")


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


def plist_xml(python, times):
    intervals = "\n".join(
        f"    <dict><key>Hour</key><integer>{int(t[:2])}</integer>"
        f"<key>Minute</key><integer>{int(t[3:])}</integer></dict>" for t in times)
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


def cmd_install(a):
    times = sorted(t.strip().zfill(5) for t in a.times.split(",") if t.strip())
    old = {}
    if os.path.exists(CONFIG):
        with open(CONFIG) as f:
            old = json.load(f)
    config = {
        "todo_file": a.todo_file,
        "section": a.section,
        "weekdays_only": not a.weekends,
        "snooze_minutes": a.snooze,
        "slots": build_slots(times, old.get("slots", [])),
    }
    plist = plist_xml(sys.executable, times)
    if a.dry_run:
        print(f"Would write {CONFIG}:\n{json.dumps(config, indent=2, ensure_ascii=False)}\n")
        print(f"Would copy {SRC_APP} -> {APP_DIR}\nWould write {PLIST}:\n{plist}")
        return
    os.makedirs(APP_DIR, exist_ok=True)
    os.makedirs(LOGS, exist_ok=True)
    for name in APP_FILES:
        shutil.copy2(os.path.join(SRC_APP, name), os.path.join(APP_DIR, name))
    with open(CONFIG, "w") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    with open(PLIST, "w") as f:
        f.write(plist)
    subprocess.run(["launchctl", "bootout", f"{domain()}/{LABEL}"], capture_output=True)
    r = subprocess.run(["launchctl", "bootstrap", domain(), PLIST], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"launchctl bootstrap failed: {r.stderr.strip()}")
    print(f"Installed. Runs at {', '.join(times)}"
          f"{' on weekdays' if config['weekdays_only'] else ' every day'}.\nConfig: {CONFIG}")


def cmd_test(a):
    if not os.path.exists(os.path.join(APP_DIR, "buddy.py")):
        sys.exit("Not installed yet. Run install first.")
    args = [sys.executable, os.path.join(APP_DIR, "buddy.py")]
    if a.slot:
        args.append(a.slot)
    else:
        with open(CONFIG) as f:
            args.append(json.load(f)["slots"][0]["name"])  # a slot name skips the weekend check
    log = open(os.path.join(LOGS, "out.log"), "a")
    subprocess.Popen(args, cwd=APP_DIR, stdout=log, stderr=log, start_new_session=True)
    print("The avocado is walking in at the bottom-left of the screen.")


def cmd_uninstall(a):
    subprocess.run(["launchctl", "bootout", f"{domain()}/{LABEL}"], capture_output=True)
    if os.path.exists(PLIST):
        os.remove(PLIST)
    shutil.rmtree(APP_DIR, ignore_errors=True)
    if a.all:
        shutil.rmtree(HOME_DIR, ignore_errors=True)
    print("Removed the schedule and the app." + (" Config deleted too." if a.all else f" Config kept at {CONFIG}."))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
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
            s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("test")
    s.add_argument("slot", nargs="?")
    s.set_defaults(fn=cmd_test)
    s = sub.add_parser("uninstall")
    s.add_argument("--all", action="store_true")
    s.set_defaults(fn=cmd_uninstall)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
