"""
Name:        jump_defaults.py
Description: the defaults of the switches over a table of the game's jumps taken off where the value ranges prove the
             index reaches only entries the switch has a case for
Version:     0.1.0
Created:     17-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/page_links.py calls it with the value ranges it works out (one analysis for both). The generator writes a jump
through a table of the cartridge as a switch on the routine the table gives, with a default that stops the program
with the address the original would have jumped to (core emit.CHECKED_JUMPS):

  jump_target = ROM_AT32(GModePtrs_HUD, (int8_t)((game_mode) * 4u) / 4u) & 0xFFFFFFu;
  switch (routine_of(jump_target))
  {
  case ..._ROUTINE: ...
  default:
      ngp_invalid_jump(jump_target);
  }

The static analysis (decompile_program.TABLE_JUMPS) bounds the index where the instructions before the read do; this
pass asks tools/value_ranges.py, which follows the whole program (a RAM variable or a field by everything stored in
it, a byte of a table by what the cartridge holds there, a loop's counter turn by turn). Where every index the read can
have is a whole entry of the cartridge's bytes whose address is a routine the switch has a case for, the default
is a jump the game cannot make and goes, as it goes for a register that holds a constant (CLOSED_SWITCHES). An entry
of 0 or FFFFFFFFh (no target: the original would jump there), or a byte outside the cartridge, keeps it; so does a
switch that ends a function that returns a value (each case returns, and without the default the function's C would
run off its end: StartActClear).

The reads it knows (the forms the writer gives a long of a table, T's address from rom_refs.h):

  ROM_AT32(T, i)                  T + 4 * i
  T[i], T an array of longs       T + 4 * i   (rom_arrays.py's read, T declared RomRef, uint32_t or int32_t)
  ROM_ROW(ROMLONG, T, i)->Value   T + 4 * i
  TABLE32(T, offset)              T + offset
  ref_u32 / ref_read32 (ROM_REF(T) + offset), and (ref_step(ROM_REF(T), offset))   T + offset

OUT/jump_defaults.txt lists every such switch and why its default went or stayed.
"""
import re
from collections import namedtuple

import value_ranges

READS = {"ROM_AT32": 4, "TABLE32": 1, "ref_u32": 1, "ref_read32": 1}
Site = namedtuple("Site", "function index scale table default stop cases ends")
BASE = 0x200000


def routine_addresses(header):
    """{NAME: address} of the routines program.h numbers (NAME_ROUTINE, /* ADDRESS */)"""
    return {name: int(address, 16) for name, address in
            re.findall(r"^\t(\w+)_ROUTINE,\s*/\* ([0-9A-F]{6}) \*/", header, re.M)}


def long_arrays(rom_data_h):
    """The names rom_data.h declares arrays of longs (rom_arrays.py's tables read as T[i])"""
    return set(re.findall(r"^extern const (?:RomRef|uint32_t|int32_t) (\w+)\[", rom_data_h, re.M))


def read_of(node, addresses, longs=frozenset()):
    """(T, index node, scale) of a read of a table's long, or None"""
    node = value_ranges.unparen(node)
    if node.kind == "binary" and node.op == "&":
        node = value_ranges.unparen(node.kids[0])
    if node.kind == "index":
        table = value_ranges.unparen(node.kids[0])
        if table.kind == "id" and table.op in longs and table.op in addresses:
            return table.op, node.kids[1], 4
        return None
    if node.kind == "member" and node.op == "Value":
        inner = value_ranges.unparen(node.kids[0])
        if inner.kind == "call" and inner.kids[0].kind == "id" and inner.kids[0].op == "ROM_ROW" and \
                len(inner.kids) == 4 and inner.kids[1].kind == "id" and inner.kids[1].op == "ROMLONG" and \
                inner.kids[2].kind == "id" and inner.kids[2].op in addresses:
            return inner.kids[2].op, inner.kids[3], 4
        return None
    if node.kind != "call" or node.kids[0].kind != "id" or node.kids[0].op not in READS or len(node.kids) < 2:
        return None
    name = node.kids[0].op
    if name in ("ROM_AT32", "TABLE32"):
        if len(node.kids) != 3 or node.kids[1].kind != "id" or node.kids[1].op not in addresses:
            return None
        return node.kids[1].op, node.kids[2], READS[name]
    if len(node.kids) != 2:
        return None
    ref = value_ranges.unparen(node.kids[1])
    if ref.kind == "binary" and ref.op == "+":
        sides = [value_ranges.unparen(kid) for kid in ref.kids]
    elif ref.kind == "call" and ref.kids[0].kind == "id" and ref.kids[0].op == "ref_step" and len(ref.kids) == 3:
        sides = [value_ranges.unparen(ref.kids[1]), ref.kids[2]]
    else:
        return None
    for at, side in enumerate(sides):
        if side.kind == "call" and side.kids[0].kind == "id" and side.kids[0].op == "ROM_REF" and len(side.kids) == 2 \
                and side.kids[1].kind == "id" and side.kids[1].op in addresses:
            return side.kids[1].op, sides[1 - at], 1
    return None


