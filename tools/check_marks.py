"""
Name:        check_marks.py
Description: the check of the data's addresses by name (step B): the C that names them (tools/decompile_program.py
             with DATA_NAMES) against the same C without the names, its names_printed.txt and the listing
Version:     0.2.1
Created:     01-12-2026
Modified:    10-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
It reads files only, and uses no part of the decompiler: NAMED is the C made with the names, PLAIN the same generation's
C without them (DATA_NAMES off, all else the same).
  1. Each line of NAMED/names_printed.txt (FUNCTION INSTRUCTION LABEL OFFSET PART BITS) has its label in an operand of
     its instruction, in AS's listing (build/asm/Main.lst), by the label's address in the listing's table of symbols.
  2. Each name put back as its number gives PLAIN, file by file: every NAME_ADDRESS (program.h's defines), and the
     forms the core's emit.mark_text writes ((NAME_ADDRESS + 0xKu), its & 0xFFFFu, >> 16 and & 0xFFFF0000u), become
     the literal of their value, on both sides, and so does a sum of two literals that a name leaves (the by-value
     names already write NAME_ADDRESS + 0xKu). program.h is compared without the defines DATA_NAMES adds. Any other
     difference is a failure, with its file and place.
  3. Each function's names in NAMED's text and its lines of names_printed.txt are the same (label, offset, part).
  4. The numbers left in the data's range (the listing's data and binary files below the save area) in NAMED's program
     files and program.h but its defines (table.c's registry names its tables) are only EXCEPTIONS', each with its
     reason, and each of those is there: any other is a failure, and so is an exception that is in no place.
  5. --plant: the planted faults, one of each kind, on copies in memory: each has to make a check fail. They are a mark
     lost, the wrong label, the wrong offset, a low word without its part, a false address marked, and an exception
     taken out of the list.
It exits 1 on a failure.
  py tools/check_marks.py NAMED PLAIN [--listing build/asm/Main.lst] [--map build/asm/cartridge_map.tsv] [--plant]
"""
import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = r"[A-Za-z_][A-Za-z0-9_]*"
LITERAL = r"(?:0x[0-9A-F]+u|[0-9]u)"
DEFINE = re.compile(rf"^#define ({NAME})_ADDRESS (0x[0-9A-F]+)u$", re.M)
OFFSET_FORM = re.compile(rf"\(({NAME})_ADDRESS ([+-]) ({LITERAL})\)")
BARE = re.compile(rf"\b({NAME})_ADDRESS\b")
PARTS = {"low": (re.compile(rf"\(({LITERAL}) & 0xFFFFu\)"), lambda value: value & 0xFFFF),
         "high": (re.compile(rf"\(({LITERAL}) >> 16\)"), lambda value: value >> 16),
         "page": (re.compile(rf"\(({LITERAL}) & 0xFFFF0000u\)"), lambda value: value & 0xFFFF0000)}
# a sum of two literals where nothing binds tighter on either side (a name's place, and its offset)
SUM = re.compile(rf"(?:(?<=[(,=\[])|(?<=\+ )|(?<=: )|(?<=\? )|(?<=n ))({LITERAL}) ([+-]) ({LITERAL})(?=\s*[),;\]]|\s+[-+&|^<>=!?:])")
# a literal in parentheses of its own, which a name in a sum leaves (the console's rom_address_name adds them)
PARENTHESIZED = re.compile(rf"\(({LITERAL})\)")
DATA_LITERAL =re.compile(r"\b0x([23][0-9A-F]{5})u\b")
ADDED = "/* the data's labels the C names the addresses of (DATA_NAMES) */"
FUNCTION = re.compile(rf"^[A-Za-z_][A-Za-z0-9_ *]*\b({NAME})\(.*\)$")
# the numbers of the data's range the C keeps as numbers: {address: (the only function it may be in, or None for
# any; its reason)} (item 5's design had 24 at c4)
EXCEPTIONS = {
    0x200000: ("Bios_IdFlash", "the flash's base, in the BIOS's code: the BIOS has no listing"),
    0x200800: (None, "LD IX,800h and LD QIX,20h (399EF8, Plr_WalkState): two numbers of 16 bits, a speed"),
    0x280000: (None, "a byte (28h) written into XDE's third byte: (xde0 & ~0xFF0000u) | 0x280000u"),
    0x390000: (None, "XBC's top half left from LD XBC,39A8B6h (a code address), with WA below: an old high half"),
    0x39008C: (None, "XWA's top half (39h) left in the register, with a sound's number (8Ch) below: an old high half"),
    0x3C0089: (None, "a top half left in XDE (3Ch), with another number below: an old high half"),
    0x3C0101: (None, "a top half left in XHL (3Ch), with another number below: an old high half"),
    0x3D008D: (None, "a top half left in XWA (3Dh), with a sound's number below: an old high half"),
    0x3E008D: (None, "a top half left in XWA (3Eh), with a sound's number below: an old high half"),
    0x3E0302: (None, "a top half left in XHL (3Eh), with a tile map's place (0302h) below: an old high half"),
    0x3E0306: (None, "a top half left in XHL (3Eh), with a tile map's place (0306h) below: an old high half"),
    0x3E0314: (None, "a top half left in XHL (3Eh), with a tile map's place (0314h) below: an old high half"),
}


