"""
Name:        check_code_targets.py
Description: checks that the decompiled C has every target its own text and the game's tables give: the objects'
             routines and callbacks its numbers name, and every entry of the tables its switches jump through; and
             that what it finds missing or cannot follow is what was read and accepted, no more and no less
Version:     0.3.2
Created:     29-11-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
A target the C does not have stops the game where it is needed (call_code's fault, a switch's default), and no
comparison with a reference finds it unless a scenario goes there. This check needs no scenario and nothing of the
decompiler's analysis: the text of the C, the listing's map (build/asm/cartridge_map.tsv: which bytes are
instructions, and the data's lines), and the cartridge's own bytes, read with the TLCS-900/H decoder where a table is
made of jumps.
  1. Each number of the C that is the address of an instruction of the cartridge has to be in the code table
     (table.c). To be a case of some switch is enough for the others, not for an object's routine (but for the
     BIOS's, which calls its objects' routines from a switch). The numbers in a case, a comment, or a call that only
     says where the program is (ngp_unknown_call, ngp_swi, ngp_invalid_jump, ngp_trace_function) are left out. They
     are put together by how they are used:
       routine          stored at an object's start (ngp_write32(POINTER, NUMBER)), or put in OBJECTS' variables,
                        itself or through a variable. A pointer to something else looks the same: an interrupt's
                        vector is here too, and the ones that are a case say so
       new object       put in a variable, with AddObjToGblList the next thing called
       callback         put in another variable of the RAM, or given to SetTmr0Callback
       at an offset     stored at another field
       given to others  put in a variable, with another function the next one called
       other            anything else: compared, the base of a table of jumps, part of a sum
     A number that is an instruction's address by chance is there too (the last three have to be read one by one).
     The BIOS has no map: a number of the BIOS is looked at only where it is a routine or a new object. Where a
     routine or a new object is read from a table that is found as in 2, each entry of the table has to be in the
     code table ("routines' tables").
  2. For each switch over a jump's target (or over its offset from a number), the table it reads is looked for in
     the lines before it, and each entry that is an instruction's address has to have a case. A table of numbers, of
     4 bytes or of 3, goes from its base to the next label, or to the first that is not 0 or an instruction's
     address. A table of jumps goes from its base through the entries that each end in a jump that is always taken
     (and are as long as the first). A switch over a variable that numbers are put in has them as its entries. A
     switch that is in several functions, with the same table, counts once. One whose table is not found this way
     (an address kept in the RAM or given by the caller, a table of pointers to the targets, one of the BIOS's) is
     "not followed", and listed. A switch over an offset is only known by the stop in its default.
  3. Each number of the cartridge's data (the listing's lines: 4 bytes from the line's start, the next 4..., and the
     lines of 3 bytes) that is the address of an instruction has to be in the code table or a case of some switch.
     They are listed by the label they are under, the ones that are a function's start (by symbols.txt) apart: those
     are seldom by chance. Whether something jumps through that data has to be read.
  4. The places with no target at all: ngp_unknown_call, and ngp_invalid_jump out of a switch's default. They stop
     the game whenever it gets there.
It only says that a target is there. It does not say that the target is the right function, or that the game gets to
it. A stored address the C works out (with no such number in it, and not in the data) is not seen. Nor is a table's
entry past the end this finds for it.

The accepted list (tools/code_targets_accepted.txt) is written by hand. Each line has what was found, where it is, and
why it is right. The exit code is 1 if this finds anything that is not in it, **or if something in it is gone**. It is
2 if the list itself is wrong (a line that is not whole, one that is there twice, a reason that is missing). Its lines:
  number (KIND)      an address of 1, and the function it is in ("xN" if more than once in it)
  routines' table    an entry missing in a table of routines of 1, and the table with the function that reads it
  switch's table     an entry missing in 2, and the table with the functions that jump through it
  not followed       the cases of a switch of 2 whose table is not found, and its function ("xN" the same way). With
                     no table to compare them with, the cases have to be the ones that were read: one more or one
                     less is found
  data               an address of 3, and the label it is under
  no target          a place of 4, and its function
  count              how many things it looked at. If it sees fewer (because the text of the C is another one, say),
                     it finds less, and that would look like a C with nothing missing
Two counts have no accepted number: how many numbers are given to others, and how many are used in another way. They
change with almost any line of the C that is written another way, without a target more or less. The addresses of
those two kinds that the C does not have are on the list like the rest.
--found FILE writes what this finds in the list's form, with its reason where the list has one, and "?" where it has
none. The list is not accepted with a "?".
A "number (other)" of the list that the C writes by its label's name now, in the same function and of the same value
(decompile_program.py's DATA_NAMES: C_DIR's names_printed.txt and program.h), is "named now", which is no failure.

A routine's address that the C writes by the routine's name (decompile_program.py's ROUTINE_NAMES: program.h's block,
tools/routine_names.py) is read as its number: what this finds, and the accepted list, are the same either way. So is a
routine the C keeps by number (ROUTINE_NUMBERS: ROUTINE(name), a case NAME_ROUTINE; tools/routine_refs.py), and a row of
table.c with no function is not in the code table.

Usage: py tools/check_code_targets.py C_DIR [--root REPOSITORY] [--accepted FILE] [--found FILE] [--list]
"""
import argparse
import re
import sys
sys.dont_write_bytecode = True
from collections import Counter, defaultdict
from pathlib import Path

