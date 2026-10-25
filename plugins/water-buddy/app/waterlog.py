"""Water buddy's brain: the config, the daily goal, the drink log, and when to show up.

The log is one JSON object per line in log.jsonl: a drink is {"ts", "ml", "goal", "via"},
anything else the popup saw is {"ts", "event"} (shown, snooze, skip, missed, done_for_today).
Days are local calendar days.

Used by buddy.py (the popup) and by the plugin's scripts/water.py (the commands).
Stdlib only, so the commands run without the buddy's venv.
"""
import json
import os
from datetime import date, datetime, timedelta

HOME_DIR = os.environ.get("WATER_BUDDY_HOME") or os.path.expanduser(
    "~/Library/Application Support/water-buddy")
CONFIG_FILE = os.path.join(HOME_DIR, "config.json")
LOG_FILE = os.path.join(HOME_DIR, "log.jsonl")

DEFAULTS = {
    "goal_ml": 2200,
    "profile": {},               # what setup asked, kept so a re-run can show the working
    "vessel": "glass",           # glass | bottle
    "vessel_ml": 250,
    "start": "09:00",
    "end": "19:00",
    "every_minutes": 60,
    "weekdays_only": False,
    "snooze_minutes": 15,
    "sound": "Glass",            # a macOS system sound, a path to an audio file, or "none"
    "character": "glass",        # or the path to a Lottie .json
    "skip_when_locked": True,
    "auto_hide_minutes": 10,     # unanswered for this long: it leaves, logged as missed
    "paused": False,
}

VESSEL_ML = {"glass": 250, "bottle": 750}

# Drinks, per day. Weight-based when we have it; otherwise EFSA's adequate intake.
ML_PER_KG = 33
ACTIVITY_ML = {"low": 0, "some": 350, "lots": 700}
NO_WEIGHT_ML = {"female": 2000, "male": 2500, None: 2200}
EXTRA_ML = {"pregnant": 300, "breastfeeding": 700}
GOAL_MIN, GOAL_MAX = 1500, 4000


def load_config():
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        with open(CONFIG_FILE) as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    os.makedirs(HOME_DIR, exist_ok=True)
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, CONFIG_FILE)


# ── The goal ───────────────────────────────────────────────────────────────────


def calc_goal(weight_kg=None, activity="low", sex=None, extra=None):
    """(goal in ml, the working as lines) for a day's drinks."""
    lines = []
    if weight_kg:
        ml = round(weight_kg * ML_PER_KG)
        lines.append(f"{weight_kg:g} kg × {ML_PER_KG} ml = {ml} ml")
    else:
        ml = NO_WEIGHT_ML.get(sex, NO_WEIGHT_ML[None])
        lines.append(f"No weight given: {ml} ml, the everyday adequate intake"
                     + (f" for a {sex}" if sex else ""))
    add = ACTIVITY_ML.get(activity or "low", 0)
    if add:
        ml += add
        lines.append(f"+ {add} ml for {'some' if activity == 'some' else 'a lot of'} activity")
    if extra in EXTRA_ML:
        ml += EXTRA_ML[extra]
        lines.append(f"+ {EXTRA_ML[extra]} ml while {extra}")
    clamped = min(GOAL_MAX, max(GOAL_MIN, ml))
    if clamped != ml:
        lines.append(f"Kept within {GOAL_MIN}–{GOAL_MAX} ml")
    goal = int(round(clamped / 100.0) * 100)
    lines.append(f"= {goal} ml a day")
    return goal, lines


# ── Amounts ────────────────────────────────────────────────────────────────────

FRACTIONS = {0.25: "¼", 0.5: "½", 0.75: "¾"}


def count(n):
    whole, frac = int(n), round(n - int(n), 2)
    if frac in FRACTIONS:
        return (str(whole) if whole else "") + FRACTIONS[frac]
    return f"{n:g}"


def vessel_count(ml, cfg):
    """ml as a number of glasses or bottles, to the nearest half glass or quarter bottle."""
    step = 0.25 if cfg["vessel"] == "bottle" else 0.5
    return round(ml / cfg["vessel_ml"] / step) * step


def in_vessels(ml, cfg):
    n = vessel_count(ml, cfg)
    unit = cfg["vessel"] if 0 < n <= 1 else cfg["vessel"] + ("es" if cfg["vessel"] == "glass" else "s")
    return f"{count(n)} {unit}"


def litres(ml):
    return f"{ml / 1000:.1f} L"


def servings(cfg):
    """The amounts the popup offers, first one the main button."""
    v = cfg["vessel_ml"]
    if cfg["vessel"] == "bottle":
        return [{"label": "¼ bottle", "ml": round(v / 4)},
                {"label": "½", "ml": round(v / 2)},
                {"label": "1 bottle", "ml": v}]
    return [{"label": "1 glass", "ml": v},
            {"label": "½", "ml": round(v / 2)},
            {"label": "2", "ml": v * 2}]


# ── The log ────────────────────────────────────────────────────────────────────


def _now():
    return datetime.now().replace(microsecond=0)


def append(entry, when=None):
    os.makedirs(HOME_DIR, exist_ok=True)
    entry = {"ts": (when or _now()).isoformat(), **entry}
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def drink(ml, cfg, via="popup", when=None):
    return append({"ml": int(ml), "goal": cfg["goal_ml"], "via": via}, when)