def literal(value):
    value &= 0xFFFFFFFF
    return f"{value}u" if value < 10 else f"0x{value:X}u"


def value_of(text):
    return int(text[:-1], 16) if text.startswith("0x") else int(text[:-1])


def defines(folder):
    return {name: int(value, 16) for name, value in DEFINE.findall((folder / "program.h").read_text(encoding="ascii"))}


def as_numbers(text, addresses):
    """'text' with every name of the data's addresses as its number (check 2)."""
    def offset(match):
        base = addresses.get(match.group(1))
        if base is None:
            return match.group(0)
        delta = value_of(match.group(3))
        return literal(base + delta if match.group(2) == "+" else base - delta)

    def bare(match):
        base = addresses.get(match.group(1))
        return match.group(0) if base is None else literal(base)
    text = OFFSET_FORM.sub(offset, text)
    text = BARE.sub(bare, text)
    for pattern, part in PARTS.values():
        text = pattern.sub(lambda match: literal(part(value_of(match.group(1)))), text)
    while True:
        folded = PARENTHESIZED.sub(lambda match: match.group(1), text)
        folded = SUM.sub(lambda match: literal(value_of(match.group(1)) + (1 if match.group(2) == "+" else -1)
                                               * value_of(match.group(3))), folded)
        if folded == text:
            return text
        text = folded


def files_of(folder):
    # (the program's files by theme, tools/program_files.py: every .c but table.c)
    return sorted(path.name for path in folder.glob("*.c") if path.name != "table.c") + ["program.h", "table.c"]


def check_same(named, plain, texts=None):
    """Check 2: [failures]."""
    failures = []
    addresses = {**defines(plain), **defines(named)}
    if files_of(named) != files_of(plain):
        return [f"the C's files are not the same: {files_of(named)} and {files_of(plain)}"]
    for name in files_of(named):
        mine = (texts or {}).get(name) or (named / name).read_text(encoding="ascii")
        theirs = (plain / name).read_text(encoding="ascii")
        if name == "program.h" and ADDED in mine:
            head, _, tail = mine.partition(ADDED)
            mine = head.rstrip("\n") + "\n\n" + tail.split("\n\n", 1)[1] if "\n\n" in tail else head
        one, two = (" ".join(as_numbers(text, addresses).split()) for text in (mine, theirs))
        if one != two:
            at = next(k for k in range(min(len(one), len(two)) + 1) if k == min(len(one), len(two)) or one[k] != two[k])
            failures.append(f"{name}: not the same with the names as numbers, at '{one[max(0, at - 60):at + 40]}' and "
                            f"'{two[max(0, at - 60):at + 40]}'")
    return failures


def functions_text(folder, texts=None):
    """{function: its C} of the program's files."""
    found = {}
    for name in files_of(folder):
        if name in ("program.h", "table.c"):
            continue
        lines, current = ((texts or {}).get(name) or (folder / name).read_text(encoding="ascii")).splitlines(), None
        for number, line in enumerate(lines):
            match = FUNCTION.match(line)
            if match and number + 1 < len(lines) and lines[number + 1] == "{":
                current = match.group(1)
                found[current] = []
            elif current is not None:
                found[current].append(line)
    return {function: "\n".join(lines) for function, lines in found.items()}


def names_in(text, addresses):
    """Counter of (label, offset, part) of mark_text's forms in a function's C."""
    found = Counter()
    for match in re.finditer(rf"\(\(({NAME})_ADDRESS ([+-]) ({LITERAL})\) (& 0xFFFFu|>> 16|& 0xFFFF0000u)\)"
                             rf"|\(({NAME})_ADDRESS (& 0xFFFFu|>> 16|& 0xFFFF0000u)\)"
                             rf"|\(({NAME})_ADDRESS ([+-]) ({LITERAL})\)|\b({NAME})_ADDRESS\b", text):
        groups = match.groups()
        parts = {"& 0xFFFFu": "low", ">> 16": "high", "& 0xFFFF0000u": "page"}
        if groups[0]:
            found[groups[0], (1 if groups[1] == "+" else -1) * value_of(groups[2]), parts[groups[3]]] += 1
        elif groups[4]:
            found[groups[4], 0, parts[groups[5]]] += 1
        elif groups[6]:
            found[groups[6], (1 if groups[7] == "+" else -1) * value_of(groups[8]), "whole"] += 1
        elif groups[9] in addresses:
            found[groups[9], 0, "whole"] += 1
    return found


