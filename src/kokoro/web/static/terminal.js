"use strict";
// xterm handles the native byte stream. Agent names and status come from Space.
class NativeView {
  constructor(onBusy) {
    this.onBusy = onBusy;
    this.host = document.getElementById("terminal");
    this.note = document.getElementById("termStatus");
    this.retry = document.getElementById("retry");
    this.retry.onclick = () => this.open(this.agent, this.endpoint, true);
    new ResizeObserver(() => this.fit()).observe(this.host);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) this.fit();
    });
    document.getElementById("dialog").addEventListener("close", () => this.focus());
  }
  defaultSize() {
    return window.innerWidth < 600 ? 12 : 14;
  }
  setFontSize(size) {
    this.fontSize = size;
    if (this.term) {
      this.term.options.fontSize = size;
      this.fit();
    }
  }
  fit() {
    if (!this.ready || !this.host.clientWidth || !this.host.clientHeight) return;
    this.addon.fit();
  }
  focus() {
    if (this.ready && this.host.clientWidth && !document.querySelector("dialog[open]")) this.term.focus();
  }
  close() {
    this.ready = false;
    const old = this.socket;
    this.socket = null;
    old?.close();
    this.term?.dispose();
    this.term = null;
    this.host.replaceChildren();
  }
  show(message, retry=false) {
    this.note.hidden = !message;
    this.note.firstElementChild.textContent = message;
    this.retry.hidden = !retry;
  }
  enableScroll(term) {
    // xterm normally turns a pixel wheel event into at most one mouse report.
    // Use line events so xterm still handles coordinates and terminal protocols.
    let pixels = 0, last = 0;
    term.attachCustomWheelEventHandler(event => {
      if (event.deltaMode !== WheelEvent.DOM_DELTA_PIXEL || event.ctrlKey || event.metaKey ||
          event.shiftKey || event.altKey || !event.deltaY || term.modes.mouseTrackingMode === "none") return true;
      if (event.timeStamp - last > 200 || pixels * event.deltaY < 0) pixels = 0;
      last = event.timeStamp;
      const height = term.element.querySelector(".xterm-screen").clientHeight / term.rows;
      if (!height) return true;
      pixels += event.deltaY;
      const lines = Math.trunc(pixels / height);
      pixels %= height;
      const count = Math.min(Math.abs(lines), term.rows);
      for (let i = 0; i < count; i++) {
        event.target.dispatchEvent(new WheelEvent("wheel", {
          bubbles:true, cancelable:true, deltaMode:WheelEvent.DOM_DELTA_LINE, deltaY:Math.sign(lines),
          clientX:event.clientX, clientY:event.clientY
        }));
      }
      return false;
    });
  }
  enableIME(term) {
    let keySent = false, finishing = false;
    term.element.addEventListener("keydown", event => {
      if (event.target !== term.textarea) return;
      keySent = false;
      // Some IMEs consume Slash entirely. Keep Shift alone out of xterm
      // so it still accepts the following native insertText.
      if (event.key === "Shift" && event.keyCode !== 229) event.stopPropagation();
    }, true);
    // A keypress may already have sent the character through xterm.
    term.onKey(() => { keySent = true; });
    const clearKey = () => { keySent = false; };
    term.textarea.addEventListener("keyup", clearKey);
    term.textarea.addEventListener("blur", clearKey);

    // xterm 6 reads the textarea on the next turn after compositionend.
    term.textarea.addEventListener("compositionend", () => {
      finishing = true;
      setTimeout(() => { finishing = false; }, 0);
    });
    term.textarea.addEventListener("beforeinput", event => {
      if (keySent || event.isComposing || event.inputType !== "insertText" ||
          event.data !== "？" || !event.cancelable || event.defaultPrevented) return;
      // A 229 keydown makes xterm ignore input and sample the textarea once,
      // possibly before the IME commits. Consume this commit exactly once,
      // keeping it out of both textarea reads and behind any pending word.
      event.preventDefault();
      if (finishing) setTimeout(() => {
        if (this.term === term) term.input(event.data);
      }, 0);
      else term.input(event.data);
    });
  }
  open(agent, endpoint, force=false) {
    if (!force && this.agent?.sid === agent.sid && this.endpoint?.token === endpoint.token && this.socket) return;
    this.close();
    this.agent = agent;
    this.endpoint = endpoint;
    this.show("正在连接 Codex CLI…");
    const term = this.term = new Terminal({
      fontFamily:'Menlo, Monaco, "SFMono-Regular", Consolas, monospace',
      fontSize:this.fontSize, lineHeight:1.18, cursorBlink:true,
      scrollback:10000, allowProposedApi:false,
      theme:{background:"#15161b",foreground:"#ecedf1",cursor:"#f8f8fa",selectionBackground:"#454569",
             black:"#1b1e27",brightBlack:"#9095a3",green:"#8dd7ab",blue:"#88b9ff",cyan:"#88dae2"}
    });
    const addon = this.addon = new FitAddon.FitAddon();
    term.loadAddon(addon);
    term.open(this.host);
    this.enableIME(term);
    this.enableScroll(term);
    addon.fit();
    const socket = this.socket = new WebSocket(endpoint.url);
    socket.binaryType = "arraybuffer";
    let problem = "", clipped;
    const active = () => socket===this.socket && socket.readyState===WebSocket.OPEN;
    const size = () => ({cols:term.cols,rows:term.rows});
    socket.onopen = () => {
      if (active()) socket.send(JSON.stringify({...size(),sid:agent.sid,token:endpoint.token,if_free:true}));
    };
    const send = bytes => { if (this.ready && active()) socket.send(bytes); };
    term.onData(text => send(new TextEncoder().encode(text)));
    term.onBinary(text => send(Uint8Array.from(text, c => c.charCodeAt(0))));
    term.onResize(() => {
      if (this.ready && active()) socket.send(JSON.stringify(size()));
    });
    socket.onmessage = event => {
      if (!active()) return;
      if (typeof event.data !== "string") {
        const bytes = new Uint8Array(event.data);
        // Older runners evict whole chunks (up to 64 KiB) without reporting it.
        if (!this.ready && (clipped ?? bytes.length > 3 * 1024 * 1024 - 65536)) {
          // Restore Codex's alternate screen, SGR mouse and bracketed paste before replay.
          term.write("\x1b[?1049h\x1b[?1003h\x1b[?1006h\x1b[?2004h");
          clipped = false;
        }
        term.write(bytes);
        return;
      }
      const msg = JSON.parse(event.data);
      if (msg.error) problem = msg.error;
      if (msg.cols) {
        clipped = msg.clipped;
        term.resize(msg.cols,msg.rows);
        // Don't send historical cursor replies back into a live terminal.
        this.ready = !msg.replay;
      }
      if (msg.ready) term.write("", () => {
        if (!active()) return;
        this.ready = true;
        this.show("");
        this.fit();
        this.focus();
      });
    };
    socket.onclose = event => {
      if (socket !== this.socket) return;
      this.ready = false;
      if (event.code===4004) return this.onBusy();
      const reason = {4001:"Codex CLI 已退出",4002:"此终端已在另一个页面打开"};
      this.show(problem || reason[event.code] || "终端连接已断开", true);
    };
  }
}
