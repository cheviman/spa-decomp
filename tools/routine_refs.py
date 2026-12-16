"""
Name:        routine_refs.py
Description: batch 12 of the typed C: every routine the program reaches by address has a number in one list, its row in
             table.c's ngp_game_code. A field or a variable that keeps a routine is written ROUTINE(Name), a switch on
             one is over routine_of() with a case a number, and a jump into a table of jumps is a switch over the offset
Version:     0.2.0
Created:     14-12-2026
Modified:    16-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The generator's last pass over the written C (tools/decompile_program.py, after object_pointers.apply), so what it reads
is the C as the other passes leave it. What the PC's build stores is the Pocket's address, as before (the RAM and its
hash are the same); a build with NGP_ROUTINE_NUMBERS (the Game Gear's) stores the number. What it writes:
  - program.h: the list (enum, NO_ROUTINE first, by address), ROUTINE(name) and routine_of() for both builds; the
    NAME_ADDRESS of a routine only where the C still needs the address itself (a table of jumps' base, a place it
    stops with)
  - table.c: ngp_game_code with a row for each number (no function where the routine is only ever switched on: a call
    of it by address stops as before), and the PC's routine_stored() and routine_of() over it; the BIOS's tables of
    routines (the vectors, the system calls) as the numbers of their rows (code_tables)
restore() gives a file as it was, for the tools that read the C's numbers (tools/check_code_targets.py).
"""
import re
from collections import Counter
from pathlib import Path

import routine_names

BLOCK = "/* the routines the program reaches by address (tools/routine_refs.py), each with a number: its row in table.c's"
# a comment or a string, left as it is, or a routine's address by name, with what stands before and after it
TOKEN = re.compile(r'(/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\\n])*")|\b(\w+)_ADDRESS\b', re.S)
# the calls whose argument is the address itself: a place the program stops with, or a read of the bytes there
ADDRESS_CALLS = re.compile(r"\b(?:ngp_invalid_jump|ngp_unknown_call|ngp_swi|ngp_trace_function|ngp_read\w*|data\w*|"
                           r"DATA\w*|RAM\w*)\($")
VALUE_END = re.compile(r"\s*(?:[;),?:]|\|\||&&|==|!=)")     # what follows a value on its own
SWITCH = re.compile(r"(\t+)switch \((.*)\)")
ENTRY = re.compile(r"\t\{ 0x([0-9A-F]{6})u, (\w+) \},")
LISTED = re.compile(r"^\t(\w+)_ROUTINE,\s*/\* ([0-9A-F]{6}) \*/$", re.M)


def listed(header):
    """{name: address} of program.h's list of routines (empty: it has none)."""
    return {name: int(address, 16) for name, address in LISTED.findall(header)}


def restore(text, routines):
    """'text' with the routines of 'routines' (listed's) as their numbers again (ROUTINE(), NAME_ROUTINE and
    routine_address(NAME_ROUTINE)), and the switches as they were."""
    if not routines:
        return text
    text = re.sub(r"\bswitch \(routine_of\((.*)\)\)$", r"switch (\1)", text, flags=re.M)
    text = re.sub(r"\bROUTINE\((\w+)\)", lambda m: f"0x{routines[m.group(1)]:06X}u", text)
    text = re.sub(r"\broutine_address\((\w+)_ROUTINE\)",
                  lambda m: f"0x{routines[m.group(1)]:06X}u" if m.group(1) in routines else m.group(0), text)
    return re.sub(r"\b(\w+)_ROUTINE\b",
                  lambda m: f"0x{routines[m.group(1)]:06X}u" if m.group(1) in routines else m.group(0), text)


class Routines:
    """The program's routines: the symbols' and table.c's."""

    def __init__(self, header, table, symbols):
        labels = routine_names.labels(symbols)
        # (a NAME_ADDRESS that program.h defines for a routine of that name)
        self.named = {name: int(value, 16) for name, value in re.findall(r"^#define (\w+)_ADDRESS 0x([0-9A-F]+)u", header, re.M)
                      if labels.get(int(value, 16)) == name}
        self.rows = {}              # address -> the function table.c's row has
        self.names = {}             # address -> the routine's name in the list
        for value, function in ENTRY.findall(table):
            address = int(value, 16)
            self.rows[address] = function
            name = labels.get(address)
            if name is None:
                # (no routine of the symbols starts there: a copy of one in the RAM, or a name only table.c has)
                name = f"{function}_COPY" if address < 0x200000 else function
            self.names[address] = name
        self.used = set()           # the addresses the C keeps or switches on

    def number(self, address, name):
        """The list's name of the routine at 'address', which the C uses."""
        self.used.add(address)
        return self.names.setdefault(address, name)


