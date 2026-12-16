"""
Name:        run_scenarios.py
Description: runs the scenarios on the reference (ngpref) and on the decompiled C, and compares them in state,
             picture and sound
Version:     0.1.0
Created:     30-11-2026
Modified:    30-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The reference (MAME with the sound's timing model) once, kept; the decompiled C (the program and the
sound) against it, in state, picture and sound.

What is kept is used again only if everything it comes from is the same. Each run that ended well leaves NAME.run.json:
its command (without where it writes), the NGP_ variables of its environment, the SHA-256 of every file that side
reads (its program, timing.txt, the script, setup.nv but for setup, the dumps and, for the C, every file of
assets/pieces) and of what it wrote. What a run left before is deleted before it starts, and one whose inputs changed
while it ran does not count. An interrupted run goes on where it was.

A scenario is the same when:
- the reference ended with 0, the runtime's chips beside MAME's have every count at 0, and it hashed the driver's code
  in the Z80's RAM as 0 (all of z80_code.txt's bytes: the pieces have zeros there, and the C has none of that code);
- the C ended with 0, with no address outside its RAM, no read of a byte that no piece has (that one ends its run),
  and only the reads past the cartridge and where nothing is that are known (PAST_CARTRIDGE, NOTHING_THERE);
- the console goes off on both sides in the same frame, only in setup, which is compared up to the frame before
  (power_off_rule.py: the host turns it off for the C, from assets-4 on);
- the copies of code that were made are the same (docs/notes-sdl.md: the C, from assets-3 on, has none of that code, so
  both sides get --copied-code);
- every line of the three files of hashes is.

With no names, the scenarios are exactly the ones of tests/scenarios.txt: one that is missing, or a script that is not
in it, is a failure. The Japanese ones (japanese_*, not in the list yet) start from build/setup_ja.nv.

Usage: py tools/run_scenarios.py OUT [--jobs 2] [--exe PROGRAM] [--reference NGPREF] [--reference-out FOLDER]
           [--controls FOLDER] [--reference-only] [scenario ...]
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from power_off_rule import TURNS_OFF, last_frame, same_frames  # noqa: F401  (TURNS_OFF: for its checks)

ROOT = Path(__file__).resolve().parents[1]
ORDER = ROOT / "tests" / "scenarios.txt"
CONTROLS = "tests/controls"
POWER_OFF = ("FF27A2", "FF1074")     # the C's ngp_power_off() (tools/decompile_program.py's POWER_OFF)
# the LDIRs that copy code to the RAM: PC, TO and LENGTH (tools/decompile_program.py's CODE_COPIES)
COPIES = [word for copy in (("3F1CD9", "6D26", "89"), ("3F1F54", "6E00", "115"), ("3F2032", "6E00", "98"))
          for word in ("--copied-code", *copy)]
# (--reference: a copy kept apart, so that a build of ngpref does not make all of its runs stale)
REFERENCE = ROOT / "build" / "bin" / "ngpref.exe"
TIMING = ROOT / "build" / "decompiled_sound" / "timing.txt"
NVRAM = ROOT / "build" / "setup.nv"
# the scenarios that start from a console that was never set up, and the ones that start from one set up in Japanese
# (the NVRAM that setup_japanese leaves), by how their names start
NO_NVRAM, JAPANESE, JAPANESE_NVRAM = ("setup", "setup_japanese"), "japanese_", ROOT / "build" / "setup_ja.nv"
DUMPS = ROOT / "rom"
PIECES = ROOT / "assets" / "pieces"
# the pieces have zeros where the Z80's RAM has its driver's code (data_assets.py with no --from-dump: z80_code.txt says
# where): the reference hashes those bytes as 0 while the driver's load (the LDIR at 3F1C1E) wrote them last, and the C
# has to find the driver's tables at 0381 at each start of the Z80, or it stops (docs/notes-sdl.md, "The Z80 driver
# with no code in the assets")
Z80_CODE = PIECES / "z80_code.txt"
Z80_CODE_EXTRA = ["--z80-code", "3F1C1E", Z80_CODE.relative_to(ROOT).as_posix()]
REFERENCE_EXTRA = [word for address in POWER_OFF for word in ("--power-off", address)] + Z80_CODE_EXTRA
C_EXTRA = ["--runtime-board", "--run-decompiled", "--decompiled-sound", "--sound-driver", "SndDrv_StreamCm",
           "0381"] + Z80_CODE_EXTRA
SKIP = ["--state-skip", "6B4C", "6BFF", "--sound-state-skip", "0080", "00BF"]
KINDS = {"h": "--hashes", "v": "--video-hashes", "s": "--sound-hashes"}
# the C's reads over the bus past the cartridge's end, and where nothing is at all, by scenario (any other number is a
# failure; docs/notes-sdl.md, "The reads over the bus that find nothing"). test_stage1's level 0F reads past its tables
PAST_CARTRIDGE = {"test_stage1": 19445, "setup": 2}     # (setup: Bios_PowerInt, 9FFFF8 and 9FFFF7)
NOTHING_THERE = {"test_stage1": 222691}
IDLE = 0x00004000          # BELOW_NORMAL_PRIORITY_CLASS

hashes, hashes_lock = {}, threading.Lock()


def digest(path):
    """The SHA-256 of a file (worked out again only when its size or its time changed)."""
    path = Path(path)
    info = path.stat()
    key = (str(path.resolve()), info.st_size, info.st_mtime_ns)
    with hashes_lock:
        if key not in hashes:
            hashes[key] = hashlib.sha256(path.read_bytes()).hexdigest()
        return hashes[key]


def stamp(*paths):
    whole = hashlib.sha256()
    for path in paths:
        whole.update(Path(path).read_bytes())
    return whole.hexdigest()[:16]


def nvram_of(scenario):
    """The NVRAM that a scenario starts from, or None."""
    return None if scenario in NO_NVRAM else JAPANESE_NVRAM if scenario.startswith(JAPANESE) else NVRAM


def inputs(exe, scenario, extra, controls):
    """{what: SHA-256} of every file that a run reads."""
    files = {"program": Path(exe), "timing": TIMING, "script": ROOT / controls / f"{scenario}.txt"}
    nvram = nvram_of(scenario)
    if nvram is not None:
        files[nvram.name] = nvram
    if "--z80-code" in extra:
        files["pieces/z80_code.txt"] = Z80_CODE
    folders = {"rom": DUMPS}
    if "--run-decompiled" in extra:
        folders["pieces"] = PIECES
    for name, folder in folders.items():
        found = {f"{name}/{path.relative_to(folder).as_posix()}": path for path in sorted(folder.rglob("*")) if path.is_file()}
        if not found:
            raise SystemExit(f"{folder} has no files")
        files.update(found)
    return {what: digest(path) for what, path in files.items()}


def command_of(exe, scenario, extra, controls):
    """What is run, without the files it writes."""
    nvram = nvram_of(scenario)
    return [str(exe)] + ([] if nvram is None else ["--nvram", nvram.relative_to(ROOT).as_posix()]) + [
        "--script", f"{controls}/{scenario}.txt", "--timing", "frames"] + SKIP + ["--sound-timing", str(TIMING)] + COPIES + extra


def outputs(folder, scenario, trace):
    """{what: path} of the files that a run writes."""
    found = {kind: folder / f"{scenario}.{kind}" for kind in KINDS}
    if trace:
        found["trace"] = folder / f"{scenario}.trace"
    return found


def recipe(exe, scenario, extra, controls, trace):
    """Everything that a run comes from."""
    return {"command": command_of(exe, scenario, extra, controls) + (["--trace"] if trace else []),
            "environment": {name: value for name, value in sorted(os.environ.items()) if name.startswith("NGP_")},
            "inputs": inputs(exe, scenario, extra, controls)}


def kept(folder, scenario, wanted, trace):
    """True if the run that is there comes from all of 'wanted', and its files are the ones it wrote."""
    record = folder / f"{scenario}.run.json"
    try:
        found = json.loads(record.read_text(encoding="utf-8"))
        files = {**outputs(folder, scenario, trace), "log": folder / f"{scenario}.log"}
        return found["recipe"] == wanted and found["files"] == {what: digest(path) for what, path in files.items()}
    except (OSError, ValueError, KeyError):
        return False


def write_record(folder, scenario, made_with, trace):
    files = {**outputs(folder, scenario, trace), "log": folder / f"{scenario}.log"}
    (folder / f"{scenario}.run.json").write_text(json.dumps(
        {"recipe": made_with, "files": {what: digest(path) for what, path in files.items()}}, indent=1), encoding="utf-8")


def run(exe, scenario, folder, extra, mark="", controls=CONTROLS, trace=False):
    """Runs one scenario into 'folder' unless what is there comes from the same files and command. (exit code, seconds;
    0 seconds when it is kept.) 'mark' is not used: the record has everything."""
    wanted = recipe(exe, scenario, extra, controls, trace)
    if kept(folder, scenario, wanted, trace):
        return 0, 0.0
    log, written = folder / f"{scenario}.log", outputs(folder, scenario, trace)
    for path in (*written.values(), log, *(folder / f"{scenario}.{kind}" for kind in ("run.json", "done", "script"))):
        path.unlink(missing_ok=True)
    command = command_of(exe, scenario, extra, controls)
    for what, path in written.items():
        command += [KINDS.get(what, "--trace"), str(path)]
    start = time.time()
    with log.open("w") as file:
        code = subprocess.run(command, cwd=ROOT, stdout=file, stderr=subprocess.STDOUT, creationflags=IDLE).returncode
    if code == 0 and not all(path.exists() and path.stat().st_size for path in written.values()):
        code = -1001      # it ended with 0 and did not write them all
    if code == 0 and recipe(exe, scenario, extra, controls, trace) != wanted:
        code = -1002      # a file it reads changed while it ran
    if code == 0:
        write_record(folder, scenario, wanted, trace)
    return code, time.time() - start


WHY = {-1001: "with 0, and without writing all its files", -1002: "with 0, but a file it reads changed while it ran"}


def chips(log):
    """What the reference says of the runtime's chips beside MAME's, or None when every count is there and 0."""
    found = re.findall(r"^runtime (TMP95C061|K2GE registers) unlike MAME's: (.*)$", log, re.M)
    if sorted(name for name, _ in found) != ["K2GE registers", "TMP95C061"]:
        return f"the chips' lines in the reference's log: {found}"
    wrong = [f"{name}: {counts}" for name, counts in found if any(int(n) for n in re.findall(r"\d+", counts))]
    return "the runtime's chips are not MAME's: " + "; ".join(wrong) if wrong else None


def z80_code_bytes():
    """How many bytes of the Z80's RAM z80_code.txt says the driver's code is in; it stops when it is none, as pieces
    made with --from-dump have the code and would prove nothing of it."""
    places = [line.split() for line in Z80_CODE.read_text(encoding="utf-8").splitlines()
              if line.strip() and not line.startswith("#")]
    total = sum(int(last, 16) - int(first, 16) + 1 for first, last in places)
    if not total:
        raise SystemExit(f"{Z80_CODE} has no places: the pieces were made with --from-dump")
    return total


def driver_code(log, expected):
    """What the reference's log says of the driver's code, or None when it is all of z80_code.txt's bytes."""
    found = re.findall(r"^the Z80's code: (\d+) bytes in \d+ places, copied by 3F1C1E$", log, re.M)
    return None if found == [str(expected)] else f"the Z80's code in the reference: {found}, not {expected} bytes"


