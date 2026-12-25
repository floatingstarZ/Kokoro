"""Opt-in, offline memory experiment. The host binds the identity, project and directory."""

import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from kokoro.core.long_memory import add, initialize, private_input, terms

SCHEMA = """
CREATE TABLE IF NOT EXISTS publications(
    node_id INTEGER PRIMARY KEY REFERENCES node(id), shared_id INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS evidence ON node(ref);
CREATE VIRTUAL TABLE IF NOT EXISTS local_index USING fts5(tokens);
CREATE TABLE IF NOT EXISTS muted(key TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS board.summary(
    id INTEGER PRIMARY KEY AUTOINCREMENT, author TEXT NOT NULL, area TEXT NOT NULL,
    topic TEXT NOT NULL, body TEXT, origin TEXT NOT NULL, at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(author, area, topic)
);
CREATE VIRTUAL TABLE IF NOT EXISTS board.words USING fts5(tokens);
"""
FIELDS = {
    "recall": {"query"},
    "remember": {"text", "visibility", "topic", "scope", "kind"},
    "forget_shared": {"topic", "scope"},
    "feedback": {"text", "target", "action"},
}


def clean(value, limit):
    if (
        not isinstance(value, str)
        or not 0 < len(value.strip()) <= limit
        or "\x00" in value
    ):
        raise ValueError("invalid text")
    return value.strip()


def tokens(value):
    return " ".join(sorted(terms(value)))


def publish(db, author, area, topic, body, origin="note"):
    """Caller owns the transaction. A withdrawal hides an older Markdown entry too."""
    old = db.execute(
        "SELECT id,body,origin FROM board.summary WHERE author=? AND area=? AND topic=?",
        (author, area, topic),
    ).fetchone()
    if old:
        if (origin == "markdown" and old[2] != origin) or old[1:] == (body, origin):
            return old[0]
        db.execute("DELETE FROM board.words WHERE rowid=?", (old[0],))
        db.execute("DELETE FROM board.summary WHERE id=?", (old[0],))
    key = db.execute(
        "INSERT INTO board.summary(author,area,topic,body,origin) VALUES(?,?,?,?,?)",
        (author, area, topic, body, origin),
    ).lastrowid
    if body is not None:
        db.execute(
            "INSERT INTO board.words(rowid,tokens) VALUES(?,?)",
            (key, tokens(topic + " " + body)),
        )
    return key