import hardware
import rom_refs
import routine_names
import routine_refs

ROOT = Path(__file__).resolve().parents[1]
BASE, END = 0x200000, 0x400000
BIOS = 0xFF0000
NUMBER = re.compile(r"\b0x([0-9A-F]{6})u?\b")
FAULTS = ("routine", "new object", "callback")
NOT_COUNTED = ("given to others", "other")
# the variables of the RAM that are an object: the number put in one is its routine
# (round 7: tools/ram_fields.py writes the objects at a fixed address' routine as their field, PLAYER_OBJECT->State)
OBJECTS = ("PlayerObject", "PLAYER_OBJECT->State", "POWERUP_OBJECT->State", "GLOBAL_OBJECT->State",
           "ROOT_OBJECT->State", "NO_OBJECT->State")
# a store through the types' records (types-1): OBJECT(xiz)->State is the object's routine (its offset 0, as
# ngp_write32(xiz, N) was); any other 32-bit field of a record is at an offset of it (BOBJ(x)->State is +40h), as
# ngp_write32(x + n, N) was, and a narrower one holds no address (main fills WIDE_FIELDS from program.h). An object
# is a C pointer (object_pointers.py): self->State, object->State, (*p_object)->State, obj_from_ref(link)->State
FIELD_STORE = r"(?:([A-Z]+)\((.+)\)|\w+|\(\*\w+\)|obj_from_ref\(.+\))->(\w+)"
WIDE_FIELDS = set()
# the 32-bit fields at a record's offset 0 (RAMLONG(x)->Value, as ngp_write32(x, N) was), by their record's macro
# (main fills it from program.h: a struct whose first member is a uint32_t)
ZERO_FIELDS = set()
# each function's own variables by name (its parameters and the variables it declares), by its lines' identity: since
# tools/variable_names.py names them, a variable of the function is not always a register's name, and is never the RAM's
OWN_VARIABLES = {}
DECLARED = re.compile(r"^\t(?:const )?(?:u?int(?:8|16|32|64)_t|bool|struct Object|RomRef|RoutineRef)\b(.*);$")


def field_kind(match):
    record = match.group(1) or "OBJECT"      # (with no macro, the record is an object's pointer)
    if (record, match.group(3)) == ("OBJECT", "State") or (record, match.group(3)) in ZERO_FIELDS:
        return "routine"
    return "at an offset" if match.group(3) in WIDE_FIELDS else "other"