def event(name, when=None):
    return append({"event": name}, when)


def entries(day=None):
    """Log entries, oldest first; only `day`'s if given. Bad lines are skipped."""
    out = []
    try:
        with open(LOG_FILE) as f:
            for line in f:
                try:
                    e = json.loads(line)
                    ts = datetime.fromisoformat(e["ts"])
                except (ValueError, KeyError, TypeError):
                    continue
                if day is None or ts.date() == day:
                    e["_ts"] = ts
                    out.append(e)
    except OSError:
        pass
    return out


def undo_last_drink(day=None):
    """Remove the day's last drink from the log. Returns it, or None."""
    day = day or date.today()
    try:
        with open(LOG_FILE) as f:
            lines = f.readlines()
    except OSError:
        return None
    for i in range(len(lines) - 1, -1, -1):
        try:
            e = json.loads(lines[i])
            if "ml" in e and datetime.fromisoformat(e["ts"]).date() == day:
                break
        except (ValueError, KeyError, TypeError):
            continue
    else:
        return None
    del lines[i]
    tmp = LOG_FILE + ".tmp"
    with open(tmp, "w") as f:
        f.writelines(lines)
    os.replace(tmp, LOG_FILE)
    return e


# ── Today ──────────────────────────────────────────────────────────────────────


def _at(day, hhmm):
    h, m = map(int, hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m)


def expected_by(now, cfg):
    """How much a steady day would have had by now: the goal spread over start to end."""
    start, end = _at(now.date(), cfg["start"]), _at(now.date(), cfg["end"])
    if end <= start:
        return cfg["goal_ml"]
    share = (now - start).total_seconds() / (end - start).total_seconds()
    return round(cfg["goal_ml"] * min(1.0, max(0.0, share)))


def today(cfg, now=None):
    now = now or _now()
    day = entries(now.date())
    drinks = [e for e in day if "ml" in e]
    drank = sum(e["ml"] for e in drinks)
    expected = expected_by(now, cfg)
    behind = max(0, expected - drank)
    if drank >= cfg["goal_ml"]:
        pace = "done"
    elif behind < cfg["vessel_ml"] / 2:
        pace = "on pace"
    else:
        pace = "behind"
    return {
        "date": now.date().isoformat(),
        "drank_ml": drank,
        "goal_ml": cfg["goal_ml"],
        "left_ml": max(0, cfg["goal_ml"] - drank),
        "expected_ml": expected,
        "behind_ml": behind,
        "pace": pace,
        "drinks": len(drinks),
        "last_drink": drinks[-1]["_ts"].isoformat() if drinks else None,
        "done_for_today": any(e.get("event") == "done_for_today" for e in day),
        "reminders": sum(1 for e in day if e.get("event") == "shown"),
        "snoozed": sum(1 for e in day if e.get("event") == "snooze"),
        "skipped": sum(1 for e in day if e.get("event") in ("skip", "missed")),
    }


def history(cfg, days=7, now=None):
    """Drank vs goal for the last `days` days, oldest first."""
    now = now or _now()
    by_day = {}
    for e in entries():
        if "ml" in e:
            d = by_day.setdefault(e["_ts"].date(), {"drank_ml": 0, "goal_ml": e.get("goal")})
            d["drank_ml"] += e["ml"]
            d["goal_ml"] = e.get("goal") or d["goal_ml"]
    out = []
    for i in range(days - 1, -1, -1):
        d = now.date() - timedelta(days=i)
        row = by_day.get(d, {"drank_ml": 0, "goal_ml": None})
        out.append({"date": d.isoformat(), "drank_ml": row["drank_ml"],
                    "goal_ml": row["goal_ml"] or cfg["goal_ml"]})
    return out


# ── When to show up ────────────────────────────────────────────────────────────


def run_times(start, end, every):
    """The schedule: from start to end (both included when they land), every `every` min."""
    t, stop, out = _at(date.today(), start), _at(date.today(), end), []
    if every < 15:
        raise ValueError("Every 15 minutes at the most.")
    if stop <= t:
        raise ValueError("The end time has to be after the start time.")
    while t <= stop:
        out.append(t.strftime("%H:%M"))
        t += timedelta(minutes=every)
    return out


def should_show(cfg, now=None):
    """(show?, why not) for a scheduled run. A run from the commands always shows."""
    now = now or _now()
    if cfg.get("weekdays_only") and now.weekday() >= 5:
        return False, "weekend"
    hhmm = now.strftime("%H:%M")
    if not cfg["start"] <= hhmm <= _plus(cfg["end"], 10):   # launchd can run a few min late
        return False, "outside hours"
    t = today(cfg, now)
    if t["done_for_today"]:
        return False, "done for today"
    if t["pace"] == "done":
        return False, "goal reached"
    if t["last_drink"]:
        since = (now - datetime.fromisoformat(t["last_drink"])).total_seconds() / 60
        if since < cfg["every_minutes"] / 2:
            return False, f"drank {int(since)} min ago"
    return True, ""


def _plus(hhmm, minutes):
    t = _at(date.today(), hhmm) + timedelta(minutes=minutes)
    return "23:59" if t.date() != date.today() else t.strftime("%H:%M")
