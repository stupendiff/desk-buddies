"""Water buddy — a glass and its alarm clock that pop up through the day to get you drinking.

Run by launchd (com.stupendiff.water-buddy) every `every_minutes` from `start` to `end`.
Each tap on an amount logs a drink (waterlog.py does the writing); the bubble shows the day
so far against the goal. It stays away once the goal is reached or you say done for today.

Config: ~/Library/Application Support/water-buddy/config.json (or $WATER_BUDDY_HOME),
written by the plugin's setup skill.

    python3 buddy.py              # scheduled run: skips when there's no need (see should_show)
    python3 buddy.py --now        # show it now, whatever the time or the day so far
"""
import json
import os
import subprocess
import sys
import threading
import time

import AppKit
import objc
import webview
from PyObjCTools import AppHelper
from webview.platforms.cocoa import BrowserView

import waterlog

HERE = os.path.dirname(os.path.abspath(__file__))
PIDFILE = os.path.join(waterlog.HOME_DIR, "buddy.pid")

WIN_W, WIN_H = 340, 420
MARGIN = 12

CFG = waterlog.load_config()
ARGS = sys.argv[1:]


def build_message():
    """What the bubble says, and the numbers it keeps live as drinks are tapped."""
    t = waterlog.today(CFG)
    goal, drank = t["goal_ml"], t["drank_ml"]
    if t["pace"] == "done":
        title, sub = "Goal done for today", "Anything more is a bonus."
    elif not t["drinks"]:
        title, sub = "First water of the day", f"Today's goal is {waterlog.litres(goal)}."
    elif t["pace"] == "behind":
        title = "Catch-up sip?"
        sub = f"About {waterlog.in_vessels(t['behind_ml'], CFG)} behind a steady day."
    else:
        title, sub = "Water time", "Right on pace."
    return {"title": title, "sub": sub, "drank": drank, "goal": goal,
            "vessel": CFG["vessel"], "vessel_ml": CFG["vessel_ml"],
            "servings": waterlog.servings(CFG)}


def character_file():
    name = CFG.get("character") or "glass"
    path = os.path.join(HERE, "glass.json") if name == "glass" else os.path.expanduser(name)
    return path if os.path.exists(path) else os.path.join(HERE, "glass.json")