DEFINITION = re.compile(r"^(?:static )?\w[\w *]*?\b(\w+)\((.*)\)$")
BLOCK_COMMENT = re.compile(r"^\t+/\*.*\*/$")
PLACES = re.compile(r"\b(?:ngp_unknown_call|ngp_swi|ngp_invalid_jump|ngp_trace_function)\(.*")
CALL = re.compile(r"(?<![\w.>])([A-Za-z_]\w*)\(")
NOT_CALLS = {"if", "while", "for", "switch", "return", "sizeof", "LINKED", "IN_PAGE", "PAGE_ADD", "ref_step", "ref_link", "ref_at", "ref_read8", "ref_read16",
             "ref_read32", "ROM_AT8", "ROM_AT16", "ROM_AT32", "ROM_ROW", "ROM_REF", "ROM_PAST8", "ROM_PAST16", "ROM_PAST32", "object_def", "ngp_read8",
             "obj_from_ref", "obj_ref", "obj_addr",
             "ngp_read16", "ngp_read32", "DATA8", "DATA16", "DATA32", "RAM8", "RAM16", "RAM32",
             # the types' records and accesses (types-1): OBJECT(xiz)->Signal is no call
             "OBJECT", "BOBJ", "JOYPAD", "SPRENTRY", "SPRENTRY_ADDRESS", "AS8", "AS16", "AS32", "AT8", "AT16", "AT32"}


def functions(folder):
    """{name: its lines, without the braces around them}."""
    found = {}
    header = Path(folder) / "program.h"
    declared = header.read_text(encoding="utf-8") if header.exists() else ""
    routines, numbered = routine_names.in_header(declared), routine_refs.listed(declared)
    # (ram.c and ram_image.c, tools/ram_variables.py's, have no routine of the program; table_calls.c, table.c's calls
    # of its routines, neither)
    for path in sorted(path for path in Path(folder).glob("*.c")
                       if path.name not in ("table.c", "table_calls.c", "ram.c", "ram_image.c")):
        # (the one-line comments inside the functions, tools/block_comments.py's, are not code: a switch's default
        # with one before its ngp_invalid_jump is still the default's)
        lines = [line for line in routine_names.numbers(routine_refs.restore(path.read_text(encoding="utf-8"), numbered),
                                                        routines).splitlines() if not BLOCK_COMMENT.match(line)]
        at = 0
        while at < len(lines):
            match = DEFINITION.match(lines[at])
            if match and at + 1 < len(lines) and lines[at + 1] == "{":
                end = lines.index("}", at)
                found[match.group(1)] = body = lines[at + 2:end]
                own = set(re.findall(r"(?:u?int(?:8|16|32|64)_t|bool|struct Object|RomRef|RoutineRef) \**(\w+)", match.group(2)))
                for line in body:
                    declared = DECLARED.match(line)
                    if declared:
                        own |= set(re.findall(r"(?:^|,)\s*\*?(\w+)", declared.group(1)))
                OWN_VARIABLES[id(body)] = own
                at = end
            at += 1
    return found


def offset_cases(lines):
    """The targets of a function's switches over an offset into a table of jumps (their default stops with the offset
    plus the table's address): the cases plus that address."""
    for at, line in enumerate(lines):
        match = re.fullmatch(r"(\t+)switch \((\w+)\)", line)
        if not match:
            continue
        indent, value = match.groups()
        inside = lines[at:next(later for later in range(at + 1, len(lines)) if lines[later] == indent + "}")]
        base = next((found.group(1) for found in (re.fullmatch(
            rf"\t+ngp_invalid_jump\({value} \+ 0x([0-9A-F]{{6}})u\);", one) for one in inside) if found), None)
        if base:
            yield from (int(base, 16) + int(one, 16) for text in inside
                        for one in re.findall(rf"^{indent}case 0x([0-9A-F]+)u:", text))


