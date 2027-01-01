#!/usr/bin/env python3
"""Time a tmux session switch in real iTerm2, with and without tmux -CC.

Usage: spike.py RESULTS_DIR

Each scenario launches iTerm2, attaches to one of two tmux sessions of the same shape, and
switches between them with `tmux switch-client`. iTerm2 then gets the same %session-changed it
gets when you switch from its tmux dashboard.
"""
import json
import os
import plistlib
import random
import re
import shutil
import statistics
import subprocess
import sys
import time
from collections import Counter, namedtuple
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROXY = HERE / "control_proxy.py"
APP = Path("/Applications/iTerm.app")
DOMAIN = "com.googlecode.iterm2"
TMUX = shutil.which("tmux")
SOCKET = "switchspike"
COLUMNS, ROWS = 100, 30
HISTORY = 50_000  # lines in every pane
SHAPES = {"1x1": (1, 1), "5x2": (5, 2), "10x1": (10, 1)}  # tmux windows x panes in each
UNLIMITED = None

TABS = {"OpenTmuxWindowsIn": 2}  # Open tmux windows as tabs in the attaching window
OWN_STATUS_BAR = {"UseTmuxStatusBar": False}  # Status bar shows native components

Scenario = namedtuple("Scenario", "name shape scrollback settings round_trips sample_seconds")
# iTerm2 saves its window arrangement in the tmux session. The scenarios don't reset that, so the
# ones that use tabs come last and show what changing the setting does to sessions already in use.
SCENARIOS = [
    Scenario("defaults-1x1", "1x1", 1_000, {}, 2, 5),
    Scenario("defaults-5x2", "5x2", 1_000, {}, 2, 8),
    Scenario("defaults-10x1", "10x1", 1_000, {}, 2, 10),
    Scenario("scrollback-100", "5x2", 100, {}, 2, 8),
    Scenario("scrollback-10000", "5x2", 10_000, {}, 2, 15),
    Scenario("scrollback-unlimited", "5x2", UNLIMITED, {}, 1, 40),
    Scenario("own-status-bar", "5x2", 1_000, OWN_STATUS_BAR, 2, 8),
]
TAB_SCENARIOS = [
    Scenario("tabs", "5x2", 1_000, TABS, 2, 8),
    Scenario("tabs-unlimited", "5x2", UNLIMITED, TABS, 1, 40),
]


def run(*args, check=True):
    return subprocess.run([str(a) for a in args], check=check, capture_output=True,
                          text=True).stdout.strip()


def tmux(*args, check=True):
    return run(TMUX, "-L", SOCKET, *args, check=check)


def wait_until(what, test, timeout=60, interval=0.05):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = test()
        if value:
            return value
        time.sleep(interval)
    raise TimeoutError("gave up waiting until %s" % what)


# tmux sessions


def write_log_text(path):
    rnd = random.Random(1)
    words = ("GET POST worker queue cache miss render users orders timeout retry ok started "
             "finished partial layout sql commit").split()
    colors = {"INFO": 32, "DEBUG": 36, "WARN": 33}
    with open(path, "w") as f:
        for i in range(HISTORY + ROWS):
            level = rnd.choice(list(colors))
            message = " ".join(rnd.choice(words) for _ in range(rnd.randint(3, 7)))
            f.write("12:%02d:%02d \x1b[%dm%-5s\x1b[0m [%08x] %s %.1fms\n" % (
                i // 60 % 60, i % 60, colors[level], level, rnd.getrandbits(32), message,
                rnd.random() * 1000))


def pair(shape):
    return shape + "-a", shape + "-b"


def build_sessions(results):
    """Make two sessions of every shape. Returns {session name: tmux's number for it}."""
    text, config = results / "log.txt", results / "tmux.conf"
    write_log_text(text)
    config.write_text("set -g history-limit %d\nset -g status-interval 0\n" % HISTORY)
    size = ("-x", COLUMNS, "-y", ROWS)
    fill = "cat '%s'; exec sleep 100000" % text
    ids = {}
    for shape, (windows, panes) in SHAPES.items():
        for name in pair(shape):
            tmux("-f", config, "new-session", "-d", "-s", name, *size, fill)
            for _ in range(windows - 1):
                tmux("new-window", "-d", "-t", name + ":", fill)
            for window in tmux("list-windows", "-t", name, "-F", "#{window_id}").split():
                for _ in range(panes - 1):
                    tmux("split-window", "-d", "-h", "-t", window, fill)
            ids[name] = int(tmux("display", "-p", "-t", name, "#{session_id}").lstrip("$"))
    wait_until("every pane's scrollback fills", lambda: HISTORY * 0.85 < min(
        int(n) for n in tmux("list-panes", "-a", "-F", "#{history_size}").split()), timeout=300)
    text.unlink()
    return ids


