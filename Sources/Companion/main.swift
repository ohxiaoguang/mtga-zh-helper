import AppKit
import HelperCore
import SwiftUI

struct Item: Decodable, Sendable {
    let name, detail: String
    var stats: String
    var highlightRank: Int? = nil
    let slot, packIndex: Int?
    let winRate, improvement, averagePick, pairWinRate: Double?

    func value(_ metric: DraftMetric) -> Double? {
        switch metric {
        case .winRate: winRate
        case .improvement: improvement
        case .averagePick: averagePick
        }
    }
}
struct Event: Decodable, Sendable {
    let kind: String
    let title, footer: String?
    var legend: String?
    var rows: [Item]?
    var pair: String? = nil
    var advanced: Bool? = nil
    var metric: DraftMetric? = nil

    // 用当前设置重新排列已收到的牌包，切换指标无需重新请求数据。
    func displayed(by metric: DraftMetric) -> Event {
        guard let legend, !legend.isEmpty, let rows else { return self }
        var result = self
        let columns = metric.columns(advanced: advanced == true)
        result.legend = (columns.map(\.title) + (pair.map { [$0 + "胜率"] } ?? [])).joined(separator: "    ")
        result.metric = metric
        let sorted = rows.sorted { metric.precedes($0.value(metric), $1.value(metric)) }
        result.rows = sorted.enumerated().map { index, row in
            var item = row
            item.highlightRank = metric.highlightRank(sortedIndex: index, value: row.value(metric))
            var fields = columns.map { $0.format(row.value($0)) }
            if pair != nil { fields.append(DraftMetric.winRate.format(row.pairWinRate)) }
            item.stats = fields.joined(separator: "  ")
            return item
        }
        return result
    }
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
                let emphasized = state.metric == .improvement ? row.highlightRank != nil : n < 3
                HStack {
                    if let rank = row.highlightRank {
                        Image(systemName: "\(rank).circle.fill").foregroundStyle(row.highlightColor)
                    }
                    VStack(alignment:.leading,spacing:1) {
                        Text(row.name).lineLimit(1).fontWeight(emphasized ? .semibold : .regular)
                        if !row.detail.isEmpty {
                            Text(row.detail).font(.caption2).foregroundStyle(.secondary).lineLimit(1)
                        }
                    }
                    Spacer()
                    Text(row.stats).monospacedDigit()
                        .foregroundStyle(state.metric == .improvement ? row.improvementColor : (emphasized ? Color.mint : .white))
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
    var gamePID: pid_t = 0
    var gameRect: CGRect?
    var detector = DraftLayoutDetector()
    var displayedLayout: DraftLayout?
    var modifiers, mouseUp: Any?
    var pending: Task<Void, Never>?
    var options = DraftOptions(), persisted = DraftOptions()
    var offline = false, pinned = false
    var layoutItems: [NSMenuItem] = []
    var namesItem, detailsItem: NSMenuItem?
    var panel = NSPanel(contentRect:.zero,styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
    let runtime: Runtime = {
        var instance = Runtime(Bundle.main.executableURL!.deletingLastPathComponent())
        instance.selected = ProcessInfo.processInfo.environment["MTGA_HELPER_GAME"]
        return instance
    }()

    func applicationDidFinishLaunching(_ notification: Notification) {
        guard CommandLine.arguments.count==3, let pid=Int32(CommandLine.arguments[1]),
              pid==getppid(), pid>1 else { NSApp.terminate(nil); return }
        gamePID = pid
        persisted = runtime.preferences.overlay
        options = persisted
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
        menu.addItem(.separator())
        menu.addItem(withTitle: "本次会话显示", action: nil, keyEquivalent: "")
        for (index, layout) in DraftLayout.allCases.enumerated() {
            let entry = menu.addItem(withTitle: layout.title, action: #selector(switchLayout(_:)), keyEquivalent: "")
            entry.target = self
            entry.tag = index
            layoutItems.append(entry)
        }
        menu.addItem(.separator())
        namesItem = menu.addItem(withTitle: "显示卡名", action: #selector(toggleNames), keyEquivalent: "")
        detailsItem = menu.addItem(withTitle: "常显详细指标", action: #selector(toggleDetails), keyEquivalent: "")
        namesItem?.target = self
        detailsItem?.target = self
        item.menu=menu
        panel.hasShadow = false
        panel.animationBehavior = .none
        observeGame()
        refreshOverlay()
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
        pending?.cancel()
        if let modifiers { NSEvent.removeMonitor(modifiers) }
        if let mouseUp { NSEvent.removeMonitor(mouseUp) }
        NSWorkspace.shared.notificationCenter.removeObserver(self)
        NotificationCenter.default.removeObserver(self)
        if child?.isRunning == true { child?.terminate() }
        panel.orderOut(nil)
        if let icon { NSStatusBar.system.removeStatusItem(icon) }
    }
    @objc func stop() { NSApp.terminate(nil) }
    @objc func manager() { NSWorkspace.shared.open(runtime.app) }
    @objc func toggle() {
        visible.toggle()
        refreshOverlay()
    }

    @objc func switchLayout(_ sender: NSMenuItem) {
        options.layout = DraftLayout.allCases[sender.tag]
        refreshOverlay()
    }

    @objc func toggleNames() {
        options.names.toggle()
        refreshOverlay()
    }

    @objc func toggleDetails() {
        pinned.toggle()
        refreshOverlay()
    }

    func receive(_ event: Event) {
        switch event.kind {
        case "offline":
            NSSound.beep()
            icon?.button?.title = " 连接中断"
            offline = true
        case "online":
            icon?.button?.title = ""
            offline = false
        case "pack": last = event
        default: last = nil
        }
        refreshOverlay()
    }

    // 游戏重新获得焦点时读取管理器保存的布局。菜单中的临时切换不写入配置。
    @objc func workspaceChanged(_ notification: Notification) {
        guard NSWorkspace.shared.frontmostApplication?.processIdentifier == gamePID else {
            panel.orderOut(nil)
            return
        }
        let saved = runtime.preferences.overlay
        if saved != persisted {
            persisted = saved
            options = saved
        }
        refreshOverlay()
        settle()
    }

    // 拖动、切换空间和全屏动画后补一次定位，不常驻轮询。
    func settle() {
        pending?.cancel()
        pending = Task { @MainActor [weak self] in
            do { try await Task.sleep(for: .milliseconds(450)) } catch { return }
            self?.refreshOverlay(onlyIfMoved: true)
        }
    }

    func observeGame() {
        let center = NSWorkspace.shared.notificationCenter
        for notification in [NSWorkspace.didActivateApplicationNotification, NSWorkspace.activeSpaceDidChangeNotification,
                             NSWorkspace.didWakeNotification] {
            center.addObserver(self, selector: #selector(workspaceChanged), name: notification, object: nil)
        }
        NotificationCenter.default.addObserver(self, selector: #selector(workspaceChanged),
                                               name: NSApplication.didChangeScreenParametersNotification, object: nil)
        // 仅在系统派发修饰键变化、鼠标释放事件时刷新，不监听文字输入。
        modifiers = NSEvent.addGlobalMonitorForEvents(matching: .flagsChanged) { [weak self] _ in
            Task { @MainActor in self?.refreshOverlay() }
        }
        mouseUp = NSEvent.addGlobalMonitorForEvents(matching: .leftMouseUp) { [weak self] _ in
            Task { @MainActor in
                guard let self, self.last != nil, self.visible,
                      NSWorkspace.shared.frontmostApplication?.processIdentifier == self.gamePID else { return }
                self.refreshOverlay(onlyIfMoved: true)
                self.settle()
            }
        }
    }

    func refreshOverlay(onlyIfMoved: Bool = false) {
        for entry in layoutItems {
            entry.title = DraftLayout.allCases[entry.tag].title
            entry.state = DraftLayout.allCases[entry.tag] == options.layout ? .on : .off
        }
        namesItem?.state = options.names ? .on : .off
        detailsItem?.state = pinned ? .on : .off
        let flags = NSEvent.modifierFlags
        let display = DraftDisplay(visible: visible, pinned: pinned,
                                   shift: flags.contains(.shift), option: flags.contains(.option))
        guard display != .hidden, last != nil || offline,
              NSWorkspace.shared.frontmostApplication?.processIdentifier == gamePID else {
            panel.orderOut(nil)
            return
        }
        let rect = GameWindow.frame(pid: gamePID)
        var resolved = options
        if options.layout == .automatic, last != nil, !offline {
            let detected = detector.readGameLayout()
            resolved.layout = detected ?? .bottom
            layoutItems.first?.title = "自动检测 · " + (detected?.title ?? "未确定，暂用 8 列")
        }
        if onlyIfMoved && panel.isVisible && gameRect == rect && displayedLayout == resolved.layout { return }
        displayedLayout = resolved.layout
        gameRect = rect
        if offline {
            showList(Event(kind:"offline",title:"游戏连接中断",footer:"正在等待重新连接",legend:nil,rows:[]))
            return
        }
        guard let event = last?.displayed(by: options.metric), let rows = event.rows else { panel.orderOut(nil); return }
        let slots = rows.map { options.originalOrder ? $0.packIndex : $0.slot }
        guard options.layout != .list else { showList(event); return }
        guard let rect else { panel.orderOut(nil); return }
        guard let grid = DraftGrid(size: rect.size, slots: slots, options: resolved) else {
            showList(Event(kind: event.kind, title: event.title,
                           footer: "牌位不完整或超出窗口，已切换列表 · " + (event.footer ?? ""),
                           legend: event.legend, rows: event.rows, metric: event.metric))
            return
        }
        let expanded = display == .expanded
        let pair = event.pair
        let badges = Badges(metric: options.metric, rows: rows, grid: grid, size: rect.size, names: options.names, expanded: expanded, pair: pair)
        panel.ignoresMouseEvents = true
        panel.isMovableByWindowBackground = false
        let view = NSHostingView(rootView: badges)
        view.sizingOptions = []
        panel.contentView = view
        panel.setFrame(rect, display: true)
        panel.orderFrontRegardless()
    }

    func showList(_ event: Event) {
        let view = NSHostingView(rootView: Pack(state: event))
        let screen = NSScreen.screens.first { $0.frame.intersects(gameRect ?? .zero) }?.visibleFrame
            ?? NSScreen.main!.visibleFrame
        let size = view.fittingSize
        let keep = panel.isVisible && !panel.ignoresMouseEvents && screen.intersects(panel.frame)
        let x = keep ? panel.frame.minX : screen.maxX - size.width - 22
        let y = keep ? panel.frame.maxY : screen.maxY - 60
        panel.ignoresMouseEvents = false
        panel.isMovableByWindowBackground = true
        view.sizingOptions = []
        panel.contentView = view
        panel.setFrame(NSRect(x:x,y:max(y-size.height,screen.minY),width:size.width,height:size.height),display:true)
        panel.orderFrontRegardless()
    }

}

let app=NSApplication.shared
app.setActivationPolicy(.accessory)
let session=Session()
app.delegate=session
app.run()
