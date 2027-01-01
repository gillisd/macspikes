#!/usr/bin/env python3
"""Time a tmux session switch in real iTerm2, with and without tmux -CC.

Usage: spike.py RESULTS_DIR

Session "small" has one idle pane. Session "big" has WINDOWS x PANES panes with long scrollback.
Each scenario launches iTerm2, attaches to "small", and switches back and forth with
`tmux switch-client`, which sends iTerm2 the same %session-changed a switch from its dashboard does.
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
from collections import namedtuple
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = Path("/Applications/iTerm.app")
DOMAIN = "com.googlecode.iterm2"
TMUX = shutil.which("tmux")
SOCKET = "switchspike"
COLUMNS, ROWS = 100, 30
WINDOWS, PANES = 5, 2
HISTORY = 50_000

NATIVE_WINDOWS, TABS_IN_ATTACHING_WINDOW = 0, 2  # values of OpenTmuxWindowsIn
UNLIMITED = None

Scenario = namedtuple("Scenario", "name open_in scrollback repeats sample_seconds")
SCENARIOS = [
    Scenario("windows-100", NATIVE_WINDOWS, 100, 3, 6),
    Scenario("windows-1000", NATIVE_WINDOWS, 1_000, 3, 8),
    Scenario("windows-10000", NATIVE_WINDOWS, 10_000, 3, 15),
    Scenario("windows-unlimited", NATIVE_WINDOWS, UNLIMITED, 1, 45),
    Scenario("tabs-100", TABS_IN_ATTACHING_WINDOW, 100, 3, 6),
    Scenario("tabs-1000", TABS_IN_ATTACHING_WINDOW, 1_000, 3, 8),
    Scenario("tabs-10000", TABS_IN_ATTACHING_WINDOW, 10_000, 3, 15),
]


def run(*args, check=True):
    return subprocess.run([str(a) for a in args], check=check, capture_output=True,
                          text=True).stdout.strip()


def tmux(*args, check=True):
    return run(TMUX, "-L", SOCKET, *args, check=check)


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


def build_sessions(results):
    tmux("kill-server", check=False)
    text = results / "log.txt"
    write_log_text(text)
    config = results / "tmux.conf"
    config.write_text("set -g history-limit %d\nset -g status-interval 0\n" % HISTORY)
    size = ("-x", COLUMNS, "-y", ROWS)
    fill = "cat '%s'; exec sleep 100000" % text
    tmux("-f", config, "new-session", "-d", "-s", "small", *size, "exec sleep 100000")
    tmux("new-session", "-d", "-s", "big", *size, fill)
    for _ in range(WINDOWS - 1):
        tmux("new-window", "-d", "-t", "big:", fill)
    for window in tmux("list-windows", "-t", "big", "-F", "#{window_id}").split():
        for _ in range(PANES - 1):
            tmux("split-window", "-d", "-h", "-t", window, fill)
    wait_until("the big session's scrollback fills", lambda: min(
        int(n) for n in tmux("list-panes", "-s", "-t", "big", "-F", "#{history_size}").split()
    ) > HISTORY * 0.85, timeout=180)
    text.unlink()
    return {name: int(tmux("display", "-p", "-t", name, "#{session_id}").lstrip("$"))
            for name in ("small", "big")}


def wait_until(what, test, timeout=60, interval=0.05):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = test()
        if value:
            return value
        time.sleep(interval)
    raise TimeoutError("gave up waiting until %s" % what)


# iTerm2


def write_preferences(command, open_in=NATIVE_WINDOWS, scrollback=1_000):
    with open(APP / "Contents/Resources/DefaultBookmark.plist", "rb") as f:
        base = plistlib.load(f)
    base.update({"Columns": COLUMNS, "Rows": ROWS})
    gateway = dict(base, **{"Name": "gateway", "Guid": "SPIKE-GATEWAY", "Custom Command": "Yes",
                            "Command": command})
    tmux_profile = dict(base, **{"Name": "tmux", "Guid": "SPIKE-TMUX",
                                 "Scrollback Lines": scrollback or 1_000,
                                 "Unlimited Scrollback": scrollback is UNLIMITED})
    preferences = {
        "New Bookmarks": [gateway, tmux_profile],
        "Default Bookmark Guid": "SPIKE-GATEWAY",
        "OpenTmuxWindowsIn": open_in,
        "TmuxWindowsShouldCloseAfterDetach": True,
        # Nothing below changes what is measured. It keeps dialogs and old windows away.
        "RunJobsInServers": False,
        "PromptOnQuit": False,
        "SUEnableAutomaticChecks": False,
        "SUHasLaunchedBefore": True,
        "NoSyncOnboardingWindowHasBeenShown34": True,
        "NoSyncTipsDisabled": True,
        "NoSyncNextAnnoyanceTime": 4e9,
        "NSQuitAlwaysKeepsWindows": False,
        "ApplePersistenceIgnoreState": True,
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
        run("pkill", "-9", "-f", "control_proxy.py", check=False)
        for client in tmux("list-clients", "-F", "#{client_name}", check=False).split():
            tmux("detach-client", "-t", client, check=False)
        time.sleep(1)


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

    def wait_for_windows_open(self, session_id, since, timeout):
        # TmuxController saves @affinities once the last window it is opening has opened.
        command = "set -t $%d @affinities" % session_id
        return wait_until("iTerm2 opens every window", lambda: next(
            (e for e in self.poll()[since:] if e["dir"] == "in" and command in e["text"]), None),
            timeout)

    def settle(self, quiet=1.5):
        count, since = len(self.poll()), time.time()
        while time.time() - since < quiet:
            time.sleep(0.1)
            if len(self.poll()) != count:
                count, since = len(self.entries), time.time()


def control_switch(wire, target, session_id, timeout=180):
    wire.settle()
    since = len(wire.entries)
    client = tmux("list-clients", "-F", "#{client_name}")
    tmux("switch-client", "-c", client, "-t", target)
    opened = wire.wait_for_windows_open(session_id, since, timeout)
    entries = wire.entries[since:]
    changed = next(e for e in entries if e.get("session") == session_id)
    commands = [e for e in entries if e["dir"] == "in" and changed["at"] <= e["at"] <= opened["at"]]
    data = [e for e in entries if e["dir"] == "out" and changed["at"] <= e["at"] <= opened["at"]]
    capture = next(e for e in commands if "capture-pane" in e["text"])
    return {
        "total": opened["at"] - changed["at"],
        "close_old_tabs": commands[0]["at"] - changed["at"],
        "list_windows": capture["at"] - commands[0]["at"],
        "load_and_open": opened["at"] - capture["at"],
        "bytes": sum(e["n"] for e in data),
        "capture_commands": sum(e["text"].count("capture-pane") for e in commands),
    }


def plain_switch(target):
    client = tmux("list-clients", "-F", "#{client_name}")
    written = lambda: int(tmux("list-clients", "-F", "#{client_written}"))
    before = value = written()
    start = last = time.time()
    tmux("switch-client", "-c", client, "-t", target)
    while time.time() - last < 0.5:
        now = written()
        if now != value:
            value, last = now, time.time()
    return {"total": last - start, "bytes": value - before}


# Main-thread profile


FRAME = re.compile(r"^([\s+!:|]*)(\d+) (.+?)  \(in ([^)]+)\)")


def main_thread_tree(path):
    """Yield (column, samples, symbol, image) for each frame of the main thread's call tree."""
    inside = False
    for line in open(path, errors="replace"):
        if re.match(r"^\s+\d+ Thread_", line):
            inside = "com.apple.main-thread" in line
            if inside:
                yield 0, int(line.split()[0]), "main thread", ""
        elif line.startswith("Total number in stack"):
            return
        elif inside:
            frame = FRAME.match(line)
            if frame:
                yield frame.start(2), int(frame.group(2)), frame.group(3), frame.group(4)