def read_printed(named, lines=None):
    lines = lines if lines is not None else (named / "names_printed.txt").read_text(encoding="ascii").splitlines()
    printed = []
    for line in lines:
        if line and not line.startswith("#"):
            function, instruction, label, offset, part, bits = line.split()
            printed.append((function, int(instruction, 16), label, int(offset), part, int(bits)))
    return printed


def listing_labels(listing):
    """({instruction's address: its operands' text}, {LABEL in capitals: address}) of AS's listing."""
    text = Path(listing).read_text(encoding="latin-1")
    end = text.index("symbol table (* = unused):")
    symbols = {name.upper(): int(value, 16) for name, value in
               re.findall(rf"\s\*?({NAME}) :\s+([0-9A-F]+) ", text[end:])}
    operands = {}
    for line in text[:end].splitlines():
        match = re.match(r"^\(\d+\)\s*\d+/\s*([0-9A-F]+) : (.*)$", line)
        if match:
            source = match.group(2)[20:].split(";")[0]
            source = re.sub(rf"^{NAME}:", "", source).strip()
            words = source.split(None, 1)
            if len(words) == 2:
                operands.setdefault(int(match.group(1), 16), words[1])
    return operands, symbols


def check_listing(printed, operands, symbols, addresses):
    """Check 1: [failures]."""
    failures = []
    for function, instruction, label, offset, part, bits in printed:
        text = operands.get(instruction, "")
        named = {symbols.get(word.upper()) for word in re.findall(NAME, text)}
        if addresses.get(label) not in named:
            failures.append(f"{function} {instruction:06X}: its operand '{text}' names no label at {label}'s address")
    return failures


def check_functions(printed, functions, addresses):
    """Check 3: [failures]."""
    failures = []
    listed = defaultdict(set)
    for function, _, label, offset, part, _ in printed:
        listed[function].add((label, offset, part))
    marked_labels = {label for _, _, label, _, _, _ in printed}
    for function in sorted(set(listed) | set(functions)):
        found = {key for key in names_in(functions.get(function, ""), addresses) if key[0] in marked_labels}
        if function in listed and not listed[function] <= found:
            failures.append(f"{function}: names_printed.txt has {sorted(listed[function] - found)}, its C does not")
    return failures


def data_numbers(named, rows, texts=None):
    """Check 4: {address: [(place, function)]} of the literals of the data's range in NAMED's program files."""
    data = set()
    for start, length, kind in rows:
        if kind in ("data", "binclude"):
            data.update(range(start, min(start + length, 0x3F8000)))
    found = defaultdict(list)
    for name in files_of(named):
        if name == "table.c":
            continue    # (the registry's addresses, each by its table's name)
        lines, function = ((texts or {}).get(name) or (named / name).read_text(encoding="ascii")).splitlines(), None
        for number, line in enumerate(lines, 1):
            heading = FUNCTION.match(line)
            if heading and number < len(lines) and lines[number] == "{":
                function = heading.group(1)
            if line.startswith("#define "):
                continue
            for match in DATA_LITERAL.finditer(line):
                address = int(match.group(1), 16)
                if address in data:
                    found[address].append((f"{name}:{number}", function))
    return found


def read_map(path):
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            words = line.split("\t")
            rows.append((int(words[0], 16), int(words[1]), words[2]))
    return rows


def run(named, plain, operands, symbols, rows, texts=None, printed_lines=None, quiet=False, exceptions=None):
    addresses = {**defines(plain), **defines(named)}
    printed = read_printed(named, printed_lines)
    results = {1: check_listing(printed, operands, symbols, addresses), 2: check_same(named, plain, texts),
               3: check_functions(printed, functions_text(named, texts), addresses)}
    numbers = data_numbers(named, rows, texts)
    exceptions = EXCEPTIONS if exceptions is None else exceptions
    def excepted(address, function):
        return address in exceptions and exceptions[address][0] in (None, function)

    results[4] = [f"{address:06X}: a number of the data's range left in the C, at "
                  + " ".join(f"{place} ({function})" for place, function in places[:4])
                  for address, places in sorted(numbers.items())
                  if any(not excepted(address, function) for _, function in places)]
    results[4] += [f"{address:06X}: in EXCEPTIONS ({why}), and in no place of the C"
                   for address, (_, why) in sorted(exceptions.items())
                   if not any(excepted(address, function) for _, function in numbers.get(address, []))]
    if not quiet:
        for number, failures in results.items():
            print(f"{number}. {len(failures)} failures" + "".join(f"\n   {failure}" for failure in failures[:20]))
        print(f"4. {sum(map(len, numbers.values()))} numbers of the data's range left in the C, at {len(numbers)} "
              f"addresses, {sum(address in exceptions for address in numbers)} of them in EXCEPTIONS")
        print(f"   names: {len(printed)} lines of names_printed.txt, {len({p[2] for p in printed})} labels")
    return results, numbers


