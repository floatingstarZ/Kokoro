import Foundation

// Optional local proxy preset, selected at build time or from the workspace menu.
func localProxy() -> [String: String] {
  [
    "http_proxy": "http://127.0.0.1:7890",
    "https_proxy": "http://127.0.0.1:7890",
    "all_proxy": "socks5://127.0.0.1:7890",
  ]
}

func launchEnvironment(_ input: [String: String], proxy: [String: String]) -> [String: String] {
  var env = input
  for k in Array(env.keys)
  where k.hasPrefix("KOKORO_") || k.hasPrefix("CODEX_") || k.hasPrefix("PYTHON") {
    env.removeValue(forKey: k)
  }
  env["PATH"] =
    NSHomeDirectory() + "/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
  env["KOKORO_NO_BROWSER"] = "1"
  for (key, value) in proxy where env[key] == nil && env[key.uppercased()] == nil {
    env[key] = value
  }
  let bypass = Set(
    [env["no_proxy"], env["NO_PROXY"], "localhost,127.0.0.1,::1"].compactMap { $0 }.flatMap {
      $0.split(separator: ",")
    }
  ).sorted().joined(separator: ",")
  env["NO_PROXY"] = bypass
  env["no_proxy"] = bypass
  return env
}

// On the background queue, before stopping a shared service. Fail closed if unavailable.
func canRestart(_ address: String, project: String) -> Bool {
  guard address == "http://127.0.0.1:8771", let url = URL(string: address + "/api") else {
    return false
  }
  var req = URLRequest(url: url, timeoutInterval: 4)
  req.httpMethod = "POST"
  req.setValue("1", forHTTPHeaderField: "X-KoKoRo")
  req.setValue("application/json", forHTTPHeaderField: "Content-Type")
  req.httpBody = Data(#"{"action":"state","panel":""}"#.utf8)
  let config = URLSessionConfiguration.ephemeral
  config.connectionProxyDictionary = [:]
  let session = URLSession(configuration: config)
  defer { session.invalidateAndCancel() }
  final class State: @unchecked Sendable { var allowed = false }
  let state = State()
  let gate = DispatchSemaphore(value: 0)
  session.dataTask(with: req) { bytes, response, _ in
    defer { gate.signal() }
    guard (response as? HTTPURLResponse)?.statusCode == 200, let bytes = bytes,
      let s = try? JSONSerialization.jsonObject(with: bytes) as? [String: Any],
      s["cwd"] as? String == project, s["running_count"] as? Int == 0,
      s["capture"] as? Bool == false, let rows = s["agents"] as? [[String: Any]]
    else { return }
    state.allowed = rows.allSatisfy { a in
      (a["queued"] as? Int ?? 0) == 0
        && !["sending", "running", "waiting", "approval"].contains(a["state"] as? String ?? "")
        && !(a["active_id"] is String)
    }
  }.resume()
  return gate.wait(timeout: .now() + 5) == .success && state.allowed
}

func runLauncher(_ path: String, project: String, action: String, env: [String: String]) -> String {
  let p = Process()
  let pipe = Pipe()
  p.executableURL = URL(fileURLWithPath: path)
  p.currentDirectoryURL = URL(fileURLWithPath: project)
  p.arguments = ["web", action, "-C", project, "--port", "8771"]
  p.environment = env
  p.standardOutput = pipe
  p.standardError = FileHandle.nullDevice
  p.standardInput = FileHandle.nullDevice
  do {
    try p.run()
    let bytes = pipe.fileHandleForReading.readDataToEndOfFile()
    p.waitUntilExit()
    if p.terminationStatus == 0 {
      return String(decoding: bytes, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
    }
  } catch {}
  return ""
}

func proxyAvailable() -> Bool {
  let fd = socket(AF_INET, SOCK_STREAM, 0)
  guard fd >= 0 else { return false }
  defer { Darwin.close(fd) }
  var a = sockaddr_in()
  a.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
  a.sin_family = sa_family_t(AF_INET)
  a.sin_port = UInt16(7890).bigEndian
  a.sin_addr.s_addr = inet_addr("127.0.0.1")
  return withUnsafePointer(to: &a) { ptr in
    ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) {
      Darwin.connect(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) == 0
    }
  }
}