def summarize_sample(path, threshold=0.02):
    """The main thread's tree with only iTerm2's own frames that hold enough samples."""
    total, stack, lines = 0, [], []
    for column, samples, symbol, image in main_thread_tree(path):
        while stack and stack[-1][0] >= column:
            stack.pop()
        depth = sum(shown for _, shown in stack)
        shown = column == 0 or (image == "iTerm2" and samples >= threshold * total)
        if column == 0:
            total = samples
        if shown:
            lines.append("%6d %5.1f%% %s%s" % (samples, 100 * samples / total, "  " * depth, symbol))
        stack.append((column, shown))
    return "\n".join(lines)


def sampled_switch(iterm2, wire, session_id, scenario, results):
    path = results / ("sample-%s.txt" % scenario.name)
    sampler = subprocess.Popen(["sudo", "sample", str(iterm2.process.pid),
                                str(scenario.sample_seconds), "1", "-file", str(path)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    control_switch(wire, "big", session_id)
    sampler.wait()
    run("sudo", "chmod", "a+r", path)
    summary = summarize_sample(path)
    (results / ("main-thread-%s.txt" % scenario.name)).write_text(summary + "\n")
    print("\n--- main thread, %s ---\n%s" % (scenario.name, summary), flush=True)


# Scenarios


def measure_control(scenario, ids, results):
    log = results / ("wire-%s.jsonl" % scenario.name)
    write_preferences("%s %s %s %s small %s" % (sys.executable, HERE / "control_proxy.py", TMUX,
                                                SOCKET, log),
                      scenario.open_in, scenario.scrollback)
    rows = {"to_big": [], "to_small": []}
    with ITerm2(results) as iterm2:
        wire = WireLog(log)
        try:
            wire.wait_for_windows_open(ids["small"], 0, 90)
            for _ in range(scenario.repeats):
                rows["to_big"].append(control_switch(wire, "big", ids["big"]))
                rows["to_small"].append(control_switch(wire, "small", ids["small"]))
            sampled_switch(iterm2, wire, ids["big"], scenario, results)
        finally:
            run("screencapture", "-x", results / ("screen-%s.png" % scenario.name), check=False)
    return rows


def measure_plain(ids, results):
    write_preferences("%s -L %s attach -t small" % (TMUX, SOCKET))
    rows = {"to_big": [], "to_small": []}
    with ITerm2(results):
        wait_until("plain tmux attaches", lambda: tmux("list-clients", "-F", "#{client_name}"))
        time.sleep(3)
        for _ in range(5):
            rows["to_big"].append(plain_switch("big"))
            rows["to_small"].append(plain_switch("small"))
        run("screencapture", "-x", results / "screen-plain.png", check=False)
    return rows


def median(rows, key):
    return statistics.median(r[key] for r in rows)


def report(measurements):
    lines = ["| scenario | to big, s | close old | list windows | load and open | KB | to small, s |",
             "|---|---|---|---|---|---|---|"]
    for name, rows in measurements.items():
        big, small = rows["to_big"], rows["to_small"]
        phases = ["close_old_tabs", "list_windows", "load_and_open"]
        cells = ["%.2f" % median(big, p) if p in big[0] else "" for p in phases]
        lines.append("| %s | %.2f | %s | %.0f | %.2f |" % (
            name, median(big, "total"), " | ".join(cells), median(big, "bytes") / 1e3,
            median(small, "total")))
    return "\n".join(lines)


def environment():
    version = run("defaults", "read", APP / "Contents/Info", "CFBundleShortVersionString")
    return "iTerm2 %s, %s, macOS %s, %s, %s cores; big = %d windows x %d panes, %d-line history" % (
        version, run(TMUX, "-V"), run("sw_vers", "-productVersion"),
        run("sysctl", "-n", "machdep.cpu.brand_string"), run("sysctl", "-n", "hw.ncpu"),
        WINDOWS, PANES, HISTORY)


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("This replaces iTerm2's preferences, so it only runs on a GitHub Actions runner.")
    results = Path(sys.argv[1]).resolve()
    results.mkdir(parents=True, exist_ok=True)
    print(environment(), flush=True)
    ids = build_sessions(results)
    measurements, failures = {}, []
    for name, measure in [("plain", lambda: measure_plain(ids, results))] + [
            (s.name, lambda s=s: measure_control(s, ids, results)) for s in SCENARIOS]:
        try:
            measurements[name] = measure()
            print("\n%s: %s" % (name, json.dumps(measurements[name])), flush=True)
        except (TimeoutError, StopIteration, subprocess.CalledProcessError) as error:
            failures.append(name)
            print("\n%s FAILED: %r" % (name, error), flush=True)
    tmux("kill-server", check=False)
    table = "%s\n\n%s\n" % (environment(), report(measurements))
    (results / "report.md").write_text(table)
    (results / "measurements.json").write_text(json.dumps(measurements, indent=1))
    print("\n" + table, flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write(table)
    if failures:
        sys.exit("failed: %s" % ", ".join(failures))


if __name__ == "__main__":
    main()