# iTerm2


def write_preferences(command=None, scrollback=1_000, settings=()):
    """`command` is what the first window runs. None means a login shell."""
    with open(APP / "Contents/Resources/DefaultBookmark.plist", "rb") as f:
        base = plistlib.load(f)
    base.update({"Columns": COLUMNS, "Rows": ROWS})
    first = dict(base, **{"Name": "first", "Guid": "SPIKE-FIRST", "Command": command or "",
                          "Custom Command": "Yes" if command else "No"})
    tmux_profile = dict(base, **{"Name": "tmux", "Guid": "SPIKE-TMUX",
                                 "Scrollback Lines": scrollback or 1_000,
                                 "Unlimited Scrollback": scrollback is UNLIMITED})
    preferences = {
        "New Bookmarks": [first, tmux_profile],
        "Default Bookmark Guid": "SPIKE-FIRST",
        "TmuxWindowsShouldCloseAfterDetach": True,
        # The rest keeps dialogs and old windows out of the way.
        "RunJobsInServers": False,
        "PromptOnQuit": False,
        "SUEnableAutomaticChecks": False,
        "SUHasLaunchedBefore": True,
        "NoSyncOnboardingWindowHasBeenShown34": True,
        "NoSyncTipsDisabled": True,
        "NoSyncNextAnnoyanceTime": 4e9,
        "NoSyncConfirmRunOpenFile": True,
        "NoSyncConfirmRunOpenFile_selection": 0,
        "NSQuitAlwaysKeepsWindows": False,
        "ApplePersistenceIgnoreState": True,
        **dict(settings),
    }
    path = HERE / "preferences.plist"
    with open(path, "wb") as f:
        plistlib.dump(preferences, f)
    run("defaults", "delete", DOMAIN, check=False)
    run("defaults", "import", DOMAIN, path)
    path.unlink()


class ITerm2:
    def __init__(self, results):
        support = Path.home() / "Library/Application Support/iTerm2/SavedState"
        shutil.rmtree(support, ignore_errors=True)
        with open(results / "iterm2-output.txt", "a") as output:
            self.process = subprocess.Popen([APP / "Contents/MacOS/iTerm2"], stdout=output,
                                            stderr=output, start_new_session=True)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.process.kill()
        self.process.wait()
        run("pkill", "-9", "-f", PROXY.name, check=False)
        for client in tmux("list-clients", "-F", "#{client_name}", check=False).split():
            tmux("detach-client", "-t", client, check=False)
        time.sleep(1)

    def cpu_seconds(self):
        seconds = 0.0
        for part in run("ps", "-o", "time=", "-p", self.process.pid).split(":"):
            seconds = seconds * 60 + float(part)
        return seconds


class WireLog:
    """The log control_proxy.py writes, read as it grows."""

    def __init__(self, path):
        self.path, self.offset, self.entries = path, 0, []

    def poll(self):
        if self.path.exists():
            with open(self.path, "rb") as f:
                f.seek(self.offset)
                for line in f:
                    if not line.endswith(b"\n"):
                        break
                    self.offset += len(line)
                    self.entries.append(json.loads(line))
        return self.entries

    def windows_open(self, session_id, since=0):
        """The command TmuxController sends once the last window of the session has opened."""
        save, loading = "set -t $%d @affinities" % session_id, False
        for entry in self.poll()[since:]:
            if entry["dir"] == "in":
                # Tabs that close also save affinities, but before any pane is loaded.
                _, capture, rest = entry["text"].rpartition("capture-pane")
                loading = loading or bool(capture)
                if loading and save in rest:
                    return entry
        return None

    def settle(self, quiet=1.5):
        count, since = len(self.poll()), time.time()
        while time.time() - since < quiet:
            time.sleep(0.1)
            if len(self.poll()) != count:
                count, since = len(self.entries), time.time()


def control_switch(iterm2, wire, name, session_id, timeout=180):
    wire.settle()
    since, cpu = len(wire.entries), iterm2.cpu_seconds()
    tmux("switch-client", "-c", tmux("list-clients", "-F", "#{client_name}"), "-t", name)
    opened = wait_until("every window opens", lambda: wire.windows_open(session_id, since),
                        timeout)["at"]
    wire.settle()
    entries = wire.entries[since:]
    start = next(e["at"] for e in entries if e.get("session") == session_id)
    replies = [e for e in entries if e["dir"] == "out" and start <= e["at"] <= opened]
    size, sent, handed_over = sum(e["n"] for e in replies), 0, start
    for reply in replies:
        sent += reply["n"]
        handed_over = reply["done"]
        if sent >= 0.99 * size:
            break
    about_a_pane = [e["at"] for e in entries if e["dir"] == "in" and re.search(r"%\d+", e["text"])]
    return {"tmux_done": handed_over - start, "windows_open": opened - start,
            "panes_ready": max(about_a_pane) - start, "cpu": iterm2.cpu_seconds() - cpu,
            "kb": size / 1e3}


