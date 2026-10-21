"""Todo buddy — a walking avocado that reads out your todo list a few times a day.

Run by launchd (com.stupendiff.todo-buddy) at the times in config.json; the time of
day picks the message. Reads the todo file only; never writes to it.

Config: ~/Library/Application Support/todo-buddy/config.json (or $TODO_BUDDY_CONFIG),
written by the plugin's setup skill.

Test by hand:  python3 buddy.py [slot name, e.g. morning]
"""
import json
import os
import re
import sys
import threading
import time
from datetime import datetime

import AppKit
import objc
import webview
from PyObjCTools import AppHelper
from webview.platforms.cocoa import BrowserView

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.environ.get("TODO_BUDDY_CONFIG") or os.path.expanduser(
    "~/Library/Application Support/todo-buddy/config.json")

WIN_W, WIN_H = 340, 480
MARGIN = 12

DEFAULTS = {
    "todo_file": "~/TODO.md",
    "section": "Today",          # "" reads every open item in the file
    "weekdays_only": True,
    "snooze_minutes": 30,
    "slots": [
        {"name": "morning",   "time": "10:00", "title": "Your day looks like",            "show": 5},
        {"name": "afternoon", "time": "14:00", "title": "Important things to close",      "show": 3},
        {"name": "evening",   "time": "18:00", "title": "Open today — to close tomorrow", "show": 6,
         "carry": True},
    ],
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_FILE) as f:
            cfg.update(json.load(f))
    except OSError:
        pass
    cfg["todo_file"] = os.path.expanduser(cfg["todo_file"])
    return cfg


CFG = load_config()


def pick_slot():
    slots = CFG["slots"]
    if len(sys.argv) > 1:
        for s in slots:
            if s["name"] == sys.argv[1]:
                return s
    # The latest slot that has started; before the first one, the first one.
    now = datetime.now().strftime("%H:%M")
    started = [s for s in slots if s["time"] <= now]
    return max(started, key=lambda s: s["time"]) if started else min(slots, key=lambda s: s["time"])


def read_todos():
    """Open top-level checkbox items under '## <section>' (or the whole file), trimmed to their headline."""
    try:
        with open(CFG["todo_file"]) as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    section = CFG["section"].strip()
    items, in_section = [], not section
    for line in lines:
        if section and line.startswith("## "):
            in_section = line[3:].strip() == section
            continue
        m = re.match(r"[-*] \[ \] (.*)", line)
        if in_section and m:
            text = m.group(1).split(" — ")[0]
            text = re.sub(r"↳\S+", "", text).replace("`", "").strip()
            items.append(text if len(text) <= 70 else text[:67] + "…")
    return items


def build_message(slot):
    items = read_todos()
    where = f"under {CFG['section']}" if CFG["section"] else "on your list"
    if not items:
        sub = f"Nothing open {where}. Enjoy it."
    elif slot.get("carry"):
        sub = f"{len(items)} still open. Carry these into tomorrow:"
    else:
        sub = f"{len(items)} open {where}. Top {min(slot['show'], len(items))}:"
    return {"title": slot["title"], "sub": sub, "items": items[: slot["show"]],
            "more": max(0, len(items) - slot["show"]),
            "file": os.path.basename(CFG["todo_file"])}


def read_file(name):
    with open(os.path.join(HERE, name)) as f:
        return f.read()


