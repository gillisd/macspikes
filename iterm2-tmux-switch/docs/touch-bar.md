# iTerm2 builds Touch Bar buttons on Macs that have no Touch Bar

iTerm2 creates a set of Touch Bar items for each window it opens, even on a Mac without a Touch
Bar. Switching tmux sessions with `tmux -CC` opens many windows at once, so the cost adds up: it
took 14–24% of the main thread's working time in a switch to a session with five tmux windows.

- **iTerm2 version:** 3.7.10 and 3.7.20261214-nightly. The cause below is from the source at
  `ec07b1a` (January 1, 2027).
- **OS version:** macOS 26.7.3 on a GitHub Actions runner, an Apple M1 virtual machine with no
  Touch Bar.

## Steps to reproduce

1. On a Mac without a Touch Bar, create two tmux sessions with five windows each.
2. Attach to one with `tmux -CC attach`. Leave iTerm2 set to open tmux windows as native windows,
   which is the default.
3. Run `sample iTerm2 8`, and switch to the other session while it runs.
4. In the main thread's call tree, look for
   `-[PseudoTerminal(TouchBar) updateTouchBarIfNeeded:]`.

## What happened

This is the share of the main thread's busy time that went to the Touch Bar during a switch. Each
column is one job of the [spike](../README.md).

| tmux windows in the session | 3.7.10 | 3.7.10 | nightly | nightly |
|---|---|---|---|---|
| 1 | 18% | 19% | 22% | 20% |
| 5, with 2 panes each | 16% | 24% | 14% | 14% |
| 10 | 21% | 29% | 21% | 23% |
| 5, as tabs in the attaching window | 1% | 1% | 1% | 1% |

The last row opens no new iTerm2 windows, which is why it costs almost nothing. With five native
windows, 91–96% of the Touch Bar time went into building one item: the row of 24 function-key
buttons.

## What should have happened

iTerm2 shouldn't build Touch Bar items on a Mac that has no Touch Bar.

## Cause

[`IsTouchBarAvailable()`][available] checks whether `NSApp` responds to
`setAutomaticCustomizeTouchBarMenuItemEnabled:`. That shows macOS has the Touch Bar API, not that
the Mac has a Touch Bar.

When a tab's title changes, [`tabTitleDidChange:`][title] calls
[`updateTouchBarIfNeeded:`][update], which calls [`updateTouchBarFunctionKeyLabels`][labels]. That
method looks up the function-key items with `itemForIdentifier:` so that it can set their labels.
In a new window they don't exist yet, so looking them up [creates them][buttons].

Nothing in that path is specific to tmux, so opening any window probably has the same cost. Only
tmux session switches were measured.

## Possible fix

Skip the label update while `self.touchBar.isVisible` is false, and set the labels when the bar
appears. This hasn't been tested.

## Evidence

The profiles are `sample-defaults-5x2.txt` in the artifacts of runs
[A](https://github.com/gillisd/macspikes/actions/runs/53182588906) and
[B](https://github.com/gillisd/macspikes/actions/runs/53184085413), which GitHub keeps until
April 1, 2027. iTerm2's template for performance issues asks for a process sample, so attach one.

[available]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/System/iTermSystemVersion.m#L12
[title]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/TerminalView/PseudoTerminal.m#L1993
[update]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/TouchBar/PseudoTerminal%2BTouchBar.m#L134
[labels]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/TouchBar/PseudoTerminal%2BTouchBar.m#L50
[buttons]: https://github.com/gnachman/iTerm2/blob/ec07b1a9e7408a075bddc0073dc0eca8408f9454/sources/TouchBar/PseudoTerminal%2BTouchBar.m#L278
