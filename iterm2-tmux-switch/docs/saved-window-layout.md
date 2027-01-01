# Switching tmux sessions overwrites the next session's saved window layout

With "Open tmux windows as tabs in the attaching window" turned on, iTerm2 remembers which tmux
windows you moved to another iTerm2 window. Attaching to the session puts them back there.
Switching to the session doesn't: iTerm2 overwrites the saved layout just before reading it, so
every tmux window opens in the attaching window and the old layout is lost.

- **iTerm2 version:** 3.7.10 and 3.7.20261214-nightly. The cause below is from the source at
  `ec07b1a` (January 1, 2027).
- **OS version:** macOS 26.7.3, with tmux 3.8a.

## Steps to reproduce

1. In Settings > General > tmux, turn on "Open tmux windows as tabs in the attaching window". In
   beta builds it's in Settings > Integrations > tmux Integration.
2. Open two iTerm2 windows, each with an ordinary shell tab. In the second one, run
   `tmux -CC attach -t B`, where session B has three tmux windows.
3. Drag one of session B's tabs into the first iTerm2 window.
4. Switch to another tmux session, A, then back to B.

## What happened

The tab opens in the second iTerm2 window with the others. Both builds gave the same result:

| Session B's tmux windows | In the attaching window | In the other window |
|---|---|---|
| Saved layout | 2 | 1 |
| After attaching to B | 2 | 1 |
| After switching from A to B | 3 | 0 |

These numbers come from a [script](../saved-layout/check.py). It can't drag a tab, so it writes the
layout straight into the tmux option where iTerm2 keeps it, then switches from A to B. The steps
above are the same test by hand, and haven't been tried yet.

## What should have happened

The tab goes back to the first iTerm2 window, as it does when you attach. The setting's tooltip
says that tmux windows remembered in another open window "go back to their previous window".

## Cause

iTerm2 keeps the layout in three options on the tmux session: `@affinities`,
`@per_window_settings` and `@origins`. On a switch, it writes all three before it reads them. In
the nightly build, it wrote them 0.419 s after `%session-changed` and read them at 0.446 s.

1. [`sessionChangedTo:sessionId:`][changed] stores the new session's number, then closes the old
   session's tabs.
2. Each closing tab [queues a save][queue] for the next pass of the run loop.
3. By then the old tabs are gone and the number is the new session's. So
   [`saveAffinities`][affinities], [`savePerWindowSettings`][settings] and
   [`saveWindowOrigins`][origins] write a layout without any tmux windows into the new session.
4. Only then does iTerm2 ask tmux for the new session's layout, and it gets the empty one.

[`savePerTabSettings`][tabs] and [`saveTabGroups`][groups] avoid this by doing nothing until the
new session's options have been read. The three layout options have no such check. The method that
queues the save has a check for closing tabs during a switch, but it is
[commented out][commented].

In the spike's timing runs, this happened in all 36 switches with the setting on and in none of the
132 with native windows.

## Possible fix

Don't save the layout until the new session's options have been read, as `savePerTabSettings`
already does. This hasn't been tested.

## Workaround

Give each session its own `tmux -CC` connection, so that you attach to it and never switch.

## Evidence

[This run](https://github.com/gillisd/macspikes/actions/runs/53195494062) has the results for both
builds. Its artifacts hold screenshots and a log of every command iTerm2 sent
(`wire-3x1-a.jsonl`). GitHub keeps them until April 1, 2027. iTerm2's bug template also asks for
your preferences file and a debug log, which the script doesn't save.

[changed]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/tmux/TmuxController.m#L647
[queue]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/TerminalView/PseudoTerminal.m#L8872
[commented]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/TerminalView/PseudoTerminal.m#L8874
[affinities]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/tmux/TmuxController.m#L3874
[settings]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/tmux/TmuxController.m#L4174
[origins]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/tmux/TmuxController.m#L3807
[tabs]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/tmux/TmuxController.m#L3985
[groups]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/tmux/TmuxController.m#L4011