class Memory:
    def __init__(self, root, sid, project, *, graph=None):
        if not isinstance(sid, str) or not re.fullmatch("[0-9a-f]{32}", sid):
            raise ValueError("invalid identity")
        self.sid = sid
        self.project = clean(project, 64)
        if not re.fullmatch(r"\w[\w.-]*", self.project):
            raise ValueError("invalid project")
        root = Path(root)
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        folder = graph or root / "private" / self.project / sid
        if graph is None and not folder.exists():
            initialize(folder, [])
        self.db = sqlite3.connect(
            (folder / "graph.db").resolve().as_uri() + "?mode=rw", uri=True, timeout=0.1
        )
        try:
            self.db.execute(
                "ATTACH DATABASE ? AS board", (str(root / "shared.sqlite"),)
            )
            self.db.executescript(SCHEMA)
        except Exception:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def import_legacy(self, directory):
        """One-off, explicit offline snapshot of scoped summaries. Never a live directory scan."""
        if directory.is_symlink():
            raise ValueError("unsafe directory")
        with self.db:
            for file in sorted(directory.glob("*.md")):
                match = re.fullmatch(r"\w[\w.-]{0,31}--([a-f0-9]{32})\.md", file.name)
                if not match or file.is_symlink() or not file.is_file():
                    continue
                info = file.stat()
                if info.st_nlink != 1 or info.st_size > 1024 * 1024:
                    continue
                for line in file.read_text(encoding="utf-8").splitlines():
                    parsed = re.fullmatch(
                        r"- \*\*(通用|项目 \w[\w.-]*) / ([^*]{1,80})\*\* (.{1,800})",
                        line,
                    )
                    if not parsed:
                        continue
                    area, topic, body = parsed.groups()
                    area = "*" if area == "通用" else area[3:]
                    publish(
                        self.db,
                        match[1],
                        area,
                        clean(topic, 80),
                        clean(body, 800),
                        "markdown",
                    )

    def input(self, turn, text):
        clean(turn, 160)
        clean(text, 1_000_000)
        with self.db:
            if not private_input(text):
                keep_current = False
                if text.lstrip().startswith("<send_user_message_question_reply>"):
                    row = self.db.execute(
                        "SELECT n.op,n.kind,n.source FROM meta m JOIN node n ON n.id=m.value "
                        "WHERE m.key='current'"
                    ).fetchone()
                    if row and row[1:] == ("E", "当前输入"):
                        op = row[0]
                        suffix = op[len(turn) + 1:] if op.startswith(turn + ":") else ""
                        keep_current = op == turn or re.fullmatch(r"[1-9][0-9]*", suffix) is not None
                if not keep_current:
                    self.db.execute("DELETE FROM meta WHERE key='current'")
                return None
            self.db.execute("DELETE FROM meta WHERE key='current'")
            # Keep repeated steers, including identical messages, within the same native turn.
            index = self.db.execute(
                "SELECT count(*) FROM node WHERE op=? OR op GLOB ?",
                (turn, turn + ":[0-9]*"),
            ).fetchone()[0]
            op = turn if not index else f"{turn}:{index}"
            event = add(self.db, op, "E", text, "当前输入")
            self.db.execute("INSERT INTO meta VALUES('current',?)", (event,))
            self._index()
        return event

    def _index(self):
        # Pick up completed replies written by native delivery since the last input.
        row = self.db.execute("SELECT value FROM meta WHERE key='indexed'").fetchone()
        last = int(row[0]) if row else 0
        start = last
        for last, kind, body, shared in self.db.execute(
            "SELECT id,kind,body,node_id FROM node LEFT JOIN publications ON node_id=id "
            "WHERE id>? ORDER BY id",
            (start,),
        ):
            if kind != "F" and not shared:
                self.db.execute(
                    "INSERT INTO local_index(rowid,tokens) VALUES(?,?)",
                    (last, tokens(body)),
                )
        self.db.execute("INSERT OR REPLACE INTO meta VALUES('indexed',?)", (last,))

    def _current(self):
        row = self.db.execute("SELECT value FROM meta WHERE key='current'").fetchone()
        if not row:
            raise ValueError("private input required")
        return int(row[0])

    def _lookup(self, key):
        if key.startswith("#"):
            row = self.db.execute(
                "SELECT source,body,ref FROM node WHERE id=?", (int(key[1:]),)
            ).fetchone()
            if row:
                src, body, ref = row
                return f"{key} 私有·{src} {body[:1400]}" + (
                    f" [依据 #{ref}]" if ref else ""
                )
        else:
            row = self.db.execute(
                "SELECT author,area,topic,body,origin,at FROM board.summary "
                "WHERE id=? AND area IN (?, '*') AND body IS NOT NULL",
                (int(key[1:]), self.project),
            ).fetchone()
            if row:
                author, area, topic, body, origin, at = row
                return f"{key} 共享·{origin} {area}/{topic} · {author} · {at} · {body}"
        return None

    def candidates(self, query, *, automatic=False):
        current = self._current()
        if not automatic and re.fullmatch(
            r"[#S][1-9]\d{0,15}(?:\s+[#S][1-9]\d{0,15}){0,7}", query
        ):
            return list(dict.fromkeys(re.findall(r"[#S]\d+", query)))
        keys = sorted(terms(query), key=lambda t: (-len(t), t))[:64]
        if not keys:
            return []
        expr = " OR ".join(f'"{k}"' for k in keys)
        # Separate budgets prevent a popular shared rule from burying a recent private correction.
        shared = self.db.execute(
            "SELECT s.id FROM board.words w JOIN board.summary s ON s.id=w.rowid "
            "WHERE words MATCH ? AND s.area IN (?, '*') ORDER BY s.area='*',w.rank,s.id DESC LIMIT 6",
            (expr, self.project),
        )
        ids = [f"S{i}" for (i,) in shared]
        for order, limit in (("n.id DESC", 2), ("f.rank,n.id DESC", 4)):
            result = self.db.execute(
                "SELECT n.id FROM local_index f JOIN node n ON n.id=f.rowid "
                "WHERE local_index MATCH ? AND n.id!=? "
                "AND NOT EXISTS (SELECT 1 FROM node source JOIN publications p ON p.node_id=source.id "
                "LEFT JOIN board.summary live ON live.id=p.shared_id "
                "WHERE source.ref=CASE WHEN n.source='本体终答' THEN n.ref ELSE n.id END "
                "GROUP BY source.ref HAVING count(live.id)=0) "
                "ORDER BY " + order + " LIMIT ?",
                (expr, current, limit),
            )
            ids.extend(f"#{i}" for (i,) in result)
        muted = (
            {k for (k,) in self.db.execute("SELECT key FROM muted")}
            if automatic
            else set()
        )
        return [k for k in dict.fromkeys(ids) if k not in muted]

    def call(self, name, args):
        if (
            name not in FIELDS
            or not isinstance(args, dict)
            or args.keys() - FIELDS[name]
        ):
            raise ValueError("invalid arguments")
        with self.db:
            current = self._current()
            if name == "recall":
                keys = self.candidates(clean(args.get("query"), 600))
                return (
                    "\n".join(filter(None, map(self._lookup, keys))) or "未找到相关记忆"
                )
            if name == "feedback":
                text = clean(args.get("text"), 800)
                action = args.get("action", "note")
                target = args.get("target", "")
                if action not in ("note", "mute", "restore") or not isinstance(
                    target, str
                ):
                    raise ValueError("invalid feedback")
                if action != "note":
                    if not re.fullmatch(
                        r"[#S][1-9]\d{0,15}", target
                    ) or not self._lookup(target):
                        raise ValueError("unknown target")
                    sql = (
                        "INSERT OR IGNORE INTO muted VALUES(?)"
                        if action == "mute"
                        else "DELETE FROM muted WHERE key=?"
                    )
                    self.db.execute(sql, (target,))
                note = add(
                    self.db,
                    json.dumps([current, action, target, text]),
                    "F",
                    text,
                    "本体反馈",
                    current,
                )
                return f"已记录 #{note}"
            if name == "remember":
                text = clean(args.get("text"), 800)
                kind = args.get("kind", "B")
                visibility = args.get("visibility", "private")
                if kind not in ("B", "I") or visibility not in ("private", "shared"):
                    raise ValueError("invalid memory")
                if visibility == "private":
                    if "scope" in args or "topic" in args:
                        raise ValueError("private notes have no publication scope")
                    note = add(
                        self.db,
                        json.dumps([current, kind, text]),
                        kind,
                        text,
                        "本体记录",
                        current,
                    )
                    self._index()
                    return f"已记下 #{note}"
                if kind != "B":
                    raise ValueError("cannot share intentions")
            topic = clean(args.get("topic"), 80)
            scope = args.get("scope", "project")
            if scope not in ("project", "global") or not topic.isprintable():
                raise ValueError("invalid scope")
            area = "*" if scope == "global" else self.project
            body = None if name == "forget_shared" else text
            key = publish(self.db, self.sid, area, topic, body)
            if body is None:
                return "已撤回本人的共享摘要"
            note = add(
                self.db,
                json.dumps(["publish", current, key]),
                "B",
                body,
                "共享摘要",
                current,
            )
            self.db.execute(
                "INSERT OR IGNORE INTO publications VALUES(?,?)", (note, key)
            )
            return f"已共享 S{key} · 私有存档 #{note}"
