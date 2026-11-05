"""The todo file: read its open items, tick them, add to it, clear what's ticked, and move
whole items about for the board (reorder, park, drop, edit).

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
DEFAULT_PARKED = "Parked"
TEMPLATE = "# TODO\n\n## Today\n"

ITEM_RE = re.compile(r"^[-*] \[( |x|X)\] (.*)$")
BULLET_RE = re.compile(r"^[-*] (.*)$")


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


def parked(cfg=None):
    """The heading for things set down but not for today. "" turns parking off."""
    cfg = load_config() if cfg is None else cfg
    return cfg.get("parked", DEFAULT_PARKED)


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


def _inside(lines, name, exclude=""):
    """Per line: is it inside '## <name>'? With name empty, every line not under '## <exclude>'."""
    out, on = [], not name
    for line in lines:
        if line.startswith("## "):
            here = line[3:].strip()
            on = here == name if name else not (exclude and here == exclude)
            out.append(False)
        else:
            out.append(on)
    return out


def headline(text):
    """An item trimmed to what fits in a bubble: no ' — why', no ↳ refs, no backticks."""
    text = text.split(" — ")[0]
    text = " ".join(w for w in text.split() if not w.startswith("↳")).replace("`", "").strip()
    return text if len(text) <= 70 else text[:67] + "…"


def items(path, name="", ticked=False, exclude=""):
    """Top-level items under '## <name>' (the whole file but '## <exclude>' when empty), open
    or ticked.

    Each is {n, line, raw, text, full, section}: `line` is the 0-based line number and
    `raw` the line as it is, so a later write can check it is still the same item.
    """
    try:
        lines = _read(path)
    except OSError:
        return []
    out, here = [], ""
    inside = _inside(lines, name, exclude)
    for i, line in enumerate(lines):
        if line.startswith("## "):
            here = line[3:].strip()
        it = _item(line)
        if inside[i] and it and it[0] == ticked:
            out.append({"n": len(out) + 1, "line": i, "raw": line, "text": headline(it[1]),
                        "full": it[1], "section": here})
    return out


def open_items(path, name, exclude=""):
    return items(path, name, exclude=exclude)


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


def _block_end(lines, i, end=None):
    """The line after the item at `i` and its indented sub-items (blank lines between them too)."""
    end = len(lines) if end is None else end
    i += 1
    while i < end:
        if _indented(lines[i]) and lines[i].strip():
            i += 1
        elif not lines[i].strip():
            # A blank line belongs to the item only if more of its sub-items follow.
            j = i
            while j < end and not lines[j].strip():
                j += 1
            if j < end and _indented(lines[j]):
                i = j
            else:
                break
        else:
            break
    return i


def prune_done(path, name, exclude=""):
    """Delete ticked items under '## <name>', with their sub-items. Returns how many went."""
    try:
        lines = _read(path)
    except OSError:
        return 0
    inside = _inside(lines, name, exclude)
    keep, gone, i = [], 0, 0
    while i < len(lines):
        it = _item(lines[i])
        if inside[i] and it and it[0]:
            gone += 1
            i = _block_end(lines, i)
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


# ── Whole items: the board's moves, park and drop ──────────────────────────────
#
# A "list" is one '## heading' and the top-level items under it. Under the heading the avocado
# reads, an item is a checkbox line; under the parked heading, any top-level bullet. Each item
# is a block: its line plus its indented sub-items. Moves rewrite only the blocks; notes,
# '###' lines and blank lines between items stay where they are, byte for byte.


def version(path):
    """A short hash of the file as it is now ("" when missing). Every board write checks it."""
    import hashlib
    try:
        with open(path, "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()[:12]
    except OSError:
        return ""


def _eol(lines):
    return "\r" if lines and lines[0].endswith("\r") else ""


def _bullet(line):
    """The text of a top-level plain bullet (not a checkbox), else None."""
    line = line.rstrip("\r")
    if ITEM_RE.match(line):
        return None
    m = BULLET_RE.match(line)
    return m.group(1).strip() if m and m.group(1).strip() else None


def _region(lines, name):
    """(start, end) of the lines under the first '## <name>', or None. "" is the part above
    the first heading."""
    heads = [i for i, l in enumerate(lines) if l.startswith("## ")]
    if not name:
        return (0, heads[0] if heads else len(lines))
    for k, h in enumerate(heads):
        if lines[h][3:].strip() == name:
            return (h + 1, heads[k + 1] if k + 1 < len(heads) else len(lines))
    return None


def _is_head(line, kind):
    return bool(_item(line)) or (kind == "parked" and _bullet(line) is not None)


def _spans(lines, name, kind):
    """[(start, end)] of every item block in the list."""
    reg = _region(lines, name)
    if not reg:
        return []
    out, i = [], reg[0]
    while i < reg[1]:
        if _is_head(lines[i], kind):
            j = _block_end(lines, i, reg[1])
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def _sub_text(line):
    t = line.strip()
    return t[2:].strip() if t[:2] in ("- ", "* ") else t


def _view(block):
    """What the board shows for a block: its text, ticked or not, and its sub-items' text."""
    it = _item(block[0])
    text, done = (it[1], it[0]) if it else (_bullet(block[0]) or "", False)
    return {"text": text, "done": done, "sub": [_sub_text(l) for l in block[1:] if l.strip()]}


