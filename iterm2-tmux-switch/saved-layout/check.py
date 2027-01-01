#!/usr/bin/env python3
"""Check whether iTerm2 keeps a tmux window in its own iTerm2 window across a session switch.

Usage: check.py RESULTS_DIR

Two iTerm2 windows are open: the one that runs `tmux -CC`, and another. Session B's saved layout
says its last tmux window belongs in the other one. With "Open tmux windows as tabs in the
attaching window" turned on, iTerm2 should put that window back there. This opens session B twice,
by switching to it from session A and by attaching to it, and reports where the window ends up.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import spike  # noqa: E402

spike.SHAPES = {"3x1": (3, 1)}
spike.HISTORY = 500
A, B = spike.pair("3x1")


def saved_layout(session):
    """{iTerm2 window: [tmux windows]}, from the option iTerm2 keeps it in."""
    value = spike.tmux("show-options", "-v", "-q", "-t", session, "@affinities")
    layout = {}
    for group in bytes.fromhex(value[len("a_"):]).decode().split(" "):
        *tmux_windows, iterm2_window = group.split(";")[0].split(",")
        layout[iterm2_window] = tmux_windows
    return layout


def save_layout(session, layout):
    text = " ".join(",".join(windows + [guid]) + ";" for guid, windows in layout.items())
    spike.tmux("set-option", "-t", session, "@affinities", "a_" + text.encode().hex())


def open_second_window(results):
    click = ("osascript", "-e", 'tell application "System Events" to tell process "iTerm2" to '
                                'click menu item "New Window" of menu "Shell" of menu bar 1')
    try:  # iTerm2's menus are not reachable until it has finished launching.
        spike.wait_until("iTerm2 opens a second window", lambda: spike.run(*click, check=False), 40, 1)
    except TimeoutError:
        spike.run("screencapture", "-x", results / "screen-no-second-window.png", check=False)
        spike.run(*click)
    time.sleep(2)


def attach(session, ids, results):
    log, script = results / ("wire-%s.jsonl" % session), results / ("attach-%s.command" % session)
    script.write_text("#!/bin/sh\nexec %s\n" % spike.proxy_command(session, log))
    script.chmod(0o755)
    spike.run("open", "-a", spike.APP, script)
    wire = spike.WireLog(log)
    spike.wait_until("iTerm2 attaches", lambda: wire.windows_open(ids[session]), 90)
    wire.settle()
    return wire


def switch(wire, session, session_id):
    """Switch, then return when iTerm2 wrote and read the saved layout, after %session-changed."""
    since = len(wire.poll())
    client = spike.tmux("list-clients", "-F", "#{client_name}")
    spike.tmux("switch-client", "-c", client, "-t", session)
    spike.wait_until("iTerm2 switches", lambda: wire.windows_open(session_id, since), 90)
    wire.settle()
    entries = wire.entries[since:]
    start = next(e["at"] for e in entries if e.get("session") == session_id)
    command = re.compile(r"(set|show -v -q) -t \$%d @affinities" % session_id)
    return [("write" if found[1] == "set" else "read", round(e["at"] - start, 3))
            for e in entries if e["dir"] == "in" for found in command.finditer(e["text"])]


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("This replaces iTerm2's preferences, so it only runs on a GitHub Actions runner.")
    results = Path(sys.argv[1]).resolve()
    results.mkdir(parents=True, exist_ok=True)
    ids = spike.build_sessions(results)
    windows = [w.lstrip("@") for w in
               spike.tmux("list-windows", "-t", B, "-F", "#{window_id}").split()]
    spike.write_preferences(settings=spike.TABS)
    with spike.ITerm2(results):
        open_second_window(results)
        wire = attach(A, ids, results)
        before = saved_layout(A)
        attaching = next(guid for guid, tabs in before.items() if tabs)
        other = next(guid for guid, tabs in before.items() if not tabs)
        wanted = {attaching: windows[:-1], other: windows[-1:]}

        save_layout(B, wanted)
        order = switch(wire, B, ids[B])
        switched = saved_layout(B)
        spike.run("screencapture", "-x", results / "screen-switched.png", check=False)

        spike.tmux("detach-client", "-t", spike.tmux("list-clients", "-F", "#{client_name}"))
        time.sleep(3)
        save_layout(B, wanted)
        attach(B, ids, results)
        attached = saved_layout(B)
        spike.run("screencapture", "-x", results / "screen-attached.png", check=False)
    spike.tmux("kill-server", check=False)

    rows = [("saved layout", wanted), ("after attaching to B", attached),
            ("after switching from A to B", switched)]
    lines = [spike.environment(), "", "tmux windows of session B in each iTerm2 window:", "",
             "| | attaching window | other window |", "|---|---|---|"]
    lines += ["| %s | %d | %d |" % (name, len(layout.get(attaching, [])),
                                    len(layout.get(other, []))) for name, layout in rows]
    lines += ["", "What iTerm2 did with B's saved layout during the switch, in seconds: " +
              ", ".join("%s at %.3f" % step for step in order), ""]
    report = "\n".join(lines)
    (results / "report.md").write_text(report)
    (results / "layouts.json").write_text(json.dumps({name: layout for name, layout in rows},
                                                     indent=1))
    print(report, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(report)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit("%s\n%s" % (error, error.stderr))
