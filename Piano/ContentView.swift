import SwiftUI

/// One key on the keyboard.
/// `whiteIndex` is the position of the owning/neighbouring white key (0-based,
/// left to right). A black key sits on the boundary just after that white key.
struct PianoKey: Identifiable {
    let id: Int        // MIDI note number
    let name: String
    let isBlack: Bool
    let whiteIndex: Int
}

enum Keyboard {
    // One octave, C4 (middle C) up to C5.
    static let white: [PianoKey] = [
        PianoKey(id: 60, name: "C", isBlack: false, whiteIndex: 0),
        PianoKey(id: 62, name: "D", isBlack: false, whiteIndex: 1),
        PianoKey(id: 64, name: "E", isBlack: false, whiteIndex: 2),
        PianoKey(id: 65, name: "F", isBlack: false, whiteIndex: 3),
        PianoKey(id: 67, name: "G", isBlack: false, whiteIndex: 4),
        PianoKey(id: 69, name: "A", isBlack: false, whiteIndex: 5),
        PianoKey(id: 71, name: "B", isBlack: false, whiteIndex: 6),
        PianoKey(id: 72, name: "C", isBlack: false, whiteIndex: 7),
    ]

    static let black: [PianoKey] = [
        PianoKey(id: 61, name: "C♯", isBlack: true, whiteIndex: 0),
        PianoKey(id: 63, name: "D♯", isBlack: true, whiteIndex: 1),
        PianoKey(id: 66, name: "F♯", isBlack: true, whiteIndex: 3),
        PianoKey(id: 68, name: "G♯", isBlack: true, whiteIndex: 4),
        PianoKey(id: 70, name: "A♯", isBlack: true, whiteIndex: 5),
    ]
}

struct ContentView: View {
    var body: some View {
        VStack(spacing: 16) {
            Text("macspikes · piano")
                .font(.headline)
                .foregroundStyle(.secondary)

            GeometryReader { geo in
                let whiteWidth = geo.size.width / CGFloat(Keyboard.white.count)
                let blackWidth = whiteWidth * 0.62
                let blackHeight = geo.size.height * 0.6

                ZStack(alignment: .topLeading) {
                    HStack(spacing: 2) {
                        ForEach(Keyboard.white) { key in
                            KeyView(key: key)
                        }
                    }

                    ForEach(Keyboard.black) { key in
                        KeyView(key: key)
                            .frame(width: blackWidth, height: blackHeight)
                            .offset(
                                x: whiteWidth * CGFloat(key.whiteIndex + 1) - blackWidth / 2,
                                y: 0
                            )
                    }
                }
            }
            .padding(.horizontal, 8)
            .padding(.bottom, 24)
        }
        .padding(.top, 24)
    }
}

struct KeyView: View {
    let key: PianoKey
    @State private var pressed = false

    var body: some View {
        RoundedRectangle(cornerRadius: 8)
            .fill(fillColor)
            .overlay(
                RoundedRectangle(cornerRadius: 8)
                    .stroke(Color.black.opacity(0.25), lineWidth: 1)
            )
            .overlay(alignment: .bottom) {
                if !key.isBlack {
                    Text(key.name)
                        .font(.caption2)
                        .foregroundStyle(.secondary)
                        .padding(.bottom, 8)
                }
            }
            .contentShape(Rectangle())
            .gesture(
                DragGesture(minimumDistance: 0)
                    .onChanged { _ in
                        guard !pressed else { return }
                        pressed = true
                        ToneEngine.shared.noteOn(midi: key.id)
                    }
                    .onEnded { _ in
                        pressed = false
                        ToneEngine.shared.noteOff(midi: key.id)
                    }
            )
            .animation(.easeOut(duration: 0.05), value: pressed)
    }

    private var fillColor: Color {
        if key.isBlack {
            return pressed ? Color(white: 0.35) : Color.black
        } else {
            return pressed ? Color(white: 0.85) : Color.white
        }
    }
}

#Preview {
    ContentView()
}
