"""
Name:        routine_names.py
Description: a routine's address that the C writes as a number, by the routine's name (NAME_ADDRESS, which
             program.h defines): the same number to the compiler. The generator writes the C so
             (tools/decompile_program.py, ROUTINE_NAMES); run alone, this makes the named copy of a C already written
             and checks that nothing else changed
Version:     0.1.0
Created:     10-12-2026
Modified:    10-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
A routine is what symbols.txt has as func at an address, as the listing names it: an object's state, a routine
handed on, a case of a switch on one, the base of a table of jumps. A code label (loc_...) is not one: it is a place
inside a routine, and the one number of the C that equals one is no address at all (title.c's 0x3E0809, a tile map's
place, 0809h, under what the register had above, 3Eh). These names are not the data's (names_printed.txt): their
defines are a block of their own in program.h, which the tools that read the C's numbers put back (numbers():
check_code_targets.py). table.c is left as it is: it has each number beside its function. Comments and strings are
left as they are.

Usage: py -B tools/routine_names.py C_DIR [--symbols symbols.txt] [--out DIR]
       py -B tools/routine_names.py NEW_C_DIR --against OLD_C_DIR
  C_DIR     a generated C with no routine named (its .c files and program.h); only read
  --symbols the program's names and addresses
  --out     writes the named copy there (a folder with no .c file of its own, or one this tool wrote)
  --against for a C that names them (a generation's): each of its files, the names put back, against the other C's
            (its names put back too). Exit 1 and the first lines that differ: what changed besides the names
What it checks, on every .c file but table.c: with each name put back as its number the file is the one read, byte for
byte; the tokens that differ are numbers, each now its routine's NAME_ADDRESS and defined with that value; and no
routine's number is left. Exit 1 if not.
"""
import argparse
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLOCK = "/* the routines the C names the addresses of (ROUTINE_NAMES) */"
MARKER = "routine_names.txt"    # (what --out leaves: that the folder is this tool's)
DEFINE = re.compile(r"#define ([A-Za-z_]\w*)_ADDRESS 0x([0-9A-F]{6})u")
NAME = re.compile(r"[A-Za-z_]\w*")
# a comment or a string, left as it is, or a number of six digits
CODE = re.compile(r'(/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\\n])*")|\b0x([0-9A-F]{6})u\b', re.S)
TOKEN = re.compile(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\\n])*"|\w+|\s+|.', re.S)


def labels(symbols):
    """{address: name} of symbols.txt's routines (func; the first name of an address), those that C can write."""
    found = {}
    for line in Path(symbols).read_text(encoding="utf-8").splitlines():
        words = line.partition("#")[0].split()
        if len(words) >= 3 and words[1] == "func" and re.fullmatch(r"[0-9A-F]{6}", words[0]) \
                and NAME.fullmatch(words[2]):
            found.setdefault(int(words[0], 16), words[2])
    return found


def by_name(text, routines, used):
    """'text' (C) with each number that is a routine's address as NAME_ADDRESS, the names put in 'used' {name: address}."""
    def one(match):
        if match.group(1):
            return match.group(0)
        address = int(match.group(2), 16)
        name = routines.get(address)
        if name is None:
            return match.group(0)
        used[name] = address
        return f"{name}_ADDRESS"
    return CODE.sub(one, text)


def defines(used):
    """program.h's lines for the names of 'used', by address; none with nothing used."""
    if not used:
        return []
    return ["", BLOCK] + [f"#define {name}_ADDRESS 0x{address:06X}u"
                          for name, address in sorted(used.items(), key=lambda item: item[1])]


def in_header(header):
    """{name: address} of program.h's block of routine names (empty: it has none)."""
    found = {}
    for line in header.partition(BLOCK)[2].splitlines()[1:]:
        match = DEFINE.fullmatch(line)
        if match is None:
            break
        found[match.group(1)] = int(match.group(2), 16)
    return found


def numbers(text, routines):
    """'text' with the names of 'routines' ({name: address}, in_header's) put back as their numbers."""
    if not routines:
        return text
    return re.sub(r"\b(\w+)_ADDRESS\b",
                  lambda match: f"0x{routines[match.group(1)]:06X}u" if match.group(1) in routines else match.group(0),
                  text)


def check(before, after, routines, used):
    """What is not as it has to be between a file's text and its named one: [text]."""
    faults = []
    if numbers(after, used) != before:
        faults.append("with the names put back as numbers it is not the file read")
    one, two = TOKEN.findall(before), TOKEN.findall(after)
    if len(one) != len(two):
        faults.append(f"{len(one)} tokens, {len(two)} named")
    else:
        for old, new in zip(one, two):
            if old != new:
                match = re.fullmatch(r"0x([0-9A-F]{6})u", old)
                name = new[:-len("_ADDRESS")] if new.endswith("_ADDRESS") else None
                if not match or name is None or used.get(name) != int(match.group(1), 16):
                    faults.append(f"'{old}' is '{new}'")
                    break
    left = Counter()
    for match in CODE.finditer(after):
        if not match.group(1) and int(match.group(2), 16) in routines:
            left[match.group(2)] += 1
    if left:
        faults.append(f"{sum(left.values())} routines' numbers left: " + " ".join(sorted(left)[:5]))
    return faults