def _as_kind(block, kind):
    """A block moved into a list of `kind`: parked items lose their checkbox, todo items get one."""
    head, eol = block[0].rstrip("\r"), "\r" if block[0].endswith("\r") else ""
    it = _item(head)
    if kind == "parked" and it:
        head = head[:2] + it[1]
    elif kind == "todo" and not it:
        head = head[:2] + "[ ] " + (_bullet(head) or "")
    return [head + eol] + block[1:]


def _blocks(lines, name, kind):
    return [lines[a:b] for a, b in _spans(lines, name, kind)]


def _put(lines, name, kind, blocks):
    """Make the list under '## <name>' hold exactly `blocks`, in that order. Returns new lines.

    The k-th existing block's place gets the k-th new block; extra blocks go after the last
    one (or after the heading's last line of text); places left over are removed. A missing
    heading is added at the end of the file.
    """
    eol = _eol(lines)
    blocks = [_as_kind(b, kind) for b in blocks]
    reg = _region(lines, name)
    if reg is None:
        if not blocks:
            return list(lines)
        lines = list(lines)
        trailing = bool(lines) and lines[-1] == ""
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ([eol] if lines else []) + ["## " + name + eol, eol]
        for b in blocks:
            lines += b
        if trailing:
            lines.append("")
        return lines

    starts = dict(_spans(lines, name, kind))
    out, k, last, i = list(lines[:reg[0]]), 0, None, reg[0]
    while i < reg[1]:
        if i in starts:
            if k < len(blocks):
                out += blocks[k]
                last = len(out)
                k += 1
            i = starts[i]
        else:
            out.append(lines[i])
            i += 1
    if k < len(blocks):
        rest = [l for b in blocks[k:] for l in b]
        if last is None:
            body = [j for j in range(reg[0], len(out)) if out[j].strip()]
            if body:
                last = body[-1] + 1
            else:
                last = reg[0]
                if name:
                    rest = [eol] + rest
        out[last:last] = rest
        after = last + len(rest)
        if after < len(out) and out[after].startswith("## "):
            out.insert(after, eol)      # keep a blank line before the next heading
    return out + lines[reg[1]:]