def quiet(scenario, log):
    """What the C's log says of its data and its RAM, or None when it is what it must be."""
    reads = re.findall(r"; (\d+) reads over the bus where they have none", log)
    found = re.findall(r"^reads over the bus that find nothing, from the hand-over on: (\d+) where there is nothing, "
                       r"(\d+) past the cartridge, (\d+) that no piece has$", log, re.M)
    # (a build with SPA_RAM_GUARD counts none: the first such access stops it, "none, with the guard")
    outside = ["0" if count == "none, with the guard" else count
               for count in re.findall(r"^addresses of the C outside its RAM: (\d+|none, with the guard)", log, re.M)]
    if reads != ["0"]:
        return f"the C's reads with no data: {reads}, not 0"
    known = (NOTHING_THERE.get(scenario, 0), PAST_CARTRIDGE.get(scenario, 0), 0)
    if found != [tuple(str(count) for count in known)]:
        return (f"the C's reads where nothing is, past the cartridge and with no piece: {found}, not "
                f"{', '.join(str(count) for count in known)}")
    return f"the C's addresses outside its RAM: {outside}, not 0" if outside != ["0"] else None


def compare(scenario, reference, out):
    """(whether the three are the same in every frame the rule compares, what differs)."""
    logs = [(folder / f"{scenario}.log").read_text(errors="replace") for folder in (reference, out)]
    last, problem = last_frame(scenario, *logs)
    if problem:
        return False, problem
    copies = [re.findall(r"^copies of code made: (.*)$", log, re.M) for log in logs]
    if len(copies[0]) != 1 or copies[0] != copies[1]:
        return False, f"the copies of code: the reference {copies[0]}, the C {copies[1]}"
    found = []
    for kind in KINDS:
        what = same_frames((reference / f"{scenario}.{kind}").read_text(), (out / f"{scenario}.{kind}").read_text(), last)
        if what:
            found.append(f"{kind}: {what}")
    return not found, "; ".join(found) or (f"(up to frame {last}: the console goes off in the next one)" if last else "")


