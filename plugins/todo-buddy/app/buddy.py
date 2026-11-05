"""Todo buddy — a walking avocado that reads out your todo list a few times a day.

Run by launchd (com.stupendiff.todo-buddy) at the times in config.json; the time of
day picks the message. Each item has a checkbox: ticking it marks the line `- [x]` in
the todo file, and the next walk-in clears ticked items (todolist.py does the writing).

"+ N more" grows the window upward, in place, to show up to EXPAND items; "Open the full list"
starts the board (board.py), the localhost page where the order is changed. When a weekly
`review` is set ("thu 18:30"), the avocado brings the parked items back once a week instead.

Config: ~/Library/Application Support/todo-buddy/config.json (or $TODO_BUDDY_CONFIG),
written by the plugin's setup skill.

    python3 buddy.py              # scheduled run: skips weekends unless they're switched on
    python3 buddy.py --now        # show it now, any day
    python3 buddy.py morning      # a particular slot, any day
    python3 buddy.py --review     # the weekly look at what's parked, now
"""
import json
import os
import sys
import threading
import time
from datetime import datetime

import AppKit
import objc
import webview
from PyObjCTools import AppHelper
from webview.platforms.cocoa import BrowserView
from webview.window import FixPoint

import board
import todolist

HERE = os.path.dirname(os.path.abspath(__file__))

WIN_W, WIN_H = 340, 480
MARGIN = 12
EXPAND = 10     # "+ N more" grows the bubble in place to show this many
STATE_FILE = os.path.join(todolist.HOME_DIR, "state.json")
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

DEFAULTS = {
    "todo_file": "~/TODO.md",
    "section": "Today",          # "" reads every open item in the file
    "parked": "Parked",          # set down, not for today; "" turns parking off
    "review": "off",             # or "thu 18:30": the parked items, once a week
    "weekdays_only": True,
    "snooze_minutes": 30,
    "character": "avocado",      # or the path to a Lottie .json
    "slots": [
        {"name": "morning",   "time": "10:00", "title": "Your day looks like",            "show": 5},
        {"name": "afternoon", "time": "14:00", "title": "Important things to close",      "show": 3},
        {"name": "evening",   "time": "18:00", "title": "Open today — to close tomorrow", "show": 6,
         "carry": True},
    ],
}


def load_config():
    cfg = dict(DEFAULTS)
    cfg.update(todolist.load_config())
    cfg["todo_file"] = os.path.expanduser(cfg["todo_file"])
    return cfg


CFG = load_config()
ARGS = sys.argv[1:]


def pick_slot():
    slots = CFG["slots"]
    for s in slots:
        if s["name"] in ARGS:
            return s
    # The latest slot that has started; before the first one, the first one.
    now = datetime.now().strftime("%H:%M")
    started = [s for s in slots if s["time"] <= now]
    return max(started, key=lambda s: s["time"]) if started else min(slots, key=lambda s: s["time"])


def _bubble(it):
    return {k: it[k] for k in ("line", "raw", "text")}


def build_message(slot):
    """What the bubble says. `{n}` in `sub` is the open count, kept live as items are ticked."""
    items = todolist.open_items(CFG["todo_file"], CFG["section"].strip(), exclude=CFG["parked"])
    where = f"under {CFG['section']}" if CFG["section"] else "on your list"
    if not items:
        sub = f"Nothing open {where}. Enjoy it."
    elif slot.get("carry"):
        sub = "{n} still open. Carry these into tomorrow:"
    else:
        sub = "{n} open %s. Top %d:" % (where, min(slot["show"], len(items)))
    show = slot["show"]
    return {"title": slot["title"], "sub": sub, "open": len(items),
            "items": [_bubble(it) for it in items[:show]],
            "more": max(0, len(items) - show),
            "extra": [_bubble(it) for it in items[show:EXPAND]],
            "beyond": max(0, len(items) - max(show, EXPAND)),
            "file": os.path.basename(CFG["todo_file"])}


def build_review():
    """The weekly bubble: what's parked, nothing to tick."""
    parked = todolist.parked_items(CFG["todo_file"], CFG["parked"]) if CFG["parked"] else []
    return {"mode": "review", "title": "Parked", "open": len(parked),
            "thoughts": [p["text"] for p in parked],
            "sub": "{n} things set down. Pick one up for next week, or let it go.",
            "items": [], "extra": [], "more": 0, "beyond": 0,
            "file": os.path.basename(CFG["todo_file"])}