def board_lists(path, cfg=None):
    """The lists the board shows: [(heading, kind)].

    The heading the avocado reads, or with that set to "" every heading holding checkbox items;
    then the parked heading, when parking is on.
    """
    cfg = load_config() if cfg is None else cfg
    main, park = section(cfg), parked(cfg)
    if main:
        out = [(main, "todo")]
    else:
        try:
            lines = _read(path)
        except OSError:
            lines = []
        names = [""] + [l[3:].strip() for l in lines if l.startswith("## ")]
        out, seen = [], set()
        for n in names:
            if n in seen or (park and n == park):
                continue
            seen.add(n)
            if _spans(lines, n, "todo"):
                out.append((n, "todo"))
        if not out:
            out = [(DEFAULT_SECTION, "todo")]
    if park and park != main:
        out.append((park, "parked"))
    return out


def snapshot(path, cfg=None):
    """Every item in the board's lists, with ids good for this version of the file only."""
    try:
        lines = _read(path)
    except OSError:
        lines = []
    out = []
    for li, (name, kind) in enumerate(board_lists(path, cfg)):
        out.append({"name": name, "kind": kind, "items": [
            dict(_view(b), id="%d.%d" % (li, bi))
            for bi, b in enumerate(_blocks(lines, name, kind))]})
    return {"lists": out, "version": version(path)}


def _clean(text):
    return " ".join(str(text).split())


def change(path, op, body, cfg=None, trash=None):
    """One change from the board (or `drop`). Writes the file; returns a short line saying what
    happened. ValueError, and no write, when it can't be done.

    The caller checks the version first: ids are positions in the file as it was read.
    ops: arrange {layout: {heading: [ids]}}, tick {id, done}, edit {id, text}, drop {id},
         undo {}, add {list, text}.
    """
    init(path)
    lines = _read(path)
    wanted = board_lists(path, cfg)
    blocks = {}
    for li, (name, kind) in enumerate(wanted):
        for bi, b in enumerate(_blocks(lines, name, kind)):
            blocks["%d.%d" % (li, bi)] = b
    kinds = dict(wanted)

    def where(id_):
        if id_ not in blocks:
            raise ValueError("That item isn't on the list any more.")
        li, bi = (int(x) for x in id_.split("."))
        return wanted[li][0], wanted[li][1], bi

    def current(name, kind):
        return _blocks(lines, name, kind)

    if op == "arrange":
        layout = body.get("layout") or {}
        placed = [i for name, _ in wanted for i in layout.get(name, [])]
        if sorted(placed) != sorted(blocks) or any(n not in kinds for n in layout):
            raise ValueError("That order doesn't hold every item exactly once; nothing changed.")
        # Bottom of the file first, so the places above stay put while each list is rewritten.
        order = sorted(wanted, key=lambda w: (_region(lines, w[0]) or (len(lines) + 1, 0))[0],
                       reverse=True)
        new = lines
        for name, kind in order:
            if _region(new, name) is not None:
                new = _put(new, name, kind, [blocks[i] for i in layout.get(name, [])])
        for name, kind in wanted:            # headings that don't exist yet, at the end
            if _region(new, name) is None:
                new = _put(new, name, kind, [blocks[i] for i in layout.get(name, [])])
        if new != lines:
            _write(path, new)
        return "Saved the new order."

    if op == "tick":
        name, kind, bi = where(str(body.get("id", "")))
        a = _spans(lines, name, kind)[bi][0]
        if kind != "todo" or not _item(lines[a]):
            raise ValueError("Parked items have no tick. Move it to %s first." % section(cfg))
        lines[a] = lines[a][:2] + ("[x]" if body.get("done", True) else "[ ]") + lines[a][5:]
        _write(path, lines)
        return ("Ticked: %s" if body.get("done", True) else "Unticked: %s") % _view([lines[a]])["text"]

    if op == "edit":
        name, kind, bi = where(str(body.get("id", "")))
        parts = [l.rstrip() for l in str(body.get("text", "")).split("\n")]
        parts = [p for p in parts if p.strip()]
        if not parts:
            raise ValueError("An item needs some words. To take it off the list, drop it.")
        have = current(name, kind)
        old = have[bi]
        eol = "\r" if old[0].endswith("\r") else ""
        head = old[0].rstrip("\r")
        it = _item(head)
        lead = head[:6] if it else head[:2]
        new = [lead + _clean(parts[0]) + eol]
        subs = [_clean(_sub_text(p)) for p in parts[1:]]
        if subs == [_clean(t) for t in _view(old)["sub"]]:
            new += old[1:]                  # sub-items untouched: keep them byte for byte
        else:
            new += ["  - " + t + eol for t in subs]
        have[bi] = new
        _write(path, _put(lines, name, kind, have))
        return "Saved: %s" % _clean(parts[0])

    if op == "drop":
        name, kind, bi = where(str(body.get("id", "")))
        have = current(name, kind)
        gone = have.pop(bi)
        if trash is not None:
            trash.append((name, kind, bi, gone))
        _write(path, _put(lines, name, kind, have))
        return "Dropped: %s" % _view(gone)["text"]

    if op == "undo":
        if not trash:
            raise ValueError("Nothing to undo.")
        name, kind, bi, block = trash.pop()
        have = current(name, kind)
        have.insert(min(bi, len(have)), block)
        _write(path, _put(lines, name, kind, have))
        return "Back: %s" % _view(block)["text"]

    if op == "add":
        name, text = str(body.get("list", "")), _clean(body.get("text", ""))
        if name not in kinds:
            raise ValueError("Add it where?")
        if not text:
            raise ValueError("Nothing to add.")
        kind = kinds[name]
        if kind == "todo":
            added, _ = add(path, [text], name)
        else:
            added = park(path, [text], name)[0]
        return ("Added: %s" if added else "Already on the list: %s") % text

    raise ValueError("Unknown change: %s" % op)


