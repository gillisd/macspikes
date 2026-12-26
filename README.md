# Piano

A simple one-octave SwiftUI piano for iPhone. First spike in `macspikes`, used
to prove out the **GitHub Actions macOS runner** build path.

## What it does

- One octave of keys (C4–C5), white and black, laid out responsively.
- Tap-and-hold a key to play; release to stop. Polyphonic (hold chords).
- Tones are **synthesised at runtime** with `AVAudioSourceNode` (a sine voice
  per key with a short attack/release envelope), so there are no audio assets
  to commit.

## Project layout

```
Piano/
  PianoApp.swift     app entry point
  ContentView.swift  keyboard UI
  ToneEngine.swift   AVAudioEngine sine synth
project.yml          XcodeGen spec (no .xcodeproj checked in)
.github/workflows/   CI that builds on a macOS runner
```

The `.xcodeproj` is **generated** from `project.yml` with
[XcodeGen](https://github.com/yonaskolb/XcodeGen) rather than committed, which
keeps the repo free of a large, merge-hostile `project.pbxproj`.

## Build & run locally

```bash
brew install xcodegen
xcodegen generate
open Piano.xcodeproj   # then Run on a simulator or device
```

Running on a physical device needs your own signing team; the simulator does
not.

## CI

`.github/workflows/ios.yml` runs on `macos-latest`: it installs XcodeGen,
generates the project, and builds for the iOS Simulator with
`CODE_SIGNING_ALLOWED=NO` (simulator builds need no certificates). That build
succeeding is the "test" — it confirms a Mac runner can take a spike from
source to a compiled `.app`.

## Known simplifications

- `ToneEngine` takes a lock in the audio render block. Fine for a spike; a real
  synth would use a lock-free command queue to avoid audio-thread stalls.
- Sliding a finger between keys doesn't glissando — a key stops only on release.
- No audio-session interruption / route-change handling.
