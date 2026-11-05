"""The whole todo list on a localhost page: reorder, park, tick, edit, add, drop.

    python3 board.py --serve TODO.md     what `todo.py board` and the popup run, detached

The popup shows the top few items; this shows all of them, plus the parked ones, and is where
the order gets changed. Drag a row or use its arrows. Drag between the list and Parked to set
something down or pick it back up. Click an item's words to edit them. × drops an item outright,
with an undo for as long as the board runs.

Every write goes through todolist.change, so lines it doesn't touch stay byte for byte. Each
write carries the version (a hash of the file) the page last saw. If the file changed since
(a command in Claude Code, the popup, a hand edit), nothing is written and the page reloads.

Bound to 127.0.0.1 only, with a random token in the address that every call must carry, so
another site open in the browser can't write to the file. It stops itself after IDLE_MINUTES
with no request; an open page pings it once a minute. A board still running older code (from
before a plugin update) is replaced the next time one is opened.

Feedback: when FEEDBACK_URL is set, the page has a Feedback box. What's typed there goes, with
the plugin and macOS versions and nothing else (never the list), to the maker's Google Sheet
through an Apps Script web app (feedback/Code.gs at the repo root). Unset, there's no box.

Stdlib only, so it runs with any Python 3.9+.
"""
import argparse
import hashlib
import json
import os
import platform
import secrets
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import todolist  # noqa: E402

STATE_FILE = os.path.join(todolist.HOME_DIR, "board.json")
LOGS = os.environ.get("TODO_BUDDY_LOGS") or os.path.expanduser("~/Library/Logs/todo-buddy")
IDLE_MINUTES = 15
# The maker's Apps Script web app (feedback/Code.gs). Empty: no Feedback box on the page.
FEEDBACK_URL = os.environ.get(
    "TODO_BUDDY_FEEDBACK_URL",
    "https://script.google.com/macros/s/AKfycbxoyl0kxwVGY7oCwNhBZ68d-OnS2MA-RgYb0iL2nKuqBdvZyJFDAvFiiLfPEAB-R6x8Xw/exec")
FEEDBACK_MAX = 2000


def plugin_version():
    """This copy's version: VERSION beside it once installed, else the plugin's own plugin.json."""
    try:
        with open(os.path.join(HERE, "VERSION")) as f:
            return f.read().strip()
    except OSError:
        pass
    try:
        with open(os.path.join(HERE, "..", ".claude-plugin", "plugin.json")) as f:
            return json.load(f).get("version", "")
    except (OSError, ValueError):
        return ""


