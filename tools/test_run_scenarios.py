"""
Name:        test_run_scenarios.py
Description: the checks of what run_scenarios.py keeps and of its rules
Version:     0.1.0
Created:     30-11-2026
Modified:    30-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
Nothing is really run (its program is a stand-in that writes the files), and
everything is in a folder of its own. Each thing a run comes from is changed once: it has to be run again, that side
only, and once; with nothing changed it is kept.

Usage: py -B tools/test_run_scenarios.py
"""
import importlib
import json
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
run54 = importlib.import_module(sys.argv[1] if len(sys.argv) > 1 else "run_scenarios")
good = bad = 0


def check(what, right):
    global good, bad
    good, bad = good + bool(right), bad + (not right)
    if not right:
        print("WRONG:", what)


home = Path(tempfile.mkdtemp(prefix="run54_"))
try:
    for folder in ("rom", "assets/pieces", "tests/controls", "build", "model", "out"):
        (home / folder).mkdir(parents=True)
    files = {"exe_r": "reference.exe", "exe_c": "c.exe", "timing": "build/timing.txt", "nv": "build/setup.nv", "rom": "rom/game.ngc",
             "bios": "rom/bios.rom", "piece": "assets/pieces/a.txt", "follows": "assets/pieces/follows.txt",
             "script": "tests/controls/one.txt", "setup": "tests/controls/setup.txt"}
    for name, place in files.items():
        (home / place).write_text(f"{name} 1\n")
    run54.ROOT, run54.TIMING, run54.NVRAM = home, home / files["timing"], home / files["nv"]
    run54.DUMPS, run54.PIECES = home / "rom", home / "assets" / "pieces"
    calls, behave = [], {}

    def fake(command, cwd, stdout, stderr, creationflags):
        calls.append(command)
        if "during" in behave:
            behave.pop("during")()
        stdout.write("log\n")
        stdout.flush()
        for option in ("--hashes", "--video-hashes", "--sound-hashes", "--trace"):
            if option in command and option != behave.get("leave_out"):
                Path(command[command.index(option) + 1]).write_text("1 a\n")
        return SimpleNamespace(returncode=behave.get("code", 0))

    run54.subprocess = SimpleNamespace(run=fake, STDOUT=None)
    model, out = home / "model", home / "out"

    def reference(name="one"):
        before = len(calls)
        return run54.run(home / files["exe_r"], name, model, run54.REFERENCE_EXTRA, trace=True)[0], len(calls) - before

    def c(name="one"):
        before = len(calls)
        return run54.run(home / files["exe_c"], name, out, run54.C_EXTRA)[0], len(calls) - before

    check("the first time both are run", reference() == (0, 1) and c() == (0, 1))
    check("the second time both are kept", reference() == (0, 0) and c() == (0, 0))
    for name, who in (("exe_r", "r"), ("exe_c", "c"), ("timing", "rc"), ("nv", "rc"), ("rom", "rc"), ("bios", "rc"), ("piece", "c"),
                      ("follows", "c"), ("script", "rc")):
        (home / files[name]).write_text(f"{name} 22\n")
        check(f"{name} changed", reference() == (0, int("r" in who)) and c() == (0, int("c" in who)))
        check(f"{name}: kept after it", reference() == (0, 0) and c() == (0, 0))
    (home / "assets/pieces/new.txt").write_text("x")
    check("a new piece", reference() == (0, 0) and c() == (0, 1))
    (home / "assets/pieces/new.txt").unlink()
    check("a piece less", reference() == (0, 0) and c() == (0, 1))
    check("setup's first time", reference("setup") == (0, 1) and c("setup") == (0, 1))
    (home / files["nv"]).write_text("nv 333\n")
    check("setup does not read setup.nv", reference("setup") == (0, 0) and c("setup") == (0, 0))
    check("... the others do", reference() == (0, 1) and c() == (0, 1))
    for name in ("setup_japanese", "japanese_name"):
        (home / f"tests/controls/{name}.txt").write_text(f"{name}\n")
    run54.JAPANESE_NVRAM = home / "build" / "setup_ja.nv"
    run54.JAPANESE_NVRAM.write_text("ja 1\n")
    check("the Japanese ones are run", c("setup_japanese") == (0, 1) and c("japanese_name") == (0, 1))
    check("setup_japanese starts from no NVRAM, the others of Japanese from their own, the rest from setup.nv",
          ["--nvram" in call for call in calls[-2:]] == [False, True]
          and calls[-1][calls[-1].index("--nvram") + 1] == "build/setup_ja.nv"
          and run54.command_of("x", "one", [], run54.CONTROLS)[1:3] == ["--nvram", "build/setup.nv"])
    (home / files["nv"]).write_text("nv 4444\n")
    check("setup.nv changed: none of those reads it", c("setup_japanese") == (0, 0) and c("japanese_name") == (0, 0) and c() == (0, 1))
    run54.JAPANESE_NVRAM.write_text("ja 22\n")
    check("the Japanese NVRAM changed: only those that read it",
          c("setup_japanese") == (0, 0) and c("japanese_name") == (0, 1) and c() == (0, 0))
    reference()
    for name in ("setup_japanese", "japanese_name"):
        (home / f"tests/controls/{name}.txt").unlink()
    check("only the two setups turn the console off", sorted(run54.TURNS_OFF) == sorted(run54.NO_NVRAM) == ["setup", "setup_japanese"])
    for what, attribute, value in (("--power-off", "REFERENCE_EXTRA", run54.REFERENCE_EXTRA[:2]),
                                   ("the C's options", "C_EXTRA", run54.C_EXTRA + ["--more"]),
                                   ("--copied-code", "COPIES", run54.COPIES[:4]), ("the skips", "SKIP", run54.SKIP[:3])):
        old = getattr(run54, attribute)
        setattr(run54, attribute, value)
        who = {"REFERENCE_EXTRA": (1, 0), "C_EXTRA": (0, 1)}.get(attribute, (1, 1))
        check(f"{what} changed", (reference()[1], c()[1]) == who)
        setattr(run54, attribute, old)
        check(f"{what} back", (reference()[1], c()[1]) == who)
    run54.os.environ["NGP_TEST_OF_RUN54"] = "1"
    check("an NGP_ variable", (reference()[1], c()[1]) == (1, 1))
    del run54.os.environ["NGP_TEST_OF_RUN54"]
    check("... and without it", (reference()[1], c()[1]) == (1, 1))
    for kind in ("h", "v", "s", "log"):
        (out / f"one.{kind}").write_text("2 b changed\n")
        check(f"the C's .{kind} is not the one it wrote", c() == (0, 1))
    (model / "one.trace").unlink()
    check("the trace is gone", reference() == (0, 1))
    (out / "one.run.json").write_text("{")
    check("a record cut short", c() == (0, 1))
    (out / "one.run.json").unlink()
    (out / "one.done").write_text("63c54104bcaeacba_e45fa1")
    check("a .done of before, with no record, is nothing", c() == (0, 1) and not (out / "one.done").exists())

    behave["code"] = 2
    (home / files["exe_c"]).write_text("exe_c 4\n")
    check("a run that fails is not kept", c()[0] == 2 and c()[1] == 1 and not (out / "one.run.json").exists())
    behave.pop("code")
    check("... and then it is run", c() == (0, 1))
    for option in ("--hashes", "--video-hashes", "--sound-hashes"):
        behave["leave_out"] = option
        (home / files["exe_c"]).write_text(f"exe_c {option}\n")
        check(f"one that ends with 0 and leaves out {option}", c()[0] == -1001 and not (out / "one.run.json").exists())
        behave.pop("leave_out")
    check("... then it is run", c() == (0, 1))
    (home / files["exe_c"]).write_text("exe_c during\n")
    behave["during"] = lambda: (home / files["piece"]).write_text("piece while it runs\n")
    check("a piece that changes while it runs", c()[0] == -1002 and not (out / "one.run.json").exists())
    check("... then it is run", c() == (0, 1) and c() == (0, 0))
    record = json.loads((out / "one.run.json").read_text())
    check("the record has every input", sorted(record["recipe"]["inputs"]) == sorted(
        ["program", "timing", "script", "setup.nv", "rom/game.ngc", "rom/bios.rom", "pieces/a.txt", "pieces/follows.txt"]))

    run54.ORDER = home / "order.txt"
    run54.ORDER.write_text("setup one")
    args = SimpleNamespace(controls=run54.CONTROLS, scenarios=[])

    def stops(**change):
        try:
            return not run54.choose(SimpleNamespace(**{**vars(args), **change}))
        except SystemExit:
            return True

    check("the list, in its order", run54.choose(args) == ["setup", "one"])
    run54.ORDER.write_text("setup one two")
    check("a scenario that is missing", stops())
    run54.ORDER.write_text("setup")
    check("a script that is not in the list", stops())
    run54.ORDER.write_text("setup one one")
    check("a name twice in the list", stops())
    run54.ORDER.write_text("")
    check("an empty list", stops())
    run54.ORDER.write_text("setup one")
    check("a name with no script, one twice, and one that is right",
          stops(scenarios=["three"]) and stops(scenarios=["one", "one"]) and not stops(scenarios=["one"]))
    (home / "empty").mkdir()
    check("another folder with no scripts", stops(controls="empty"))

    line = "the program's data: 5 pieces of the assets, 9 bytes; {} reads over the bus where they have none\naddresses of the C outside its RAM: {}\n"
    check("the reads with no data", run54.quiet("zone1", line.format(0, 0)) is None
          and run54.quiet("test_stage1", line.format(19445, 0)) is None
          and all(run54.quiet(*case) for case in (("zone1", line.format(1, 0)), ("test_stage1", line.format(0, 0)),
                                                  ("zone1", line.format(0, 1)), ("zone1", ""), ("zone1", line.format(0, 0) * 2))))
    zero = "runtime K2GE registers unlike MAME's: 0 reads, 0 frames' memory\nruntime TMP95C061 unlike MAME's: 0 reads, 0 states\n"
    check("the chips", run54.chips(zero) is None and run54.chips(zero.replace("0 states", "2 states"))
          and run54.chips(zero.replace("0 frames", "1 frames")) and run54.chips("") and run54.chips(zero * 2))
finally:
    shutil.rmtree(home, ignore_errors=True)
print(f"{good} of {good + bad} checks right")
sys.exit(1 if bad else 0)