HTML = """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  html, body { background: transparent; width: 100vw; height: 100vh; overflow: hidden; }
  body { font-family: -apple-system, 'Helvetica Neue', sans-serif; user-select: none; }

  /* Speech bubble */
  .bubble {
    position: absolute; left: 8px; bottom: 126px; width: 316px;
    background: #fffdf5; color: #1f2a1f;
    border: 2px solid #1f2a1f; border-radius: 16px;
    padding: 14px 16px 12px;
    box-shadow: 0 10px 30px rgba(0,0,0,0.25);
    opacity: 0; transform: translateY(8px) scale(0.96); transform-origin: bottom left;
    transition: opacity 0.25s, transform 0.25s;
    pointer-events: none;
  }
  .bubble.show { opacity: 1; transform: none; pointer-events: auto; }
  .bubble::after {               /* tail pointing at the avocado */
    content: ""; position: absolute; left: 86px; bottom: -11px;
    width: 18px; height: 18px; background: #fffdf5;
    border-right: 2px solid #1f2a1f; border-bottom: 2px solid #1f2a1f;
    transform: rotate(45deg);
  }
  .title { font-size: 15px; font-weight: 700; margin-bottom: 3px; }
  .sub   { font-size: 12px; color: #5b6b5b; margin-bottom: 8px; }
  ul     { list-style: none; max-height: 170px; overflow-y: auto; }
  li     { font-size: 13px; line-height: 1.35; padding: 4px 0 4px 16px; position: relative;
           border-top: 1px solid #ece8d8; }
  li:first-child { border-top: none; }
  li::before { content: ""; position: absolute; left: 2px; top: 10px;
               width: 7px; height: 7px; border-radius: 50%; background: #7cb342; }
  .more  { font-size: 12px; color: #5b6b5b; margin-top: 4px; }
  .actions { display: flex; gap: 8px; justify-content: flex-end; margin-top: 10px; }
  button { font: inherit; font-size: 12px; border-radius: 8px; padding: 6px 12px; cursor: pointer; }
  .snooze { background: transparent; border: 1px solid #c9c3ad; color: #5b6b5b; }
  .ok     { background: #2e7d32; border: 1px solid #2e7d32; color: #fff; font-weight: 600; }
  button:hover { filter: brightness(0.95); }

  /* Walking avocado */
  .walker {
    position: absolute; left: 18px; bottom: 0; width: 160px; height: 160px;
    transform: translateX(-200px);
  }
  .walker.walking { transition: transform 2.6s linear; }
  #avo { width: 100%; height: 100%; }
  #avo.left { transform: scaleX(-1); }
</style>
</head>
<body>
  <div class="bubble" id="bubble">
    <div class="title" id="title"></div>
    <div class="sub" id="sub"></div>
    <ul id="items"></ul>
    <div class="more" id="more"></div>
    <div class="actions">
      <button class="snooze" onclick="leave('snooze')">Snooze __SNOOZE__m</button>
      <button class="ok" onclick="leave('close')">Got it</button>
    </div>
  </div>
  <div class="walker" id="walker"><div id="avo"></div></div>

<script>__LOTTIE__</script>
<script>
let MSG = __MSG__;
const anim = lottie.loadAnimation({
  container: document.getElementById('avo'), renderer: 'svg',
  loop: true, autoplay: false, animationData: __AVOCADO__,
});

function fill() {
  document.getElementById('title').textContent = MSG.title;
  document.getElementById('sub').textContent = MSG.sub;
  const ul = document.getElementById('items');
  ul.innerHTML = '';
  MSG.items.forEach(t => { const li = document.createElement('li'); li.textContent = t; ul.appendChild(li); });
  document.getElementById('more').textContent = MSG.more ? `+ ${MSG.more} more in ${MSG.file}` : '';
}

function chime() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    [[660, 0], [880, 0.12]].forEach(([f, d]) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.connect(g); g.connect(ctx.destination); o.type = 'sine'; o.frequency.value = f;
      g.gain.setValueAtTime(0, ctx.currentTime + d);
      g.gain.linearRampToValueAtTime(0.12, ctx.currentTime + d + 0.03);
      g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + d + 0.5);
      o.start(ctx.currentTime + d); o.stop(ctx.currentTime + d + 0.5);
    });
  } catch (e) {}
}

// Walk in from the left edge, stop, then talk.
function enter() {
  const w = document.getElementById('walker'), avo = document.getElementById('avo');
  w.classList.remove('walking'); w.style.transform = 'translateX(-200px)';
  avo.classList.remove('left');
  void w.offsetWidth;
  w.classList.add('walking'); w.style.transform = 'translateX(0)';
  anim.play();
  setTimeout(() => {
    anim.goToAndStop(0, true);
    document.getElementById('bubble').classList.add('show');
    chime();
  }, 2600);
}

// Hide the bubble, walk off to the left, then tell Python.
function leave(action) {
  document.getElementById('bubble').classList.remove('show');
  const w = document.getElementById('walker');
  document.getElementById('avo').classList.add('left');
  anim.play();
  w.style.transform = 'translateX(-200px)';
  setTimeout(() => { anim.stop(); window.pywebview.api[action](); }, 2700);
}

window.addEventListener('pywebviewready', () => { fill(); setTimeout(enter, 300); });
</script>
</body>
</html>
"""