def unnamed(folder):
    """{file: its text with the routines' names put back and program.h's block of them taken out} of a C's .c and .h."""
    header = (folder / "program.h").read_text(encoding="utf-8")
    routines = in_header(header)
    found = {}
    for path in sorted(folder.glob("*.c")) + [folder / "program.h"]:
        text = path.read_text(encoding="utf-8")
        if path.name == "program.h" and routines:
            # (the block as the generator writes it: a blank line, its comment, a line for each name)
            head, _, tail = text.partition(f"{chr(10)}{BLOCK}{chr(10)}")
            text = head + "".join(tail.splitlines(True)[len(routines):])
        found[path.name] = numbers(text, routines)
    return found, len(routines)


def against(new, old):
    """Prints what differs between the two C's besides the routines' names; 1 if anything does."""
    (mine, named), (theirs, _) = unnamed(new), unnamed(old)
    different = sorted(name for name in mine.keys() | theirs.keys() if mine.get(name) != theirs.get(name))
    print(f"routine names against {old.name}: {named} routines by name; with their numbers back, "
          f"{len(different)} of {len(mine.keys() | theirs.keys())} files differ")
    for name in different[:8]:
        one, two = mine.get(name, "").splitlines(), theirs.get(name, "").splitlines()
        at = next((line for line, pair in enumerate(zip(one, two)) if pair[0] != pair[1]), min(len(one), len(two)))
        print(f"  {name}:{at + 1}: '{(one[at:at + 1] or [''])[0].strip()[:90]}' was "
              f"'{(two[at:at + 1] or [''])[0].strip()[:90]}'")
    return 1 if different else 0


def main():
    parser = argparse.ArgumentParser(description="a C's routine addresses by name, and the check that nothing else changed")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--symbols", default=str(ROOT / "symbols.txt"))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--against", type=Path)
    args = parser.parse_args()
    if args.against:
        return against(args.folder, args.against)
    paths = sorted(path for path in args.folder.glob("*.c") if path.name not in ("table.c", "table_calls.c"))
    if not paths:
        sys.exit(f"no functions' files in {args.folder}")
    header = (args.folder / "program.h").read_bytes().decode("utf-8")
    if BLOCK in header:
        sys.exit(f"{args.folder} has its routines named already")
    routines = labels(args.symbols)
    # (a name that the header already defines or writes for something else keeps its number)
    taken = set(re.findall(r"\w+", re.sub(r"/\*.*?\*/", " ", header, flags=re.S)))
    routines = {address: name for address, name in routines.items() if f"{name}_ADDRESS" not in taken}
    texts, used, faults = {}, {}, []
    for path in paths:
        before = path.read_bytes().decode("utf-8")
        texts[path.name] = by_name(before, routines, used)
        faults += [f"{path.name}: {what}" for what in check(before, texts[path.name], routines, used)]
    count = sum(len(re.findall(r"\b\w+_ADDRESS\b", texts[path.name])) -
                len(re.findall(r"\b\w+_ADDRESS\b", path.read_bytes().decode("utf-8"))) for path in paths)
    print(f"routine names: {count} numbers by name, {len(used)} routines, in {len(paths)} files; "
          f"{len(faults)} faults")
    for fault in faults[:20]:
        print(f"  {fault}")
    if args.out:
        out = args.out
        if out.exists() and any(out.glob("*.c")) and not (out / MARKER).exists():
            sys.exit(f"{out} has a C that this tool did not write: nothing there is touched")
        out.mkdir(parents=True, exist_ok=True)
        for name, text in texts.items():
            (out / name).write_bytes(text.encode("utf-8"))
        newline = "\r\n" if "\r\n" in header else "\n"
        # (where the generator puts them: with the other defines, before the records)
        head, found, tail = header.partition(newline + newline + "#pragma pack")
        block = newline.join(defines(used))
        header_out = head + newline + block + found + tail if found else header + block + newline
        (out / "program.h").write_bytes(header_out.encode("utf-8"))
        for path in args.folder.iterdir():
            if path.is_file() and path.name != "program.h" and path.name not in texts:
                (out / path.name).write_bytes(path.read_bytes())
        (out / MARKER).write_text("".join(f"{address:06X} {name}\n" for name, address in
                                          sorted(used.items(), key=lambda item: item[1])), encoding="ascii")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
