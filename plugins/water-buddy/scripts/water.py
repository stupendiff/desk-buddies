"""Water buddy's commands: the goal, the drink log, and the glass that pops up. Driven by the skills.

The goal and the log (work without setup, on any OS):
  python3 water.py goal [--weight KG] [--activity low|some|lots] [--sex female|male]
                        [--extra pregnant|breastfeeding] [--vessel glass|bottle] [--vessel-ml N]
  python3 water.py log ML [--via chat]                   # log a drink, in ml
  python3 water.py log --undo                            # take back today's last drink
  python3 water.py today [--days 7] [--json]             # today against the goal, or a week

The glass (macOS):
  python3 water.py check                                 # macOS? installed? config, today
  python3 water.py sounds [--play NAME|PATH]             # the system sounds, or play one
  python3 water.py install [--goal-ml N | profile flags as for goal] [--vessel glass|bottle]
                           [--vessel-ml N] [--start 09:00] [--end 19:00] [--every 60]
                           [--weekdays-only | --every-day] [--snooze 15] [--sound Glass|PATH|none]
                           [--character glass|PATH.json] [--dry-run]
  python3 water.py schedule on|off                       # pause or resume; keeps everything
  python3 water.py run                                   # show the glass now
  python3 water.py uninstall [--all]                     # --all also deletes config and log

Install keeps anything it isn't told: a re-run with only --every 45 changes just that.
It makes a venv with pywebview in it, and the schedule runs the glass with that venv's
Python, so this script itself needs only the standard library.

For tests: WATER_BUDDY_HOME, WATER_BUDDY_PLIST and WATER_BUDDY_LOGS move everything it writes.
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

import waterlog as W  # noqa: E402

HOME_DIR = W.HOME_DIR
APP_DIR = os.path.join(HOME_DIR, "app")
VENV = os.path.join(HOME_DIR, "venv")
PLIST = os.environ.get("WATER_BUDDY_PLIST") or os.path.expanduser(
    "~/Library/LaunchAgents/com.stupendiff.water-buddy.plist")
LABEL = os.path.basename(PLIST)[: -len(".plist")]
LOGS = os.environ.get("WATER_BUDDY_LOGS") or os.path.expanduser("~/Library/Logs/water-buddy")
# The plugin cache path changes with every version, so the app is copied out of it.
APP_FILES = ["buddy.py", "waterlog.py", "glass.json", "lottie_light.min.js"]
SYSTEM_SOUNDS = "/System/Library/Sounds"


def domain():
    return f"gui/{os.getuid()}"


def launchctl(*args):
    return subprocess.run(["launchctl", *args], capture_output=True, text=True)


def venv_python():
    return os.path.join(VENV, "bin", "python3")


def is_installed():
    return os.path.exists(PLIST) and os.path.exists(os.path.join(APP_DIR, "buddy.py"))


def configured():
    return os.path.exists(W.CONFIG_FILE)


# ── The goal and the log ───────────────────────────────────────────────────────


def profile_from(a):
    return {k: v for k, v in {"weight_kg": a.weight, "activity": a.activity, "sex": a.sex,
                              "extra": a.extra}.items() if v is not None}


def vessel_from(a, cfg):
    vessel = a.vessel or cfg["vessel"]
    ml = a.vessel_ml or (cfg["vessel_ml"] if vessel == cfg["vessel"] else W.VESSEL_ML[vessel])
    return vessel, ml


def cmd_goal(a):
    cfg = W.load_config()
    p = profile_from(a)
    goal, lines = W.calc_goal(p.get("weight_kg"), p.get("activity", "low"), p.get("sex"),
                              p.get("extra"))
    cfg["vessel"], cfg["vessel_ml"] = vessel_from(a, cfg)
    for line in lines:
        print(line)
    print(f"That's about {W.in_vessels(goal, cfg)} of {cfg['vessel_ml']} ml.")


def status_line(t, cfg):
    s = (f"{W.litres(t['drank_ml'])} of {W.litres(t['goal_ml'])} today "
         f"({W.count(W.vessel_count(t['drank_ml'], cfg))} of {W.in_vessels(t['goal_ml'], cfg)})")
    if t["pace"] == "done":
        return s + ". Goal done."
    if t["pace"] == "behind":
        return s + f". About {W.in_vessels(t['behind_ml'], cfg)} behind a steady day."
    return s + ". On pace."


def cmd_log(a):
    cfg = W.load_config()
    if a.undo:
        e = W.undo_last_drink()
        print(f"Took back {e['ml']} ml from {e['ts'][11:16]}." if e else "No drink logged today.")
    else:
        if a.ml is None or not 0 < a.ml <= 3000:
            sys.exit("Give the amount in ml, between 1 and 3000.")
        W.drink(a.ml, cfg, via=a.via)
        print(f"Logged {a.ml} ml.")
    print(status_line(W.today(cfg), cfg))


def cmd_today(a):
    cfg = W.load_config()
    t = W.today(cfg)
    if a.days > 1:
        rows = W.history(cfg, a.days)
        if a.json:
            print(json.dumps({"today": t, "days": rows}, indent=2))
            return
        for r in rows:
            share = r["drank_ml"] / r["goal_ml"] if r["goal_ml"] else 0
            bar = "█" * min(10, round(share * 10)) + "·" * max(0, 10 - round(share * 10))
            print(f"{r['date']}  {bar}  {W.litres(r['drank_ml'])} / {W.litres(r['goal_ml'])}")
        met = sum(1 for r in rows if r["drank_ml"] >= r["goal_ml"])
        print(f"Goal met on {met} of {len(rows)} days.")
        return
    if a.json:
        print(json.dumps(t, indent=2))
        return
    print(status_line(t, cfg))
    if t["reminders"]:
        print(f"Reminders: {t['reminders']} shown, {t['snoozed']} snoozed, {t['skipped']} skipped or missed.")
    if t["done_for_today"]:
        print("Said done for today, so no more reminders until tomorrow.")


# ── The glass ──────────────────────────────────────────────────────────────────


def system_sounds():
    try:
        return sorted(f[:-5] for f in os.listdir(SYSTEM_SOUNDS) if f.endswith(".aiff"))
    except OSError:
        return []


def sound_ok(name):
    return (name.lower() == "none" or name in system_sounds()
            or os.path.isfile(os.path.expanduser(name)))


def sound_path(name):
    p = os.path.expanduser(name)
    return p if os.path.isfile(p) else os.path.join(SYSTEM_SOUNDS, f"{name}.aiff")


def cmd_sounds(a):
    if a.play:
        if not sound_ok(a.play) or a.play.lower() == "none":
            sys.exit(f"No sound {a.play!r}. Pick one of: {', '.join(system_sounds())}, or a file path.")
        subprocess.run(["afplay", sound_path(a.play)])
        print(f"Played {a.play}.")
        return
    print(", ".join(system_sounds()) or "No system sounds found.")


def cmd_check(_):
    out = {"macos": platform.system() == "Darwin", "macos_version": platform.mac_ver()[0],
           "python": sys.executable, "venv": os.path.exists(venv_python()),
           "installed": is_installed(), "configured": configured()}
    if out["installed"]:
        out["schedule_loaded"] = launchctl("print", f"{domain()}/{LABEL}").returncode == 0
    if configured():
        cfg = W.load_config()
        out["config"] = cfg
        out["run_times"] = W.run_times(cfg["start"], cfg["end"], cfg["every_minutes"])
        out["today"] = W.today(cfg)
    print(json.dumps(out, indent=2, ensure_ascii=False))


def parse_time(raw):
    m = re.match(r"^(\d{1,2}):(\d{2})$", raw.strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError(f"Not a time: {raw!r} (use HH:MM, 24-hour)")
    return f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"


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


def character_ok(name):
    return name == "glass" or (name.endswith(".json") and os.path.isfile(os.path.expanduser(name)))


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


def new_config(a):
    """The saved config with this install's flags on top. Raises ValueError on a bad flag."""
    cfg = W.load_config()
    p = profile_from(a)
    if a.goal_ml:
        if not W.GOAL_MIN // 2 <= a.goal_ml <= 6000:
            raise ValueError(f"A goal of {a.goal_ml} ml looks off. Give it in ml, like 2500.")
        cfg["goal_ml"], cfg["profile"] = a.goal_ml, {**p, "set_by_hand": True}
    elif p:
        cfg["goal_ml"], _ = W.calc_goal(p.get("weight_kg"), p.get("activity", "low"),
                                        p.get("sex"), p.get("extra"))
        cfg["profile"] = p
    cfg["vessel"], cfg["vessel_ml"] = vessel_from(a, cfg)
    for key, val in [("start", a.start), ("end", a.end)]:
        if val:
            cfg[key] = parse_time(val)
    for key, val in [("every_minutes", a.every), ("snooze_minutes", a.snooze)]:
        if val is not None:
            cfg[key] = val
    if a.weekdays_only or a.every_day:
        cfg["weekdays_only"] = bool(a.weekdays_only)
    if a.sound:
        if not sound_ok(a.sound):
            raise ValueError(f"No sound {a.sound!r}. Pick one of: {', '.join(system_sounds())}, "
                             "a file path, or none.")
        cfg["sound"] = a.sound
    if a.character:
        if not character_ok(a.character):
            raise ValueError(f"No character {a.character!r}. Use glass, or the path to a Lottie .json.")
        cfg["character"] = a.character
    cfg["paused"] = False
    W.run_times(cfg["start"], cfg["end"], cfg["every_minutes"])  # raises on a bad window
    return cfg