def plain_switch(iterm2, name):
    written = lambda: int(tmux("list-clients", "-F", "#{client_written}"))
    before = value = written()
    cpu = iterm2.cpu_seconds()
    start = last = time.time()
    tmux("switch-client", "-c", tmux("list-clients", "-F", "#{client_name}"), "-t", name)
    while time.time() - last < 1.5:
        now = written()
        if now != value:
            value, last = now, time.time()
    return {"tmux_done": last - start, "cpu": iterm2.cpu_seconds() - cpu,
            "kb": (value - before) / 1e3}


# Main-thread profile


FRAME = re.compile(r"^([\s+!:|]*)(\d+) (.+?)  \(in ([^)]+)\)")
SCROLLBACK, TOUCH_BAR = "receive, parse and store scrollback", "update the Touch Bar"
CATEGORIES = [  # The first one with a symbol on the stack gets the sample.
    (SCROLLBACK, ("TmuxHistoryParser", "parseDumpHistoryResponse", "setHistory:")),
    (TOUCH_BAR, ("TouchBar",)),
    ("set up the tmux status bar", ("installTmuxStatusBarMonitor",)),
    ("create windows, tabs and panes", ("requestDidComplete", "reallySetTmuxMode:")),
    ("close the old windows", ("closeAllPanes",)),
    (SCROLLBACK, ("terminalHandleTmuxInput:",)),
]


def main_thread_frames(path):
    """Yield (column, samples, symbol, image) for the main thread's call tree."""
    inside = False
    with open(path, errors="replace") as f:
        for line in f:
            if re.match(r"^\s+\d+ Thread_", line):
                inside = "Main Thread" in line or "com.apple.main-thread" in line
            elif line.startswith("Total number in stack"):
                return
            elif inside:
                frame = FRAME.match(line)
                if frame:
                    yield frame.start(2), int(frame[2]), frame[3], frame[4]


def main_thread_stacks(path):
    """Yield (samples, frames) for each distinct stack, outermost frame first."""
    stack = []
    for column, samples, symbol, image in main_thread_frames(path):
        while stack and stack[-1][0] >= column:
            yield tuple(stack.pop()[1:])
        if stack:
            stack[-1][1] -= samples
        stack.append([column, samples, (stack[-1][2] if stack else ()) + ((symbol, image),)])
    while stack:
        yield tuple(stack.pop()[1:])


def categorize(frames):
    for name, markers in CATEGORIES:
        if any(marker in symbol for marker in markers for symbol, _ in frames):
            return name
    in_iterm2 = any(image == "iTerm2" and symbol != "main" for symbol, image in frames)
    if not in_iterm2 and any("mach_msg" in symbol for symbol, _ in frames):
        return None  # waiting for something to do
    return "draw, and everything else"


