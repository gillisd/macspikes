# Why is switching tmux sessions slow with `tmux -CC`?

Switching sessions in plain tmux is instant. With iTerm2's tmux integration (`tmux -CC`) it takes
seconds. This spike runs real iTerm2 on a macOS runner to find out where the time goes.

## Answer

iTerm2 doesn't switch sessions, it starts over. When tmux says `%session-changed`, iTerm2 closes
every window of the old session, then builds every window, tab and pane of the new one and reloads
each pane's scrollback. (`-[TmuxController sessionChangedTo:sessionId:]` calls `closeAllPanes`,
then `openWindowsInitial`.) It opens the windows one after another on its main thread. Plain tmux
only redraws the window you are looking at, which takes about 4 KB.

tmux is not the slow part. With default settings it has handed everything over after 0.7–1.4 s of
a 2.8–7.0 s switch.

## Results

Seconds from `%session-changed` until iTerm2 has finished with the last pane. Each figure is the
median for one job. "5 × 2" means 5 tmux windows with 2 panes each.

| Switch between two sessions | 3.7.10, run A | 3.7.10, run B | nightly, run A | nightly, run B |
|---|---|---|---|---|
| plain tmux, 5 × 2 | 0.04 | 0.05 | 0.02 | 0.04 |
| `-CC`, 1 × 1 | 0.63 | 0.91 | 0.37 | 0.43 |
| **`-CC`, 5 × 2, default settings** | **3.87** | **6.99** | **2.79** | **3.15** |
| `-CC`, 10 × 1 | 5.42 | 7.88 | 3.96 | 4.78 |
| 5 × 2, 100 lines of scrollback | 3.56 | 3.64 | 2.54 | 3.21 |
| 5 × 2, 10,000 lines of scrollback | 8.32 | 4.51 | 4.11 | 5.00 |
| 5 × 2, unlimited scrollback | 14.34 | 17.38 | 7.91 | 8.95 |
| 5 × 2, native status bar | 3.83 | 4.34 | 2.32 | 2.81 |
| 5 × 2, tabs in the attaching window | 2.70 | 2.90 | 1.49 | 1.79 |
| 5 × 2, tabs and unlimited scrollback | | 12.56 | | 8.56 |

What the main thread does during a 5 × 2 switch with default settings, leaving out idle time:

| Work | Share |
|---|---|
| create windows, tabs and panes | 24–41% |
| draw, and everything else | 21–31% |
| update the Touch Bar | 14–24% |
| set up the tmux status bar | 0–14% |
| close the old windows | 7–9% |
| receive, parse and store scrollback | 5–10% |

- **The number of tmux windows matters most.** Ten windows take 9 to 11 times as long as one.
- **Scrollback matters once it is big.** Going from 1,000 lines to unlimited, with 50,000 lines in
  every pane, makes the switch 2.5 to 3.7 times longer and sends 18 MB instead of 0.45 MB.
- **The Touch Bar work is wasted on a Mac without one.** `IsTouchBarAvailable()` checks for the
  macOS API, not the hardware. With tabs in one window it drops to about 1%. Details are
  in [docs/touch-bar.md](docs/touch-bar.md).

## What helps

1. **One `tmux -CC` connection per session.** Both sessions' windows stay open, so there is nothing
   to rebuild. With two connections, bringing the other session's window forward reloaded no panes.
2. **Tabs in the attaching window** instead of native windows: 30–59% less time. But each switch
   then forgets which tmux windows you moved to another iTerm2 window. Details are in
   [docs/saved-window-layout.md](docs/saved-window-layout.md).
3. **No unlimited scrollback** in the profile tmux windows use (by default, the one named "tmux").

Showing the native status bar instead of tmux's made no consistent difference.

## How it works

- `spike.py` builds pairs of tmux sessions filled with made-up log lines, writes iTerm2
  preferences for each scenario, launches iTerm2, and switches with `tmux switch-client`. It
  profiles one extra switch per scenario with `sample`; that one is not in the timings.
- `control_proxy.py` sits between iTerm2 and tmux and timestamps everything that crosses.
- `.github/workflows/iterm2-tmux-switch.yml` runs both on the current release and the nightly.
- `saved-layout/check.py` reproduces the forgotten layout.
  `.github/workflows/iterm2-saved-layout.yml` runs it on the same two builds.

`spike.py` and `check.py` only run on a GitHub Actions runner, because they replace iTerm2's
preferences.

## Limits

- Runners are noisy: the same scenario took 3.9 s in one job and 7.0 s in another. Compare figures
  within a column.
- The runner is a 3-core M1 virtual machine, so a real Mac's times will differ.
- tmux runs on the same machine, so there is no network time here.

Runs: [A](https://github.com/gillisd/macspikes/actions/runs/53182588906),
[B](https://github.com/gillisd/macspikes/actions/runs/53184085413). iTerm2 source read at
`0cd78af`, tmux 3.8a, macOS 26.7.3.