def case_address(label, routines):
    """The routine a case's label is, or None."""
    named = re.fullmatch(r"(\w+)_ADDRESS", label)
    if named:
        return routines.named.get(named.group(1))
    number = re.fullmatch(r"0x([0-9A-F]{6})u", label)
    return int(number.group(1), 16) if number and int(number.group(1), 16) in routines.rows else None


def switches(lines, routines, where, counts):
    """Writes the switches on routines' addresses, in 'lines' (changed in place)."""
    for at, line in enumerate(lines):
        match = SWITCH.fullmatch(line)
        if not match:
            continue
        indent, subject = match.groups()
        end = next(later for later in range(at + 1, len(lines)) if lines[later] == indent + "}")
        cases = [(number, found.group(1)) for number, found in
                 ((number, re.fullmatch(indent + r"case (.+):", lines[number])) for number in range(at + 1, end)) if found]
        addresses = [case_address(label, routines) for _, label in cases]
        if not any(address is not None for address in addresses):
            continue
        if any(address is None for address in addresses):
            raise SystemExit(f"routine_refs: {where}: switch ({subject}) has cases that are routines and others that "
                             f"are not: {[label for _, label in cases]}")
        computed = None
        if re.fullmatch(r"jump_target\w*", subject):
            for before in range(at - 1, max(-1, at - 12), -1):
                assigned = re.fullmatch(rf"(\t+){subject} = (.*);", lines[before])
                if assigned:
                    computed = re.fullmatch(r"\((\w+)_ADDRESS \+ (.+)\) & 0xFFFFFFu", assigned.group(2))
                    break
        if computed and computed.group(1) in routines.named:
            # (a jump into a table of jumps: the offset is what there is to switch on)
            base, offset = computed.group(1), computed.group(2)
            lines[before] = f"{assigned.group(1)}{subject} = {offset};"
            for number in range(before + 1, end):
                text = lines[number].strip()
                if number == at or not re.search(rf"\b{subject}\b", text):
                    continue
                if text != f"ngp_invalid_jump({subject});":
                    raise SystemExit(f"routine_refs: {where}: {subject} is used besides the switch over a table of "
                                     f"jumps: {text}")
                # (a jump no case takes: to the table's address and the offset, the table by its row)
                table_row = routines.number(routines.named[base], base)
                lines[number] = lines[number].replace(f"({subject});", f"({subject} + routine_address({table_row}_ROUTINE));")
            for (number, _), address in zip(cases, addresses):
                difference = address - routines.named[base]
                if difference < 0:
                    raise SystemExit(f"routine_refs: {where}: a case before its table of jumps {base}")
                lines[number] = f"{indent}case 0x{difference:X}u:"
            counts["switches over a table of jumps' offset"] += 1
            continue
        lines[at] = f"{indent}switch (routine_of({subject}))"
        for (number, label), address in zip(cases, addresses):
            name = routines.number(address, label.removesuffix("_ADDRESS"))
            lines[number] = f"{indent}case {name}_ROUTINE:"
        counts["switches over a routine's number"] += 1


def stored(text, routines, counts):
    """'text' with each routine's address that is a value on its own as ROUTINE(Name)."""
    def one(match):
        if match.group(1) or match.group(2) not in routines.named:
            return match.group(0)
        line_start = text.rfind("\n", 0, match.start()) + 1
        before = text[line_start:match.start()].rstrip()
        if not re.search(r"(?:[=(,?:]|\breturn)$", before) or not VALUE_END.match(text, match.end()) \
                or ADDRESS_CALLS.search(before):
            counts["left as an address"] += 1
            return match.group(0)
        counts["kept as ROUTINE()"] += 1
        return f"ROUTINE({routines.number(routines.named[match.group(2)], match.group(2))})"
    return TOKEN.sub(one, text)


STOPS = re.compile(r"\b(?:ngp_invalid_jump|ngp_unknown_call)\(")