class Game:
    """The cartridge's bytes, which addresses are instructions, and where the labels are."""

    def __init__(self, root):
        sys.path.insert(0, str(root / "tools" / "console"))
        sys.path.insert(0, str(root / "tools"))
        from extract_assets import find_rom
        from tlcs900 import disassembler
        self.image = Path(find_rom(str(root / "rom"))).read_bytes()
        self.dis = disassembler
        space = bytearray(0x1000000)
        space[BASE:BASE + len(self.image)] = self.image
        self.memory = disassembler.FlatMemory(bytes(space), 0xFFFFFF)
        self.code, self.label, self.rows, previous = {}, {}, [], None
        for line in (root / "build" / "asm" / "cartridge_map.tsv").read_text(encoding="utf-8").splitlines():
            words = line.split("\t")
            if line.startswith("#") or not re.fullmatch(r"[0-9A-Fa-f]{6}", words[0]):
                continue
            if words[2] == "code":
                self.code[int(words[0], 16)] = int(words[1])
            # (the label is the one the line is under: only its first line is where it is)
            if words[3] != previous:
                self.label[int(words[0], 16)] = previous = words[3]
            if words[2] != "code":
                self.rows.append((int(words[0], 16), int(words[1]), words[3]))
        self.covered = set()
        for address, length in self.code.items():
            self.covered.update(range(address, address + length))

    def number(self, address, size=4):
        return int.from_bytes(self.image[address - BASE:address - BASE + size], "little")

    def entries(self, base):
        """The targets of the table at 'base': what kind it is, and [(the entry's place, its target)]."""
        found, at = [], base
        if base in self.code:
            # each entry is what the program jumps to: instructions up to a jump that is always taken
            size = None
            while at in self.code:
                start = at
                while at in self.code:
                    instruction = self.dis.decode(self.memory, at)
                    at += instruction.length
                    if instruction.flow != self.dis.FLOW_BRANCH:
                        break
                size = at - start if size is None else size
                if instruction.flow != self.dis.FLOW_JUMP or at - start != size:
                    break
                found.append((start, start))
            return "jumps", found
        for size, kind in ((4, "longs"), (3, "numbers of 3 bytes")):
            at = base
            while at + size <= END and at not in self.covered and (at == base or at not in self.label):
                target = self.number(at, size)
                if target in self.code:
                    found.append((at, target))
                elif target != 0:    # (0 is an entry with nothing)
                    break
                at += size
            if found:
                break
        return kind, found


# a datum's NAME_ADDRESS: the number, or ROM_DATA(array, place in it, number) where the data is C arrays
ADDRESS_DEFINE = r"^#define (\w+)_ADDRESS (?:0x([0-9A-F]+)u|ROM_DATA\(\w+, 0x[0-9A-F]+u, 0x([0-9A-F]+)u\))"


def names_of(header):
    return {name: int(value or array, 16) for name, value, array in re.findall(ADDRESS_DEFINE, header, re.M)}


def table_base(text, names):
    """The address of the table an expression reads a long from, or jumps into; None where there is none."""
    paged = re.search(r"0x([0-9A-F]{2})0000u \| \(uint16_t\)\((?:0x([0-9A-F]+)u)", text)
    if paged:
        return int(paged.group(1), 16) << 16 | int(paged.group(2), 16)
    # (the first of these that names a datum: a pointer's row, script_byte[1], is no table's name)
    for pattern in (r"\bROM_REF\((\w+)\)", r"\b(\w+)_ADDRESS\b", r"\b(\w+)\[", r"\b(?:TABLE32|ROM_AT32)\((\w+),",
                    r"\bROM_ROW\(\w+, (\w+),"):
        named = next((found for found in re.finditer(pattern, text) if found.group(1) in names), None)
        if named:
            return names[named.group(1)]
    numbers = [int(value, 16) for value in NUMBER.findall(text) if value != "FFFFFF"]
    return next((value for value in numbers if BASE <= value < END), None)


def followed(lines, at, variable, names, depth=0):
    """The table 'variable' comes from, with the lines before 'at': the last assignment of it, and what that reads."""
    if depth > 6:
        return None
    for before in range(at - 1, max(-1, at - 60), -1):
        match = re.fullmatch(rf"\t+{re.escape(variable)} (\|?\+?)= (.*);", lines[before])
        if not match:
            continue
        value = match.group(2)
        base = table_base(value, names)
        if base is not None:
            return base
        for other in re.findall(r"(?<![\w.>])\*?[a-z]\w*(?![\w(])", value):
            if other != variable or match.group(1) or depth < 3:
                found = followed(lines, before, other, names, depth + 1)
                if found is not None:
                    return found
        return None
    return None


# what a number handed to one of these calls is; to any other call it is given to others
ARGUMENT_OF = {"AddObjToGblList": "new object", "SetTmr0Callback": "callback"}


