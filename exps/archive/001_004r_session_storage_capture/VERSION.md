# Experiment 001-004r — Session storage and capture workspace

Based on 003r. The center remains the native `codex --yolo` PTY. This revision adds a storage plane around the terminal: selectable native session location, SQLite session index, portable backup/load archives, and raw PTY capture linked to each web session.

The native Codex transcript remains in Codex's own `sessions/` directory. Kokoro does not rewrite it into a second chat history. A custom storage root contains `codex-home/sessions`, `kokoro.sqlite3`, `captures/`, and `backups/`; the default root remains the local `CODEX_HOME`.

Stable baseline: `../001_native_codex_tui_wrapper`
Previous revision: `../001_002r_web_session_workspace`