def stopped(text, routines, counts):
    """'text' with each routine's address in a place the program stops with (a jump no case takes, a call of something
    that is no routine: the address it went to, which is reported) as routine_address(Name_ROUTINE): its row's."""
    done, position = [], 0
    for match in STOPS.finditer(text):
        if match.start() < position:
            continue
        depth, end = 1, match.end()
        while depth:
            depth += {"(": 1, ")": -1}.get(text[end], 0)
            end += 1

        def one(found):
            if found.group(1) or found.group(2) not in routines.named:
                return found.group(0)
            counts["addresses stopped at as routine_address()"] += 1
            counts["left as an address"] -= 1
            return f"routine_address({routines.number(routines.named[found.group(2)], found.group(2))}_ROUTINE)"
        done += [text[position:match.end()], TOKEN.sub(one, text[match.end():end])]
        position = end
    return "".join(done + [text[position:]])


def declarations(routines, order):
    """program.h's lines of the list and of what reads it."""
    lines = [BLOCK,
             "   ngp_game_code, by address. ROUTINE(name) is what a field or a variable keeps of one, and routine_of() the",
             "   number of what is kept (NO_ROUTINE: none). The PC's build keeps the Pocket's address, so its RAM is the",
             "   Pocket's; a build with NGP_ROUTINE_NUMBERS keeps the number */",
             "enum", "{", "\tNO_ROUTINE,"]
    lines += [f"\t{routines.names[address]}_ROUTINE,".ljust(48) + f" /* {address:06X} */" for address in order]
    lines += ["\tROUTINE_COUNT", "};",
              "uint32_t routine_address(unsigned number);     /* the Pocket's address of a routine, in both builds */",
              "#ifdef NGP_ROUTINE_NUMBERS",
              "#define ROUTINE(name) ((uint32_t)name##_ROUTINE)",
              "#define routine_of(stored) ((unsigned)(uint16_t)(stored))",
              "#else",
              "uint32_t routine_stored(unsigned number);      /* the Pocket's address of a routine, and back */",
              "unsigned routine_of(uint32_t stored);",
              "#define ROUTINE(name) routine_stored(name##_ROUTINE)",
              "#endif"]
    return lines


CONVERSIONS = """_Static_assert(sizeof ngp_game_code / sizeof ngp_game_code[0] == ROUTINE_COUNT, "a row for each number");

/* the Pocket's address of a routine by its number, in both builds: where a jump that no case of a table of jumps takes
   would go (the table's address and the offset) */
uint32_t routine_address(unsigned number)
{
	return ngp_game_code[number].address;
}

#ifndef NGP_ROUTINE_NUMBERS
/* the Pocket's address of a routine, which is what a field or a variable keeps of it */
uint32_t routine_stored(unsigned number)
{
	return ngp_game_code[number].address;
}

/* (the rows are by address, and the top byte of what is kept is not part of it) */
unsigned routine_of(uint32_t stored)
{
	unsigned low = 1, high = ROUTINE_COUNT;

	stored &= 0xFFFFFFu;
	while (low < high)
	{
		const unsigned middle = (low + high) / 2;
		if (ngp_game_code[middle].address < stored)
			low = middle + 1;
		else
			high = middle;
	}
	return low < ROUTINE_COUNT && ngp_game_code[low].address == stored ? low : NO_ROUTINE;
}
#endif
"""


CODE_TABLE = re.compile(r"^static const uint32_t (\w+)_values\[(\d+)\] =\n\{\n((?:\t\w+_ADDRESS,\s+/\* \+[0-9A-F]+ \*/\n)+)\};\n",
                        re.M)
CODE_TABLE_ROW = re.compile(r'^(\t\{ "(\w+)", 0x[0-9A-F]{6}u, 4, \d+, )\2_values( \},)$', re.M)


