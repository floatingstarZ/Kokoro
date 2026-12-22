"use strict";
(() => {
  const pending = new Map();
  let sequence = 0;
  window.mobileResult = (id, data) => {
    const call = pending.get(id);
    if (!call) return;
    pending.delete(id);
    clearTimeout(call.timer);
    if (data.error) call.reject(Error(data.error));
    else call.resolve(data);
  };
  window.mobileRequest = body => new Promise((resolve, reject) => {
    const id = String(++sequence);
    const timer = setTimeout(() => window.mobileResult(id, {error:"连接超时"}), 50000);
    pending.set(id, {resolve, reject, timer});
    window.KoKoRo.request(id, JSON.stringify(body));
  });
})();
