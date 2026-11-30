"""
Name:        power_off_rule.py
Description: the power off's rule for a comparison of two runs (run_scenarios.py's), and its own checks
Version:     0.1.0
Created:     30-11-2026
Modified:    30-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
Usage: py tools/power_off_rule.py   (the checks: no program is run)
"""
import re

POWER_OFF = re.compile(r"^power off: (?:frame ([0-9]+)|none)$", re.M)
TURNS_OFF = {"setup", "setup_japanese"}     # the scenarios that turn the console off: no other one may


def power_off_frame(log, who):
    """(the frame the console went off in or None, what is wrong or None), from a run's output."""
    found = POWER_OFF.findall(log.replace("\r\n", "\n"))
    if len(found) != 1:
        return None, f"{who}: {len(found)} 'power off' lines in its log, not 1"
    return (int(found[0]) if found[0] else None), None


def last_frame(scenario, reference_log, c_log):
    """(the last frame to compare or None for all of them, what is wrong or None)."""
    reference, problem = power_off_frame(reference_log, "the reference")
    ours, problem2 = power_off_frame(c_log, "the C")
    if problem or problem2:
        return None, problem or problem2
    if reference != ours:
        return None, f"the console goes off in frame {reference} of the reference and {ours} of the C"
    if (reference is not None) != (scenario in TURNS_OFF):
        return None, "the console goes off, and must not" if reference is not None else "the console does not go off"
    return (None, None) if reference is None else (reference - 1, None)


def same_frames(a, b, last):
    """What differs in two files of hashes (their text), or None. With 'last', the reference's 'a' is compared up to
    that frame, and the C's 'b' must end exactly there."""
    a, b = a.split("\n"), b.split("\n")
    a, b = a[:-1] if a[-1] == "" else a, b[:-1] if b[-1] == "" else b
    if last is not None:
        a = [line for line in a if int(line.split()[0]) <= last]
        for who, lines in (("the reference", a), ("the C", b)):
            if not lines or int(lines[-1].split()[0]) != last:
                return f"{who} does not end in frame {last}, the last before the console goes off"
    if not a:
        return "the reference is empty"
    if a == b:
        return None
    first = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    at = (a[first] if first < len(a) else b[first]).split()[0]
    return f"from frame {at} ({len(a)} and {len(b)} lines)"


if __name__ == "__main__":
    def log(text):
        return f"frames: 1\n{text}copied code: not given\n"
    off, other, none, twice = log("power off: frame 12\n"), log("power off: frame 13\n"), log("power off: none\n"), \
        log("power off: none\npower off: frame 12\n")

    def hashes(first, last, changed=None):
        return "".join(f"{f} {'x' if f == changed else f * 7}\n" for f in range(first, last + 1))
    checks = [
        last_frame("setup", off, off) == (11, None),
        last_frame("setup", off, off.replace("\n", "\r\n")) == (11, None),
        last_frame("attract", none, none) == (None, None),
        *(last_frame(*case)[1] is not None for case in (
            ("setup", off, other), ("setup", off, none), ("setup", none, off), ("setup", none, none),
            ("attract", off, off), ("attract", none, off), ("attract", off, none),
            ("setup", log(""), off), ("setup", off, log("")), ("attract", log(""), log("")), ("setup", twice, off))),
        same_frames(hashes(1, 20), hashes(1, 11), 11) is None,
        same_frames(hashes(1, 20, 12), hashes(1, 11), 11) is None,
        same_frames(hashes(1, 20), hashes(1, 20), None) is None,
        *(same_frames(*case) is not None for case in (
            (hashes(1, 20, 11), hashes(1, 11), 11), (hashes(1, 20), hashes(1, 11, 1), 11),
            (hashes(1, 20), hashes(1, 10), 11), (hashes(1, 20), hashes(1, 12), 11), (hashes(1, 10), hashes(1, 10), 11),
            (hashes(1, 20), "", 11), ("", "", 11), ("", "", None), (hashes(1, 20), hashes(1, 19), None),
            (hashes(1, 20), hashes(2, 11), 11))),
    ]
    print(f"{sum(checks)} of {len(checks)} checks right")
    raise SystemExit(0 if all(checks) else 1)
