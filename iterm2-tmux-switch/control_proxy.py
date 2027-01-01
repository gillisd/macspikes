#!/usr/bin/env python3
"""Stand between iTerm2 and tmux control mode, and timestamp everything that crosses.

Usage: control_proxy.py TMUX SOCKET SESSION LOG

iTerm2 runs this where it would run `tmux -CC attach`. It starts `tmux -C` (the same protocol
without the terminal handling) on pipes and adds the two things -CC adds: the terminal settings
and the DCS introducer that makes iTerm2 enter tmux mode. So iTerm2 reads one pty, as it does
when it talks to tmux directly.

Each log line is a JSON object:
  {"dir": "in",  "at": T, "text": ...}            a command from iTerm2
  {"dir": "out", "at": T, "done": T, "n": bytes}  a chunk from tmux; done = iTerm2 took it all
"""
import json
import os
import re
import subprocess
import sys
import termios
import threading
import time

CHUNK = 1 << 16
SESSION_CHANGED = re.compile(rb"%session-changed \$(\d+) ")


def imitate_control_control():
    """The terminal settings client.c uses for -CC."""
    attrs = termios.tcgetattr(0)
    attrs[0] = termios.ICRNL | termios.IXANY
    attrs[1] = termios.OPOST | termios.ONLCR
    attrs[2] = termios.CREAD | termios.CS8 | termios.HUPCL
    attrs[3] = 0
    attrs[6][termios.VMIN] = 1
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(0, termios.TCSANOW, attrs)


def write_all(fd, data):
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


def main():
    tmux, socket, session, log_path = sys.argv[1:5]
    imitate_control_control()
    log = open(log_path, "a", buffering=1)
    client = subprocess.Popen([tmux, "-L", socket, "-C", "attach", "-t", session],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    write_all(1, b"\x1bP1000p")

    def from_iterm2():
        while True:
            try:
                data = os.read(0, CHUNK)
            except OSError:
                break
            if not data:
                break
            log.write(json.dumps({"dir": "in", "at": time.time(),
                                  "text": data.decode("utf-8", "replace")}) + "\n")
            write_all(client.stdin.fileno(), data)
        client.kill()

    threading.Thread(target=from_iterm2, daemon=True).start()
    while True:
        data = os.read(client.stdout.fileno(), CHUNK)
        if not data:
            break
        at = time.time()
        write_all(1, data)
        entry = {"dir": "out", "at": at, "done": time.time(), "n": len(data)}
        changed = SESSION_CHANGED.search(data)
        if changed:
            entry["session"] = int(changed.group(1))
        log.write(json.dumps(entry) + "\n")
    write_all(1, b"\x1b\\")


main()