def parse_review(raw):
    """"thu 18:30" -> ("thu", "18:30"); "off" or nothing -> None. ValueError otherwise."""
    raw = " ".join(str(raw or "").lower().split())
    if raw in ("", "off", "none"):
        return None
    parts = raw.split(" ")
    if len(parts) == 2 and parts[0][:3] in DAYS and len(parts[1]) == 5 and parts[1][2] == ":":
        h, m = parts[1].split(":")
        if h.isdigit() and m.isdigit() and int(h) < 24 and int(m) < 60:
            return parts[0][:3], parts[1]
    raise ValueError("Not a review time: %r (a day and a time, like \"thu 18:30\", or off)" % raw)


def _state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def review_due(now=None):
    """Its day, at or after its time, and not shown yet today.

    "Not shown yet" rather than an exact minute, because launchd runs a missed job once on wake:
    a Mac asleep at 18:30 still gets the review when it opens at 21:00.
    """
    try:
        when = parse_review(CFG.get("review"))
    except ValueError:
        return False
    now = now or datetime.now()
    if not when or DAYS[now.weekday()] != when[0] or now.strftime("%H:%M") < when[1]:
        return False
    return _state().get("review_shown") != now.date().isoformat()


def mark_review_shown():
    state = _state()
    state["review_shown"] = datetime.now().date().isoformat()
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)


def prune():
    """Clear the items ticked since the last walk-in."""
    gone = todolist.prune_done(CFG["todo_file"], CFG["section"].strip(), exclude=CFG["parked"])
    if gone:
        print(f"[buddy] cleared {gone} ticked item(s)", flush=True)


def character_file():
    name = CFG.get("character") or "avocado"
    path = os.path.join(HERE, "avocado.json") if name == "avocado" else os.path.expanduser(name)
    return path if os.path.exists(path) else os.path.join(HERE, "avocado.json")


