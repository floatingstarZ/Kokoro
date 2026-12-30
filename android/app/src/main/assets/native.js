"use strict";
(() => {
  const pending = new Map();
  let sequence = 0;
  window.mobileResult = (id, data) => {
    const call = pending.get(id);
    if (!call) return;
    pending.delete(id);
    clearTimeout(call.timer);
    if (data.error) {
      if (data.access === "paused" || data.access === "revoked") window.mobileCache?.lock(data.error);
      call.reject(Object.assign(Error(data.error), {access:data.access, rejected:data.rejected===true || !!data.access}));
    }
    else call.resolve(data);
  };
  const request = window.mobileRequest = body => new Promise((resolve, reject) => {
    const id = String(++sequence);
    const timer = setTimeout(() => window.mobileResult(id, {error:"连接超时"}), 50000);
    pending.set(id, {resolve, reject, timer});
    window.KoKoRo.request(id, JSON.stringify(body));
  });
  if (!window.KoKoRo.supportsCache?.()) return;

  // Each session gets its newest page before any long session gets a second turn.
  const sessions = new Map(), queue = new Set();
  let index, busy = false, cursors = {};
  function pull(sid, foreground=false, version) {
    return request({action:"sync", sid, cursor:cursors[sid]?.cursor || "", foreground, view_version:version});
  }
  const cache = window.mobileCache = {
    delta:false,
    restore(list) { cursors = list.cursors || {}; },
    connect(list) { this.delta = list.delta === 1 && !!window.KoKoRo.supportsDelta?.(); },
    pull,
    stop() {
      sessions.clear();
      queue.clear();
      index = null;
      progress();
    },
    sync(agents, sid, page, home) {
      const next = JSON.stringify(agents);
      if (index !== next) {
        index = next;
        request({action:"cache-index", agents, sid}).catch(() => {
          if (index === next) {
            index = null;
            progress();
          }
        });
        const active = new Set(agents.map(a => a.sid));
        for (const [id, job] of sessions) if (!active.has(id)) {
          queue.delete(job);
          sessions.delete(id);
          delete cursors[id];
        }
        for (const a of agents) {
          let job = sessions.get(a.sid);
          if (!job) {
            job = {sid:a.sid, revision:0};
            sessions.set(a.sid, job);
          } else if (job.updated === a.updated && job.state === a.state && job.queued === a.queued && !job.failed) continue;
          Object.assign(job, {updated:a.updated, state:a.state, queued:a.queued});
          job.latest = true;
          job.failed = job.complete = false;
          queue.add(job);
        }
      }
      // Save foreground responses immediately. Never replace an in-flight older page.
      function latest(id, data) {
        const job = sessions.get(id);
        if (!job || !(data?.messages || data?.delta)) return;
        job.revision++;
        job.latest = false;
        if (!job.resume) queue.delete(job);
        save(job, data);
      }
      latest(sid, page);
      if (home?.history_sync === 1 && home.initial_sid !== sid) latest(home.initial_sid, home);
      progress();
      drain();
    }
  };

  function progress() {
    const jobs = [...sessions.values()];
    const left = jobs.filter(job => !job.complete).length;
    const failed = !index || jobs.some(job => job.failed);
    cache.retry = !!jobs.length && failed;
    cache.status = !jobs.length ? "" : failed ? "部分消息未同步 · 点此重试" :
      left ? "正在同步 · 还剩 " + left + " 个会话" : "全部会话已同步";
    cache.progress();
  }

  function fail(job) {
    if (sessions.get(job.sid) !== job) return;
    job.failed = true;
    index = null;
    progress();
  }

  async function save(job, page, before) {
    const sid = job.sid;
    job.complete = false;
    try {
      let saved = cursors[sid];
      if (page.messages) {
        if (page.history_sync !== 1 || !page.messages.every(m => m.record)) throw Error("消息格式已变更");
        saved = await request({action:"cache-save", sid, before, messages:page.messages,
          complete:page.has_more===false, cursor:page.cursor, base_cursor:page.base_cursor,
          full_page:page.full_page, reset:page.reset});
        if (saved.patched?.length) {
          const patches = new Map(saved.patched.map(m => [m.record,m]));
          page.messages = page.messages.map(m => patches.get(m.record) || m);
        }
        if (saved.cursor) cursors[sid] = {cursor:saved.cursor, complete:saved.complete, resume:saved.resume};
      }
      if (!saved) throw Error("未读取同步位置");
      if (sessions.get(sid) !== job) return;
      if (page.catch_up) job.latest = true;
      job.complete = saved.complete && !job.latest;
      job.resume = saved.resume;
      if (job.complete) queue.delete(job);
      else if (job.latest || (job.resume && job.resume !== before)) queue.add(job);
      else if (!job.latest) fail(job);
      if (page.messages) cache.saved(sid, before, page, saved);
      progress();
      if (!before) drain();
    } catch {
      // A competing refresh may already have committed the base. Reload the
      // durable cursor rather than applying an output suffix to the wrong text.
      if (cache.delta && sessions.get(sid) === job) {
        try {
          const fresh = await request({action:"cache-cursors", sids:[sid]});
          Object.assign(cursors, fresh.cursors);
        } catch {}
      }
      fail(job);
    }
  }

  async function drain() {
    if (busy || document.hidden || !queue.size) return;
    busy = true;
    const job = queue.values().next().value;
    queue.delete(job);
    const {sid, revision} = job;
    const before = job.latest ? undefined : job.resume;
    job.latest = false;
    try {
      const page = cache.delta && !before ? await pull(sid) : await request({action:"history", sid, before});
      if (sessions.get(sid) !== job || (!before && job.revision !== revision)) return;
      await save(job, page, before);
    } catch { fail(job); }
    finally {
      busy = false;
      if (queue.size) setTimeout(drain, 50);
    }
  }
})();