def code_tables(table, header, symbols, routines, counts):
    """table.c's text with the BIOS's tables of routines (decompile_program.py's bios_table_lines: an element each a
    routine's or a code label's NAME_ADDRESS) as the routines' numbers, NAME_routines[]: each is a row of ngp_game_code
    (with no function where the C has none: a BIOS entry nothing of the program runs), whose address the runtime puts in
    the table's bytes (ngp_code_table's routines). A table with another value stays as it is."""
    declared = {name: int(value, 16) for name, value in re.findall(r"^#define (\w+)_ADDRESS 0x([0-9A-F]+)u", header, re.M)}
    code = {}
    for line in Path(symbols).read_text(encoding="utf-8").splitlines():
        words = line.partition("#")[0].split()
        if len(words) >= 3 and words[1] in ("func", "code") and re.fullmatch(r"[0-9A-F]{6}", words[0]):
            code.setdefault(words[2], int(words[0], 16))
    done = set()

    def one(match):
        name, count, body = match.groups()
        elements = re.findall(r"^\t(\w+)_ADDRESS,\s+(/\* \+[0-9A-F]+ \*/)$", body, re.M)
        if any(code.get(label) is None or declared.get(label) != code[label] for label, _ in elements):
            return match.group(0)
        lines = [f"static const uint16_t {name}_routines[{count}] =", "{"]
        for label, comment in elements:
            lines.append(f"\t{routines.number(code[label], label)}_ROUTINE,    {comment}")
        counts["routines in the BIOS's tables"] += len(elements)
        done.add(name)
        return "\n".join(lines + ["};", ""])

    table = CODE_TABLE.sub(one, table)
    table = CODE_TABLE_ROW.sub(lambda m: f"{m.group(1)}NULL, {m.group(2)}_routines{m.group(3)}" if m.group(2) in done
                               else m.group(0), table)
    if len(re.findall(r"\b(\w+)_routines\b", table)) != 2 * len(done):
        raise SystemExit(f"routine_refs: table.c's registry has not the BIOS's tables {sorted(done)} once each")
    return table


def apply(out, symbols):
    """Rewrites the C of 'out' (its .c files, program.h and table.c) with the routines by number; the log's line."""
    header = (out / "program.h").read_text(encoding="utf-8")
    table = (out / "table.c").read_text(encoding="utf-8")
    routines, counts = Routines(header, table, symbols), Counter()
    texts = {}
    for path in sorted(out.glob("*.c")):
        if path.name in ("table.c", "ram.c", "ram_image.c"):
            continue
        lines = path.read_text(encoding="utf-8").split("\n")
        switches(lines, routines, path.name, counts)
        texts[path] = stopped(stored("\n".join(lines), routines, counts), routines, counts)
    table = code_tables(table, header, symbols, routines, counts)
    order = sorted(set(routines.rows) | routines.used)
    repeated = [name for name, count in Counter(routines.names[address] for address in order).items() if count > 1]
    if repeated:
        raise SystemExit(f"routine_refs: two routines of one name: {' '.join(repeated[:8])}")
    for path, text in texts.items():
        path.write_text(text, encoding="utf-8", newline="\n")

    # table.c: a row for each number
    first = table.index("const ngp_code_entry ngp_game_code[] =")
    count_line = re.search(r"^const unsigned ngp_game_code_count = \d+;\n", table, re.M)
    rows = ["\t{ 0x000000u, NULL },"]
    rows += [f"\t{{ 0x{address:06X}u, {routines.rows.get(address, 'NULL')} }}," for address in order]
    table = (table[:first] + "\n".join(["const ngp_code_entry ngp_game_code[] =", "{"] + rows + ["};", "", ""])
             + f"const unsigned ngp_game_code_count = {len(rows)};\n\n" + CONVERSIONS + table[count_line.end():])
    (out / "table.c").write_text(table, encoding="utf-8", newline="\n")

    # program.h: the addresses still needed, and the list
    words = set(re.findall(r"\b(\w+)_ADDRESS\b", "\n".join(list(texts.values()) + [table])))
    used = {}
    if routine_names.BLOCK in header:
        head, _, tail = header.partition(routine_names.BLOCK + "\n")
        block = routine_names.in_header(header)
        rest = "".join(tail.splitlines(True)[len(block):])
        used = {name: address for name, address in block.items() if name in words}
        kept = "".join(f"{line}\n" for line in routine_names.defines(used)[1:])
        header = head + kept + rest
    at = header.index("#pragma pack") if "#pragma pack" in header else header.rindex("#endif")
    header = header[:at] + "\n".join(declarations(routines, order)) + "\n\n" + header[at:]
    (out / "program.h").write_text(header, encoding="utf-8", newline="\n")
    return (f"{len(order)} routines by number ({len(routines.rows)} called by address), "
            + ", ".join(f"{count} {what}" for what, count in sorted(counts.items()))
            + f", {len(used)} routines whose address the C still writes")