def cmd_install(a):
    if platform.system() != "Darwin":
        sys.exit("The glass is Mac-only for now. Logging with `log` and `today` still works.")
    try:
        cfg = new_config(a)
    except ValueError as e:
        sys.exit(str(e))
    times = W.run_times(cfg["start"], cfg["end"], cfg["every_minutes"])
    plist = plist_xml(venv_python(), times)
    if a.dry_run:
        print(f"Would write {W.CONFIG_FILE}:\n{json.dumps(cfg, indent=2, ensure_ascii=False)}\n")
        print(f"Would {'reuse' if os.path.exists(venv_python()) else 'create'} the venv {VENV}"
              f" (with pywebview)")
        print(f"Would copy {SRC_APP} -> {APP_DIR}")
        print(f"Would write {PLIST}, running at {', '.join(times)}")
        return
    err = ensure_venv()
    if err:
        sys.exit(err)
    os.makedirs(APP_DIR, exist_ok=True)
    os.makedirs(LOGS, exist_ok=True)
    for name in APP_FILES:
        shutil.copy2(os.path.join(SRC_APP, name), os.path.join(APP_DIR, name))
    W.save_config(cfg)
    os.makedirs(os.path.dirname(PLIST), exist_ok=True)
    with open(PLIST, "w") as f:
        f.write(plist)
    launchctl("bootout", f"{domain()}/{LABEL}")
    launchctl("enable", f"{domain()}/{LABEL}")
    r = launchctl("bootstrap", domain(), PLIST)
    if r.returncode:
        sys.exit(f"launchctl bootstrap failed: {r.stderr.strip()}")
    print(f"Installed. Goal {W.litres(cfg['goal_ml'])} a day "
          f"(about {W.in_vessels(cfg['goal_ml'], cfg)}). Checks in every {cfg['every_minutes']} min "
          f"from {cfg['start']} to {cfg['end']}"
          f"{' on weekdays' if cfg['weekdays_only'] else ', every day'}.\nConfig: {W.CONFIG_FILE}")


