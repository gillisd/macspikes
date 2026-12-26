import SwiftUI

@main
struct PianoApp: App {
    var body: some Scene {
        WindowGroup {
            ContentView()
                .onAppear { ToneEngine.shared.start() }
        }
    }
}
