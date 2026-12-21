"use strict";
// Only the public application shell is cached, never a request, key or response from an Agent.
const shell=["/","/app.js","/style.css","/wire.js","/mqtt.min.js","/panels.js","/panels.css"];
self.addEventListener("install",e=>e.waitUntil(
  caches.open("phone").then(c=>c.addAll(shell)).then(()=>self.skipWaiting())));
self.addEventListener("activate",e=>e.waitUntil(self.clients.claim()));
self.addEventListener("fetch",e=>{
  const u=new URL(e.request.url);
  if(e.request.method==="GET"&&u.origin===self.location.origin&&shell.includes(u.pathname))
    e.respondWith(caches.match(u.pathname));
});