def cmd_schedule(a):
    if not is_installed():
        sys.exit("Not installed yet. Run install first.")
    cfg = W.load_config()
    if a.state == "off":
        launchctl("bootout", f"{domain()}/{LABEL}")
        launchctl("disable", f"{domain()}/{LABEL}")   # stays off after a restart too
        print("Schedule off. `run` still shows the glass; `schedule on` brings it back.")
    else:
        launchctl("enable", f"{domain()}/{LABEL}")
        launchctl("bootout", f"{domain()}/{LABEL}")
        r = launchctl("bootstrap", domain(), PLIST)
        if r.returncode:
            sys.exit(f"launchctl bootstrap failed: {r.stderr.strip()}")
        print(f"Schedule on: every {cfg['every_minutes']} min from {cfg['start']} to {cfg['end']}.")
    cfg["paused"] = a.state == "off"
    W.save_config(cfg)


def cmd_run(_):
    if platform.system() != "Darwin":
        sys.exit("The glass is Mac-only for now. Logging with `log` and `today` still works.")
    if not (os.path.exists(os.path.join(APP_DIR, "buddy.py")) and os.path.exists(venv_python())):
        sys.exit("The glass isn't set up on this Mac yet. Run setup first.")
    os.makedirs(LOGS, exist_ok=True)
    log = open(os.path.join(LOGS, "out.log"), "a")
    subprocess.Popen([venv_python(), os.path.join(APP_DIR, "buddy.py"), "--now"], cwd=APP_DIR,
                     stdout=log, stderr=log, start_new_session=True)
    print("The glass is popping up at the bottom-right of the screen.")