def sites(functions, texts, addresses, longs=frozenset()):
    """[Site] of the switches on routine_of(v) whose v was set right before from a table's long, with a default that
    stops; and the rows of the ones that are no such switch"""
    found = []
    for function in functions:
        text = texts[function.path]
        body = function.body
        for at, (what, node) in enumerate(body):
            if what != "test":
                continue
            subject = value_ranges.unparen(node)
            if subject.kind != "call" or subject.kids[0].kind != "id" or subject.kids[0].op != "routine_of" or \
                    len(subject.kids) != 2 or value_ranges.unparen(subject.kids[1]).kind != "id":
                continue
            if not re.match(r"\s*switch \($", text[text.rfind("\n", 0, node.start) + 1:node.start]):
                continue
            variable = value_ranges.unparen(subject.kids[1]).op
            setting = body[at - 1][1] if at and body[at - 1][0] == "expression" else None
            if setting is None or setting.kind != "assign" or setting.op != "=" or \
                    value_ranges.unparen(setting.kids[0]).kind != "id" or \
                    value_ranges.unparen(setting.kids[0]).op != variable:
                continue
            read = read_of(setting.kids[1], addresses, longs)
            if read is None:
                continue
            # (the switch's braces, its cases and its default's two lines)
            opening = text.index("{", node.end)
            depth, close = 0, opening
            while True:
                depth += {"{": 1, "}": -1}.get(text[close], 0)
                if not depth:
                    break
                close += 1
            inside = text[opening:close]
            stop = re.search(r"\n(\t+)default:\n\1\tngp_invalid_jump\(" + variable + r"\);\n(?=\t*$)", inside)
            if stop is None:
                continue
            if inside.count("default:") != 1:
                continue
            cases = re.findall(r"\n\t+case (\w+)_ROUTINE:", inside)
            # (the switch ends a function that returns a value: without the default its C would run off the end)
            ends = not re.match(r"(?:void|static void)\b", text[function.header[0]:function.header[1]]) and \
                re.match(r"\s*\n}", text[close + 1:]) is not None
            found.append(Site(function, read[1], read[2], read[0], (opening + stop.start() + 1, opening + stop.end()),
                              stop.group(0).strip(), frozenset(cases), ends))
    return found


def aligned(node):
    """Whether the value of 'node' is a multiple of 4 by its form: a product by a multiple of 4 or a shift by 2 or more,
    through casts (to 8 bits or wider: a multiple of 4 stays one) and parentheses"""
    node = value_ranges.unparen(node)
    while node.kind == "cast":
        node = value_ranges.unparen(node.kids[0])
    if node.kind != "binary":
        return False
    numbers = [value_ranges.number_of(value_ranges.unparen(kid)) for kid in node.kids]
    if node.op == "*":
        return any(number is not None and number % 4 == 0 for number in numbers)
    if node.op == "<<":
        return numbers[1] is not None and numbers[1] >= 2
    return False


def close(found, ranges, addresses, routines, image):
    """{path: [(first, past, "")]} of the defaults that go, and the rows of OUT/jump_defaults.txt"""
    by_address = {address: name for name, address in routines.items()}
    edits, rows = {}, []
    for site in found:
        index = ranges.range_of(site.index)
        why = None
        if site.ends:
            why = "the switch ends a function that returns a value: without the default, its C would run off its end"
        elif index is None:
            why = "the index's range is not known"
        elif index[0] < 0 or (index[1] - index[0]) * site.scale > 0x1000:
            why = f"the index can be {index[0]:X}h-{index[1]:X}h"
        elif site.scale == 1 and not (index[0] == index[1] or aligned(site.index)):
            why = f"the offset can be {index[0]:X}h-{index[1]:X}h, and is not a number of whole entries by its form"
        else:
            missing = []
            for number in range(index[0], index[1] + 1):
                place = addresses[site.table] + site.scale * number
                if site.scale == 1 and number % 4:
                    continue              # (aligned: a number of whole entries by its form)
                if not BASE <= place <= BASE + len(image) - 4:
                    missing.append(f"{place:06X} is outside the cartridge")
                    break
                entry = int.from_bytes(image[place - BASE:place - BASE + 4], "little")
                name = by_address.get(entry & 0xFFFFFF)
                if entry in (0, 0xFFFFFFFF) or name not in site.cases:
                    missing.append(f"entry {number:X}h is {entry:08X}"
                                   + (f" ({name}, no case)" if name else ""))
            if missing:
                why = "; ".join(missing[:3])
            else:
                why = None
                rows.append(f"{site.function.path.name}\t{site.function.name}\tclosed\t{site.table} "
                            f"by {index[0]:X}h-{index[1]:X}h: every entry is a case")
                edits.setdefault(site.function.path, []).append((site.default[0], site.default[1], ""))
                continue
        rows.append(f"{site.function.path.name}\t{site.function.name}\tkept\t{site.table}: {why}")
    return edits, rows