def choose(args):
    """The scenarios to run; it stops if the list is not what it must be."""
    there = {path.stem for path in (ROOT / args.controls).glob("*.txt")}
    if args.scenarios:
        unknown = sorted(set(args.scenarios) - there)
        if unknown or len(set(args.scenarios)) != len(args.scenarios):
            raise SystemExit(f"no script, or twice in the list: {unknown or args.scenarios}")
        return args.scenarios
    if args.controls != CONTROLS:
        if not there:
            raise SystemExit(f"{args.controls} has no scripts")
        return sorted(there)
    accepted = accepted_names()
    if set(accepted) != there or len(set(accepted)) != len(accepted) or not accepted:
        raise SystemExit(f"the scripts are not the ones of {ORDER.name}: missing {sorted(set(accepted) - there)}, "
                         f"not in it {sorted(there - set(accepted))}, {len(accepted)} names in it")
    return accepted


def accepted_names():
    return [word for line in ORDER.read_text(encoding="utf-8").splitlines() for word in line.partition("#")[0].split()]


def reference_folder(controls, program=None):
    options = hashlib.sha256(" ".join(SKIP + COPIES + Z80_CODE_EXTRA).encode()).hexdigest()[:6]
    return ROOT / "build" / "scenarios" / (f"{stamp(program or REFERENCE, TIMING)}_{options}"
                                           + ("" if controls == CONTROLS else "_" + Path(controls).name))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--exe", default=str(ROOT / "build" / "bin" / "ngpref_decompiled.exe"))
    parser.add_argument("--reference", default=str(REFERENCE), help="ngpref")
    parser.add_argument("--reference-out", help="where its runs are kept (build/scenarios/, by what they come from)")
    parser.add_argument("--controls", default=CONTROLS, help="the folder of the scripts (its own reference's folder)")
    parser.add_argument("--reference-only", action="store_true", help="make and check the reference's runs only")
    parser.add_argument("scenarios", nargs="*")
    args = parser.parse_args()
    scenarios = choose(args)
    code_bytes = z80_code_bytes()
    out, exe, program = Path(args.out).resolve(), Path(args.exe).resolve(), Path(args.reference).resolve()
    reference = Path(args.reference_out).resolve() if args.reference_out else reference_folder(args.controls, program)
    for folder in (reference, out):
        folder.mkdir(parents=True, exist_ok=True)
    accepted = len(accepted_names())
    print(f"reference {reference.name}, program {stamp(exe)}, {len(scenarios)} scenarios"
          + (f" of the {accepted} of {ORDER.name}" if args.controls == CONTROLS else f" of {args.controls}")
          + f", {args.jobs} at a time", flush=True)

    def both(scenario):
        code, took = run(program, scenario, reference, REFERENCE_EXTRA, controls=args.controls, trace=True)
        if code:
            return scenario, False, f"the reference ended {WHY.get(code, f'with {code}')}", took, 0.0
        log = (reference / f"{scenario}.log").read_text(errors="replace")
        problem = chips(log) or driver_code(log, code_bytes)
        if problem:
            return scenario, False, problem, took, 0.0
        if args.reference_only:
            return scenario, True, "(only the reference)", took, 0.0
        code, took2 = run(exe, scenario, out, C_EXTRA, controls=args.controls)
        text = (out / f"{scenario}.log").read_text(errors="replace")
        if code:
            lines = [line for line in text.splitlines() if line]
            return scenario, False, f"the C ended {WHY.get(code, f'with {code}')}: {lines[-1][:150] if lines else ''}", took, took2
        same, what = compare(scenario, reference, out)
        problem = quiet(scenario, text)
        return scenario, same and not problem, "; ".join(part for part in (problem, what) if part), took, took2

    results = []
    with ThreadPoolExecutor(args.jobs) as pool:
        for scenario, same, what, took, took2 in pool.map(both, scenarios):
            results.append(same)
            print(f"{scenario:<20} {'same' if same else 'DIFFERS'}  {what}  (reference {took:.0f} s, C {took2:.0f} s)", flush=True)
    print(f"{sum(results)} of {len(results)} scenarios the same in state, picture and sound"
          + ("" if len(results) == accepted or args.controls != CONTROLS else f" (NOT the whole {accepted})"))
    return 0 if results and all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
