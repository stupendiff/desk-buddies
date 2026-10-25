"""Tests for the goal, the drink log, when the glass shows up, and the commands around them.

Stdlib unittest, no GUI imports, temp dirs only (nothing is scheduled or installed):

    python3 -m unittest discover plugins/water-buddy/tests

The ones that matter most: the goal comes out the same for the same answers, a scheduled
run stays away when it should, and a re-install changes only what it was told to.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(ROOT, "scripts", "water.py")

# Keep any real config and log out of it, before waterlog reads the environment.
_SANDBOX = tempfile.mkdtemp()
os.environ["WATER_BUDDY_HOME"] = _SANDBOX
os.environ["WATER_BUDDY_PLIST"] = os.path.join(_SANDBOX, "test.water-buddy.plist")
os.environ["WATER_BUDDY_LOGS"] = os.path.join(_SANDBOX, "logs")
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import waterlog as W  # noqa: E402

DAY = datetime(2026, 10, 21)   # a Wednesday


def at(hhmm, day=DAY):
    h, m = map(int, hhmm.split(":"))
    return day.replace(hour=h, minute=m)


def cli(*args):
    return subprocess.run([sys.executable, CLI, *args], capture_output=True, text=True,
                          env=os.environ)


class Fresh(unittest.TestCase):
    def setUp(self):
        for f in (W.CONFIG_FILE, W.LOG_FILE):
            if os.path.exists(f):
                os.remove(f)
        self.cfg = W.load_config()


class Goal(unittest.TestCase):
    def test_weight_and_activity(self):
        goal, lines = W.calc_goal(72, "some")
        self.assertEqual(goal, 2700)          # 72 × 33 = 2376, + 350, to the nearest 100
        self.assertEqual(lines[-1], "= 2700 ml a day")

    def test_without_weight(self):
        self.assertEqual(W.calc_goal(None, "low", "female")[0], 2000)
        self.assertEqual(W.calc_goal(None, "low", "male")[0], 2500)
        self.assertEqual(W.calc_goal(None, "low")[0], 2200)

    def test_extra(self):
        self.assertEqual(W.calc_goal(60, "low", extra="breastfeeding")[0], 2700)  # 1980 + 700

    def test_kept_in_range(self):
        self.assertEqual(W.calc_goal(30, "low")[0], W.GOAL_MIN)
        goal, lines = W.calc_goal(140, "lots")
        self.assertEqual(goal, W.GOAL_MAX)
        self.assertIn("Kept within", " ".join(lines))


class Amounts(unittest.TestCase):
    def test_glasses(self):
        cfg = {"vessel": "glass", "vessel_ml": 250}
        self.assertEqual(W.in_vessels(2300, cfg), "9 glasses")
        self.assertEqual(W.in_vessels(250, cfg), "1 glass")
        self.assertEqual(W.in_vessels(125, cfg), "½ glass")
        self.assertEqual(W.in_vessels(1375, cfg), "5½ glasses")

    def test_bottles(self):
        cfg = {"vessel": "bottle", "vessel_ml": 750}
        self.assertEqual(W.in_vessels(2700, cfg), "3½ bottles")
        self.assertEqual(W.in_vessels(190, cfg), "¼ bottle")
        self.assertEqual([s["ml"] for s in W.servings(cfg)], [188, 375, 750])

    def test_glass_servings_main_first(self):
        s = W.servings({"vessel": "glass", "vessel_ml": 300})
        self.assertEqual(s[0], {"label": "1 glass", "ml": 300})


class Log(Fresh):
    def test_today_adds_up_only_today(self):
        W.drink(250, self.cfg, when=at("09:30"))
        W.drink(500, self.cfg, when=at("11:00"))
        W.drink(999, self.cfg, when=at("11:00", DAY - timedelta(days=1)))
        W.event("shown", when=at("11:00"))
        t = W.today(self.cfg, now=at("12:00"))
        self.assertEqual((t["drank_ml"], t["drinks"], t["reminders"]), (750, 2, 1))

    def test_bad_lines_skipped(self):
        W.drink(250, self.cfg, when=at("09:30"))
        with open(W.LOG_FILE, "a") as f:
            f.write("not json\n{\"ml\": 5}\n")
        self.assertEqual(W.today(self.cfg, now=at("10:00"))["drank_ml"], 250)

    def test_undo_takes_only_todays_last_drink(self):
        W.drink(100, self.cfg, when=at("09:00", DAY - timedelta(days=1)))
        W.drink(250, self.cfg, when=at("09:30"))
        W.event("shown", when=at("10:00"))
        W.drink(500, self.cfg, when=at("10:01"))
        self.assertEqual(W.undo_last_drink(DAY.date())["ml"], 500)
        self.assertEqual(W.undo_last_drink(DAY.date())["ml"], 250)
        self.assertIsNone(W.undo_last_drink(DAY.date()))
        self.assertEqual(len(W.entries()), 2)   # yesterday's drink and the event stay

    def test_pace(self):
        # 2200 over 09:00–19:00: by 14:00 a steady day has 1100.
        W.drink(1000, self.cfg, when=at("13:00"))
        self.assertEqual(W.today(self.cfg, now=at("14:00"))["pace"], "on pace")
        self.assertEqual(W.today(self.cfg, now=at("17:00"))["pace"], "behind")
        W.drink(1200, self.cfg, when=at("17:00"))
        self.assertEqual(W.today(self.cfg, now=at("17:01"))["pace"], "done")

    def test_history_keeps_the_goal_of_the_day(self):
        W.drink(2000, {**self.cfg, "goal_ml": 2000}, when=at("10:00", DAY - timedelta(days=1)))
        rows = W.history(self.cfg, days=2, now=at("10:00"))
        self.assertEqual(rows[0], {"date": "2026-10-20", "drank_ml": 2000, "goal_ml": 2000})
        self.assertEqual(rows[1]["goal_ml"], self.cfg["goal_ml"])


class WhenToShow(Fresh):
    def test_run_times(self):
        self.assertEqual(W.run_times("09:00", "12:00", 60), ["09:00", "10:00", "11:00", "12:00"])
        self.assertEqual(W.run_times("09:00", "10:00", 45), ["09:00", "09:45"])
        with self.assertRaises(ValueError):
            W.run_times("19:00", "09:00", 60)
        with self.assertRaises(ValueError):
            W.run_times("09:00", "19:00", 5)

    def test_shows_in_hours(self):
        self.assertEqual(W.should_show(self.cfg, at("10:00")), (True, ""))

    def test_outside_hours(self):
        self.assertFalse(W.should_show(self.cfg, at("08:59"))[0])
        self.assertTrue(W.should_show(self.cfg, at("19:05"))[0])   # a late launchd run
        self.assertEqual(W.should_show(self.cfg, at("22:00"))[1], "outside hours")

    def test_weekends(self):
        saturday = DAY + timedelta(days=3)
        self.assertTrue(W.should_show(self.cfg, at("10:00", saturday))[0])
        cfg = {**self.cfg, "weekdays_only": True}
        self.assertEqual(W.should_show(cfg, at("10:00", saturday))[1], "weekend")

    def test_goal_reached(self):
        W.drink(self.cfg["goal_ml"], self.cfg, when=at("09:30"))
        self.assertEqual(W.should_show(self.cfg, at("15:00"))[1], "goal reached")

    def test_done_for_today(self):
        W.event("done_for_today", when=at("11:00"))
        self.assertEqual(W.should_show(self.cfg, at("12:00"))[1], "done for today")
        self.assertTrue(W.should_show(self.cfg, at("12:00", DAY + timedelta(days=1)))[0])

    def test_just_drank(self):
        W.drink(250, self.cfg, when=at("11:45"))
        self.assertFalse(W.should_show(self.cfg, at("12:00"))[0])   # 15 min < half of 60
        self.assertTrue(W.should_show(self.cfg, at("12:30"))[0])


class Commands(Fresh):
    def test_goal_prints_the_working(self):
        r = cli("goal", "--weight", "72", "--activity", "some", "--vessel", "bottle")
        self.assertIn("72 kg × 33 ml", r.stdout)
        self.assertIn("3½ bottles of 750 ml", r.stdout)

    def test_log_and_today(self):
        self.assertEqual(cli("log", "500").returncode, 0)
        r = cli("today", "--json")
        self.assertEqual(json.loads(r.stdout)["drank_ml"], 500)
        self.assertIn("Took back 500 ml", cli("log", "--undo").stdout)
        self.assertNotEqual(cli("log", "0").returncode, 0)

    def test_install_dry_run_keeps_what_it_isnt_told(self):
        W.save_config({**self.cfg, "goal_ml": 3100, "sound": "Purr", "vessel": "bottle",
                       "vessel_ml": 1000})
        r = cli("install", "--every", "45", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = json.loads(r.stdout.split(":\n", 1)[1].split("\n\n")[0])
        self.assertEqual((cfg["goal_ml"], cfg["sound"], cfg["vessel_ml"], cfg["every_minutes"]),
                         (3100, "Purr", 1000, 45))
        self.assertIn("09:00, 09:45", r.stdout)
        self.assertFalse(os.path.exists(os.environ["WATER_BUDDY_PLIST"]))

    def test_install_profile_sets_goal(self):
        r = cli("install", "--weight", "60", "--activity", "lots", "--dry-run")
        self.assertIn('"goal_ml": 2700', r.stdout)   # 1980 + 700

    def test_vessel_switch_takes_its_default_size(self):
        W.save_config({**self.cfg, "vessel": "glass", "vessel_ml": 300})
        r = cli("install", "--vessel", "bottle", "--dry-run")
        self.assertIn('"vessel_ml": 750', r.stdout)

    def test_install_refuses_bad_values(self):
        self.assertIn("No sound", cli("install", "--sound", "Nope", "--dry-run").stderr)
        self.assertIn("after the start", cli("install", "--start", "20:00", "--end", "08:00",
                                             "--dry-run").stderr)
        self.assertIn("Not a time", cli("install", "--start", "25:00", "--dry-run").stderr)
        self.assertIn("No character", cli("install", "--character", "x.json", "--dry-run").stderr)

    def test_plist(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import water
        xml = water.plist_xml("/py", ["09:00", "09:45"])
        self.assertIn("<key>Hour</key><integer>9</integer><key>Minute</key><integer>45</integer>", xml)
        self.assertIn("buddy.py", xml)


if __name__ == "__main__":
    unittest.main()