def read_file(path):
    with open(path) as f:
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
  li     { font-size: 13px; line-height: 1.35; padding: 4px 0; border-top: 1px solid #ece8d8; }
  li:first-child { border-top: none; }
  li label { display: flex; gap: 8px; align-items: flex-start; cursor: pointer; }
  li input { -webkit-appearance: none; appearance: none; flex: none; position: relative;
             width: 14px; height: 14px; margin-top: 2px; cursor: pointer;
             border: 1.5px solid #7cb342; border-radius: 4px; background: #fff; }
  li input:checked { background: #7cb342; }
  li input:checked::after { content: ""; position: absolute; left: 3.5px; top: 0.5px;
             width: 3px; height: 7px; border: solid #fff; border-width: 0 2px 2px 0;
             transform: rotate(45deg); }
  li.done span { color: #8a958a; text-decoration: line-through; }
  .note  { font-size: 11px; color: #b45309; }
  .more  { font-size: 12px; color: #5b6b5b; margin-top: 4px; display: flex; gap: 6px; }
  .more a { color: #2e7d32; font-weight: 600; text-decoration: none; cursor: pointer; }
  .more a:hover { text-decoration: underline; }
  .more #board { margin-left: auto; }
  li.thought { color: #3b473b; }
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
    <div class="more"><span id="more"></span><a id="board" onclick="openBoard()">Open the full list →</a></div>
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
  loop: true, autoplay: false, animationData: __CHARACTER__,
});

function fill() {
  document.getElementById('title').textContent = MSG.title;
  showCount();
  const ul = document.getElementById('items');
  ul.innerHTML = '';
  // The weekly review: what's parked, nothing to tick.
  (MSG.thoughts || []).forEach(t => {
    const li = document.createElement('li'); li.className = 'thought'; li.textContent = '· ' + t;
    ul.appendChild(li);
  });
  MSG.items.forEach(it => addItem(ul, it));
  const more = document.getElementById('more');
  more.textContent = '';
  if (MSG.more && MSG.extra.length) {
    const a = document.createElement('a'); a.textContent = `+ ${MSG.more} more`; a.onclick = expand;
    more.appendChild(a);
  } else if (MSG.more) more.textContent = `+ ${MSG.more} more`;
  ul.style.maxHeight = '';
  if (expanded) { expanded = false; window.pywebview.api.grow(0); }
}

function addItem(ul, it) {
  const li = document.createElement('li'), label = document.createElement('label');
  const box = document.createElement('input'), span = document.createElement('span');
  box.type = 'checkbox';
  box.onchange = () => tick(li, box, it);
  span.textContent = it.text;
  label.append(box, span); li.appendChild(label); ul.appendChild(li);
}

// "+ N more": show up to __EXPAND__ items right here, growing the window upward to fit.
// Past that, the full list is the board.
let expanded = false;
function expand() {
  const ul = document.getElementById('items'), bubble = document.getElementById('bubble');
  MSG.extra.forEach(it => addItem(ul, it));
  expanded = true;
  MSG.sub = MSG.sub.replace(/Top \\d+:/, `Top ${MSG.items.length + MSG.extra.length}:`);
  showCount();
  document.getElementById('more').textContent = MSG.beyond ? `+ ${MSG.beyond} more` : '';
  ul.style.maxHeight = 'none';
  const need = bubble.offsetHeight + parseInt(getComputedStyle(bubble).bottom) + 12;
  window.pywebview.api.grow(need).then(got => {
    if (got < need) ul.style.maxHeight = Math.max(170, ul.offsetHeight - (need - got)) + 'px';
  });
}

function openBoard() {
  const a = document.getElementById('board');
  window.pywebview.api.board().then(ok => { a.textContent = ok ? 'Opened in your browser' : `Couldn't open it; see the log`; });
}

function showCount() {
  document.getElementById('sub').textContent = MSG.sub.replace('{n}', MSG.open);
}

// Tick or untick in the file. If the file changed under us, put the box back.
function tick(li, box, it) {
  window.pywebview.api.toggle(it.line, it.raw, box.checked).then(ok => {
    if (!ok) {
      box.checked = !box.checked;
      if (!li.querySelector('.note')) {
        const note = document.createElement('div');
        note.className = 'note'; note.textContent = `Changed in ${MSG.file}; open it there.`;
        li.appendChild(note);
      }
      return;
    }
    li.classList.toggle('done', box.checked);
    MSG.open += box.checked ? -1 : 1;
    showCount();
  });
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
    def __init__(self, review=False):
        self._window = None  # underscore: pywebview exposes public attributes to JS
        self._review = review
        self._max_h = WIN_H

    def board(self):
        try:
            url = board.launch(CFG["todo_file"])
            print(f"[buddy] opened the board at {url.split('?')[0]}", flush=True)
            return True
        except Exception as e:
            print(f"[buddy] board error: {e!r}", flush=True)
            return False

    def grow(self, height):
        """Make the window `height` tall, bottom edge where it is; 0 puts it back. Returns the height."""
        h = int(min(max(WIN_H, int(height)), self._max_h))
        try:
            self._window.resize(WIN_W, h, fix_point=FixPoint.SOUTH | FixPoint.WEST)
        except Exception as e:
            print(f"[buddy] grow error: {e!r}", flush=True)
            return WIN_H
        return h

    def toggle(self, line, raw, done):
        try:
            ok = todolist.set_done(CFG["todo_file"], int(line), raw, bool(done))
        except Exception as e:
            print(f"[buddy] tick error: {e!r}", flush=True)
            return False
        print(f"[buddy] {'ticked' if done else 'unticked'}: {raw.strip()[:60]}"
              + ("" if ok else " (not found, nothing written)"), flush=True)
        return ok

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
            prune()
            msg = build_review() if self._review else build_message(pick_slot())
            self._window.evaluate_js(f"MSG = {json.dumps(msg)}; fill();")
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


def max_height():
    """The tallest the window can grow from its bottom-left spot and stay on screen."""
    vis = AppKit.NSScreen.mainScreen().visibleFrame()
    return max(WIN_H, int(vis.size.height) - 2 * MARGIN)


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
    scheduled = not ARGS
    review = "--review" in ARGS or (scheduled and review_due())
    if review:
        msg = build_review()
        mark_review_shown()
        if not msg["open"]:
            print("[buddy] review: nothing parked", flush=True)
            return
    elif scheduled and CFG["weekdays_only"] and datetime.now().weekday() >= 5:  # Sat=5, Sun=6
        return
    else:
        prune()
        msg = build_message(pick_slot())
    html = (HTML
            .replace("__LOTTIE__", read_file(os.path.join(HERE, "lottie_light.min.js")))
            .replace("__CHARACTER__", read_file(character_file()))
            .replace("__SNOOZE__", str(CFG["snooze_minutes"]))
            .replace("__EXPAND__", str(EXPAND))
            .replace("__MSG__", json.dumps(msg)))
    # Accessory from the start (pywebview sets 'regular' on import): no Dock icon, and
    # macOS lets the window float over other apps' full-screen Spaces.
    AppKit.NSApplication.sharedApplication().setActivationPolicy_(
        AppKit.NSApplicationActivationPolicyAccessory)
    previous_app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    x, y = bottom_left()
    api = Api(review=review)
    api._max_h = max_height()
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
