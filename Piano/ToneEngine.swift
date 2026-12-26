import AVFoundation

/// A tiny polyphonic sine-wave synthesiser built on `AVAudioSourceNode`.
///
/// Tones are generated on the fly, so the app ships no audio assets. Each held
/// key is a "voice" with a short attack/release envelope to avoid clicks.
///
/// Known simplification (fine for a spike): the render block takes an `NSLock`
/// that `noteOn`/`noteOff` also take. Locking on the audio thread is normally
/// discouraged, but the critical section is tiny and this keeps the example
/// readable. A production synth would use a lock-free command ring buffer.
final class ToneEngine {
    static let shared = ToneEngine()

    private let engine = AVAudioEngine()
    private var sourceNode: AVAudioSourceNode?
    private var sampleRate: Double = 44_100

    private let twoPi = 2.0 * Double.pi
    private var attackPerSample = 1.0 / (0.005 * 44_100)   // ~5 ms
    private var releasePerSample = 1.0 / (0.25 * 44_100)   // ~250 ms

    private struct Voice {
        let midi: Int
        var phase: Double
        let increment: Double
        var amplitude: Double   // current envelope level, 0...1
        var target: Double      // 1 while held, 0 once released
    }

    private var voices: [Voice] = []
    private let lock = NSLock()

    // MARK: - Lifecycle

    func start() {
        guard sourceNode == nil else {
            if !engine.isRunning { try? engine.start() }
            return
        }

        configureSession()

        let rate = engine.outputNode.outputFormat(forBus: 0).sampleRate
        sampleRate = rate > 0 ? rate : 44_100
        attackPerSample = 1.0 / (0.005 * sampleRate)
        releasePerSample = 1.0 / (0.25 * sampleRate)

        guard let format = AVAudioFormat(
            standardFormatWithSampleRate: sampleRate,
            channels: 2
        ) else { return }

        let node = AVAudioSourceNode(format: format) { [weak self] _, _, frameCount, ablPointer in
            guard let self else { return noErr }
            return self.render(frameCount: frameCount, ablPointer: ablPointer)
        }

        sourceNode = node
        engine.attach(node)
        engine.connect(node, to: engine.mainMixerNode, format: format)
        engine.prepare()
        try? engine.start()
    }

    private func configureSession() {
        #if os(iOS)
        let session = AVAudioSession.sharedInstance()
        // `.playback` lets the instrument sound even when the ringer is silenced.
        try? session.setCategory(.playback, mode: .default)
        try? session.setActive(true)
        #endif
    }

    // MARK: - Note control (main thread)

    func noteOn(midi: Int) {
        let frequency = 440.0 * pow(2.0, (Double(midi) - 69.0) / 12.0)
        lock.lock()
        if let index = voices.firstIndex(where: { $0.midi == midi }) {
            voices[index].target = 1.0   // retrigger, keep phase to avoid a click
        } else {
            voices.append(
                Voice(
                    midi: midi,
                    phase: 0,
                    increment: twoPi * frequency / sampleRate,
                    amplitude: 0,
                    target: 1.0
                )
            )
        }
        lock.unlock()
    }

    func noteOff(midi: Int) {
        lock.lock()
        if let index = voices.firstIndex(where: { $0.midi == midi }) {
            voices[index].target = 0.0
        }
        lock.unlock()
    }

    // MARK: - Audio rendering (audio thread)

    private func render(
        frameCount: AVAudioFrameCount,
        ablPointer: UnsafeMutablePointer<AudioBufferList>
    ) -> OSStatus {
        let abl = UnsafeMutableAudioBufferListPointer(ablPointer)

        // Cache channel pointers once per buffer.
        var channels: [UnsafeMutablePointer<Float>] = []
        channels.reserveCapacity(abl.count)
        for buffer in abl {
            if let data = buffer.mData?.assumingMemoryBound(to: Float.self) {
                channels.append(data)
            }
        }

        let frames = Int(frameCount)

        lock.lock()
        let count = voices.count
        for frame in 0..<frames {
            var mix = 0.0
            for i in 0..<count {
                // Envelope ramp toward the target level.
                if voices[i].amplitude < voices[i].target {
                    voices[i].amplitude = min(
                        voices[i].target,
                        voices[i].amplitude + attackPerSample
                    )
                } else if voices[i].amplitude > voices[i].target {
                    voices[i].amplitude = max(
                        voices[i].target,
                        voices[i].amplitude - releasePerSample
                    )
                }

                mix += sin(voices[i].phase) * voices[i].amplitude * 0.15

                voices[i].phase += voices[i].increment
                if voices[i].phase > twoPi { voices[i].phase -= twoPi }
            }

            // Soft clip so stacked voices never hard-clip.
            let value = Float(tanh(mix))
            for channel in channels {
                channel[frame] = value
            }
        }

        // Drop voices that have finished releasing.
        voices.removeAll { $0.target == 0 && $0.amplitude <= 0.0001 }
        lock.unlock()

        return noErr
    }
}
