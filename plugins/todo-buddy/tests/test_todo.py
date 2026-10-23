"""Tests for the todo file handling and the commands around it.

Stdlib unittest, no GUI imports, temp dirs only (nothing is scheduled or installed):

    python3 -m unittest discover plugins/todo-buddy/tests

The ones that matter most: lines it doesn't edit stay byte for byte, a done never guesses
between two matches, and ticked items go only from the heading the avocado reads.
"""
import difflib
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(ROOT, "scripts", "todo.py")

# Keep any real config out of it, before todolist reads the environment.
_SANDBOX = tempfile.mkdtemp()
os.environ["TODO_BUDDY_HOME"] = _SANDBOX
os.environ.pop("TODO_BUDDY_CONFIG", None)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import todolist as T  # noqa: E402
import todo as cli  # noqa: E402

SAMPLE = (
    "# My list\n"
    "\n"
    "Some notes up top.\n"
    "\n"
    "## Today\n"
    "\n"
    "- [ ] Send the report — needs last week's numbers ↳abc123\n"
    "- [ ] Plan the offsite\n"
    "  - Book the venue\n"
    "\n"
    "  - Send the invite\n"
    "* [ ] Reply to `Sam`\n"
    "- [x] Already done today\n"
    "  - with a sub-item\n"
    "\n"
    "## Later\n"
    "\n"
    "- [ ] Read the book\n"
    "- [x] Ticked but not in Today\n"
    "\tTabbed   note, kept exactly.\n"
    "\n"
    "## Notes\n"
    "Plan the offsite is also mentioned here, not as an item."
)  # no trailing newline, on purpose


def changed(before, after):
    """Lines removed and added between two texts."""
    diff = list(difflib.ndiff(before.split("\n"), after.split("\n")))
    return ([l[2:] for l in diff if l.startswith("- ")],
            [l[2:] for l in diff if l.startswith("+ ")])


class FileCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "TODO.md")
        self.write(SAMPLE)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text):
        with open(self.path, "w", newline="") as f:
            f.write(text)

    def read(self):
        with open(self.path, newline="") as f:
            return f.read()

    def assertNoTmp(self):
        self.assertEqual(os.listdir(self.tmp.name), ["TODO.md"])


class ReadTests(FileCase):

    def test_reads_only_open_top_level_items_in_the_section(self):
        texts = [it["text"] for it in T.open_items(self.path, "Today")]
        self.assertEqual(texts, ["Send the report", "Plan the offsite", "Reply to Sam"])

    def test_empty_section_reads_the_whole_file(self):
        texts = [it["full"] for it in T.open_items(self.path, "")]
        self.assertEqual(len(texts), 4)
        self.assertEqual(texts[-1], "Read the book")

    def test_headline_drops_notes_refs_and_backticks_and_caps_length(self):
        self.assertEqual(T.headline("Do it — because ↳x1 `now`"), "Do it")
        self.assertEqual(T.headline("Ping `Sam` ↳x1 today"), "Ping Sam today")
        long = T.headline("word " * 30)
        self.assertEqual(len(long), 68)
        self.assertTrue(long.endswith("…"))

    def test_items_carry_line_raw_and_section(self):
        it = T.open_items(self.path, "")[3]
        self.assertEqual(it["section"], "Later")
        self.assertEqual(self.read().split("\n")[it["line"]], it["raw"])

    def test_missing_file_reads_as_empty(self):
        self.assertEqual(T.open_items(os.path.join(self.tmp.name, "nope.md"), "Today"), [])

    def test_find_by_number_words_and_exact(self):
        found = T.items(self.path)
        self.assertEqual(T.find(found, "4")[0]["full"], "Read the book")
        self.assertEqual(T.find(found, "9"), [])
        self.assertEqual(T.find(found, "OFFSITE")[0]["full"], "Plan the offsite")
        self.assertEqual(len(T.find(found, "re")), 3)  # report, Reply, Read: the CLI refuses
        self.assertEqual(T.find(found, "nothing like this"), [])