class Api:
    def __init__(self):
        self._window = None  # underscore: pywebview exposes public attributes to JS

    def close(self):
        print("[buddy] got it", flush=True)
        os._exit(0)

    def snooze(self):
        print(f"[buddy] snoozed {CFG['snooze_minutes']}m", flush=True)
        threading.Thread(target=self._snooze, daemon=True).start()

    def _snooze(self):
        try:
            AppHelper.callAfter(self._window.native.orderOut_, None)
            time.sleep(CFG["snooze_minutes"] * 60)
            self._window.evaluate_js(f"MSG = {json.dumps(build_message(pick_slot()))}; fill();")
            AppHelper.callAfter(self._window.native.orderFrontRegardless)
            self._window.evaluate_js("enter()")
            print("[buddy] back from snooze", flush=True)
        except Exception as e:
            print(f"[buddy] snooze error: {e!r}", flush=True)


def _accepts_first_mouse(self, event):
    return True


# The buddy never takes focus, so without this the first click only activates it.
objc.classAddMethods(BrowserView.WebKitHost, [
    objc.selector(_accepts_first_mouse, selector=b"acceptsFirstMouse:", signature=b"Z@:@")
])


def bottom_left():
    """Top-left x, y for the window, inside the visible area (clear of the Dock)."""
    screen = AppKit.NSScreen.mainScreen()
    full, vis = screen.frame(), screen.visibleFrame()
    x = vis.origin.x + MARGIN
    y = full.size.height - vis.origin.y - WIN_H - MARGIN
    return int(x), int(y)


def float_everywhere(window, previous_app):
    """Show on every Space, including over full-screen apps, without taking focus.

    The window starts hidden: pywebview activates the app on start, and an app with a
    visible window gets you switched to that window's Space. Once the window is on all
    Spaces, show it in place and hand focus back to the app you were in.
    """
    def apply():
        ns = window.native
        ns.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorStationary
        )
        ns.setLevel_(AppKit.NSStatusWindowLevel)
        ns.setHasShadow_(False)
        ns.orderFrontRegardless()
        if previous_app is not None:
            previous_app.activateWithOptions_(0)
    AppHelper.callAfter(apply)


def main():
    scheduled = len(sys.argv) == 1
    if scheduled and CFG["weekdays_only"] and datetime.now().weekday() >= 5:  # Sat=5, Sun=6
        return
    html = (HTML
            .replace("__LOTTIE__", read_file("lottie_light.min.js"))
            .replace("__AVOCADO__", read_file("avocado.json"))
            .replace("__SNOOZE__", str(CFG["snooze_minutes"]))
            .replace("__MSG__", json.dumps(build_message(pick_slot()))))
    # Accessory from the start (pywebview sets 'regular' on import): no Dock icon, and
    # macOS lets the window float over other apps' full-screen Spaces.
    AppKit.NSApplication.sharedApplication().setActivationPolicy_(
        AppKit.NSApplicationActivationPolicyAccessory)
    previous_app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    x, y = bottom_left()
    api = Api()
    window = webview.create_window(
        title="", html=html, width=WIN_W, height=WIN_H, x=x, y=y,
        frameless=True, on_top=True, transparent=True, shadow=False,
        resizable=False, hidden=True, background_color="#000001", js_api=api,
    )
    api._window = window
    window.events.shown += lambda: float_everywhere(window, previous_app)
    webview.start()


if __name__ == "__main__":
    main()