def park(path, texts, name):
    """Add plain bullets under '## <name>'. Returns (added, skipped); skips ones already there."""
    init(path)
    lines = _read(path)
    eol = _eol(lines)
    have = _blocks(lines, name, "parked")
    seen = {_view(b)["text"].lower() for b in have}
    added, skipped = [], []
    for t in texts:
        t = _clean(t)
        if not t:
            continue
        if t.lower() in seen:
            skipped.append(t)
        else:
            seen.add(t.lower())
            added.append(t)
            have.append(["- " + t + eol])
    if added:
        _write(path, _put(lines, name, "parked", have))
    return added, skipped


def listed(path, cfg=None):
    """Open items anywhere but the parked heading, then the parked ones, numbered in one run.

    The numbers `list` prints, and the ones `done` and `drop` take.
    """
    cfg = load_config() if cfg is None else cfg
    park = parked(cfg)
    out = items(path, exclude=park)
    if park:
        try:
            lines = _read(path)
        except OSError:
            lines = []
        for a, b in _spans(lines, park, "parked"):
            v = _view(lines[a:b])
            out.append({"n": len(out) + 1, "line": a, "raw": lines[a], "text": headline(v["text"]),
                        "full": v["text"], "section": park, "parked": True})
    return out


def drop(path, it):
    """Delete the item `it` (from `listed`) and its sub-items. False, and no write, if the file
    no longer has it where it was read."""
    try:
        lines = _read(path)
    except OSError:
        return False
    a = it["line"]
    if not (0 <= a < len(lines) and lines[a] == it["raw"]):
        hits = [i for i, l in enumerate(lines) if l == it["raw"]]
        if len(hits) != 1:
            return False
        a = hits[0]
    del lines[a:_block_end(lines, a)]
    _write(path, lines)
    return True


def parked_items(path, name):
    """[{n, text, full, sub}] for the items under '## <name>', the parked heading."""
    if not name:
        return []
    try:
        lines = _read(path)
    except OSError:
        return []
    out = []
    for b in _blocks(lines, name, "parked"):
        v = _view(b)
        out.append({"n": len(out) + 1, "text": headline(v["text"]), "full": v["text"],
                    "sub": v["sub"]})
    return out
