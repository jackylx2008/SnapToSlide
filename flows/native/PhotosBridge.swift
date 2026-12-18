// PhotoKit 只读适配器。标准输出为 JSON 行，诊断走结构化错误。
import Foundation
import Photos
import AppKit

func emit(_ object: [String: Any]) {
    if let data = try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]) {
        FileHandle.standardOutput.write(data)
        FileHandle.standardOutput.write(Data([10]))
    }
}

func fail(_ message: String) -> Never {
    emit(["error": message])
    exit(1)
}

var cancelFile: String? = nil
var taskDeadline: Date? = nil

func checkCancelled() {
    if let path = cancelFile, FileManager.default.fileExists(atPath: path) {
        fail("任务已取消")
    }
    if let end = taskDeadline, Date() >= end {
        fail("照片操作超时，请重试")
    }
}

func waitUntil(_ timeout: TimeInterval, _ ready: () -> Bool) -> Bool {
    let end = Date().addingTimeInterval(timeout)
    while !ready() && Date() < end {
        checkCancelled()
        RunLoop.current.run(until: Date().addingTimeInterval(0.05))
    }
    return ready()
}

var args = [CommandLine.arguments[0]]
var argumentIndex = 1
while argumentIndex < CommandLine.arguments.count {
    let argument = CommandLine.arguments[argumentIndex]
    if argument == "--cancel-file" || argument == "--deadline" {
        guard argumentIndex + 1 < CommandLine.arguments.count else { fail("缺少任务控制参数") }
        let value = CommandLine.arguments[argumentIndex + 1]
        if argument == "--cancel-file" { cancelFile = value }
        else if let seconds = Double(value) { taskDeadline = Date(timeIntervalSince1970: seconds) }
        argumentIndex += 2
    } else {
        args.append(argument)
        argumentIndex += 1
    }
}
if args.count == 1 { args.append("authorize") }
if args[1] == "screen" {
    _ = NSApplication.shared
    guard let screen = NSScreen.screens.first else { fail("无法获取主显示器") }
    let frame = screen.visibleFrame
    emit(["x": frame.minX, "y": screen.frame.maxY - frame.maxY,
          "width": frame.width, "height": frame.height])
    exit(0)
}

checkCancelled()
// 经 LaunchServices 启动，权限归属本 app，而非 Code Runner / VS Code。
let application = NSApplication.shared
application.setActivationPolicy(.accessory)
application.finishLaunching()

func statusName(_ status: PHAuthorizationStatus) -> String {
    switch status {
    case .notDetermined: return "not_determined"
    case .restricted: return "restricted"
    case .denied: return "denied"
    case .authorized: return "authorized"
    case .limited: return "limited"
    @unknown default: return "unknown"
    }
}

var status = PHPhotoLibrary.authorizationStatus(for: .readWrite)
if args[1] == "status" {
    emit(["authorization": statusName(status), "bundle_id": Bundle.main.bundleIdentifier ?? "unknown"])
    emit(["bridge_complete": true])
    exit(0)
}
if status == .notDetermined {
    application.activate(ignoringOtherApps: true)
    let lock = NSLock()
    var answer: PHAuthorizationStatus? = nil
    PHPhotoLibrary.requestAuthorization(for: .readWrite) { result in
        lock.lock(); answer = result; lock.unlock()
    }
    guard waitUntil(120, { lock.lock(); defer { lock.unlock() }; return answer != nil }) else {
        fail("等待照片授权超时，请重试并处理系统授权窗口")
    }
    lock.lock(); status = answer!; lock.unlock()
}
guard status == .authorized || status == .limited else {
    if status == .restricted {
        fail("系统限制了照片访问，请检查屏幕使用时间或设备管理限制。")
    }
    fail("照片访问被拒绝。点击「打开照片权限设置」，允许 SnapToSlide Photos 访问；若列表没有该应用，请先点击「请求照片权限」。权限列表不能手动添加 Python 脚本。")
}

if args[1] == "authorize" {
    emit(["authorization": statusName(status), "bundle_id": Bundle.main.bundleIdentifier ?? "unknown"])
} else if args[1] == "scan" {
    guard args.count == 4, let start = Double(args[2]), let end = Double(args[3]), start < end else {
        fail("无效的起止时间")
    }
    let options = PHFetchOptions()
    options.predicate = NSPredicate(format: "mediaType == %d AND creationDate >= %@ AND creationDate < %@",
        PHAssetMediaType.image.rawValue, Date(timeIntervalSince1970: start) as NSDate,
        Date(timeIntervalSince1970: end) as NSDate)
    options.sortDescriptors = [NSSortDescriptor(key: "creationDate", ascending: true)]
    let assets = PHAsset.fetchAssets(with: options)
    emit(["limited": status == .limited, "total": assets.count])
    assets.enumerateObjects { asset, _, _ in
        checkCancelled()
        if let date = asset.creationDate {
            emit(["id": asset.localIdentifier, "timestamp": date.timeIntervalSince1970])
        }
    }
} else if args[1] == "export" {
    guard args.count == 3 else { fail("缺少导出清单") }
    do {
        let data = try Data(contentsOf: URL(fileURLWithPath: args[2]))
        guard let manifest = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let items = manifest["items"] as? [[String: String]],
              let timeout = manifest["timeout"] as? Double else { fail("无效导出清单") }
        let network = manifest["network"] as? Bool ?? false
        let manager = PHImageManager.default()
        for item in items {
            checkCancelled()
            autoreleasepool {
                guard let identifier = item["id"], let path = item["path"] else { return }
                guard let asset = PHAsset.fetchAssets(withLocalIdentifiers: [identifier], options: nil).firstObject else {
                    emit(["id": identifier, "error": "照片已删除或不再授权访问"]); return
                }
                let options = PHImageRequestOptions()
                options.isNetworkAccessAllowed = network
                options.deliveryMode = .highQualityFormat
                options.resizeMode = .fast
                options.version = .current
                let lock = NSLock()
                var finished = false
                var result: NSImage? = nil
                var failure = "照片不可用；若原件仅在 iCloud，请允许下载后重试"
                var active = true
                let request = manager.requestImage(for: asset, targetSize: NSSize(width: 2560, height: 2560),
                    contentMode: .aspectFit, options: options) { image, info in
                    if (info?[PHImageResultIsDegradedKey] as? Bool) == true { return }
                    lock.lock(); defer { lock.unlock() }
                    guard active else { return }
                    if let error = info?[PHImageErrorKey] as? Error { failure = error.localizedDescription }
                    result = image; finished = true
                }
                let completed = waitUntil(timeout, { lock.lock(); defer { lock.unlock() }; return finished })
                lock.lock(); active = false; let image = result; let error = failure; lock.unlock()
                if !completed {
                    manager.cancelImageRequest(request)
                    emit(["id": identifier, "error": "读取照片超时"]); return
                }
                guard let image = image, let cg = image.cgImage(forProposedRect: nil, context: nil, hints: nil),
                      let jpeg = NSBitmapImageRep(cgImage: cg).representation(using: .jpeg, properties: [.compressionFactor: 0.9]) else {
                    emit(["id": identifier, "error": error]); return
                }
                do {
                    try jpeg.write(to: URL(fileURLWithPath: path), options: .atomic)
                    emit(["id": identifier, "ok": true])
                } catch { emit(["id": identifier, "error": "无法写入照片缓存"]) }
            }
        }
    } catch { fail("读取导出清单失败：\(error.localizedDescription)") }
} else { fail("未知操作") }
emit(["bridge_complete": true])
