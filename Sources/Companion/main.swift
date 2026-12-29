import AppKit
import HelperCore
import SwiftUI

struct Item: Decodable, Sendable {
    let name, detail, stats: String
}
struct Event: Decodable, Sendable {
    let kind: String
    let title, footer, legend: String?
    let rows: [Item]?
}

struct Pack: View {
    let state: Event
    var body: some View {
        VStack(alignment:.leading,spacing:10) {
            Label(state.title ?? "",systemImage:"rectangle.stack.fill")
                .font(.headline).foregroundStyle(.mint)
            HStack {
                Text("轮抽助手")
                Spacer()
                Text(state.legend ?? "")
            }.font(.caption).foregroundStyle(.secondary)
            ForEach(Array((state.rows ?? []).enumerated()),id:\.offset) { n, row in
                HStack {
                    VStack(alignment:.leading,spacing:1) {
                        Text(row.name).lineLimit(1).fontWeight(n < 3 ? .semibold : .regular)
                        if !row.detail.isEmpty {
                            Text(row.detail).font(.caption2).foregroundStyle(.secondary).lineLimit(1)
                        }
                    }
                    Spacer()
                    Text(row.stats).monospacedDigit().foregroundStyle(n < 3 ? Color.mint : .white)
                }.font(.system(size:12))
            }
            Text(state.footer ?? "").font(.caption).foregroundStyle(.secondary)
        }.padding(16).frame(width:410).background(Color(red:0.06,green:0.09,blue:0.13).opacity(0.96))
        .clipShape(RoundedRectangle(cornerRadius:14)).environment(\.colorScheme,.dark)
    }
}

@MainActor final class Session: NSObject, NSApplicationDelegate {
    var exitSource: DispatchSourceProcess?
    var child: Process?
    var icon: NSStatusItem?
    var last: Event?
    var visible = true
    var panel = NSPanel(contentRect:.zero,styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
    let runtime: Runtime = {
        var instance = Runtime(Bundle.main.executableURL!.deletingLastPathComponent())
        instance.selected = ProcessInfo.processInfo.environment["MTGA_HELPER_GAME"]
        return instance
    }()

    func applicationDidFinishLaunching(_ notification: Notification) {
        guard CommandLine.arguments.count==3, let pid=Int32(CommandLine.arguments[1]),
              pid==getppid(), pid>1 else { NSApp.terminate(nil); return }
        let source = DispatchSource.makeProcessSource(identifier:pid,eventMask:.exit,queue:.main)
        exitSource=source
        source.setEventHandler { NSApp.terminate(nil) }
        source.resume()
        guard getppid()==pid else { NSApp.terminate(nil); return }
        let item=NSStatusBar.system.statusItem(withLength:NSStatusItem.variableLength)
        icon=item
        item.button?.image=NSImage(systemSymbolName:"rectangle.stack",accessibilityDescription:"mtga-zh-helper")
        let menu=NSMenu()
        for (title,action) in [("显示或隐藏评分",#selector(toggle)),("打开管理工具",#selector(manager)),
                                ("结束本次辅助",#selector(stop))] {
            let choice=menu.addItem(withTitle:title,action:action,keyEquivalent:"")
            choice.target=self
        }
        item.menu=menu
        panel.level = .floating
        panel.backgroundColor = .clear
        panel.isOpaque=false
        panel.isMovableByWindowBackground=true
        panel.hidesOnDeactivate=false
        panel.collectionBehavior=[.canJoinAllSpaces,.fullScreenAuxiliary]
        let task=runtime.process("assistant",["session",CommandLine.arguments[2]])
        let pipe=Pipe()
        task.standardOutput=pipe
        child=task
        do { try task.run() } catch { NSApp.terminate(nil); return }
        Task {
            do {
                for try await line in pipe.fileHandleForReading.bytes.lines {
                    if let event=try? JSONDecoder().decode(Event.self,from:Data(line.utf8)) {
                        receive(event)
                    }
                }
            } catch {}
            NSApp.terminate(nil)
        }
    }
    func applicationWillTerminate(_ notification: Notification) {
        if child?.isRunning == true { child?.terminate() }
        panel.orderOut(nil)
        if let icon { NSStatusBar.system.removeStatusItem(icon) }
    }
    @objc func stop() { NSApp.terminate(nil) }
    @objc func manager() { NSWorkspace.shared.open(runtime.app) }
    @objc func toggle() {
        visible.toggle()
        if visible, let last { show(last) } else { panel.orderOut(nil) }
    }
    func receive(_ event: Event) {
        switch event.kind {
        case "offline":
            NSSound.beep()
            icon?.button?.title=" 连接中断"
            show(Event(kind:"offline",title:"游戏连接中断",footer:"正在等待重新连接",legend:nil,rows:[]))
        case "online":
            icon?.button?.title=""
            if let last, visible { show(last) } else { panel.orderOut(nil) }
        case "pack":
            last=event
            if visible { show(event) }
        default:
            last=nil
            panel.orderOut(nil)
        }
    }
    func show(_ event: Event) {
        let view=NSHostingView(rootView:Pack(state:event))
        let screen=panel.screen?.visibleFrame ?? NSScreen.main!.visibleFrame
        let size=view.fittingSize
        let x = panel.isVisible ? panel.frame.minX : screen.maxX-size.width-22
        let y = panel.isVisible ? panel.frame.maxY : screen.maxY-60
        panel.contentView=view
        panel.setFrame(NSRect(x:x,y:max(y-size.height,screen.minY),width:size.width,height:size.height),display:true)
        panel.orderFrontRegardless()
    }
}

let app=NSApplication.shared
app.setActivationPolicy(.accessory)
let session=Session()
app.delegate=session
app.run()
