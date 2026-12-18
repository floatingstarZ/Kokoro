"""Install session-scoped Upper configuration instructions, preserving user text."""

import json
import shlex
from pathlib import Path

START, END = "<!-- KoKoRo Upper context -->", "<!-- /KoKoRo Upper context -->"


def install(session, config):
    from native_launch import write_private

    parent = session.manifest.get("upper_parent_sid")
    if not parent:
        return None
    managed = session.store.get(parent)
    nightly = Path(__file__).resolve().parents[1]
    project = nightly.parent
    context_path = session.home / "upper-context.json"
    examples = session.home / "skills/kokoro-upper/examples"

    def describe(current):
        row = current.manifest
        return {
            "sid": current.sid,
            "name": row["name"],
            "native_id": row.get("native_id"),
            "workspace": row["workspace"],
            "session_dir": str(current.root),
            "manifest": str(current.root / "manifest.json"),
            "native_home": str(current.home),
            "native_history": str(current.home / "sessions"),
            "archived_history": str(current.home / "archived_sessions"),
            "launches": str(current.root / "launches"),
            "upper_markdown": str(current.root / "upper"),
        }

    context = {
        "schema_version": 1,
        "role": "upper_agent",
        "agent": describe(session),
        "managed_session": describe(managed),
        "default_rule_owner_sid": parent,
        "default_observe_sid": parent,
        "default_target_sid": parent,
        "project_root": str(project),
        "nightly_root": str(nightly),
        "kokoro_config": str(config.path),
        "session_root": str(session.store.root),
        "runner_dir": str(session.store.root / ".runner"),
        "runner_database": str(session.store.root / ".runner/events.sqlite3"),
        "runner_state": str(session.store.root / ".runner/service.json"),
        "guide": str(project / "docs/v0.2.1/README.md"),
        "examples": {
            "interval": str(examples / "interval.json"),
            "rate_limit_exceeded": str(examples / "rate_limit.json"),
        },
    }
    command = shlex.join(
        [
            str(nightly / "runner.sh"),
            "--" + config.backend,
            "--kokoro-config",
            str(config.path),
            "--session-root",
            str(session.store.root),
        ]
    )
    session_command = shlex.join([str(nightly / "cli_start.sh"), "--kokoro-config", str(config.path)])
    interval = {
        "id": "progress",
        "enabled": True,
        "trigger": {"type": "interval", "seconds": 1800},
        "observe": "parent",
        "target": "parent",
        "message": "检查任务进度并继续。",
        "delivery": "auto_when_ready",
        "busy": "wait",
        "coalesce": True,
        "cooldown_seconds": 0,
        "while_attached": True,
        "ttl_seconds": 3600,
        "max_events": 100,
    }
    rate_limit = {
        "id": "rate-limit",
        "enabled": True,
        "trigger": {"type": "rate_limit_exceeded"},
        "observe": "parent",
        "target": "upper_agent",
        "message": "检查父会话的限流记录，向用户报告原因与恢复建议；不要重复原任务。",
        "delivery": "auto_when_ready",
        "busy": "wait",
        "coalesce": True,
        "cooldown_seconds": 300,
        "ttl_seconds": 3600,
        "max_events": 20,
    }
    body = f"""{START}
## Upper Agent identity and managed session
You are the Upper Agent for the following parent session. Your CLI, SID, native history,
and PTY are independent. Your required name is the parent name plus _Upper.
Configure event rules when asked; these instructions do not assign a task or install rules.
Startup identity and paths (read manifests or query the CLI for live names and native IDs):
```json
{json.dumps(context, ensure_ascii=False, indent=2)}
```
The same identity snapshot is stored at {context_path}.
A null native_id is normal before the first native launch binds its identity.
Your KoKoRo SID is already assigned; do not confuse it with the native Codex ID.
Check live identities with these commands, preserving the session-root override:
KOKORO_SESSION_ROOT={shlex.quote(str(session.store.root))} {session_command} --show-session {session.sid}
KOKORO_SESSION_ROOT={shlex.quote(str(session.store.root))} {session_command} --show-session {parent}

## Finite timers for the work session
When the user asks to send a message every N seconds/minutes/hours for K times, run the
following timer command ONCE using their interval, count and exact shell-quoted text.
For example, for 10 seconds and 5 times:
{command} timer {parent} 10s 5 '这是个定时消息，你report一下当前时间。'
Use the returned rule ID to confirm creation. Report the ID and tell the user Ctrl+C when
idle returns to the work session. Timers work while attached or detached. Do not sleep,
create scripts, use cron, or send the prompts yourself. To cancel a timer:
{command} cancel {parent} RULE_ID
Only on explicit request, enable up to one restart on abnormal native process exit:
{command} recovery {parent} 1
To disable it:
{command} recovery {parent} off

## Trigger -> Event -> Delivery -> Receipt
Runner watches native session evidence and evaluates persistent rules without model calls.
Rules are owned by the parent SID by default. Observe and target also default to parent;
aliases parent/upper_agent and exact SIDs are accepted. Renames do not change stored SIDs.
Rule JSON files are import templates; SQLite at the path above is the execution source.
Saving rules is possible without a running Runner. Evaluation needs a running nightly Runner
with the observed PTY open. Delivery needs the target PTY open in that same Runner.
Use status to check ownership and readiness; saving alone does not start or take over a PTY.

Supported triggers:
- interval: {{"type":"interval","seconds":1800}}, periodic checks with missed ticks merged.
- idle_for: {{"type":"idle_for","seconds":600}}, confirmed idle/completed state lasting this long.
- turn_completed: {{"type":"turn_completed"}}, a new successful turn completion.
- turn_failed: {{"type":"turn_failed"}}, a new failed turn completion.
- rate_limit_exceeded: {{"type":"rate_limit_exceeded"}}, a new failed turn whose native
  JSONL error.codex_error_info is exactly rate_limit_exceeded. No seconds field.
Screen quotations, 429 text, and candidate log matches do not activate this last trigger.
Initial restored failures establish a baseline; repeated sampling does not replay a failure.
Automatic-event turns do not retrigger turn/limit rules. Coalescing, cooldown and max_events
limit repetition; ttl_seconds expires waiting events. Pausing does not cancel a running turn.

## Configure and verify
Use the validated CLI, not direct database edits. Save only settings requested by the user.
Do not claim a setting was saved until apply succeeds and list confirms its SID/revision.
Read existing rules before editing; apply on an existing rule requires --revision N.
Examples are installed locally; copy/edit one to set the user's message and policy, then apply.
{command} rules list {parent}
{command} rules apply {parent} --file /absolute/path/rule.json
{command} rules apply {parent} --file /absolute/path/rule.json --revision N
{command} rules pause {parent} RULE_ID
{command} rules resume {parent} RULE_ID
{command} rules delete {parent} RULE_ID
Periodic example at {examples / "interval.json"}:
```json
{json.dumps(interval, ensure_ascii=False, indent=2)}
```
Rate-limit example at {examples / "rate_limit.json"} (observe parent, report to you):
```json
{json.dumps(rate_limit, ensure_ascii=False, indent=2)}
```

## Inspect events, observations and receipts
{command} status
{command} status --session {parent}
{command} events {parent}
{command} observations {parent}
{command} receipts {parent}
{command} events {session.sid}
{command} receipts {session.sid}
events/receipts are queried by TARGET SID, rules by OWNER SID, observations by OBSERVED SID.
For the rate-limit example, inspect parent observations and YOUR events/receipts.
Each rate event retains observe_sid, native_turn, error_code, confidence and signal_source.
notify means queue for inspection only. auto_when_ready submits the configured message when
ready. Ad-hoc enqueue TARGET_SID --message TEXT queues only; add --auto to request delivery.
Writing bytes is not completion: queued -> sending -> submitted -> completed/failed,
with expired/cancelled/unknown possible. Native user items and turn IDs confirm receipts.
## Runtime requirements and limits
Interval timers default to while_attached=true. Other rules require detach unless explicitly
configured. Active turns, drafts, uncertain state and unresolved deliveries defer submission.
Never blindly resend unknown submissions. Only native user and turn records confirm delivery.
Direct --no-runner PTYs cannot receive automatic events.
No service record plus socket_missing means not_started, not a crashed Runner.
PermissionError/permission_denied may mean this tool's network-disabled sandbox blocked a
local Unix socket; it does not prove the daemon stopped. If authorized, use the tool's approved
access mechanism to check the same status command; otherwise report that access is unverified.
Do not start replacement daemons based on permission errors or bypass sandbox restrictions.
An existing direct PTY cannot be taken over. Reconnect it through nightly.sh after the user
exits its direct frontend; do not stop or close an active user session to apply settings.
Do not read credential files or export raw conversations when configuring rules.
For the complete guide read {context["guide"]}.
{END}"""
    path = session.home / "AGENTS.md"
    existing = path.read_text() if path.exists() else ""
    if START in existing and END in existing:
        before, rest = existing.split(START, 1)
        _, after = rest.split(END, 1)
        content = before + body + after
    else:
        content = existing.rstrip() + "\n\n" + body + "\n"
    if content != existing:
        write_private(path, content)

    def save(path, content):
        if not path.exists() or path.read_text() != content:
            write_private(path, content)

    save(context_path, json.dumps(context, ensure_ascii=False, indent=2) + "\n")
    for name, rule in (("interval.json", interval), ("rate_limit.json", rate_limit)):
        save(examples / name, json.dumps(rule, ensure_ascii=False, indent=2) + "\n")
    skill = session.home / "skills/kokoro-upper/SKILL.md"
    save(
        skill,
        "---\nname: kokoro-upper\ndescription: Configure and inspect KoKoRo Runner triggers, events and receipts for this Upper Agent parent session, including confirmed rate limits.\n---\n\n"
        + body
        + "\n",
    )
    return parent
