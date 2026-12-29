(() => {
  "use strict";
  if (window !== window.top || location.origin !== __ORIGIN__) return;
  const project = __PROJECT__;
  const notify = (action, value) =>
    window.webkit.messageHandlers.desktop.postMessage({ action, value });
  // Use the same final-answer IDs and read marks as the Web inbox. Never count
  // a transient idle state, a streaming delta or replies from before installation.
  let latest,
    pendingPoll = false,
    stateVersion = null,
    baseline,
    lastCount;
  function visibleConversation() {
    if (
      document.hidden ||
      !document.hasFocus() ||
      document.querySelector("dialog[open]") ||
      !document.getElementById("network")?.hidden ||
      !selected
    )
      return null;
    if (inCLI) {
      const buf = cli.term?.buffer.active;
      return cli.ready && cli.agent?.sid === selected && buf && buf.viewportY === buf.baseY
        ? selected
        : null;
    }
    const log = document.getElementById("scroll");
    if (log?.dataset.current !== selected || !log.clientHeight) return null;
    // The copy controls can change row height after scroll restoration.
    const answer = document.querySelector("#messages article:last-child .response p");
    if (!answer) return null;
    const r = answer.getBoundingClientRect(),
      frame = log.getBoundingClientRect();
    return r.bottom > frame.top && r.bottom <= frame.bottom + 1 ? selected : null;
  }
  function dockCount(list, active) {
    if (!list?.items || !list.scope) return;
    const prefix = "kokoro:replies:" + list.scope,
      start = "kokoro.desktop.dock:" + list.scope;
    const newest = list.items[0]?.seq || 0;
    if (baseline?.scope !== list.scope) {
      // A hidden launch can precede the Web inbox's first visible render.
      if (localStorage.getItem(prefix) === null) localStorage.setItem(prefix, String(newest));
      const from = localStorage.getItem(start);
      baseline = { scope: list.scope, seq: from === null ? newest : Number(from) };
      if (from === null) localStorage.setItem(start, String(newest));
    }
    const floor = Math.max(baseline.seq, Number(localStorage.getItem(prefix) || 0));
    const reading = active ? visibleConversation() : null;
    let count = 0,
      changed = false;
    for (const item of list.items) {
      const mark = prefix + ":" + item.sid + ":" + item.seq;
      if (item.seq <= floor || localStorage.getItem(mark)) continue;
      if (item.sid === reading) {
        localStorage.setItem(mark, "1");
        changed = true;
      } else count++;
    }
    if (changed) {
      // Match the inbox's bounded retention for per-answer read receipts.
      const head = prefix + ":" + reading + ":";
      Object.keys(localStorage)
        .filter((k) => k.startsWith(head))
        .sort((a, b) => Number(b.slice(head.length)) - Number(a.slice(head.length)))
        .slice(50)
        .forEach((k) => localStorage.removeItem(k));
      renderInbox();
    }
    if (count !== lastCount) {
      notify("badge", String(count));
      lastCount = count;
    }
  }
  window.desktopDockTick = async (active) => {
    if (typeof data === "undefined" || data?.cwd !== project) return;
    try {
      if (!document.hidden && document.getElementById("network")?.hidden && inbox?.items) {
        latest = inbox;
        stateVersion = null;
        dockCount(inbox, active);
        return;
      }
      if (pendingPoll) return;
      pendingPoll = true;
      try {
        const res = await api({
          action: "state",
          reply_version: latest?.version || null,
          state_version: stateVersion,
        });
        if (!document.hidden && document.getElementById("network")?.hidden && inbox?.items) return;
        if (!res.unchanged && res.cwd !== project) return;
        if (res.replies?.items) latest = res.replies;
        stateVersion = res.state_version || null;
        dockCount(latest, false);
      } finally {
        pendingPoll = false;
      }
    } catch {
      stateVersion = null;
    }
  };
})();
