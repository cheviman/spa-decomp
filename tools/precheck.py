"""
Name:        precheck.py
Description: what a generation would stop at, and what the meter would say, in a few minutes: names.txt through
             tools/listing_map.py, then the generator's own passes (tools/decompile_program.py) into build/precheck/
             with the analysis it keeps, then tools/check_code_targets.py, tools/noise_report.py and
             tools/check_typed.py (that C's memory accesses against the last generation's) and tools/routine_names.py
             (what changed besides the routines' addresses written by name) on it
Version:     0.4.0
Created:     10-12-2026
Modified:    10-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
What it lists, as the generator does: every pointer line that sets nothing, every param, result and local line of
names.txt that fits no variable (with what is there now, "now there is ..."), the faults of what is handed back and
given, the names that are no name in C, the writes into records of the cartridge (struct NAME SIZE rom: the C
would not build), and the code targets that are not accepted. When everything fits, the C in
build/precheck/ is the one the generation would write, and the meter's totals follow. Then the accesses that are not
the last generation's (--against): another width, offset or sign, one more or one less, and where each base that now
reads through data_at comes from (OUT/typed_check.txt). Last, the files that are not the last generation's once each
routine's name is its number again. Both are listed, not counted as a failure.

What it cannot see: the structure test and its planted faults (tools/check_structure.py), whether the C compiles
(nothing is compiled), the pieces' check (tools/data_assets.py --check) and anything the scenarios find. With name
lines that do not fit there is no C, so no targets and no meter.

It takes the analysis from build/cache/ when it is kept for this tree (about 4 minutes in all). It is not when the
analysis's own sources, the dumps, the listing, the traces or a data label changed: then this run works it out (about
15 minutes more) and keeps it, and the generation that follows takes it from there.

Usage: py -u -B tools/precheck.py [--out DIR] [--against DIR] [--no-listing-map] [--options="..."] [--only NAME,NAME]
  --out             where the C goes (build/precheck): a folder of this tool's own, its .c and .h removed first
  --against         the C the accesses are compared with (build/decompiled, the one the build takes)
  --no-listing-map  take symbols.txt as it is
  --options         more options for the generator (such as --no-return-bool)
  --only            write only these functions, into OUT/only.c, with no checks (to see what a tool change writes)
"""
import argparse
import glob
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = "precheck.log"
# what a generation takes besides the dumps (the same files as the round's stages)
INPUTS = {"--trace": ("build/r20/ref2/*.trace",), "--jumps": ("build/r20/ref/*.jumps", "build/r22/ref/*.jumps"),
          "--banks": ("build/r21/banks/*.banks",)}
LOW = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


def run(step, command, log, show=None):
    """Runs a step, its output into 'log' and, with 'show' (a pattern; "" for every line), to the console; its exit
    code."""
    start = time.time()
    with log.open("a", encoding="utf-8") as file:
        file.write(f"---- {step}\n")
        process = subprocess.Popen([str(part) for part in command], cwd=ROOT, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                   creationflags=LOW)
        for line in process.stdout:
            file.write(line)
            if show is not None and re.search(show, line):
                print(line.rstrip()[:400], flush=True)
        code = process.wait()
    print(f"[{time.strftime('%H:%M:%S')}] {step}: exit {code}, {time.time() - start:.0f} s", flush=True)
    return code


def main():
    parser = argparse.ArgumentParser(description="what a generation would stop at, and what the meter would say")
    parser.add_argument("--out", default=str(ROOT / "build" / "precheck"))
    parser.add_argument("--against", default=str(ROOT / "build" / "decompiled"))
    parser.add_argument("--no-listing-map", action="store_true")
    parser.add_argument("--options", default="")
    parser.add_argument("--only", metavar="NAME[,NAME]")
    args = parser.parse_args()
    out = Path(args.out).resolve()
    log = out / LOG
    if out.exists() and any(out.iterdir()) and not log.exists():
        sys.exit(f"{out} has files and no {LOG}: not a folder of this tool's, nothing there is touched")
    out.mkdir(parents=True, exist_ok=True)
    log.write_text("", encoding="utf-8")
    for pattern in ("*.c", "*.h"):
        for path in out.glob(pattern):
            path.unlink()

    inputs = []
    for option, patterns in INPUTS.items():
        found = [name for pattern in patterns for name in sorted(glob.glob(str(ROOT / pattern)))]
        if not found:
            sys.exit(f"nothing matches {' '.join(patterns)}")
        inputs += [option, *found]

    if not args.no_listing_map:
        if run("names.txt into symbols.txt", [sys.executable, "-B", ROOT / "tools" / "listing_map.py"], log, ""):
            return 1
    only = ["--only", args.only] if args.only else []
    code = run("the generator's passes", [sys.executable, "-u", "-B", ROOT / "tools" / "decompile_program.py", "--out", out,
                                          *args.options.split(), *only, *inputs], log, "")
    if code:
        print(f"the generation would stop (read above, or {log})", flush=True)
        return code
    if args.only:
        return 0
    targets = run("code targets", [sys.executable, "-B", ROOT / "tools" / "check_code_targets.py", out, "--root", ROOT], log,
                  r"^(decompiled:|missing:|accepted: |not accepted|accepted, and gone)")
    meter = run("the meter", [sys.executable, "-B", ROOT / "tools" / "noise_report.py", "--src", out], log,
                r"^(clean|faithful|strict) \(|went up")
    against, accesses = Path(args.against).resolve(), 0
    if against != out and (against / "program.h").exists():
        print(f"accesses against {against}:", flush=True)
        accesses = run("the memory accesses", [sys.executable, "-B", ROOT / "tools" / "check_typed.py", "--old", against,
                                               "--new", out, "--out", out / "typed_check.txt"], log,
                       r"^(functions compared|kinds of difference|bus -> data_at or DATAn|   bus -> |   rom -> |full report)"
                       r"|^header problems \w+: (?!none)|^only in \w+: \['|^NOT PARSED \([1-9]")
        run("what changed besides the routines' names", [sys.executable, "-B", ROOT / "tools" / "routine_names.py", out,
                                                         "--against", against], log, "")
    else:
        print(f"the accesses are not compared: no C in {against} (--against DIR)", flush=True)
    print(f"whole log: {log}", flush=True)
    return 1 if targets or meter or accesses else 0


if __name__ == "__main__":
    sys.exit(main())