class TickTests(FileCase):

    def test_tick_and_untick_change_one_line(self):
        it = T.open_items(self.path, "Today")[1]
        self.assertTrue(T.set_done(self.path, it["line"], it["raw"], True))
        self.assertEqual(changed(SAMPLE, self.read()),
                         (["- [ ] Plan the offsite"], ["- [x] Plan the offsite"]))
        self.assertTrue(T.set_done(self.path, it["line"], it["raw"], False))  # same raw undoes it
        self.assertEqual(self.read(), SAMPLE)
        self.assertNoTmp()

    def test_follows_an_item_that_moved(self):
        it = T.open_items(self.path, "Today")[1]
        self.write("New first line\n" + SAMPLE)
        self.assertTrue(T.set_done(self.path, it["line"], it["raw"], True))
        self.assertIn("- [x] Plan the offsite", self.read())

    def test_gone_or_ambiguous_writes_nothing(self):
        it = T.open_items(self.path, "Today")[1]
        self.write(SAMPLE.replace("- [ ] Plan the offsite\n", ""))
        before = self.read()
        self.assertFalse(T.set_done(self.path, it["line"], it["raw"], True))
        self.assertEqual(self.read(), before)
        self.write(SAMPLE + "\n- [ ] Plan the offsite\n")
        before = self.read()
        self.assertFalse(T.set_done(self.path, 99, it["raw"], True))
        self.assertEqual(self.read(), before)

    def test_refuses_a_line_that_is_not_an_item(self):
        self.assertFalse(T.set_done(self.path, 2, "Some notes up top.", True))
        self.assertFalse(T.set_done(self.path, 8, "  - Book the venue", True))
        self.assertEqual(self.read(), SAMPLE)


class PruneTests(FileCase):

    def test_clears_ticked_items_and_their_sub_items_in_the_section_only(self):
        it = T.open_items(self.path, "Today")[1]
        T.set_done(self.path, it["line"], it["raw"], True)
        self.assertEqual(T.prune_done(self.path, "Today"), 2)
        removed, added = changed(SAMPLE, self.read())
        self.assertEqual(added, [])
        self.assertEqual(removed, ["- [ ] Plan the offsite", "  - Book the venue", "",
                                   "  - Send the invite", "- [x] Already done today",
                                   "  - with a sub-item"])
        self.assertIn("- [x] Ticked but not in Today\n\tTabbed   note", self.read())
        self.assertFalse(self.read().endswith("\n"))
        self.assertNoTmp()

    def test_nothing_to_clear_does_not_rewrite(self):
        T.prune_done(self.path, "Today")
        before = os.stat(self.path).st_mtime_ns
        os.utime(self.path, ns=(before - 10**9, before - 10**9))
        self.assertEqual(T.prune_done(self.path, "Today"), 0)
        self.assertEqual(os.stat(self.path).st_mtime_ns, before - 10**9)


class AddTests(FileCase):

    def test_lands_after_the_last_item_in_the_section(self):
        added, skipped = T.add(self.path, ["Call   the bank "], "Today")
        self.assertEqual((added, skipped), (["Call the bank"], []))
        self.assertEqual(changed(SAMPLE, self.read()), ([], ["- [ ] Call the bank"]))
        lines = self.read().split("\n")
        self.assertEqual(lines[lines.index("- [ ] Call the bank") - 1], "  - with a sub-item")
        self.assertNoTmp()

    def test_dedupes_against_open_items_anywhere(self):
        added, skipped = T.add(self.path, ["read the BOOK", "New one", "new  one"], "Today")
        self.assertEqual((added, skipped), (["New one"], ["read the BOOK", "new one"]))

    def test_creates_a_missing_section_at_the_end(self):
        T.add(self.path, ["First"], "Inbox")
        self.assertTrue(self.read().endswith(
            "not as an item.\n\n## Inbox\n\n- [ ] First"))

    def test_no_section_appends_to_the_file(self):
        T.add(self.path, ["Last"], "")
        self.assertTrue(self.read().endswith("not as an item.\n- [ ] Last"))

    def test_creates_the_file_from_the_template(self):
        path = os.path.join(self.tmp.name, "sub", "TODO.md")
        T.add(path, ["One", "Two"], "Today")
        with open(path) as f:
            self.assertEqual(f.read(), "# TODO\n\n## Today\n\n- [ ] One\n- [ ] Two\n")

    def test_keeps_windows_line_endings(self):
        self.write("## Today\r\n\r\n- [ ] a\r\n")
        T.add(self.path, ["b"], "Today")
        self.assertEqual(self.read(), "## Today\r\n\r\n- [ ] a\r\n- [ ] b\r\n")

    def test_init_never_overwrites(self):
        self.assertFalse(T.init(self.path))
        self.assertEqual(self.read(), SAMPLE)
        path = os.path.join(self.tmp.name, "new.md")
        self.assertTrue(T.init(path))
        with open(path) as f:
            self.assertEqual(f.read(), T.TEMPLATE)


