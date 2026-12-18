// Posts one notification under this app's own name and icon: Orchestrator <title> <text>.
// Opened with no arguments, which is what a click on the notification does, it opens the dashboard.
import AppKit
import UserNotifications

final class Notifier: NSObject, NSApplicationDelegate, UNUserNotificationCenterDelegate {
    let center = UNUserNotificationCenter.current()
    let words = Array(CommandLine.arguments.dropFirst())

    func applicationWillFinishLaunching(_ note: Notification) { center.delegate = self }

    func applicationDidFinishLaunching(_ note: Notification) {
        guard words.count == 2 else {
            NSWorkspace.shared.open(URL(string: "http://localhost:4747")!)
            return quit(0)
        }
        center.requestAuthorization(options: [.alert, .sound]) { allowed, error in
            guard allowed else { return self.quit(3, error?.localizedDescription ?? "notifications are off for this app") }
            let content = UNMutableNotificationContent()
            content.title = self.words[0]
            content.body = self.words[1]
            content.sound = .default
            self.center.add(UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil)) { error in
                self.quit(error == nil ? 0 : 4, error?.localizedDescription)
            }
        }
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent note: UNNotification,
                                withCompletionHandler done: @escaping (UNNotificationPresentationOptions) -> Void) { done([.banner, .sound]) }

    func quit(_ code: Int32, _ why: String? = nil) {
        if let why { FileHandle.standardError.write(Data((why + "\n").utf8)) }
        // The system needs a moment to take the request before the process goes.
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { exit(code) }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let notifier = Notifier()
app.delegate = notifier
app.run()
