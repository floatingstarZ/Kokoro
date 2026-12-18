# Experiment 001-005r — Grok-inspired control plane workspace

Based on 004r. The center remains the native `codex --yolo` PTY. This revision adds a Bot-style control plane around it: a Primary Supervisor and durable role roster, explicit mode chips, Redirect/Stop actions, editable approval drafts, and role memory.

The native Codex transcript remains in Codex's own `sessions/` directory. Kokoro does not rewrite it into a second chat history. A custom storage root contains `codex-home/sessions`, `kokoro.sqlite3`, `kokoro-control.json`, `captures/`, and `backups/`; the default root remains the local `CODEX_HOME`.

Stable baseline: `../001_native_codex_tui_wrapper`
Previous revision: `../001_002r_web_session_workspace`