class CliHelpers(unittest.TestCase):

    def test_times_are_validated(self):
        self.assertEqual(cli.parse_times("9:30, 14:00,9:30"), ["09:30", "14:00"])
        for bad in ("25:00", "noon", "", "10:60"):
            with self.assertRaises(ValueError):
                cli.parse_times(bad)

    def test_build_slots_keeps_edits_for_unchanged_times(self):
        old = [{"name": "morning", "time": "10:00", "title": "Mine", "show": 9}]
        slots = cli.build_slots(["10:00", "11:00", "18:30"], old)
        self.assertEqual(slots[0], old[0])
        self.assertEqual([s["name"] for s in slots], ["morning", "morning-2", "evening"])
        self.assertTrue(slots[2]["carry"])

    def test_plist_runs_the_venv_python_at_every_time(self):
        xml = cli.plist_xml("/v/bin/python3", ["10:00", "18:30"])
        self.assertIn("<string>/v/bin/python3</string>", xml)
        self.assertIn("<integer>10</integer><key>Minute</key><integer>0</integer>", xml)
        self.assertIn("<integer>18</integer><key>Minute</key><integer>30</integer>", xml)

    def test_character_must_be_avocado_or_a_lottie_file(self):
        self.assertTrue(cli.character_ok("avocado"))
        self.assertFalse(cli.character_ok("dragon"))
        self.assertTrue(cli.character_ok(os.path.join(ROOT, "app", "avocado.json")))


class CliTests(unittest.TestCase):
    """The commands as the skills run them, against a sandboxed home, config and plist."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.todo = os.path.join(t, "TODO.md")
        self.home = os.path.join(t, "home")
        self.plist = os.path.join(t, "LaunchAgents", "com.stupendiff.todo-buddy-test.plist")
        os.makedirs(self.home)
        with open(os.path.join(self.home, "config.json"), "w") as f:
            json.dump({"todo_file": self.todo, "section": "Today"}, f)
        self.env = dict(os.environ, TODO_BUDDY_HOME=self.home, TODO_BUDDY_PLIST=self.plist,
                        TODO_BUDDY_LOGS=os.path.join(t, "logs"))
        self.env.pop("TODO_BUDDY_CONFIG", None)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        return subprocess.run([sys.executable, CLI, *args], env=self.env,
                              capture_output=True, text=True)

    def text(self):
        with open(self.todo) as f:
            return f.read()

    def test_add_before_setup_creates_the_file(self):
        r = self.run_cli("add", "This is a plugin test task", "Second plugin test task")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.text(), "# TODO\n\n## Today\n\n- [ ] This is a plugin test task\n"
                                      "- [ ] Second plugin test task\n")

    def test_list_done_undo_and_ambiguity(self):
        self.run_cli("add", "This is a plugin test task", "Second plugin test task")
        listed = json.loads(self.run_cli("list", "--json").stdout)
        self.assertEqual([i["n"] for i in listed["items"]], [1, 2])

        before = self.text()
        r = self.run_cli("done", "plugin test task")      # matches both
        self.assertEqual(r.returncode, 2)
        self.assertIn("2 open items match", r.stdout)
        self.assertEqual(self.text(), before)

        r = self.run_cli("done", "This is a plugin test task")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("- [x] This is a plugin test task", self.text())

        r = self.run_cli("done", "2")                     # numbering is of what's still open
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.run_cli("done", "1").returncode, 0)
        self.assertIn("- [x] Second plugin test task", self.text())

        self.assertEqual(self.run_cli("done", "second", "--undo").returncode, 0)
        self.assertIn("- [ ] Second plugin test task", self.text())

    def test_done_outside_the_section_says_it_stays(self):
        with open(self.todo, "w") as f:
            f.write("## Today\n\n## Later\n\n- [ ] Elsewhere\n")
        r = self.run_cli("done", "elsewhere")
        self.assertIn("stays there ticked", r.stdout)

    def test_install_dry_run_writes_nothing(self):
        before = sorted(os.listdir(self.tmp.name)), sorted(os.listdir(self.home))
        r = self.run_cli("install", "--todo-file", self.todo, "--dry-run")
        if sys.platform != "darwin":
            self.assertNotEqual(r.returncode, 0)
            return
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Would write", r.stdout)
        self.assertEqual((sorted(os.listdir(self.tmp.name)), sorted(os.listdir(self.home))), before)
        self.assertFalse(os.path.exists(self.todo))

    def test_install_refuses_bad_times_and_characters(self):
        if sys.platform != "darwin":
            self.skipTest("install is Mac-only")
        r = self.run_cli("install", "--todo-file", self.todo, "--times", "25:00", "--dry-run")
        self.assertIn("Not a time", r.stderr)
        r = self.run_cli("install", "--todo-file", self.todo, "--character", "dragon", "--dry-run")
        self.assertIn("No character", r.stderr)

    def test_uninstall_leaves_the_todo_file(self):
        self.run_cli("add", "Keep me")
        before = self.text()
        r = self.run_cli("uninstall", "--all")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.text(), before)
        self.assertFalse(os.path.exists(self.home))

    def test_run_before_setup_points_to_setup(self):
        r = self.run_cli("run")
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue("setup" in r.stderr or "Mac-only" in r.stderr)


if __name__ == "__main__":
    unittest.main()
