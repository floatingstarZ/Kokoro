"""Opt-in, per-owner memory program and immutable release history in graph.db.

The program is data: small arithmetic expressions, never Python eval/import. The
runtime reads only a verified revision. Editing the local draft is inert.
"""

import ast
import hashlib
import json
import math
import operator
import re
import sqlite3
from contextlib import closing

from kokoro.errors import Conflict, RequestError

DEFAULT = dict(
    version=1,
    rank="base + 0.06 * user + 0.15 * feedback",
    confidence="base + 0.05 * feedback",
    width=1,
    adviser="auto",
    pool="lexical",
    sources="all",
)
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}
STATES = ("classic", "workspace")


def expression(source, *, base, user, feedback):
    """Arithmetic on three bounded features. No imports, calls, attribute access or loops."""
    if not isinstance(source, str) or not 1 <= len(source) <= 200:
        raise ValueError("invalid expression length")
    fields = {"base": base, "user": user, "feedback": feedback}

    def value(n):
        if isinstance(n, ast.Name) and n.id in fields:
            return fields[n.id]
        if isinstance(n, ast.Constant) and type(n.value) in (int, float) and abs(n.value) <= 10:
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            return OPS[type(n.op)](value(n.left), value(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -value(n.operand)
        raise ValueError("unsupported rank expression")

    try:
        tree = ast.parse(source.strip(), mode="eval")
    except SyntaxError as e:
        raise ValueError("invalid rank expression") from e
    if len(list(ast.walk(tree))) > 50:
        raise ValueError("rank expression too large")
    v = value(tree.body)
    if not math.isfinite(v) or abs(v) > 100:
        raise ValueError("out of range")
    return v


def pool_mode(program):
    """The first local trial used a boolean flag. Keep those stored hashes reversible."""
    if "semantic" in program:
        if type(program["semantic"]) != bool or "pool" in program:
            raise ValueError("invalid legacy pool flag")
        return "fusion" if program["semantic"] else "lexical"
    return program.get("pool")


def verify(program):
    if (
        not isinstance(program, dict)
        or set(program) - {"pool", "semantic"} != set(DEFAULT) - {"pool"}
        or type(program["version"]) != int
        or program["version"] != 1
        or type(program["width"]) != int
        or not 1 <= program["width"] <= 3
        or program["adviser"] not in ("auto", "off")
        or program["sources"] not in ("all", "user")
        or pool_mode(program) not in ("lexical", "semantic", "fusion")
    ):
        raise ValueError("invalid memory policy")
    for user in (0, 1):
        for feedback in (-1, 0, 1):
            for base in (0.0, 0.5, 1.0):
                for key in ("rank", "confidence"):
                    expression(program[key], base=base, user=user, feedback=feedback)
    return hashlib.sha256(json.dumps(program, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def meta(db, key, default=""):
    row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def active(db):
    return meta(db, "luna_mode") == "workspace"


def release(db, key=None):
    key = key or meta(db, "luna_release")
    row = db.execute("SELECT program FROM luna_version WHERE hash=?", (key,)).fetchone()
    if not row:
        raise ValueError("unknown memory version")
    program = json.loads(row[0])
    if verify(program) != key:
        raise ValueError("modified release")
    return key, program


def draft(folder):
    home = folder / "luna"
    file = home / "draft.json"
    if folder.is_symlink() or home.is_symlink() or file.is_symlink():
        raise ValueError("invalid workspace path")
    return file


def publish(db, program, expected, action, reason):
    key = verify(program)
    if key != expected or not isinstance(reason, str) or not 0 < len(reason.strip()) <= 300:
        raise ValueError("check the draft digest and reason")
    with db:
        db.execute("INSERT OR IGNORE INTO luna_version VALUES(?,?)", (key, json.dumps(program)))
        release(db, key)
        db.execute(
            "INSERT INTO luna_change(action,previous,version,reason) VALUES(?,?,?,?)",
            (action, meta(db, "luna_release"), key, reason),
        )
        db.execute("INSERT OR REPLACE INTO meta VALUES('luna_release',?)", (key,))
        db.execute("UPDATE luna_sample SET status='superseded' WHERE status IN ('pending','ready')")
    return key


def install(db, folder):
    path = draft(folder)
    path.parent.mkdir(exist_ok=True, mode=0o700)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS luna_version(hash TEXT PRIMARY KEY,program TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS luna_change(
            id INTEGER PRIMARY KEY,action TEXT,previous TEXT,version TEXT,reason TEXT,at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS luna_sample(
            event INTEGER PRIMARY KEY,turn TEXT NOT NULL,thread TEXT NOT NULL,version TEXT NOT NULL,
            created REAL NOT NULL,status TEXT NOT NULL,pool TEXT NOT NULL,engine TEXT NOT NULL,
            fast_ms INTEGER,review_ms INTEGER,error TEXT,feedback_cursor INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS luna_packet(
            event INTEGER,revision INTEGER,packet TEXT NOT NULL,trace TEXT NOT NULL,
            offered REAL,PRIMARY KEY(event,revision));
        CREATE TABLE IF NOT EXISTS luna_review(
            id INTEGER PRIMARY KEY,event INTEGER,revision INTEGER,phase TEXT,slot TEXT,
            rating TEXT,note TEXT,at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE UNIQUE INDEX IF NOT EXISTS first_review ON luna_review(event,revision,slot)
            WHERE phase='feedback';
        CREATE INDEX IF NOT EXISTS review_sample ON luna_review(event,revision);
    """)
    if not meta(db, "luna_release"):
        publish(db, DEFAULT, verify(DEFAULT), "install", "built-in policy")
    if not path.exists():
        with path.open("x") as f:
            json.dump(release(db)[1], f, indent=2)
            f.write("\n")


def switch(db, folder, mode):
    if mode not in STATES:
        raise RequestError("请选择记忆模式")
    if mode == "workspace":
        install(db, folder)
    with db:
        if meta(db, "luna_release"):
            db.execute("UPDATE luna_sample SET status='superseded' WHERE status IN ('pending','ready')")
        db.execute("INSERT OR REPLACE INTO meta VALUES('luna_mode',?)", (mode,))
        db.execute("DELETE FROM meta WHERE key='current'")


def connect(folder, readonly=False, timeout=0.2):
    graph = folder / "graph.db"
    if graph.is_symlink() or folder.is_symlink() or not graph.is_file():
        raise RequestError("未找到该本体的记忆库")
    return sqlite3.connect(
        graph.resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw"), timeout=timeout, uri=True
    )


def change(space, sid, mode):
    """Web owners can change mode on idle, personal identities only."""
    from kokoro.core.long_memory import graph_path

    if not isinstance(sid, str) or not re.fullmatch("[0-9a-f]{32}", sid):
        raise RequestError("请选择记忆所属的本体")
    row = space.by_sid(sid)
    if space.scope or not row["memory"] or row["owner_sid"] or row["profile"] or row["closed_at"]:
        raise RequestError("请选择独立的长期记忆本体")
    if space.one(
        "SELECT 1 FROM messages WHERE target_sid=? AND state IN ('queued','sending','running','unknown')", sid
    ):
        raise Conflict("请等本轮完成后再切换记忆模式")
    path = graph_path(space, sid)
    with closing(connect(path)) as db:
        if mode != meta(db, "luna_mode", "classic"):
            switch(db, path, mode)
            space.loaded.discard(row["thread"])
    return dict(mode=mode)