def profile_switch(iterm2, wire, name, session_id, scenario, results):
    wire.settle()
    path = results / ("sample-%s.txt" % scenario.name)
    sampler = subprocess.Popen(["sudo", "sample", str(iterm2.process.pid),
                                str(scenario.sample_seconds), "1", "-file", str(path)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    control_switch(iterm2, wire, name, session_id)
    sampler.wait()
    run("sudo", "chmod", "a+r", path)
    samples = Counter()
    for count, frames in main_thread_stacks(path):
        samples[categorize(frames)] += count
    del samples[None]
    busy = sum(samples.values())
    return {name: count / busy for name, count in samples.most_common()}


# Scenarios


def proxy_command(name, log):
    return "%s %s %s %s %s %s" % (sys.executable, PROXY, TMUX, SOCKET, name, log)


def measure_control(scenario, ids, results):
    here, there = pair(scenario.shape)
    log = results / ("wire-%s.jsonl" % scenario.name)
    write_preferences(proxy_command(here, log), scenario.scrollback, scenario.settings)
    with ITerm2(results) as iterm2:
        wire = WireLog(log)
        try:
            wait_until("iTerm2 attaches", lambda: wire.windows_open(ids[here]), 90)
            switches = [control_switch(iterm2, wire, name, ids[name])
                        for _ in range(scenario.round_trips) for name in (there, here)]
            profile = profile_switch(iterm2, wire, there, ids[there], scenario, results)
        finally:
            run("screencapture", "-x", results / ("screen-%s.png" % scenario.name), check=False)
    return {"switches": switches, "profile": profile}


def measure_plain(shape, results):
    here, there = pair(shape)
    write_preferences("%s -L %s attach -t %s" % (TMUX, SOCKET, here))
    with ITerm2(results) as iterm2:
        wait_until("plain tmux attaches", lambda: tmux("list-clients", "-F", "#{client_name}"))
        time.sleep(3)
        return {"switches": [plain_switch(iterm2, name) for _ in range(3)
                             for name in (there, here)]}


def measure_two_connections(shape, ids, results):
    """Attach to both sessions at once, so that switching means bringing a window forward."""
    names, wires = pair(shape), {}
    write_preferences()
    with ITerm2(results) as iterm2:
        time.sleep(3)
        for name in names:
            log, script = results / ("wire-two-%s.jsonl" % name), results / ("%s.command" % name)
            script.write_text("#!/bin/sh\nexec %s\n" % proxy_command(name, log))
            script.chmod(0o755)
            wire = wires[name] = WireLog(log)
            run("open", "-a", APP, script)
            wait_until("iTerm2 attaches", lambda: wire.windows_open(ids[name]), 90)
            wire.settle()
        attached = tmux("list-clients", "-F", "#{client_session}").split()
        # Front to back: the second session's windows, the first's, and the one that ran tmux.
        windows = SHAPES[shape][0]
        since = {name: len(wire.poll()) for name, wire in wires.items()}
        start = time.time()
        run("osascript", "-e", 'tell application "System Events" to tell process "iTerm2" to '
                               'perform action "AXRaise" of window %d' % (2 * windows))
        for wire in wires.values():
            wire.settle()
        run("screencapture", "-x", results / "screen-two-connections.png", check=False)
        raised = {name: wire.entries[since[name]:] for name, wire in wires.items()}
        told_tmux = [e["at"] for e in raised[names[0]] if "select-window" in e.get("text", "")]
        return {"attached": attached,
                "seconds_until_first_session_is_current": told_tmux[0] - start if told_tmux else None,
                "panes_reloaded": sum("capture-pane" in e.get("text", "")
                                      for entries in raised.values() for e in entries),
                "kb": sum(e.get("n", 0) for entries in raised.values() for e in entries) / 1e3}


def report(measurements):
    columns = [("tmux_done", "tmux done, s"), ("windows_open", "windows open, s"),
               ("panes_ready", "panes ready, s"), ("cpu", "iTerm2 CPU, s"), ("kb", "KB sent")]
    lines = ["| scenario | %s |" % " | ".join(title for _, title in columns),
             "|---|" + "---|" * len(columns)]
    for name, measured in measurements.items():
        if "switches" in measured:
            cells = []
            for key, _ in columns:
                values = [s[key] for s in measured["switches"] if key in s]
                cells.append("%.2f" % statistics.median(values) if values else "")
            lines.append("| %s | %s |" % (name, " | ".join(cells)))
    lines += ["", "Main thread while switching, idle time left out:", ""]
    for name, measured in measurements.items():
        if "profile" in measured:
            lines.append("- %s: %s" % (name, "; ".join(
                "%.0f%% %s" % (100 * share, what) for what, share in measured["profile"].items())))
    lines += ["", "Two connections: %s" % json.dumps(measurements.get("two-connections"))]
    return "\n".join(lines)


def environment():
    version = run("defaults", "read", APP / "Contents/Info", "CFBundleShortVersionString")
    return "iTerm2 %s, %s, macOS %s, %s with %s cores. Every pane has %d lines of history." % (
        version, run(TMUX, "-V"), run("sw_vers", "-productVersion"),
        run("sysctl", "-n", "machdep.cpu.brand_string"), run("sysctl", "-n", "hw.ncpu"), HISTORY)


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("This replaces iTerm2's preferences, so it only runs on a GitHub Actions runner.")
    results = Path(sys.argv[1]).resolve()
    results.mkdir(parents=True, exist_ok=True)
    print(environment(), flush=True)
    ids = build_sessions(results)
    jobs = [("plain-5x2", lambda: measure_plain("5x2", results))]
    jobs += [(s.name, lambda s=s: measure_control(s, ids, results)) for s in SCENARIOS]
    jobs += [("two-connections", lambda: measure_two_connections("5x2", ids, results))]
    jobs += [(s.name, lambda s=s: measure_control(s, ids, results)) for s in TAB_SCENARIOS]
    measurements, failures = {}, []
    for name, measure in jobs:
        try:
            measurements[name] = measure()
            print("%s: %s" % (name, json.dumps(measurements[name])), flush=True)
        except (TimeoutError, StopIteration, subprocess.CalledProcessError) as error:
            failures.append(name)
            print("%s FAILED: %r %s" % (name, error, getattr(error, "stderr", "")), flush=True)
    tmux("kill-server", check=False)
    text = "%s\n\n%s\n" % (environment(), report(measurements))
    (results / "report.md").write_text(text)
    (results / "measurements.json").write_text(json.dumps(measurements, indent=1))
    print("\n" + text, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text)
    if failures:
        sys.exit("failed: %s" % ", ".join(failures))


if __name__ == "__main__":
    main()
