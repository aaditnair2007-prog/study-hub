// Study Hub: HTML -> A4 PDF with the macOS WebKit engine (no extra software needed).
// Built automatically by render.py into _study-hub/cache.nosync/bin/htmltopdf.
// Usage: htmltopdf <root-dir> in1.html out1.pdf [in2.html out2.pdf ...]
// Each page waits until the page script sets window.__ready = true (pagination), max 15 s.
import AppKit
import WebKit

var args = Array(CommandLine.arguments.dropFirst())
guard args.count >= 3, (args.count - 1) % 2 == 0 else {
    FileHandle.standardError.write("usage: htmltopdf <root-dir> in.html out.pdf ...\n".data(using: .utf8)!)
    exit(2)
}
let root = URL(fileURLWithPath: args.removeFirst(), isDirectory: true)
var jobs: [(URL, URL)] = []
var k = 0
while k < args.count { jobs.append((URL(fileURLWithPath: args[k]), URL(fileURLWithPath: args[k + 1]))); k += 2 }

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)

final class Runner: NSObject, WKNavigationDelegate {
    let jobs: [(URL, URL)]
    var idx = 0
    var failed = 0
    var polls = 0
    let window: NSWindow
    let web: WKWebView

    init(jobs: [(URL, URL)]) {
        self.jobs = jobs
        let conf = WKWebViewConfiguration()
        if #available(macOS 13.3, *) { conf.preferences.shouldPrintBackgrounds = true }
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 794, height: 1123), configuration: conf)
        window = NSWindow(contentRect: NSRect(x: -20000, y: -20000, width: 794, height: 1123),
                          styleMask: [.borderless], backing: .buffered, defer: false)
        super.init()
        window.contentView = web
        web.navigationDelegate = self
    }

    func next() {
        if idx >= jobs.count { exit(failed == 0 ? 0 : 1) }
        polls = 0
        web.loadFileURL(jobs[idx].0, allowingReadAccessTo: root)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { waitReady() }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { fail("\(error)") }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { fail("\(error)") }

    func waitReady() {
        web.evaluateJavaScript("window.__ready === true") { result, _ in
            if (result as? Bool) == true || self.polls > 300 {
                if self.polls > 300 { FileHandle.standardError.write("warning: page script not ready, printing anyway: \(self.jobs[self.idx].0.lastPathComponent)\n".data(using: .utf8)!) }
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) { self.printCurrent() }
            } else {
                self.polls += 1
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) { self.waitReady() }
            }
        }
    }

    func fail(_ msg: String) {
        FileHandle.standardError.write("failed: \(jobs[idx].0.path): \(msg)\n".data(using: .utf8)!)
        failed += 1; idx += 1
        DispatchQueue.main.async { self.next() }
    }

    func printCurrent() {
        let out = jobs[idx].1
        try? FileManager.default.removeItem(at: out)
        let info = NSPrintInfo()
        info.paperSize = NSSize(width: 595.28, height: 841.89)
        info.topMargin = 0; info.bottomMargin = 0; info.leftMargin = 0; info.rightMargin = 0
        info.horizontalPagination = .fit
        info.verticalPagination = .automatic
        info.isHorizontallyCentered = false
        info.isVerticallyCentered = false
        info.jobDisposition = .save
        info.dictionary()[NSPrintInfo.AttributeKey.jobSavingURL] = out
        let op = web.printOperation(with: info)
        op.showsPrintPanel = false
        op.showsProgressPanel = false
        op.view?.frame = web.bounds
        op.runModal(for: window, delegate: self, didRun: #selector(printed(_:success:contextInfo:)), contextInfo: nil)
    }

    @objc func printed(_ op: NSPrintOperation, success: Bool, contextInfo: UnsafeMutableRawPointer?) {
        if success { print("ok \(jobs[idx].1.path)") } else { failed += 1; FileHandle.standardError.write("print failed: \(jobs[idx].0.path)\n".data(using: .utf8)!) }
        idx += 1
        DispatchQueue.main.async { self.next() }
    }
}

let runner = Runner(jobs: jobs)
DispatchQueue.main.async { runner.next() }
app.run()