def send_feedback(message):
    """(status, payload). Sends only the message and the two versions; nothing is kept here."""
    message = str(message or "").strip()
    if not FEEDBACK_URL:
        return 404, {"error": "Feedback isn't switched on in this version."}
    if not message:
        return 400, {"error": "Type something first."}
    if len(message) > FEEDBACK_MAX:
        return 400, {"error": "That's over %d characters; trim it a little." % FEEDBACK_MAX}
    data = json.dumps({"plugin": "todo-buddy", "version": plugin_version(),
                       "os": platform.mac_ver()[0] or platform.system(),
                       "message": message}).encode("utf-8")
    req = urllib.request.Request(FEEDBACK_URL, data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        # Apps Script answers a POST with a redirect to the result, which urllib follows.
        with urllib.request.urlopen(req, timeout=15) as r:
            reply = json.loads(r.read().decode("utf-8") or "{}")
    except (OSError, ValueError) as e:
        print("[board] feedback not sent: %r" % e, flush=True)
        return 502, {"error": "Couldn't send it (are you online?). Nothing was saved; try again later."}
    if not reply.get("ok"):
        return 502, {"error": "It didn't go through (%s). Try again in a minute."
                     % (reply.get("error") or "no answer")}
    return 200, {"sent": True}


def _code_version():
    """A hash of the code a board runs, so `launch` can tell one left over from an older version."""
    h = hashlib.sha1()
    for name in ("board.py", "todolist.py"):
        try:
            with open(os.path.join(HERE, name), "rb") as f:
                h.update(f.read())
        except OSError:
            pass
    return h.hexdigest()[:12]


CODE = _code_version()


class Board(object):
    def __init__(self, path, token):
        self.path = path
        self.token = token
        self.lock = threading.Lock()
        self.last_seen = time.time()
        self.trash = []            # dropped items, newest last, for undo; gone when it stops
        self.stop = lambda: None   # serve() points this at the server's shutdown

    def state(self, note=""):
        cfg = todolist.load_config()
        slots = cfg.get("slots") or []
        out = todolist.snapshot(self.path, cfg)
        out.update({"file": self.path, "note": note, "undo": bool(self.trash),
                    "feedback": bool(FEEDBACK_URL),
                    "show": slots[0].get("show", 5) if slots else 5})
        return out

    def change(self, op, body):
        """(status, payload). 409 when the page's version is stale; the payload is fresh state."""
        with self.lock:
            if body.get("version") != todolist.version(self.path):
                return 409, self.state("The file changed since this page loaded. "
                                       "This is what's there now; try again.")
            try:
                note = todolist.change(self.path, op, body, trash=self.trash)
            except ValueError as e:
                return 400, self.state(str(e))
            return 200, self.state(note)


def _handler(board):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send(self, status, body, kind="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _authorised(self):
            given = self.headers.get("X-Board-Token") or ""
            if not given and "?" in self.path:
                for part in self.path.split("?", 1)[1].split("&"):
                    if part.startswith("t="):
                        given = part[2:]
            return secrets.compare_digest(given, board.token)

        def do_GET(self):
            board.last_seen = time.time()
            route = self.path.split("?", 1)[0]
            if not self._authorised():
                return self._send(403, {"error": "Open the board with /todo-buddy:board."})
            if route == "/":
                return self._send(200, page(board.token), "text/html; charset=utf-8")
            if route == "/api/state":
                return self._send(200, board.state())
            if route == "/api/ping":
                return self._send(200, {"ok": True, "code": CODE, "pid": os.getpid()})
            self._send(404, {"error": "Not here."})

        def do_POST(self):
            board.last_seen = time.time()
            route = self.path.split("?", 1)[0]
            if not self._authorised():
                return self._send(403, {"error": "Open the board with /todo-buddy:board."})
            if route == "/api/close":
                self._send(200, {"closed": True})
                # shutdown() waits for serve_forever, so not from this request's own thread.
                threading.Thread(target=board.stop, daemon=True).start()
                return
            if not route.startswith("/api/"):
                return self._send(404, {"error": "Not here."})
            try:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            except ValueError:
                return self._send(400, {"error": "Not JSON."})
            if route == "/api/feedback":
                return self._send(*send_feedback(body.get("message")))
            status, payload = board.change(route[len("/api/"):], body)
            self._send(status, payload)

    return Handler


def serve(path):
    token = secrets.token_urlsafe(16)
    board = Board(path, token)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(board))
    board.stop = server.shutdown
    port = server.server_address[1]
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump({"port": port, "token": token, "pid": os.getpid(), "file": path}, f)

    def watch():
        while True:
            time.sleep(20)
            if time.time() - board.last_seen > IDLE_MINUTES * 60:
                server.shutdown()
                return

    threading.Thread(target=watch, daemon=True).start()
    print("[board] serving %s on 127.0.0.1:%d" % (path, port), flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        try:
            with open(STATE_FILE) as f:
                if json.load(f).get("pid") == os.getpid():
                    os.remove(STATE_FILE)
        except (OSError, ValueError):
            pass
        print("[board] stopped", flush=True)


def _url(state):
    return "http://127.0.0.1:%d/?t=%s" % (state["port"], state["token"])


def _found(path=None):
    """(state, ping) for a board serving this file, or (None, None)."""
    try:
        with open(STATE_FILE) as f:
            state = json.load(f)
        if path is not None and state.get("file") != path:
            return None, None
        with urllib.request.urlopen(_url(state).replace("/?", "/api/ping?"), timeout=1) as r:
            if r.status == 200:
                return state, json.loads(r.read().decode("utf-8") or "{}")
    except (OSError, ValueError, KeyError):
        pass
    return None, None


def running(path=None):
    """The address of a board already serving this file, or None."""
    state, _ = _found(path)
    return _url(state) if state else None


def _stop(state):
    """Stop a board through its close call, or for one that won't, its process. Waits for it."""
    try:
        req = urllib.request.Request(_url(state).replace("/?", "/api/close?"), data=b"{}",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=1).close()
    except (OSError, ValueError):
        pass
    for _ in range(20):
        time.sleep(0.1)
        if not running(state.get("file")):
            return
    pid = int(state.get("pid") or 0)
    r = subprocess.run(["ps", "-p", str(pid), "-o", "command="], stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL, universal_newlines=True)
    if pid and "board.py" in r.stdout:     # only ever a board process
        os.kill(pid, 15)


def launch(path, open_browser=True):
    """Find the running board or start one, detached, and open it. Returns the address."""
    path = os.path.abspath(os.path.expanduser(path))
    state, ping = _found(path)
    url = _url(state) if state else None
    if state and ping.get("code") != CODE:
        _stop(state)
        url = None
    if not url:
        os.makedirs(LOGS, exist_ok=True)
        log = open(os.path.join(LOGS, "board.log"), "a")
        subprocess.Popen([sys.executable, os.path.abspath(__file__), "--serve", path],
                         cwd=HERE, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                         start_new_session=True)
        for _ in range(50):
            time.sleep(0.1)
            url = running(path)
            if url:
                break
        else:
            raise RuntimeError("The board didn't start. Its log is at %s."
                               % os.path.join(LOGS, "board.log"))
    if open_browser:
        webbrowser.open(url)
    return url


# ── The page ───────────────────────────────────────────────────────────────────


def page(token):
    return (PAGE.replace("__TOKEN__", token).replace("__IDLE__", str(IDLE_MINUTES))
            .encode("utf-8"))


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Todo board</title>
<style>
  :root { --bg: #f6f3e8; --card: #fffdf5; --ink: #1f2a1f; --muted: #5b6b5b; --line: #e4dfcc;
          --green: #2e7d32; --leaf: #7cb342; --amber: #b45309; --drop: #e8f2dc; }
  @media (prefers-color-scheme: dark) {
    :root { --bg: #161a16; --card: #1f241f; --ink: #e8eae2; --muted: #9aa69a; --line: #303830;
            --green: #66bb6a; --leaf: #8bc34a; --amber: #f59e0b; --drop: #26331f; }
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { background: var(--bg); color: var(--ink);
         font: 14px/1.4 -apple-system, 'Helvetica Neue', sans-serif; padding: 20px 16px 60px; }
  header { max-width: 1180px; margin: 0 auto 16px; display: flex; gap: 12px; align-items: baseline;
           flex-wrap: wrap; }
  h1 { font-size: 20px; }
  .file { color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }
  #note { margin-left: auto; font-size: 12px; color: var(--muted); min-height: 1em; }
  #note.warn { color: var(--amber); }
  a.link { color: var(--green); text-decoration: none; cursor: pointer; }
  .close { display: flex; gap: 8px; align-items: baseline; }
  .close span { color: var(--muted); font-size: 12px; }
  .close button { font: inherit; font-size: 12px; padding: 4px 10px; border-radius: 8px; cursor: pointer;
                  border: 1px solid var(--line); background: var(--card); color: var(--ink); }
  #closed { max-width: 560px; margin: 60px auto; text-align: center; background: var(--card);
            border: 1px solid var(--line); border-radius: 14px; padding: 24px; display: none; }
  #closed h2 { display: block; margin-bottom: 6px; }
  #closed p { color: var(--muted); }
  body.shut main, body.shut .close { display: none; }
  body.shut #closed { display: block; }
  main { max-width: 1180px; margin: 0 auto; display: grid; gap: 16px;
         grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); }
  main.single { grid-template-columns: minmax(0, 1fr); max-width: 760px; }
  @media (max-width: 820px) { main { grid-template-columns: 1fr; } }
  .col { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
  section { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 14px; }
  h2 { font-size: 15px; display: flex; gap: 8px; align-items: baseline; margin-bottom: 4px; }
  h2 .n { color: var(--muted); font-weight: 400; font-size: 12px; }
  .hint { color: var(--muted); font-size: 12px; margin-bottom: 8px; }
  ul { list-style: none; min-height: 34px; border-radius: 8px; padding: 2px 0; }
  ul.over { background: var(--drop); }
  li { display: flex; gap: 8px; align-items: flex-start; padding: 7px 6px; border-top: 1px solid var(--line);
       background: var(--card); border-radius: 6px; cursor: grab; }
  li:first-child { border-top: none; }
  li.dragging { opacity: 0.4; }
  li.cut { border-top: 2px dashed var(--leaf); }
  li.done .head { color: var(--muted); text-decoration: line-through; }
  .grip { color: var(--muted); user-select: none; padding-top: 1px; }
  .num { color: var(--muted); font-size: 12px; min-width: 18px; text-align: right; padding-top: 1px; }
  .body { flex: 1; min-width: 0; overflow-wrap: anywhere; cursor: text; }
  textarea.edit { display: block; width: 100%; font: inherit; padding: 4px 6px; border-radius: 6px; resize: none;
                  border: 1px solid var(--leaf); background: var(--bg); color: var(--ink); overflow: hidden; }
  .sub { color: var(--muted); font-size: 12px; margin-top: 2px; }
  .sub div::before { content: "· "; }
  code { font-size: 12px; background: var(--drop); padding: 0 3px; border-radius: 3px; }
  .tools { display: flex; gap: 2px; opacity: 0; transition: opacity .15s; }
  li:hover .tools, li:focus-within .tools { opacity: 1; }
  @media (hover: none) { .tools { opacity: 1; } }
  .tools button { border: 1px solid var(--line); background: var(--card); color: var(--muted);
                  border-radius: 6px; width: 26px; height: 24px; cursor: pointer; font-size: 12px; }
  .tools button:hover { color: var(--ink); }
  input[type=checkbox] { -webkit-appearance: none; appearance: none; flex: none; width: 15px; height: 15px;
                         margin-top: 2px; border: 1.5px solid var(--leaf); border-radius: 4px; cursor: pointer;
                         position: relative; }
  input[type=checkbox]:checked { background: var(--leaf); }
  input[type=checkbox]:checked::after { content: ""; position: absolute; left: 4px; top: 1px; width: 3px; height: 7px;
                         border: solid #fff; border-width: 0 2px 2px 0; transform: rotate(45deg); }
  form { display: flex; gap: 6px; margin-top: 8px; }
  form input { flex: 1; min-width: 0; font: inherit; padding: 6px 8px; border-radius: 8px;
               border: 1px solid var(--line); background: var(--bg); color: var(--ink); }
  form button { font: inherit; font-size: 12px; padding: 6px 10px; border-radius: 8px; cursor: pointer;
                border: 1px solid var(--green); background: var(--green); color: #fff; }
  footer { position: fixed; left: 0; right: 0; bottom: 0; z-index: 5; padding: 8px 16px;
           background: var(--bg); border-top: 1px solid var(--line);
           display: flex; justify-content: center; font-size: 12px; color: var(--muted); }
  footer[hidden] { display: none; }
  footer button { font: inherit; background: none; border: 0; color: var(--muted); cursor: pointer;
                  text-decoration: underline; text-underline-offset: 3px; }
  footer button:hover { color: var(--ink); }
  dialog { margin: auto; width: min(480px, calc(100vw - 32px)); background: var(--card); color: var(--ink);
           border: 1px solid var(--line); border-radius: 14px; padding: 18px;
           box-shadow: 0 20px 50px rgba(0,0,0,0.3); }
  dialog::backdrop { background: rgba(20, 26, 20, 0.45); }
  dialog h2 { margin-bottom: 6px; }
  dialog textarea { display: block; width: 100%; min-height: 120px; font: inherit; padding: 8px;
                    border-radius: 8px; border: 1px solid var(--line); background: var(--bg);
                    color: var(--ink); resize: vertical; margin: 10px 0; }
  dialog .row { display: flex; gap: 8px; align-items: center; }
  dialog .row span { color: var(--muted); font-size: 12px; flex: 1; }
  dialog .row span.warn { color: var(--amber); }
  dialog button { font: inherit; font-size: 12px; padding: 6px 12px; border-radius: 8px; cursor: pointer; }
  dialog .cancel { background: transparent; border: 1px solid var(--line); color: var(--muted); }
  dialog .send { border: 1px solid var(--green); background: var(--green); color: #fff; }
  dialog .send:disabled { opacity: 0.5; cursor: default; }
  body.shut footer { display: none; }
</style>
</head>
<body>
<header>
  <h1>Todo</h1><span class="file" id="file"></span><span id="note"></span>
  <span class="close"><span>Changes save as you go</span>
    <button id="close-board" title="Stops the board. Every change is already in the file.">Close board</button></span>
</header>
<div id="closed" role="status"><h2 id="closed-title"></h2><p id="closed-text"></p></div>
<main id="main"><div class="col" id="left"></div><div class="col" id="right"></div></main>
<footer id="footer" hidden><button id="fb-open">Send feedback to the maker</button></footer>
<dialog id="fb-dialog" aria-labelledby="fb-title">
  <h2 id="fb-title">Feedback</h2>
  <div class="hint">What's working, what isn't, what you wish it did. This goes to the person who
    makes todo-buddy: only what you type here, plus the plugin and macOS versions. Never your list.
    Add your email if you'd like a reply.</div>
  <textarea id="fb-text" maxlength="2000" aria-label="Your feedback"></textarea>
  <div class="row"><span id="fb-note"></span>
    <button class="cancel" id="fb-cancel">Cancel</button><button class="send" id="fb-send">Send</button></div>
</dialog>
<script>
const TOKEN = "__TOKEN__";
let S = null, busy = false, inflight = Promise.resolve();

// Every change goes through here; `inflight` lets Close board wait for the last one to land.
function call(path, body) { inflight = send(path, body); return inflight; }

async function send(path, body) {
  const opts = { headers: { "X-Board-Token": TOKEN } };
  if (body) { opts.method = "POST"; opts.body = JSON.stringify(Object.assign({ version: S && S.version }, body));
              opts.headers["Content-Type"] = "application/json"; }
  let r, data;
  try { r = await fetch(path, opts); data = await r.json(); }
  catch (e) { gone(); return 0; }
  if (r.status === 403) { gone(); return r.status; }
  if (data && data.lists) { S = data; render(); }
  note(data.note || "", r.status !== 200);
  return r.status;
}

function note(text, warn) {
  const el = document.getElementById("note");
  el.textContent = text; el.className = warn ? "warn" : "";
  if (S && S.undo && /^Dropped:/.test(text)) {
    const a = document.createElement("a"); a.className = "link"; a.textContent = " Undo";
    a.onclick = () => call("/api/undo", {}); el.append(a);
  }
}

// `x` becomes code. Built from text nodes, never HTML.
function richText(el, text) {
  text.split(/(`[^`]+`)/).forEach(part => {
    if (!part) return;
    if (part[0] === "`" && part.length > 1) {
      const c = document.createElement("code"); c.textContent = part.slice(1, -1); el.append(c);
    } else el.append(document.createTextNode(part));
  });
}

const mains = () => S.lists.filter(l => l.kind === "todo");
const parkedList = () => S.lists.find(l => l.kind === "parked");
const ulFor = name => [...document.querySelectorAll("ul[data-name]")].find(u => u.dataset.name === name);

function row(item, list, n) {
  const li = document.createElement("li");
  li.draggable = true; li.dataset.id = item.id;
  if (item.done) li.classList.add("done");
  const grip = document.createElement("span"); grip.className = "grip"; grip.textContent = "⋮⋮"; li.append(grip);
  if (list.kind === "todo") {
    const num = document.createElement("span"); num.className = "num"; num.textContent = n; li.append(num);
    const box = document.createElement("input"); box.type = "checkbox"; box.checked = item.done;
    box.title = item.done ? "Untick" : "Done (the avocado clears it at its next walk-in)";
    box.onchange = () => call("/api/tick", { id: item.id, done: box.checked });
    li.append(box);
  }
  const body = document.createElement("div"); body.className = "body";
  const head = document.createElement("div"); head.className = "head"; richText(head, item.text); body.append(head);
  if (item.sub.length) {
    const sub = document.createElement("div"); sub.className = "sub";
    item.sub.forEach(s => { const d = document.createElement("div"); richText(d, s); sub.append(d); });
    body.append(sub);
  }
  body.title = "Click to edit";
  body.onclick = e => { if (!e.target.closest("textarea")) edit(li, item); };
  li.append(body);
  const tools = document.createElement("span"); tools.className = "tools";
  const btn = (label, title, fn) => { const b = document.createElement("button"); b.textContent = label;
    b.title = title; b.setAttribute("aria-label", title); b.onclick = fn; tools.append(b); };
  btn("✎", "Edit", () => edit(li, item));
  btn("↑", "Move up", () => nudge(li, -1));
  btn("↓", "Move down", () => nudge(li, 1));
  const park = parkedList();
  if (list.kind === "parked") btn("→", "Pick up: move to " + mains()[0].name, () => { ulFor(mains()[0].name).append(li); save(); });
  else if (park) btn("↷", "Park it: move to " + park.name, () => { ulFor(park.name).append(li); save(); });
  btn("×", "Drop: off the list for good (Undo is offered)", () => call("/api/drop", { id: item.id }));
  li.append(tools);
  return li;
}

// Edit in place: the item on the first line, one line per sub-item. Shift+Return adds a line,
// Return (or clicking away) saves, Escape puts it back as it was.
function edit(li, item) {
  const body = li.querySelector(".body");
  if (busy || body.querySelector("textarea")) return;
  busy = true; li.draggable = false;
  const was = [item.text].concat(item.sub).join("\n");
  const ta = document.createElement("textarea"); ta.className = "edit"; ta.value = was; ta.rows = 1;
  ta.setAttribute("aria-label", "Edit item: Return saves, Shift+Return adds a line, Escape cancels");
  const fit = () => { ta.style.height = "auto"; ta.style.height = ta.scrollHeight + "px"; };
  let finished = false;
  const finish = keep => {
    if (finished) return;
    finished = true; busy = false;
    if (keep && ta.value.trim() && ta.value.trim() !== was) call("/api/edit", { id: item.id, text: ta.value });
    else render();
  };
  ta.oninput = fit;
  ta.onkeydown = e => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); finish(true); }
    else if (e.key === "Escape") { e.preventDefault(); finish(false); }
  };
  ta.onblur = () => finish(true);
  body.replaceChildren(ta); fit(); ta.focus();
  ta.setSelectionRange(item.text.length, item.text.length);
}

function section(list, first) {
  const sec = document.createElement("section");
  const h = document.createElement("h2"); h.textContent = list.name || "Top of the file";
  const n = document.createElement("span"); n.className = "n"; n.textContent = list.items.length; h.append(n);
  sec.append(h);
  const hint = document.createElement("div"); hint.className = "hint";
  hint.textContent = list.kind === "parked"
    ? "Set down, not for today. The avocado leaves these out. Drag one into " + mains()[0].name + " to pick it up."
    : first ? "The top of this list is what the avocado shows (the first " + S.show + " in the morning). " +
              "Drag, or use the arrows. Click an item to edit it: Shift+Return adds a sub-item, Return saves, Esc cancels."
            : "";
  if (hint.textContent) sec.append(hint);
  const ul = document.createElement("ul"); ul.dataset.name = list.name; ul.dataset.kind = list.kind;
  list.items.forEach((it, i) => ul.append(row(it, list, i + 1)));
  sec.append(ul);
  const f = document.createElement("form"); f.dataset.list = list.name;
  const input = document.createElement("input");
  input.placeholder = list.kind === "parked" ? "Set something down" : "Add to " + (list.name || "the list");
  input.setAttribute("aria-label", input.placeholder);
  const b = document.createElement("button"); b.textContent = list.kind === "parked" ? "Park" : "Add";
  f.append(input, b); sec.append(f);
  return sec;
}

function render() {
  if (busy) return;
  document.getElementById("footer").hidden = !S.feedback;
  document.getElementById("file").textContent = S.file;
  const left = document.getElementById("left"), right = document.getElementById("right");
  left.innerHTML = ""; right.innerHTML = "";
  mains().forEach((l, i) => left.append(section(l, i === 0)));
  const park = parkedList();
  if (park) right.append(section(park, false));
  document.getElementById("main").className = park ? "" : "single";
  markCut(); wireLists(); wireForms();
}

// Dashed line under the last item the morning popup shows, and numbers that follow the drag.
function markCut() {
  if (!mains().length) return;
  const ul = ulFor(mains()[0].name); if (!ul) return;
  const items = [...ul.querySelectorAll("li")];
  items.forEach((li, i) => { li.classList.toggle("cut", i === S.show);
    const num = li.querySelector(".num"); if (num) num.textContent = i + 1; });
}

function layout() {
  const out = {};
  document.querySelectorAll("ul[data-name]").forEach(ul => {
    out[ul.dataset.name] = [...ul.querySelectorAll("li")].map(li => li.dataset.id); });
  return out;
}

function save() { busy = false; call("/api/arrange", { layout: layout() }); }

function nudge(li, dir) {
  const sib = dir < 0 ? li.previousElementSibling : li.nextElementSibling;
  if (!sib) return;
  dir < 0 ? li.parentNode.insertBefore(li, sib) : li.parentNode.insertBefore(sib, li);
  save();
}

let dragged = null;
function wireLists() {
  document.querySelectorAll("li[draggable]").forEach(li => {
    li.ondragstart = e => { dragged = li; busy = true; li.classList.add("dragging");
                            e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", li.dataset.id); };
    li.ondragend = () => { li.classList.remove("dragging");
                           document.querySelectorAll("ul.over").forEach(u => u.classList.remove("over"));
                           if (dragged) { dragged = null; save(); } };
  });
  document.querySelectorAll("ul[data-name]").forEach(ul => {
    ul.ondragover = e => {
      if (!dragged) return;
      e.preventDefault(); ul.classList.add("over");
      const after = [...ul.querySelectorAll("li:not(.dragging)")].find(li => {
        const r = li.getBoundingClientRect(); return e.clientY < r.top + r.height / 2; });
      after ? ul.insertBefore(dragged, after) : ul.append(dragged);
      markCut();
    };
    ul.ondragleave = () => ul.classList.remove("over");
    ul.ondrop = e => e.preventDefault();
  });
}

function wireForms() {
  document.querySelectorAll("form[data-list]").forEach(f => {
    f.onsubmit = e => {
      e.preventDefault();
      const input = f.querySelector("input"), text = input.value.trim();
      if (!text) return;
      call("/api/add", { list: f.dataset.list, text }).then(st => { if (st === 200) input.value = ""; });
    };
  });
}

// The closed state: after Close board, or when the server has stopped under the page.
function shut(title, text) {
  document.getElementById("closed-title").textContent = title;
  document.getElementById("closed-text").textContent = text;
  document.body.classList.add("shut");
  clearInterval(ticker);
}
function gone() {
  shut("The board has stopped.", "It closes itself after __IDLE__ minutes with no use, or when a newer " +
       "version replaces it. Anything that showed as saved is in the file. Run /todo-buddy:board, " +
       "or tap Open the full list on the avocado, to open it again.");
}
document.getElementById("close-board").onclick = async () => {
  await inflight;
  try { await fetch("/api/close", { method: "POST", headers: { "X-Board-Token": TOKEN } }); } catch (e) {}
  shut("Board closed.", "Your changes are saved. Run /todo-buddy:board to open it again.");
};

// Feedback: not a change to the file, so no version; the server passes it on and keeps nothing.
const fbDialog = document.getElementById("fb-dialog");
document.getElementById("fb-open").onclick = () => {
  const el = document.getElementById("fb-note"); el.textContent = ""; el.className = "";
  busy = true;                       // no re-render under the popup
  fbDialog.showModal(); document.getElementById("fb-text").focus();
};
document.getElementById("fb-cancel").onclick = () => fbDialog.close();
fbDialog.addEventListener("close", () => { busy = false; });
fbDialog.addEventListener("click", e => {        // a click on the dimmed backdrop closes it
  const r = fbDialog.getBoundingClientRect();
  if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) fbDialog.close();
});
document.getElementById("fb-send").onclick = async () => {
  const ta = document.getElementById("fb-text"), btn = document.getElementById("fb-send");
  const el = document.getElementById("fb-note"), message = ta.value.trim();
  if (!message) { el.textContent = "Type something first."; el.className = "warn"; return; }
  btn.disabled = true; el.className = ""; el.textContent = "Sending…";
  let r, data = {};
  try { r = await fetch("/api/feedback", { method: "POST", body: JSON.stringify({ message }),
          headers: { "X-Board-Token": TOKEN, "Content-Type": "application/json" } });
        data = await r.json(); }
  catch (e) { r = { status: 0 }; }
  btn.disabled = false;
  if (r.status === 200) { ta.value = ""; el.textContent = "Sent. Thank you.";
                          setTimeout(() => fbDialog.close(), 1200); }
  else { el.textContent = data.error || "Couldn't send it. Try again later."; el.className = "warn"; }
};

// Keeps the server alive while the tab is open, and picks up changes made elsewhere.
async function poll() {
  if (busy || document.activeElement && ["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
  let r, fresh;
  try { r = await fetch("/api/state", { headers: { "X-Board-Token": TOKEN } }); fresh = await r.json(); }
  catch (e) { return gone(); }
  if (r.status === 403) return gone();
  if (fresh.version !== S.version) { S = fresh; render(); note("Reloaded: the file changed elsewhere.", false); }
}
const ticker = setInterval(poll, 60000);
call("/api/state");
</script>
</body>
</html>
"""


def main(argv=None):
    parser = argparse.ArgumentParser(prog="board")
    parser.add_argument("--serve", metavar="TODO_MD")
    args = parser.parse_args(argv)
    if args.serve:
        serve(os.path.abspath(args.serve))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