def use_of(lines, at, text, address):
    """How the number 'address' of the line 'at' ('text') is used: one of the kinds above."""
    number = rf"0x{address:06X}u"
    stored = re.fullmatch(rf"ngp_write32\((.*), {number}\);", text)
    if stored:
        return "at an offset" if re.search(r" \+ (?:0x[0-9A-F]+|\d+)u\)?$", stored.group(1)) else "routine"
    field = re.fullmatch(rf"{FIELD_STORE} = {number};", text)
    if field:
        return field_kind(field)
    put = re.fullmatch(rf"(\*?\w+) = {number};", text)
    if put is not None:
        return use_of_variable(lines, at, put.group(1))
    return ARGUMENT_OF.get(argument_of(text, number), "other")


def argument_of(text, number):
    """The call that takes 'number' as one of its arguments, whole (tools/use_names.py writes a constant where it is
    used, so a routine handed on is not always put in a variable first), or None."""
    for found in re.finditer(rf"(?<=[(, ]){number}(?=[,)])", text):
        depth = 0
        for at in range(found.start() - 1, -1, -1):
            if text[at] == ")":
                depth += 1
            elif text[at] == "(":
                if depth == 0:
                    called = re.search(r"(\w+)$", text[:at])
                    return called and called.group(1)
                depth -= 1
    return None


def use_of_variable(lines, at, variable):
    """The same, for what the line 'at' puts in 'variable'."""
    if variable in OBJECTS:
        return "routine"
    if not re.fullmatch(r"\*p_\w+|x[a-z]+\d*(?:_\d+)?|passed\d*|t\d+|jump_target\w*|stack_\w+", variable) \
            and variable not in OWN_VARIABLES.get(id(lines), ()):
        return "callback"
    for later in lines[at + 1:at + 12]:
        stored = re.fullmatch(rf"\t+ngp_write32\((.*), {re.escape(variable)}\);", later)
        if stored:
            return "at an offset" if re.search(r" \+ (?:0x[0-9A-F]+|\d+)u\)?$", stored.group(1)) else "routine"
        field = re.fullmatch(rf"\t+{FIELD_STORE} = {re.escape(variable)};", later)
        if field:
            return field_kind(field)
        if re.fullmatch(rf"\t+(?:{'|'.join(map(re.escape, OBJECTS))}) = {re.escape(variable)};", later):
            return "routine"
        called = next((call for call in CALL.findall(later) if call not in NOT_CALLS | hardware.CALLS
                       and not call.startswith(("ngp_", "DATA", "RAM", "TABLE"))), None)
        if called:
            return ARGUMENT_OF.get(called, "given to others")
    return "other"


def times(what, count):
    return f"{what} x{count}" if count > 1 else what


