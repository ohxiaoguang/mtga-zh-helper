import SwiftUI
import AppKit
import HelperCore
import Sparkle

@MainActor final class AppUpdates: ObservableObject {
    private let controller: SPUStandardUpdaterController?
    @Published var available = false
    @Published var automatic = false {
        didSet { controller?.updater.automaticallyChecksForUpdates = automatic }
    }

    init() {
        guard Bundle.main.object(forInfoDictionaryKey: "SUFeedURL") != nil else {
            controller = nil
            return
        }
        let service = SPUStandardUpdaterController(startingUpdater: true, updaterDelegate: nil, userDriverDelegate: nil)
        controller = service
        automatic = service.updater.automaticallyChecksForUpdates
        service.updater.publisher(for: \.canCheckForUpdates)
            .receive(on: RunLoop.main).assign(to: &$available)
    }

    func check() { controller?.checkForUpdates(nil) }
    var enabled: Bool { controller != nil }
}

@MainActor final class Delegate: NSObject, NSApplicationDelegate {
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.activate(ignoringOtherApps: true)
    }
}

@main struct ManagerApp: App {
    @StateObject private var updates = AppUpdates()
    @NSApplicationDelegateAdaptor(Delegate.self) var delegate
    var body: some Scene {
        Window("mtga-zh-helper", id: "main") {
            Dashboard(updates: updates).frame(minWidth: 540,minHeight: 440)
        }.defaultSize(width: 620,height: 510)
        .commands {
            CommandGroup(after: .appInfo) {
                Button("检查助手更新…") { updates.check() }.disabled(!updates.available)
            }
        }
    }
}

enum Panel: String, CaseIterable {
    case general = "通用", tools = "辅助功能", details = "安装详情", logs = "运行日志"
}

let executableDirectory = Bundle.main.executableURL!.deletingLastPathComponent()
let runtime = Runtime(FileManager.default.fileExists(atPath: Bundle.main.bundleURL
    .appendingPathComponent("Contents/Resources/scripts/maintenance.py").path)
    ? executableDirectory : Bundle.main.bundleURL.deletingLastPathComponent())
let local = runtime.local

struct Dashboard: View {
    @ObservedObject var updates: AppUpdates
    @State private var panel: Panel?
    @State private var prefs = runtime.preferences
    @State private var status: Reply?
    @State private var notice = ""
    @State private var busy = false
    @State private var confirm = false
    @State private var action = ""
    @State private var noteName = ""
    @State private var noteText = ""
    @State private var events = ""
    @State private var scan: SteamScan?
    @State private var scanning = false
    var libraries: [String] { scan?.paths ?? [] }
    var option: String { "\"" + runtime.bin.appendingPathComponent("launcher").path + "\" %command%" }
    var launched: Bool {
        let url = local.appendingPathComponent("launcher.jsonl")
        return (try? String(contentsOf: url, encoding: .utf8).contains("\"steamAppMatches\":true")) == true
    }

    func refresh(_ command: String = "status") {
        guard !busy else { return }
        busy = true
        notice = command == "update" ? "正在下载、合并和核验，请等待完成…" : "正在检查…"
        if command == "cleanup" { notice = "正在校验并压缩当前备份、清理旧备份…" }
        if command == "status" {
            scanning = true
            status = nil
            notice = "正在扫描 Steam 游戏目录…"
        }
        let args = command == "update" && status?.latest?.isEmpty == false ? [command,status!.latest!] : [command]
        Task {
            defer { busy = false }
            if command == "status" {
                let source = runtime
                scan = await Task.detached { source.scanSteam() }.value
                scanning = false
                notice = ""
                guard scan?.target != nil else { return }
            }
            var chosen = runtime
            chosen.selected = status?.game ?? scan?.target
            let worker = chosen
            let result = await Task.detached { worker.run(args) }.value
            if let error = result.error {
                notice = error
                if command == "status" { status = nil }
                else if command != "check" { status = await Task.detached { worker.run(["status"]) }.value }
            } else if let message = result.message {
                notice = message
                status = await Task.detached { worker.run(["status"]) }.value
            } else {
                status = result
                notice = command == "check" ? (result.update == true ? "有可用更新" :
                    (result.state == "已汉化" ? "已是最新版本" : result.state ?? "")) : ""
            }
            if let error = status?.error { notice = error }
            events = logText()
        }
    }