def cmd_uninstall(a):
    launchctl("bootout", f"{domain()}/{LABEL}")
    if W.load_config().get("paused"):
        launchctl("enable", f"{domain()}/{LABEL}")   # don't leave a 'disabled' entry behind
    if os.path.exists(PLIST):
        os.remove(PLIST)
    shutil.rmtree(APP_DIR, ignore_errors=True)
    shutil.rmtree(VENV, ignore_errors=True)
    if a.all:
        shutil.rmtree(HOME_DIR, ignore_errors=True)
    print("Removed the schedule, the app and its venv."
          + (" Config and drink log deleted too." if a.all
             else f" Config and drink log kept in {HOME_DIR}."))


def add_profile_flags(s):
    s.add_argument("--weight", type=float, help="kg")
    s.add_argument("--activity", choices=list(W.ACTIVITY_ML))
    s.add_argument("--sex", choices=["female", "male"])
    s.add_argument("--extra", choices=list(W.EXTRA_ML))
    s.add_argument("--vessel", choices=list(W.VESSEL_ML))
    s.add_argument("--vessel-ml", type=int)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("goal")
    add_profile_flags(s)
    s.set_defaults(fn=cmd_goal)
    s = sub.add_parser("log")
    s.add_argument("ml", nargs="?", type=int)
    s.add_argument("--via", default="chat")
    s.add_argument("--undo", action="store_true")
    s.set_defaults(fn=cmd_log)
    s = sub.add_parser("today")
    s.add_argument("--days", type=int, default=1)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_today)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    s = sub.add_parser("sounds")
    s.add_argument("--play")
    s.set_defaults(fn=cmd_sounds)
    s = sub.add_parser("install")
    add_profile_flags(s)
    s.add_argument("--goal-ml", type=int)
    s.add_argument("--start")
    s.add_argument("--end")
    s.add_argument("--every", type=int)
    days = s.add_mutually_exclusive_group()
    days.add_argument("--weekdays-only", action="store_true")
    days.add_argument("--every-day", action="store_true")
    s.add_argument("--snooze", type=int)
    s.add_argument("--sound")
    s.add_argument("--character")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(fn=cmd_install)
    s = sub.add_parser("schedule")
    s.add_argument("state", choices=["on", "off"])
    s.set_defaults(fn=cmd_schedule)
    sub.add_parser("run").set_defaults(fn=cmd_run)
    s = sub.add_parser("uninstall")
    s.add_argument("--all", action="store_true")
    s.set_defaults(fn=cmd_uninstall)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