def plant(named, plain, operands, symbols, rows):
    """Check 5: each planted fault has to make a check fail. Returns the count of those that did not."""
    printed_lines = (named / "names_printed.txt").read_text(encoding="ascii").splitlines()
    base_results, base_numbers = run(named, plain, operands, symbols, rows, quiet=True)
    texts = {name: (named / name).read_text(encoding="ascii") for name in files_of(named)}
    addresses = {**defines(plain), **defines(named)}
    missed = 0
    # (on the data's names: a routine's name, which is not in names_printed.txt, put back as its number is no fault)
    data_labels = {line[2] for line in read_printed(named, printed_lines)}

    def data_name(text):
        return next((found for found in re.finditer(rf"\b({NAME})_ADDRESS\b(?! [+-])", text)
                     if found.group(1) in data_labels), None)
    target = next(name for name in texts if name not in ("program.h", "table.c")
                  and re.search(r"\(\w+_ADDRESS \+ 0x", texts[name]) and data_name(texts[name]))
    whole = data_name(texts[target])
    other = next(label for label, address in addresses.items()
                 if label in data_labels and address != addresses.get(whole.group(1)))
    # (the first file with a low word by name: mark_text's form, a name or a name and its offset, & 0xFFFFu)
    low_form = re.compile(rf"\(({NAME}_ADDRESS|\({NAME}_ADDRESS [+-] {LITERAL}\)) & 0xFFFFu\)")
    low = next((name for name in texts if name not in ("program.h", "table.c") and low_form.search(texts[name])),
               None)
    faults = [
        ("a mark lost: a name in the C put back as a number (and its line out of names_printed.txt)",
         {target: texts[target].replace(whole.group(0), literal(addresses[whole.group(1)]), 1)}, None),
        ("the wrong label", {target: texts[target].replace(whole.group(0), f"{other}_ADDRESS", 1)}, None),
        ("the wrong offset", {target: re.sub(r"(\(\w+_ADDRESS \+ 0x)([0-9A-F]+)u\)",
                                             lambda m: f"{m.group(1)}{int(m.group(2), 16) + 2:X}u)", texts[target], count=1)}, None),
        ("a low word without its part", {low: low_form.sub(r"\1", texts[low], count=1)} if low else None, None),
        ("a false address marked: a line of names_printed.txt at an instruction that names no label",
         None, printed_lines + [f"{read_printed(named, printed_lines)[0][0]} 200040 {whole.group(1)} 0 whole 32"]),
    ]
    # (an exception whose places are all excepted now: taking it out has to make check 4 fail)
    used = sorted(address for address in EXCEPTIONS if address in base_numbers
                  and not any(failure.startswith(f"{address:06X}:") for failure in base_results[4]))
    for name, changed, lines in faults + [("an exception taken out of the list", None, None)]:
        exceptions = None
        if name.startswith("an exception"):
            if not used:
                print(f"5. planted, {name}: no place to plant it")
                missed += 1
                continue
            exceptions = {address: kept for address, kept in EXCEPTIONS.items() if address != used[0]}
        elif changed is not None and all(texts[file] == text for file, text in changed.items()):
            changed = None
        if changed is None and lines is None and exceptions is None:
            print(f"5. planted, {name}: no place to plant it")
            missed += 1
            continue
        results, _ = run(named, plain, operands, symbols, rows, {**texts, **(changed or {})}, lines, quiet=True,
                         exceptions=exceptions)
        found = [number for number in results if len(results[number]) > len(base_results[number])]
        print(f"5. planted, {name}: " + (f"found by check {', '.join(map(str, found))}" if found else "NOT FOUND"))
        missed += not found
    return missed


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[2].strip())
    parser.add_argument("named")
    parser.add_argument("plain")
    parser.add_argument("--listing", default=str(ROOT / "build" / "asm" / "Main.lst"))
    parser.add_argument("--map", default=str(ROOT / "build" / "asm" / "cartridge_map.tsv"))
    parser.add_argument("--plant", action="store_true")
    args = parser.parse_args()
    named, plain = Path(args.named), Path(args.plain)
    operands, symbols = listing_labels(args.listing)
    rows = read_map(args.map)
    results, numbers = run(named, plain, operands, symbols, rows)
    failed = any(results.values())
    if args.plant:
        failed |= plant(named, plain, operands, symbols, rows) > 0
    print("RESULT: " + ("failures" if failed else "right"))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