    func convert(_ language: String) {
        let board = NSPasteboard.general
        guard let input = board.string(forType:.string), input.utf8.count <= 180000 else {
            notice = "请先复制一份文本牌表"
            return
        }
        let change = board.changeCount
        busy = true
        notice = "正在本机匹配牌名…"
        Task {
            let output = await Task.detached { () -> String? in
                let task = runtime.process("assistant",[language])
                let feed = Pipe(), result = Pipe()
                task.standardInput = feed
                task.standardOutput = result
                do {
                    try task.run()
                    try feed.fileHandleForWriting.write(contentsOf:Data(input.utf8))
                    try feed.fileHandleForWriting.close()
                    let data = result.fileHandleForReading.readDataToEndOfFile()
                    task.waitUntilExit()
                    guard task.terminationStatus == 0 else { return nil }
                    return String(data:data,encoding:.utf8)
                } catch { return nil }
            }.value
            busy = false
            guard let output, !output.isEmpty, output != input, board.changeCount == change else {
                notice = "没有可转换的唯一牌名，或剪贴板已改变。保留原内容。"
                return
            }
            board.clearContents()
            board.setString(output,forType:.string)
            notice = "转换后的牌表已复制，未识别的行保留原文。"
        }
    }

    func logText() -> String {
        let file = local.appendingPathComponent("updates/events.jsonl")
        let lines = (try? String(contentsOf: file, encoding: .utf8))?.split(separator:"\n") ?? []
        let names = ["cleanup":"清理旧备份","update":"安装或更新","check":"检查版本","restore":"恢复数据库","recover":"修复上次操作","repair":"修复汉化","font":"安装字体","font-recover":"修复字体","simulate":"模拟重建"]
        var rows: [String] = []
        for line in lines.suffix(50).reversed() {
            guard let obj = try? JSONDecoder().decode([String:String].self, from: Data(line.utf8)) else { continue }
            let time = (obj["time"] ?? "").replacingOccurrences(of:"T", with:" ")
            let action = names[obj["action"] ?? ""] ?? "检查"
            let result = obj["result"] ?? ""
            rows.append([time, action, result].joined(separator: "    "))
        }
        return rows.joined(separator:"\n")
    }

    func chooseGame() {
        let picker = NSOpenPanel()
        picker.canChooseDirectories = true
        picker.canChooseFiles = false
        picker.allowsMultipleSelection = false
        picker.message = "请选择 Steam 库中包含 MTGA.app 的游戏文件夹"
        guard picker.runModal() == .OK, let url = picker.url else { return }
        selectGame(url)
    }

    func selectGame(_ url: URL) {
        let path = url.standardizedFileURL.path
        guard FileManager.default.fileExists(atPath: path + "/MTGA.app/Contents/Info.plist"),
              url.deletingLastPathComponent().lastPathComponent == "common" else {
            notice = "请选择 steamapps/common 下包含 MTGA.app 的文件夹。"
            return
        }
        do {
            try path.write(to: runtime.selectionFile, atomically:true, encoding:.utf8)
            status = nil
            refresh()
        } catch { notice = "无法保存游戏位置" }
    }

