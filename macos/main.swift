import Cocoa
import WebKit

let app = NSApplication.shared
let info = Bundle.main.infoDictionary!
let project = info["KoKoRoProject"] as! String
let launcher = info["KoKoRoLauncher"] as! String
let agent = info["KoKoRoAgent"] as? String ?? ""
let initial = agent.isEmpty ? "" : "#agent=" + agent + "&view=log"
let useProxy = info["KoKoRoLocalProxy"] as? Bool == true
let smoke = CommandLine.arguments.contains("--check")
let prefs = UserDefaults.standard

func quoted(_ value: String) -> String {
  String(data: try! JSONEncoder().encode(value), encoding: .utf8)!
}

final class Desktop: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate,
  WKUIDelegate, WKScriptMessageHandler
{
  var window: NSWindow!
  var web: WKWebView?
  var statusItem: NSStatusItem!
  var origin = ""
  var busy = false
  var checkCount = 0
  var dockTimer: Timer?
  func updateDock() {
    guard let view = web, view.url?.absoluteString.hasPrefix(origin + "/") == true else { return }
    let visible =
      app.isActive && window.isKeyWindow && window.isVisible && !window.isMiniaturized
      && window.occlusionState.contains(.visible)
    view.evaluateJavaScript("window.desktopDockTick?.(\(visible));void 0", completionHandler: nil)
  }
  func windowDidBecomeKey(_ note: Notification) { updateDock() }
  func applicationDidBecomeActive(_ note: Notification) { updateDock() }

  var route: String {
    get { smoke ? initial : (prefs.string(forKey: "route") ?? initial) }
    set { if !smoke { prefs.set(newValue, forKey: "route") } }
  }
  func applicationDidFinishLaunching(_ note: Notification) {
    installMenus()
    window = NSWindow(
      contentRect: NSRect(x: 0, y: 0, width: 1280, height: 840),
      styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
      backing: .buffered, defer: false)
    window.styleMask.remove(.fullSizeContentView)
    window.title = "KoKoRo"
    window.subtitle = "正在连接本地工作区…"
    window.minSize = NSSize(width: 720, height: 520)
    window.isReleasedWhenClosed = false
    window.delegate = self
    window.center()
    if !smoke { window.setFrameAutosaveName("Workspace") }
    window.appearance = NSAppearance(named: .darkAqua)
    window.backgroundColor = NSColor(calibratedRed: 0.08, green: 0.09, blue: 0.12, alpha: 1)
    if !smoke { show() }
    #if BADGE_TEST
      load(info["KoKoRoTestURL"] as! String)
    #else
      connect()
    #endif
  }
  func makeItem(_ title: String, _ action: Selector, _ key: String = "") -> NSMenuItem {
    let item = NSMenuItem(title: title, action: action, keyEquivalent: key)
    item.target = self
    return item
  }
  func installMenus() {
    let bar = NSMenu()
    func section(_ title: String) -> NSMenu {
      let menu = NSMenu(title: title)
      let parent = NSMenuItem()
      parent.title = title
      parent.submenu = menu
      bar.addItem(parent)
      return menu
    }
    let main = section("KoKoRo")
    main.addItem(makeItem("显示 KoKoRo", #selector(show)))
    main.addItem(makeItem("隐藏 KoKoRo", #selector(hideApp), "h"))
    main.addItem(.separator())
    main.addItem(makeItem("退出桌面端（保留后台服务）", #selector(quit), "q"))
    let edit = section("编辑")
    for (title, action, key) in [
      ("撤销", "undo:", "z"), ("剪切", "cut:", "x"), ("全选", "selectAll:", "a"),
    ] {
      edit.addItem(withTitle: title, action: NSSelectorFromString(action), keyEquivalent: key)
    }
    edit.insertItem(makeItem("复制", #selector(copyText), "c"), at: 2)
    edit.insertItem(makeItem("粘贴", #selector(pasteContent), "v"), at: 3)
    let view = section("工作区")
    view.addItem(makeItem("用本机代理重启后台…", #selector(restartWithProxy)))
    view.addItem(makeItem("重新连接", #selector(connect), "r"))
    view.addItem(makeItem("在浏览器打开", #selector(browser), "b"))
    view.addItem(makeItem("在访达中显示项目", #selector(reveal), "o"))
    view.addItem(.separator())
    view.addItem(makeItem("收起窗口", #selector(conceal), "w"))
    let windows = section("窗口")
    windows.addItem(
      withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
    windows.addItem(withTitle: "缩放", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
    app.windowsMenu = windows
    app.mainMenu = bar
    if !smoke {
      statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
      statusItem.button?.image = NSImage(
        systemSymbolName: "heart.text.square", accessibilityDescription: "KoKoRo")
      statusItem.button?.toolTip = "KoKoRo · 显示工作区"
      statusItem.button?.target = self
      statusItem.button?.action = #selector(show)
    }
  }
  @objc func show() {
    window.deminiaturize(nil)
    window.makeKeyAndOrderFront(nil)
    app.activate(ignoringOtherApps: true)
  }
  @objc func hideApp() { app.hide(nil) }
  @objc func conceal() { window.orderOut(nil) }
  @objc func quit() { app.terminate(nil) }
  @objc func reveal() { NSWorkspace.shared.open(URL(fileURLWithPath: project)) }
  @objc func browser() { external(route) }
  func windowShouldClose(_ sender: NSWindow) -> Bool {
    conceal()
    return false
  }
  func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool
  {
    #if BADGE_TEST
      return false
    #else
      show()
      return true
    #endif
  }
  func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
  func allowed(_ fragment: String) -> Bool {
    fragment.isEmpty
      || fragment.range(
        of: "^#(agent=[a-f0-9]{32}(&view=log)?(&reply=[0-9]+)?|network|chat)$",
        options: .regularExpression) != nil
  }
  func external(_ fragment: String) {
    guard allowed(fragment), !origin.isEmpty, let url = URL(string: origin + "/" + fragment) else {
      return
    }
    NSWorkspace.shared.open(url)
  }
  var pasteboard: NSPasteboard {
    smoke
      ? NSPasteboard(
        name: .init(
          "local.kokoro.desktop.check." + String(ProcessInfo.processInfo.processIdentifier)))
      : .general
  }
  func putText(_ text: String) -> Bool {
    guard !text.isEmpty else { return false }
    let board = pasteboard
    board.clearContents()
    return board.setString(text, forType: .string)
  }
  @objc func copyText() {
    guard let v = web, window.isKeyWindow, window.attachedSheet == nil else {
      app.sendAction(NSSelectorFromString("copy:"), to: nil, from: nil)
      return
    }
    v.evaluateJavaScript("window.desktopTerminalSelection?.() || ''") { value, _ in
      guard self.web === v else { return }
      if let text = value as? String, !text.isEmpty {
        _ = self.putText(text)
      } else {
        app.sendAction(NSSelectorFromString("copy:"), to: nil, from: nil)
      }
    }
  }
  func clipboardFiles(_ board: NSPasteboard) -> ([String], Data?) {
    let urls =
      board.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true])
      as? [URL] ?? []
    let paths = urls.filter { $0.isFileURL }.map { $0.path }
    if !paths.isEmpty { return (paths, nil) }
    if let bytes = board.data(forType: .png) { return ([], bytes) }
    if let data = board.data(forType: .tiff), let image = NSBitmapImageRep(data: data) {
      return ([], image.representation(using: .png, properties: [:]))
    }
    return ([], nil)
  }
  @objc func pasteContent() {
    func normal() { app.sendAction(NSSelectorFromString("paste:"), to: nil, from: nil) }
    guard let v = web, window.isKeyWindow, window.attachedSheet == nil,
      v.url?.absoluteString.hasPrefix(origin + "/") == true
    else {
      normal()
      return
    }
    let (paths, image) = clipboardFiles(pasteboard)
    if paths.isEmpty && image == nil {
      normal()
      return
    }
    if let image = image, image.count > 32 * 1024 * 1024 {
      window.subtitle = "剪贴板图片超出 32 MiB"
      return
    }
    let body = "return window.kokoroPasteFiles?.(paths,png) ?? false"
    v.callAsyncJavaScript(
      body, arguments: ["paths": paths, "png": image?.base64EncodedString() ?? ""], in: nil,
      in: .page
    ) { result in
      guard self.web === v else { return }
      switch result {
      case .success(let value): if value as? Bool != true { normal() }
      case .failure: self.window.subtitle = "粘贴失败，请重新连接后再试"
      }
    }
  }
  @objc func restartWithProxy() {
    guard !busy, !smoke else { return }
    let a = NSAlert()
    a.messageText = "通过 127.0.0.1:7890 重启工作区后台？"
    a.informativeText = "所有窗口的终端都会断开，未发送的终端输入会丢失。请先保存输入。若有任务正在执行或排队，将取消重启。"
    a.addButton(withTitle: "取消")
    a.addButton(withTitle: "重启后台")
    a.beginSheetModal(for: window) {
      if $0 == .alertSecondButtonReturn { self.launch(restart: true) }
    }
  }
  @objc func connect() { launch(restart: false) }
  func launch(restart: Bool) {
    guard !busy else { return }
    busy = true
    let address = origin
    window.subtitle = restart ? "检查后台任务和本机代理…" : "正在连接本地工作区…"
    DispatchQueue.global(qos: .userInitiated).async {
      let proxy = (useProxy || restart) ? localProxy() : [:]
      var env = launchEnvironment(ProcessInfo.processInfo.environment, proxy: proxy)
      if restart {
        guard proxyAvailable() else {
          DispatchQueue.main.async {
            self.busy = false
            self.window.subtitle = "未重启 · 请先启动本机 7890 代理"
          }
          return
        }
        for key in Array(env.keys)
        where ["http_proxy", "https_proxy", "all_proxy"].contains(key.lowercased()) {
          env.removeValue(forKey: key)
        }
        env.merge(proxy) { _, new in new }
        guard runLauncher(launcher, project: project, action: "status", env: env) == address,
          canRestart(address, project: project)
        else {
          DispatchQueue.main.async {
            self.busy = false
            self.window.subtitle = "未重启 · 有未完成的任务或无法确认空闲状态"
          }
          return
        }
        guard !runLauncher(launcher, project: project, action: "stop", env: env).isEmpty else {
          DispatchQueue.main.async {
            self.busy = false
            self.window.subtitle = "未能停止后台，请检查服务"
          }
          return
        }
      }
      let result = runLauncher(
        launcher, project: project, action: smoke ? "status" : "start", env: env)
      DispatchQueue.main.async { self.load(result) }
    }
  }
  func failed(_ message: String) {
    window.subtitle = message
    if smoke {
      print("FAIL: " + message)
      exit(1)
    }
    let alert = NSAlert()
    alert.messageText = "未能打开 KoKoRo"
    alert.informativeText = message
    alert.addButton(withTitle: "重试")
    alert.addButton(withTitle: "稍后")
    alert.beginSheetModal(for: window) { if $0 == .alertFirstButtonReturn { self.connect() } }
  }
  func load(_ address: String) {
    busy = false
    guard let u = URL(string: address), let port = u.port, (1...65535).contains(port),
      address == "http://127.0.0.1:\(port)"
    else {
      failed("请检查项目中的 nightly.sh 与 Python 环境。")
      return
    }
    origin = address
    let config = WKWebViewConfiguration()
    if smoke { config.websiteDataStore = .nonPersistent() }
    config.userContentController.add(self, name: "desktop")
    for resource in ["Desktop", "DockBadge"] {
      guard let file = Bundle.main.url(forResource: resource, withExtension: "js"),
        let source = try? String(contentsOf: file, encoding: .utf8)
      else {
        failed("缺少桌面资源")
        return
      }
      let js = source.replacingOccurrences(of: "__PROJECT__", with: quoted(project))
        .replacingOccurrences(of: "__ORIGIN__", with: quoted(origin))
      config.userContentController.addUserScript(
        WKUserScript(source: js, injectionTime: .atDocumentStart, forMainFrameOnly: true))
    }
    let view = WKWebView(frame: window.contentView!.bounds, configuration: config)
    web?.configuration.userContentController.removeScriptMessageHandler(forName: "desktop")
    web = view
    view.navigationDelegate = self
    view.uiDelegate = self
    if #available(macOS 13.3, *) { view.isInspectable = true }
    view.autoresizingMask = [.width, .height]
    window.contentView = view
    window.makeFirstResponder(view)
    dockTimer?.invalidate()
    // The Web client suspends its refresh loop while the window is hidden.
    let timer = Timer(timeInterval: 2, repeats: true) { [weak self] _ in self?.updateDock() }
    timer.tolerance = 0.35
    RunLoop.main.add(timer, forMode: .common)
    dockTimer = timer
    let path = allowed(route) ? route : initial
    view.load(URLRequest(url: URL(string: origin + "/" + path)!))
  }
  func userContentController(_ controller: WKUserContentController, didReceive msg: WKScriptMessage)
  {
    let sender = msg.frameInfo.securityOrigin
    guard msg.webView === web, msg.frameInfo.isMainFrame,
      sender.protocol == "http", sender.host == "127.0.0.1",
      origin == "http://127.0.0.1:\(sender.port)",
      let o = msg.body as? [String: String], let value = o["value"]
    else { return }
    if o["action"] == "badge" {
      guard let count = Int(value), (0...50).contains(count) else { return }
      let label = count == 0 ? nil : String(count)
      if app.dockTile.badgeLabel != label { app.dockTile.badgeLabel = label }
      return
    }
    if o["action"] == "copy" {
      let ok = putText(value)
      web?.evaluateJavaScript(
        "window.desktopCopyResult?.(" + String(ok) + ")", completionHandler: nil)
    }
    if o["action"] == "route" && allowed(value) { route = value }
    if o["action"] == "open" { external(value) }
    if o["action"] == "warning" { window.subtitle = value }
  }
  func webView(
    _ view: WKWebView, decidePolicyFor action: WKNavigationAction,
    decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
  ) {
    guard let u = action.request.url else {
      decisionHandler(.cancel)
      return
    }
    if u.absoluteString.hasPrefix(origin + "/") && action.targetFrame?.isMainFrame == true {
      decisionHandler(.allow)
      return
    }
    if action.navigationType == .linkActivated && ["https", "http"].contains(u.scheme ?? "") {
      NSWorkspace.shared.open(u)
    }
    decisionHandler(.cancel)
  }
  func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
    window.subtitle =
      URL(fileURLWithPath: project).lastPathComponent + "  ·  "
      + origin.replacingOccurrences(of: "http://", with: "")
    updateDock()
    #if !BADGE_TEST
      if smoke { testView(view) }
    #endif
  }
  func webView(
    _ view: WKWebView, didFailProvisionalNavigation nav: WKNavigation!, withError error: Error
  ) { failed(error.localizedDescription) }
  func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { connect() }
  func webView(
    _ view: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
    initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void
  ) {
    let a = NSAlert()
    a.messageText = message
    a.addButton(withTitle: "确定")
    a.addButton(withTitle: "取消")
    a.beginSheetModal(for: window) { completionHandler($0 == .alertFirstButtonReturn) }
  }
  func testView(_ view: WKWebView) {
    DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
      view.evaluateJavaScript(
        "typeof data !== 'undefined' && data?.cwd === " + quoted(project)
          + " && !inCLI && selected === " + quoted(agent)
          + " && !!document.querySelector('#prompt')"
      ) { v, err in
        if v as? Bool == true {
          self.window.performClose(nil)
          guard !self.window.isVisible && self.web === view else { exit(2) }
          let script =
            self.checkCount == 0
            ? """
            (()=>{const a=document.getElementById('prompt');a.value='offline-草稿-257';a.dispatchEvent(new Event('input',{bubbles:true}));return localStorage.getItem('kokoro.desktop.v1:'+data.cwd)?.includes('offline-草稿-257')})()
            """ : "document.getElementById('prompt').value==='offline-草稿-257'"
          view.evaluateJavaScript(script) { answer, _ in
            guard answer as? Bool == true else {
              print("draft failed")
              exit(3)
            }
            if self.checkCount == 0 {
              self.checkCount = 1
              view.reload()
            } else {
              print("OK project, selected agent, log, hidden window, draft reload")
              exit(0)
            }
          }
        } else {
          self.testView(view)
        }
      }
    }
  }
}
let desktop = Desktop()
app.delegate = desktop
#if BADGE_TEST
  app.setActivationPolicy(.regular)
  installBadgeProbe()
  DispatchQueue.main.asyncAfter(deadline: .now() + 55) { exit(4) }
#else
  app.setActivationPolicy(smoke ? .accessory : .regular)
  if smoke && agent.isEmpty {
    print("--check requires an initial agent SID")
    exit(2)
  }
  if smoke {
    DispatchQueue.main.asyncAfter(deadline: .now() + 16) {
      print("check timed out")
      exit(4)
    }
  }
#endif
app.run()