def sound_file():
    name = (CFG.get("sound") or "none").strip()
    if name.lower() == "none":
        return None
    path = os.path.expanduser(name)
    if not os.path.isfile(path):
        path = f"/System/Library/Sounds/{name}.aiff"
    return path if os.path.isfile(path) else None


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
    position: absolute; right: 8px; bottom: 150px; width: 316px;
    background: #f7fbff; color: #0f2a3d;
    border: 2px solid #0f2a3d; border-radius: 16px;
    padding: 14px 16px 12px;
    box-shadow: 0 10px 30px rgba(0,0,0,0.25);
    opacity: 0; transform: translateY(8px) scale(0.96); transform-origin: bottom right;
    transition: opacity 0.25s, transform 0.25s;
    pointer-events: none;
  }
  .bubble.show { opacity: 1; transform: none; pointer-events: auto; }
  .bubble::after {               /* tail pointing at the glass */
    content: ""; position: absolute; right: 78px; bottom: -11px;
    width: 18px; height: 18px; background: #f7fbff;
    border-right: 2px solid #0f2a3d; border-bottom: 2px solid #0f2a3d;
    transform: rotate(45deg);
  }
  .title { font-size: 15px; font-weight: 700; margin-bottom: 3px; }
  .sub   { font-size: 12px; color: #4b6375; margin-bottom: 10px; }

  /* The day so far */
  .meter { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
  .bar   { flex: 1; height: 10px; border-radius: 5px; background: #dbe9f4; overflow: hidden; }
  .fill  { height: 100%; width: 0; border-radius: 5px; background: linear-gradient(90deg, #4fc3f7, #0288d1);
           transition: width 0.6s ease-out; }
  .count { font-size: 12px; font-weight: 600; color: #0f2a3d; white-space: nowrap;
           font-variant-numeric: tabular-nums; }

  .amounts { display: flex; gap: 6px; }
  button { font: inherit; font-size: 12px; border-radius: 8px; padding: 7px 12px; cursor: pointer;
           white-space: nowrap; }
  .drink  { background: #fff; border: 1.5px solid #0288d1; color: #01579b; font-weight: 600; }
  .drink.main { background: #0288d1; color: #fff; flex: 1; }
  .actions { display: flex; gap: 8px; align-items: center; margin-top: 10px; }
  .quiet  { background: transparent; border: 1px solid #c3d3df; color: #4b6375; }
  .link   { margin-left: auto; background: none; border: none; padding: 4px 0; color: #4b6375;
            text-decoration: underline; text-underline-offset: 2px; }
  button:hover { filter: brightness(0.95); }
  .bubble.thanks .amounts, .bubble.thanks .actions { display: none; }
  .bubble.thanks .meter { margin-bottom: 2px; }

  /* The glass, rising from the bottom edge */
  .rider {
    position: absolute; right: 10px; bottom: 0; width: 170px; height: 170px;
    transform: translateY(190px);
    transition: transform 0.7s cubic-bezier(0.34, 1.4, 0.64, 1);
  }
  .rider.up { transform: translateY(0); }
  .rider.down { transition: transform 0.5s ease-in; }
  #glass { width: 100%; height: 100%; }
</style>
</head>
<body>
  <div class="bubble" id="bubble">
    <div class="title" id="title"></div>
    <div class="sub" id="sub"></div>
    <div class="meter"><div class="bar"><div class="fill" id="fill"></div></div>
      <div class="count" id="count"></div></div>
    <div class="amounts" id="amounts"></div>
    <div class="actions">
      <button class="quiet" onclick="leave('snooze')">Snooze __SNOOZE__m</button>
      <button class="quiet" onclick="leave('skip')">Skip</button>
      <button class="link" onclick="leave('done_for_today')">Done for today</button>
    </div>
  </div>
  <div class="rider" id="rider"><div id="glass"></div></div>

<script>__LOTTIE__</script>
<script>
let MSG = __MSG__;
const anim = lottie.loadAnimation({
  container: document.getElementById('glass'), renderer: 'svg',
  loop: true, autoplay: false, animationData: __CHARACTER__,
});

function litres(ml) { return (ml / 1000).toFixed(1) + ' L'; }

function meter() {
  document.getElementById('fill').style.width = Math.min(100, 100 * MSG.drank / MSG.goal) + '%';
  document.getElementById('count').textContent = `${litres(MSG.drank)} / ${litres(MSG.goal)}`;
}

function fill() {
  document.getElementById('bubble').classList.remove('thanks');
  document.getElementById('title').textContent = MSG.title;
  document.getElementById('sub').textContent = MSG.sub;
  const row = document.getElementById('amounts');
  row.innerHTML = '';
  MSG.servings.forEach((s, i) => {
    const b = document.createElement('button');
    b.className = 'drink' + (i === 0 ? ' main' : '');
    b.textContent = i === 0 ? `Drank ${s.label}` : `+${s.label}`;
    b.onclick = () => drank(s.ml);
    row.appendChild(b);
  });
  meter();
}

// Log it, let the bar fill, say so, then go.
function drank(ml) {
  window.pywebview.api.drink(ml).then(t => {
    MSG.drank = t.drank_ml;
    meter();
    document.getElementById('bubble').classList.add('thanks');
    document.getElementById('title').textContent = t.pace === 'done' ? 'That\\'s the goal. Nice.' : 'Nice.';
    document.getElementById('sub').textContent = t.pace === 'done'
      ? `${litres(t.drank_ml)} today. See you tomorrow.`
      : `${litres(t.left_ml)} to go today.`;
    setTimeout(() => leave('close'), 1800);
  });
}

// Rise up, wave for a few seconds, then talk.
function enter() {
  const r = document.getElementById('rider');
  r.classList.remove('down', 'up');
  void r.offsetWidth;
  r.classList.add('up');
  anim.play();
  setTimeout(() => {
    document.getElementById('bubble').classList.add('show');
    window.pywebview.api.ding();
  }, 700);
  setTimeout(() => anim.goToAndStop(0, true), 4700);
}

// Hide the bubble, sink back down, then tell Python.
let leaving = false;
function leave(action) {
  if (leaving) return;
  leaving = true;
  document.getElementById('bubble').classList.remove('show');
  const r = document.getElementById('rider');
  r.classList.add('down'); r.classList.remove('up');
  setTimeout(() => { anim.stop(); leaving = false; window.pywebview.api[action](); }, 600);
}

window.addEventListener('pywebviewready', () => { fill(); setTimeout(enter, 300); });
</script>
</body>
</html>
"""


class Api:
    def __init__(self):
        self._window = None  # underscore: pywebview exposes public attributes to JS
        self._shown_at = time.time()
        self._snoozing = False

    def drink(self, ml):
        waterlog.drink(int(ml), CFG, via="popup")
        t = waterlog.today(CFG)
        print(f"[buddy] drank {ml} ml, {t['drank_ml']}/{t['goal_ml']}", flush=True)
        return t

    def ding(self):
        self._shown_at = time.time()
        path = sound_file()
        if path:
            subprocess.Popen(["afplay", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def close(self):
        os._exit(0)

    def skip(self):
        waterlog.event("skip")
        print("[buddy] skipped", flush=True)
        os._exit(0)

    def done_for_today(self):
        waterlog.event("done_for_today")
        print("[buddy] done for today", flush=True)
        os._exit(0)

    def snooze(self):
        waterlog.event("snooze")
        print(f"[buddy] snoozed {CFG['snooze_minutes']}m", flush=True)
        threading.Thread(target=self._snooze, daemon=True).start()

    def _snooze(self):
        try:
            self._snoozing = True
            AppHelper.callAfter(self._window.native.orderOut_, None)
            time.sleep(CFG["snooze_minutes"] * 60)
            self._snoozing = False
            if screen_locked():
                waterlog.event("missed")
                os._exit(0)
            self._window.evaluate_js(f"MSG = {json.dumps(build_message())}; fill();")
            AppHelper.callAfter(self._window.native.orderFrontRegardless)
            self._window.evaluate_js("enter()")
            print("[buddy] back from snooze", flush=True)
        except Exception as e:
            print(f"[buddy] snooze error: {e!r}", flush=True)

    def _watch(self):
        """Leave on its own if nobody answers, so it never sits there all evening."""
        limit = CFG["auto_hide_minutes"] * 60
        while True:
            time.sleep(15)
            if not self._snoozing and time.time() - self._shown_at > limit:
                waterlog.event("missed")
                print("[buddy] no answer, leaving", flush=True)
                self._window.evaluate_js("leave('close')")
                return


def screen_locked():
    try:
        import Quartz
        d = Quartz.CGSessionCopyCurrentDictionary() or {}
        return bool(d.get("CGSSessionScreenIsLocked")) or not d.get("kCGSSessionOnConsoleKey", True)
    except Exception:
        return False


def already_running():
    """One buddy at a time: an unanswered one shouldn't get a twin an hour later."""
    try:
        with open(PIDFILE) as f:
            os.kill(int(f.read().strip()), 0)
        return True
    except (OSError, ValueError):
        pass
    os.makedirs(os.path.dirname(PIDFILE), exist_ok=True)
    with open(PIDFILE, "w") as f:
        f.write(str(os.getpid()))
    return False


def _accepts_first_mouse(self, event):
    return True


# The buddy never takes focus, so without this the first click only activates it.
objc.classAddMethods(BrowserView.WebKitHost, [
    objc.selector(_accepts_first_mouse, selector=b"acceptsFirstMouse:", signature=b"Z@:@")
])


def bottom_right():
    """Top-left x, y for the window, inside the visible area (clear of the Dock)."""
    screen = AppKit.NSScreen.mainScreen()
    full, vis = screen.frame(), screen.visibleFrame()
    x = vis.origin.x + vis.size.width - WIN_W - MARGIN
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
    if not ARGS:  # scheduled
        show, why = waterlog.should_show(CFG)
        if not show:
            print(f"[buddy] not now: {why}", flush=True)
            return
        if CFG.get("skip_when_locked", True) and screen_locked():
            print("[buddy] not now: screen locked", flush=True)
            return
    if already_running():
        print("[buddy] already showing", flush=True)
        return
    waterlog.event("shown")
    html = (HTML
            .replace("__LOTTIE__", read_file(os.path.join(HERE, "lottie_light.min.js")))
            .replace("__CHARACTER__", read_file(character_file()))
            .replace("__SNOOZE__", str(CFG["snooze_minutes"]))
            .replace("__MSG__", json.dumps(build_message())))
    # Accessory from the start (pywebview sets 'regular' on import): no Dock icon, and
    # macOS lets the window float over other apps' full-screen Spaces.
    AppKit.NSApplication.sharedApplication().setActivationPolicy_(
        AppKit.NSApplicationActivationPolicyAccessory)
    previous_app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    x, y = bottom_right()
    api = Api()
    window = webview.create_window(
        title="", html=html, width=WIN_W, height=WIN_H, x=x, y=y,
        frameless=True, on_top=True, transparent=True, shadow=False,
        resizable=False, hidden=True, background_color="#000001", js_api=api,
    )
    api._window = window
    window.events.shown += lambda: float_everywhere(window, previous_app)
    threading.Thread(target=api._watch, daemon=True).start()
    webview.start()


if __name__ == "__main__":
    main()