    func request(_ task: String) { action = task; confirm = true }
    var confirmation: String {
        switch action {
        case "cleanup": return "压缩当前备份并清理旧备份？"
        case "restore": return "恢复原版文字和字体？"
        case "recover": return "修复上次未完成的操作？"
        case "repair": return "修复不完整的汉化？"
        case "font": return "安装中文字体？"
        case "font-recover": return "回退未完成的字体操作？"
        default: return "安装或更新简体中文？"
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            if panel == nil {
                home
            } else {
                Picker("设置", selection: Binding(get: { panel ?? .general }, set: { panel = $0 })) {
                    ForEach(Panel.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                }.labelsHidden().pickerStyle(.segmented).padding(.horizontal,24).padding(.top,16)
                Form {
                    switch panel {
                    case .tools: controls
                    case .details:
                        versions
                        if !libraries.isEmpty {
                            Section("找到的游戏目录") {
                                ForEach(libraries,id:\.self) { Text($0).textSelection(.enabled) }
                            }
                        }
                    case .logs:
                        Section("最近 50 次操作") {
                            Text(events.isEmpty ? "暂无记录" : events).font(.callout).textSelection(.enabled)
                            Button("刷新记录") { events = logText() }
                        }
                    default:
                        Section("助手更新") {
                            LabeledContent("当前版本", value: Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "开发版")
                            if updates.enabled {
                                Toggle("自动检查助手更新", isOn: $updates.automatic)
                                Button("检查助手更新…") { updates.check() }.disabled(!updates.available)
                            } else {
                                Text("开发版不自动替换本地程序。")
                            }
                        }
                        Section("汉化包") {
                            Toggle("启动游戏时检查汉化更新",isOn:$prefs.updates)
                        }
                        steamOptions
                    }
                }.formStyle(.grouped).id(panel)
            }
            if busy || !notice.isEmpty {
                Divider()
                HStack {
                    if busy { ProgressView().controlSize(.small) }
                    Text(notice).font(.callout).textSelection(.enabled)
                    Spacer()
                }.padding(12)
            }
        }
        .disabled(busy)
        .navigationTitle(panel == nil ? "mtga-zh-helper" : "设置")
        .toolbar {
            if panel == nil {
                Button { panel = .general; notice = "" } label: {
                    Label("设置",systemImage:"gearshape").labelStyle(.titleAndIcon)
                }
            } else {
                Button("完成") { panel = nil; notice = "" }
            }
        }
        .onAppear { refresh() }
        .onChange(of:prefs) { value in
            do { try runtime.save(value) } catch { notice = "无法保存设置" }
        }
        .alert(confirmation, isPresented:$confirm) {
            Button("取消",role:.cancel) {}
            Button("继续") { refresh(action) }
        } message: {
            if action == "cleanup" {
                Text("请先退出游戏。助手会保留当前游戏版本和资源对应的备份，永久删除其他已验证的旧备份。清理后无法用这些备份恢复旧版游戏。")
            } else {
                Text("请先退出游戏。助手会核对并备份原版文字和字体，再替换游戏资源。安装成功后自动清理旧备份。修改字体可能影响原厂签名，助手不会重新签名游戏。\n" + (status?.game ?? ""))
            }
        }
    }

    @ViewBuilder var directoryPicker: some View {
        if libraries.count > 1 || (scan?.saved != nil && !libraries.isEmpty && scan?.saved != libraries.first) {
            Menu("更换目录") {
                ForEach(libraries, id: \.self) { path in
                    Button(path) { selectGame(URL(fileURLWithPath: path)) }
                }
                Divider()
                Button("选择其他文件夹…") { chooseGame() }
            }.fixedSize()
        } else {
            Button("更换目录…") { chooseGame() }
        }
    }

    var gameLocation: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Label("游戏目录", systemImage: "folder").font(.headline)
                if scanning {
                    ProgressView().controlSize(.small)
                } else if let scan {
                    Text(scan.summary).font(.callout).foregroundStyle(.secondary)
                }
                Spacer()
                Button { refresh() } label: {
                    Label("重新扫描", systemImage: "arrow.clockwise")
                }
                directoryPicker
            }
            if scanning {
                Text("正在扫描 Steam 游戏库…").foregroundStyle(.secondary)
            } else if let path = scan?.target {
                Text(path).lineLimit(1).truncationMode(.middle).textSelection(.enabled).help(path)
            } else {
                Text(libraries.isEmpty ? "请选择包含 MTGA.app 的文件夹。" : "请在「更换目录」中选择要使用的安装。")
                    .foregroundStyle(.secondary)
            }
        }
        .padding(14)
        .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: 10))
    }

    var home: some View {
        let item = Home(status)
        let reading = busy && status == nil
        let needsChoice = !reading && scan?.target == nil
        return VStack(spacing: 12) {
            gameLocation
            Spacer(minLength: 0)
            Image(systemName: item.command == "check" ? "checkmark.circle.fill" : "character.book.closed.fill")
                .font(.system(size: 44)).foregroundStyle(.teal)
            Text(scanning ? "正在查找游戏" : reading ? "正在检查游戏" : needsChoice ? "选择游戏位置" : item.title)
                .font(.largeTitle.bold())
            if needsChoice {
                Text(libraries.isEmpty ? "请确认游戏已安装、磁盘已连接，或手动指定游戏目录。" : "发现多份安装，助手不会自动替你选择。")
                    .foregroundStyle(.secondary)
                if libraries.isEmpty {
                    Button("选择游戏文件夹…") { chooseGame() }.buttonStyle(.borderedProminent).controlSize(.large)
                } else {
                    ScrollView {
                        VStack(spacing: 8) {
                            ForEach(libraries, id: \.self) { path in
                                Button(path) { selectGame(URL(fileURLWithPath: path)) }
                                    .lineLimit(1).truncationMode(.middle).help(path)
                            }
                        }.padding(4)
                    }.frame(maxHeight: 90)
                }
            } else {
                Text(reading ? "请稍候…" : item.hint)
                    .foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth: 390)
                Button {
                    switch item.command {
                    case "status", "check": refresh(item.command)
                    case "logs": panel = .logs
                    case "details": panel = .details
                    default: request(item.command)
                    }
                } label: {
                    Text(reading ? "检查中…" : item.button).frame(minWidth: 150)
                }.buttonStyle(.borderedProminent).controlSize(.large)
                if item.canRestore {
                    Button("恢复原版") { request("restore") }.buttonStyle(.link)
                }
            }
            Spacer(minLength: 0)
            Button("设置 Steam 启动选项与辅助功能") { panel = .general }
                .buttonStyle(.link).font(.callout)
        }.padding(20).frame(maxWidth:.infinity,maxHeight:.infinity)
    }

    @ViewBuilder var versions: some View {
        Section("本机安装") {
            LabeledContent("客户端", value: (status?.version ?? "未识别") + "  ·  Build " + (status?.build ?? "—"))
            LabeledContent("当前模式",value:status?.mode ?? "—")
            LabeledContent("已装汉化摘要",value:short(status?.installed))
            LabeledContent("最近查询摘要",value:short(status?.latest))
            LabeledContent("数据库修改时间",value:status?.date ?? "—")
            LabeledContent("游戏目录") {
                Text(status?.game ?? "未识别").lineLimit(2).textSelection(.enabled).font(.caption)
            }
            Button("选择游戏文件夹…") { chooseGame() }
            if let game = status?.game {
                Button("打开游戏目录") { NSWorkspace.shared.open(URL(fileURLWithPath:game)) }
            }
        }
        Section("原版备份") {
            LabeledContent("备份总大小", value: status?.backupBytes.map {
                ByteCountFormatter.string(fromByteCount: $0, countStyle: .file)
            } ?? "—")
            Text("安装成功后自动保留当前版本的压缩备份。手动清理也会压缩当前版本的旧格式备份。")
                .font(.callout).foregroundStyle(.secondary)
            Button("清理旧备份…") { request("cleanup") }
                .disabled((status?.backupBytes ?? 0) == 0 || status?.recovery != nil ||
                          !["原版", "已汉化"].contains(status?.state ?? ""))
            Button("打开原版备份目录") {
                if !NSWorkspace.shared.open(runtime.backups) { notice = "首次安装汉化时会自动创建原版备份。" }
            }
        }
    }
    func short(_ v:String?) -> String { (v ?? "").isEmpty ? "—" : String(v!.prefix(14)) }
    @ViewBuilder var steamOptions: some View {
        Section("Steam 启动选项") {
            Text("使用自动检查更新或游戏辅助时，复制下方参数，粘贴到 Steam 游戏属性 → 通用 → 启动选项。仅显示中文无需设置。")
            LabeledContent("启动记录",value:launched ? "曾收到 Steam 启动命令" : "尚未验证")
            Text(option).font(.system(.caption,design:.monospaced)).textSelection(.enabled)
            Button("复制启动参数") {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(option,forType:.string)
                notice = "已复制"
            }
        }
    }
    @ViewBuilder var controls: some View {
        Section("剪贴板牌表") {
            Text("手动转换带数量的牌名，保留系列和编号。只在本机处理。")
            HStack {
                Button("英文 → 中文") { convert("zh") }
                Button("中文 → 英文") { convert("en") }
            }
        }
        Section("轮抽覆盖层") {
            Picker("显示方式", selection: $prefs.overlay.layout) {
                ForEach(DraftLayout.allCases, id: \.self) { layout in
                    Text(layout.title).tag(layout)
                }
            }
            Picker("评分指标", selection: $prefs.overlay.metric) {
                ForEach(DraftMetric.allCases, id: \.self) { metric in
                    Text(metric.title).tag(metric)
                }
            }
            Text("牌面显示所选指标，列表按该指标排序。平均抓位越小，通常越早被选。")
                .font(.callout).foregroundStyle(.secondary)
            Text("按住 Shift 暂时隐藏覆盖层，松开恢复。")
                .font(.callout).foregroundStyle(.secondary)
            if prefs.overlay.layout != .list {
                if prefs.overlay.layout == .automatic {
                    Text("只读游戏布局偏好。无法判断时暂用八列，若未跟随切换，请手动选择。")
                        .font(.callout).foregroundStyle(.secondary)
                }
                Toggle("在评分上方显示卡名", isOn: $prefs.overlay.names)
                Picker("卡牌顺序", selection: $prefs.overlay.originalOrder) {
                    Text("按游戏规则推算").tag(false)
                    Text("日志原序").tag(true)
                }
                Text("首次使用建议打开卡名核对。顺序不符时可切换排序，仍不符请改用评分列表。")
                    .font(.callout).foregroundStyle(.secondary)
                DisclosureGroup("微调标签位置") {
                    Stepper("水平偏移  \(prefs.overlay.offsetX) 点", value: $prefs.overlay.offsetX, in: -200...200, step: 2)
                    Stepper("垂直偏移  \(prefs.overlay.offsetY) 点", value: $prefs.overlay.offsetY, in: -200...200, step: 2)
                    Stepper("标签间距  \(prefs.overlay.spacing)%", value: $prefs.overlay.spacing, in: 75...125)
                    HStack {
                        Text("正值向右、向下移动。").foregroundStyle(.secondary)
                        Spacer()
                        Button("还原位置") {
                            prefs.overlay.offsetX = 0
                            prefs.overlay.offsetY = 0
                            prefs.overlay.spacing = 100
                        }
                    }
                }
                Text("按住 Option 展开详情。回到游戏即应用以上设置，也可在菜单栏临时切换。")
                    .font(.callout).foregroundStyle(.secondary)
            }
        }
        Section("轮抽数据") {
            Toggle("17Lands 轮抽评分",isOn:$prefs.ratings)
            Toggle("进阶指标与色组对照",isOn:$prefs.advanced)
            Toggle("快抓使用真人轮抽数据",isOn:$prefs.premier)
            Picker("玩家分段",selection:$prefs.group) {
                Text("全部玩家").tag("all"); Text("高段").tag("top"); Text("中段").tag("middle"); Text("低段").tag("bottom")
            }
            Picker("色组",selection:$prefs.colors) {
                Text("自动推断").tag("auto"); Text("不限").tag("")
                ForEach(["WU","WB","WR","WG","UB","UR","UG","BR","BG","RG"],id:\.self) { Text($0).tag($0) }
            }
            Stepper("最低样本数  \(prefs.sample)",value:$prefs.sample,in:0...10000,step:50)
        }
        Section("游戏会话") {
            Toggle("系列、稀有度和编号",isOn:$prefs.details)
            Toggle("自定义卡牌备注",isOn:$prefs.notes)
            if prefs.notes {
                TextField("完整中文卡名",text:$noteName)
                TextField("轮抽备注",text:$noteText)
                Button("保存备注") {
                    var items=prefs.memo ?? [:]
                    items[noteName] = String(noteText.prefix(45))
                    prefs.memo=items
                    noteName=""
                    noteText=""
                }.disabled(noteName.isEmpty || noteText.isEmpty)
                ForEach((prefs.memo ?? [:]).keys.sorted(),id:\.self) { key in
                    HStack {
                        Text(key)
                        Text(prefs.memo?[key] ?? "").foregroundStyle(.secondary)
                        Spacer()
                        Button("删除") { prefs.memo?.removeValue(forKey:key) }
                    }
                }
            }
            Toggle("掉线提醒",isOn:$prefs.disconnect)
            Text("轮抽数据和游戏会话设置在下次启动游戏时生效。").foregroundStyle(.secondary)
        }
    }
}