def read_accepted(path):
    """{(the kind, what, where): its reason} of the accepted list. Exits with 2 where it is wrong."""
    found, wrong = {}, []
    for at, line in enumerate(path.read_text(encoding="ascii").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 4 or not all(parts) or parts[3] == "?":
            wrong.append(f"{path.name}:{at}: not whole, or with no reason: {line[:100]}")
        elif tuple(parts[:3]) in found:
            wrong.append(f"{path.name}:{at}: there twice: {line[:100]}")
        else:
            found[tuple(parts[:3])] = parts[3]
    if wrong:
        print("\n".join(wrong))
        raise SystemExit(2)
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--accepted", type=Path, default=ROOT / "tools" / "code_targets_accepted.txt")
    parser.add_argument("--found", type=Path, help="writes what is found, in the accepted list's form")
    parser.add_argument("--list", action="store_true", help="every missing address, not the first 12 of each kind")
    args = parser.parse_args()
    items = []    # (the kind, what, where) of each thing found
    game, code = Game(args.root), functions(args.folder)
    if not code:
        raise SystemExit(f"no functions in {args.folder}")
    names = names_of(rom_refs.header_text(args.folder))
    WIDE_FIELDS.update(re.findall(r"^\s+(?:u?int32_t|RomRef) (\w+);", (args.folder / "program.h").read_text(encoding="utf-8"), re.M))
    ZERO_FIELDS.update((struct.upper(), field) for struct, field in re.findall(
        r"^struct (\w+)\r?\n\{\r?\n\t(?:u?int32_t|RomRef) (\w+);", (args.folder / "program.h").read_text(encoding="utf-8"), re.M))
    table = {int(value, 16) for value in re.findall(r"\{ 0x([0-9A-F]{6})u, (?!NULL\b)\w+ \}",
                                                    (args.folder / "table.c").read_text(encoding="utf-8"))}
    cases = {int(value, 16) for lines in code.values() for line in lines
             for value in re.findall(r"^\t+case 0x([0-9A-F]{6})u:", line)}
    cases |= {address for lines in code.values() for address in offset_cases(lines)}
    most = None if args.list else 12

    # 1. the numbers
    kinds = defaultdict(lambda: defaultdict(list))
    used, read_tables = Counter(), {}
    for name, lines in code.items():
        for at, line in enumerate(lines):
            text = line.strip()
            if text.startswith(("case ", "/*", "//")) or re.match(r"\* ", text):
                continue
            text = PLACES.sub("", text)
            for value in NUMBER.findall(text):
                address = int(value, 16)
                if address not in game.code and address < BIOS:
                    continue
                kind = use_of(lines, at, text, address)
                if address >= BIOS:
                    if kind not in ("routine", "new object"):
                        continue
                    kind += " (the BIOS's)"
                used[kind] += 1
                if address not in table and (address not in cases or kind in ("routine", "new object")):
                    kinds[kind][address].append(f"{name}: {text}"
                                                + (" (a case of a switch)" if address in cases else ""))
            stored = re.fullmatch(rf"(?:ngp_write32\((.*?), |(?:{'|'.join(map(re.escape, OBJECTS))}) = )(.*?)\)?;", text)
            put = re.fullmatch(r"(\w+) = (.*(?:ngp_read32|ref_read32|DATA32|TABLE32|ROM_AT32|ROM_ROW)\(.*);", text)
            if stored and not re.search(r" \+ (?:0x[0-9A-F]+|\d+)u\)?$", stored.group(1) or ""):
                value = stored.group(2)
            elif put and use_of_variable(lines, at, put.group(1)) == "new object":
                value = put.group(2)
            else:
                continue
            base = followed(lines, at, value, names) if re.fullmatch(r"\*?\w+", value) else \
                table_base(value, names) if re.search(r"ngp_read32|ref_read32|DATA32|TABLE32|ROM_AT32|ROM_ROW|\w\[", value) else None
            if base is None or base in game.code:
                continue
            found = game.entries(base)[1]
            if found:
                read_tables[base] = (name, len(found), sorted({target for _, target in found} - table))
    print(f"{args.folder.name}: {len(code)} functions, {len(table)} in the code table, {len(cases)} cases, "
          f"{len(game.code)} instructions")
    items += [("count", str(len(code)), "functions"), ("count", str(len(table)), "addresses in the code table"),
              ("count", str(len(cases)), "cases"), ("count", str(len(game.code)), "instructions")]
    faults = {address for kind in FAULTS for address in kinds[kind]}
    order = ["routine", "new object", "callback", "at an offset", "routine (the BIOS's)", "new object (the BIOS's)",
             "given to others", "other"]
    for kind in order:
        found = kinds[kind] if kind in FAULTS else {address: kinds[kind][address] for address in kinds[kind]
                                                    if address not in faults}
        for address, where in found.items():
            items += [(f"number ({kind})", f"{address:06X}", times(function, count))
                      for function, count in Counter(one.split(":")[0] for one in where).items()]
        if kind not in NOT_COUNTED:
            items.append(("count", str(used[kind]), f"numbers ({kind})"))
        print(f"1. {kind}: {used[kind]} uses, {len(found)} addresses the C does not have"
              + ("" if kind in FAULTS else " (and none of those)"))
        for address, where in sorted(found.items())[:most]:
            print(f"     {address:06X}  {where[0][:110]}"
                  + (f"  (and {len(where) - 1} more)" if len(where) > 1 else ""))
    from_tables = {target for one in read_tables.values() for target in one[2]}
    for base, (name, size, lost) in sorted(read_tables.items()):
        items += [("routines' table", f"{target:06X}", f"{base:06X} {name}") for target in lost]
        items.append(("count", str(size), f"routines in the table at {base:06X}"))
        print(f"1. routines' tables: {name}: {base:06X}, {size} routines, {len(lost)} the C does not have "
              + " ".join(f"{target:06X}" for target in lost[:most]))

    # 2. the switches
    counts, lacking, not_followed, unseen = Counter(), {}, [], Counter()
    for name, lines in code.items():
        for at, line in enumerate(lines):
            match = re.fullmatch(r"(\t+)switch \((.*)\)", line)
            if not match:
                continue
            indent, value = match.groups()
            end = next(later for later in range(at + 1, len(lines)) if lines[later] == indent + "}")
            inside = lines[at:end]
            stop = next((found.group(1) for found in (re.fullmatch(r"\t+ngp_invalid_jump\((.*)\);", one)
                                                      for one in inside) if found), None)
            has = {int(one, 16) for text in inside for one in re.findall(rf"^{indent}case 0x([0-9A-F]+)u:", text)}
            offset = re.fullmatch(re.escape(value) + r" \+ 0x([0-9A-F]{6})u", stop or "")
            if offset:
                # (a switch over the offset: its cases are the targets less the base)
                base = int(offset.group(1), 16)
                has = {base + one for one in has}
            elif not has & (set(game.code) | {one for one in has if one >= BIOS}):
                continue
            elif re.fullmatch(r"\w+", value):
                base = followed(lines, at, value, names)
            else:
                base = table_base(value, names)
            counts["switches"] += 1
            counts["of them with no stop in their default"] += stop is None
            kind, found = game.entries(base) if base is not None else (None, [])
            if not {target for _, target in found} & has and re.fullmatch(r"\w+", value):
                # (the variable, or the one its 24 bits are, is one of the numbers put in
                # it: anywhere in the function, since a loop may set it below the switch)
                variables = {value} | {one.group(1) for one in (re.fullmatch(rf"	+{value} = (\w+) & 0xFFFFFFu;", one)
                                                                for one in lines[:at]) if one}
                numbers = {int(one, 16) for text in lines
                           for one in re.findall(r"^	+(?:%s) = 0x([0-9A-F]{6})u;" % "|".join(variables), text)}
                kind, found = "numbers", [(0, one) for one in sorted(numbers & set(game.code))]
                base = found[0][1] if found else base
            if not {target for _, target in found} & has:
                set_at = next((one.strip() for one in reversed(lines[:at]) if f"\t{value} = " in one), value)
                not_followed.append(f"{name}: {set_at}" + (f" ({base:06X})" if base is not None else ""))
                unseen[" ".join(f"{one:06X}" for one in sorted(has)), name] += 1
                continue
            counts[f"tables of {kind}"] += 1
            counts["entries"] += len(found)
            lost = {target for _, target in found} - has
            if lost:
                names_in, _, _, before = lacking.get(base, ([], kind, len(found), set()))
                lacking[base] = (names_in + [name], kind, len(found), before | lost)
    for base, (names_in, kind, size, lost) in lacking.items():
        lost = sorted(lost)
        print(f"2. {', '.join(names_in)}: the table at {base:06X} ({size} {kind}) has {len(lost)} targets "
              "with no case: "
              + " ".join(f"{target:06X}" for target in lost[:most]) + (" ..." if most and len(lost) > most else ""))
        items += [("switch's table", f"{target:06X}", f"{base:06X} {' '.join(sorted(set(names_in)))}")
                  for target in lost]
    items += [("not followed", has, times(name, count)) for (has, name), count in unseen.items()]
    items += [("count", str(count), what) for what, count in counts.items()]
    for text in not_followed:
        print(f"2. not followed: {text[:120]}")
    lost = len(set().union(*(one[3] for one in lacking.values())))
    print("2. " + ", ".join(f"{count} {what}" for what, count in counts.items())
          + f"; {len(lacking)} tables with {lost} different targets that have no case, "
          f"{len(not_followed)} switches not followed")

    # 3. the data
    starts = {int(value, 16) for value in re.findall(r"^([0-9A-F]{6})\s+func\b",
                                                     (args.root / "symbols.txt").read_text(encoding="utf-8"), re.M)}
    longs, under = 0, (defaultdict(set), defaultdict(set))
    for start, length, label in game.rows:
        size = 3 if length == 3 else 4
        for at in range(start, start + length - size + 1, 4):
            target = game.number(at, size)
            if target in game.code:
                longs += 1
                if target not in table and target not in cases:
                    under[target in starts][label].add(target)
    items.append(("count", str(longs), "longs of the data that are an instruction's address"))
    items += [("data", f"{target:06X}", label) for group in under for label, targets in group.items()
              for target in targets]
    print(f"3. {longs} longs of the data are an instruction's address. Not in the code table and no case:")
    for found, what in ((under[1], "where a function starts"), (under[0], "inside one")):
        print(f"3. {len(set().union(*found.values()))} {what}, under {len(found)} labels")
        for label, targets in sorted(found.items(), key=lambda item: -len(item[1]))[:most]:
            print(f"     {label}: " + " ".join(f"{target:06X}" for target in sorted(targets)[:most]))

    # 4. the places with no target
    stops = []
    for name, lines in code.items():
        for at, line in enumerate(lines):
            text = line.strip()
            if "ngp_unknown_call(" in text \
                    or text.startswith("ngp_invalid_jump(") and lines[at - 1].strip() != "default:":
                stops.append(f"{name}: {text}")
    items += [("no target", times(text.split(": ", 1)[1], count), text.split(":")[0])
              for text, count in Counter(stops).items()]
    for text in stops:
        print(f"4. {text[:150]}")
    print(f"4. {len(stops)} places with no target")

    routines = {address for kind in ("routine", "new object") for address in kinds[kind]}
    print(f"missing: {len(routines)} routines and new objects of the cartridge ({len(kinds['routine'])} and "
          f"{len(kinds['new object'])}), {len(from_tables)} of the routines' tables, "
          f"{len(kinds['callback'])} callbacks, {lost} of the switches' tables")

    # what was found, against the accepted list
    if len(set(items)) != len(items):
        raise RuntimeError(f"found twice: {[item for item, count in Counter(items).items() if count > 1]}")
    accepted = read_accepted(args.accepted) if args.accepted.exists() else {}
    if args.found:
        args.found.write_text("".join(" | ".join((*item, accepted.get(item, "?"))) + "\n" for item in items),
                              encoding="ascii", newline="\n")
    new, gone = [item for item in items if item not in accepted], [item for item in accepted if item not in set(items)]
    # a number the C now writes by its label's name (decompile_program.py's DATA_NAMES: names_printed.txt), in the same
    # function and of the same value, is gone because it is named, which is no failure
    named = named_values(args.folder)
    now_named = [item for item in gone if item[0] == "number (other)"
                 and int(item[1], 16) in named.get(item[2].split(" x")[0], set())]
    gone = [item for item in gone if item not in now_named]
    for what, found in (("not accepted", new), ("accepted, and gone", gone), ("accepted, and named now", now_named)):
        for item in found:
            print(f"{what}: " + " | ".join(item))
    print(f"accepted: {len(items) - len(new)} of the {len(items)} things found; {len(new)} not accepted, "
          f"{len(gone)} accepted and gone, {len(now_named)} named now")
    return 1 if new or gone else 0


def named_values(folder):
    """{function: {value}} of the constants the C writes by their labels' names (names_printed.txt: FUNCTION INSTRUCTION
    LABEL OFFSET PART BITS, with program.h's '#define LABEL_ADDRESS 0x...u'); empty with no such file."""
    path = folder / "names_printed.txt"
    if not path.exists():
        return {}
    addresses = {name: int(value or array, 16) for name, value, array in
                 re.findall(ADDRESS_DEFINE.replace("0x([0-9A-F]+)u|", "0x([0-9A-F]+)u|") + "$", rom_refs.header_text(folder), re.M)}
    parts = {"whole": lambda target: target, "low": lambda target: target & 0xFFFF,
             "high": lambda target: target >> 16, "page": lambda target: target & 0xFFFF0000}
    found = {}
    for line in path.read_text(encoding="ascii").splitlines():
        words = line.split()
        if len(words) == 6 and not line.startswith("#") and words[2] in addresses:
            target = (addresses[words[2]] + int(words[3])) & 0xFFFFFFFF
            found.setdefault(words[0], set()).add(parts[words[4]](target))
    return found


if __name__ == "__main__":
    sys.exit(main())
