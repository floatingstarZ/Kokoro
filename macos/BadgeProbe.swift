#if BADGE_TEST
  import Cocoa
  import WebKit

  // The fixture exchanges commands and observations in its disposable Space.
  func installBadgeProbe() {
    let root = URL(fileURLWithPath: project)
    let action = root.appendingPathComponent("action")
    let status = root.appendingPathComponent("badge")
    // Require a real badge report from each document, including after reload.
    app.dockTile.badgeLabel = "?"
    _ = Timer.scheduledTimer(withTimeInterval: 0.16, repeats: true) { _ in
      guard let window = desktop.window, let view = desktop.web else { return }
      let command = try? String(contentsOf: action, encoding: .utf8)
      switch command {
      case "show":
        desktop.show()
        window.makeFirstResponder(view)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
          guard window.isKeyWindow else { return }
          view.evaluateJavaScript(
            "document.getElementById('latest').click()", completionHandler: nil)
        }
      case "min":
        window.miniaturize(nil)
      case "close":
        window.performClose(nil)
      case "all":
        view.evaluateJavaScript(
          """
          document.getElementById('repliesBtn').click()
          document.getElementById('readAll').click()
          """, completionHandler: nil)
      case "reload":
        app.dockTile.badgeLabel = "?"
        view.reload()
      case "quit":
        exit(0)
      default:
        break
      }
      let state: String
      let active = app.isActive && window.isKeyWindow
      if !active && window.isMiniaturized {
        state = "minimized"
      } else if !active && !window.isVisible {
        state = "hidden"
      } else if active && window.isVisible && !window.isMiniaturized {
        state = "active"
      } else {
        state = "inactive"
      }
      let result = (app.dockTile.badgeLabel ?? "-") + " " + state
      do {
        try result.write(to: status, atomically: true, encoding: .utf8)
        if command != nil { try FileManager.default.removeItem(at: action) }
      } catch {
        print("Badge probe I/O failed")
        exit(1)
      }
    }
  }
#endif
