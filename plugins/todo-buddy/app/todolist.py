"""The todo file: read its open items, tick them, add to it, clear what's ticked.

The only code that writes the todo file. Edits are line-based: every line it doesn't
change stays byte for byte, because people point this at their own notes.

Used by buddy.py (the popup) and by the plugin's scripts/todo.py (the commands).
Stdlib only, so the commands run without the buddy's venv.
"""
import json
import os
import re

HOME_DIR = os.environ.get("TODO_BUDDY_HOME") or os.path.expanduser(
    "~/Library/Application Support/todo-buddy")
CONFIG_FILE = os.environ.get("TODO_BUDDY_CONFIG") or os.path.join(HOME_DIR, "config.json")

DEFAULT_FILE = "~/TODO.md"
DEFAULT_SECTION = "Today"
TEMPLATE = "# TODO\n\n## Today\n"

ITEM_RE = re.compile(r"^[-*] \[( |x|X)\] (.*)$")


def load_config():
    try:
        with open(CONFIG_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def todo_path(cfg=None):
    cfg = load_config() if cfg is None else cfg
    return os.path.expanduser(cfg.get("todo_file") or DEFAULT_FILE)


def section(cfg=None):
    cfg = load_config() if cfg is None else cfg
    return cfg.get("section", DEFAULT_SECTION)


# ── Reading ────────────────────────────────────────────────────────────────────


def _read(path):
    # newline="" keeps \r\n as it is; split/join on \n is then lossless.
    with open(path, encoding="utf-8", newline="") as f:
        return f.read().split("\n")


def _write(path, lines):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write("\n".join(lines))
    os.replace(tmp, path)


def _item(line):
    """(ticked, text) for a top-level checkbox line, else None."""
    m = ITEM_RE.match(line.rstrip("\r"))
    return (m.group(1) != " ", m.group(2).strip()) if m else None


def _inside(lines, name):
    """Per line: is it inside '## <name>'? Every line counts when name is empty."""
    if not name:
        return [True] * len(lines)
    out, on = [], False
    for line in lines:
        if line.startswith("## "):
            on = line[3:].strip() == name
            out.append(False)
        else:
            out.append(on)
    return out


def headline(text):
    """An item trimmed to what fits in a bubble: no ' — why', no ↳ refs, no backticks."""
    text = text.split(" — ")[0]
    text = " ".join(w for w in text.split() if not w.startswith("↳")).replace("`", "").strip()
    return text if len(text) <= 70 else text[:67] + "…"


def items(path, name="", ticked=False):
    """Top-level items under '## <name>' (the whole file when empty), open or ticked.

    Each is {n, line, raw, text, full, section}: `line` is the 0-based line number and
    `raw` the line as it is, so a later write can check it is still the same item.
    """
    try:
        lines = _read(path)
    except OSError:
        return []
    out, here = [], ""
    inside = _inside(lines, name)
    for i, line in enumerate(lines):
        if line.startswith("## "):
            here = line[3:].strip()
        it = _item(line)
        if inside[i] and it and it[0] == ticked:
            out.append({"n": len(out) + 1, "line": i, "raw": line, "text": headline(it[1]),
                        "full": it[1], "section": here})
    return out


def open_items(path, name):
    return items(path, name)


def find(candidates, query):
    """Items matching a number, an exact text, or else words from the text."""
    q = " ".join(query.split()).lower()
    if q.isdigit():
        return [it for it in candidates if it["n"] == int(q)]
    exact = [it for it in candidates if q in (it["full"].lower(), it["text"].lower())]
    return exact or [it for it in candidates if q in it["full"].lower()]


def headings(path):
    try:
        return [l[3:].strip() for l in _read(path) if l.startswith("## ")]
    except OSError:
        return []


# ── Writing ────────────────────────────────────────────────────────────────────


def init(path):
    """Create the file from the template. Never overwrites; True when it was created."""
    if os.path.exists(path):
        return False
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(TEMPLATE)
    return True


def _forms(raw):
    """The same item open and ticked, so a toggle finds it whichever state it is in."""
    it = _item(raw)
    if not it:
        return set()
    head, tail = raw[:2], raw[5:]
    return {head + "[ ]" + tail, head + "[x]" + tail, head + "[X]" + tail}


def set_done(path, line, raw, done=True):
    """Tick (or untick) the item `raw` at `line`. False, and no write, if it can't be found.

    If the file changed since `raw` was read, the one line that is still that item is used;
    none or several means the item isn't safely there, so nothing is written.
    """
    forms = _forms(raw)
    if not forms:
        return False
    try:
        lines = _read(path)
    except OSError:
        return False
    if not (0 <= line < len(lines) and lines[line] in forms):
        hits = [i for i, l in enumerate(lines) if l in forms]
        if len(hits) != 1:
            return False
        line = hits[0]
    new = lines[line][:2] + ("[x]" if done else "[ ]") + lines[line][5:]
    if new != lines[line]:
        lines[line] = new
        _write(path, lines)
    return True


def _indented(line):
    return line[:1] in (" ", "\t")


def prune_done(path, name):
    """Delete ticked items under '## <name>', with their sub-items. Returns how many went."""
    try:
        lines = _read(path)
    except OSError:
        return 0
    inside = _inside(lines, name)
    keep, gone, i = [], 0, 0
    while i < len(lines):
        it = _item(lines[i])
        if inside[i] and it and it[0]:
            gone += 1
            i += 1
            while i < len(lines):
                if _indented(lines[i]) and lines[i].strip():
                    i += 1
                elif not lines[i].strip():
                    # A blank line belongs to the item only if more of its sub-items follow.
                    j = i
                    while j < len(lines) and not lines[j].strip():
                        j += 1
                    if j < len(lines) and _indented(lines[j]):
                        i = j
                    else:
                        break
                else:
                    break
            continue
        keep.append(lines[i])
        i += 1
    if gone:
        _write(path, keep)
    return gone


def add(path, texts, name):
    """Add open items under '## <name>' (end of file when empty). Returns (added, skipped).

    Creates the file, and the section, when missing. An item already open anywhere in the
    file is skipped, ignoring case and spacing.
    """
    init(path)
    have = {it["full"].lower() for it in items(path)}
    added, skipped = [], []
    for t in texts:
        t = " ".join(t.split())
        if not t:
            continue
        if t.lower() in have:
            skipped.append(t)
        else:
            have.add(t.lower())
            added.append(t)
    if not added:
        return added, skipped

    lines = _read(path)
    eol = "\r" if lines and lines[0].endswith("\r") else ""
    new = ["- [ ] " + t + eol for t in added]

    if name:
        heads = [i for i, l in enumerate(lines)
                 if l.startswith("## ") and l[3:].strip() == name]
        if not heads:
            trailing = lines[-1] == ""
            while lines and not lines[-1].strip():
                lines.pop()
            lines += ([eol] if lines else []) + ["## " + name + eol, eol] + new
            if trailing:
                lines.append("")
            _write(path, lines)
            return added, skipped
        start = heads[0] + 1
        end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")),
                   len(lines))
    else:
        start, end = 0, len(lines)

    body = [i for i in range(start, end) if lines[i].strip()]
    if body:
        at = body[-1] + 1
    else:
        at, new = start, ([eol] + new) if name else new
    lines[at:at] = new
    _write(path, lines)
    return added, skipped
