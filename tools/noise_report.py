"""
Name:        noise_report.py
Description: counts what is left of the CPU and of the decompiler in the decompiled C (build/decompiled/*.c) and
             compares it with the counts last saved (tools/noise_baseline.txt)
Version:     0.2.2
Created:     29-11-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
Every kind of leftover the C can still have, counted in one pass, so a round shows what it took away and nothing
comes back unseen (the descompilado-prolijo standard's meter): gotos, functions and memory named after their
address, fields of records named after their offset, parameters and locals named after a register (any word of the
name: qwa0_3, saved_xix, xbc3_in, palette_c0) or after the machine's bookkeeping (bookkeeping_names: saved, backup,
hi, lo, a byte b0..b3), the flags as variables, the decompiler's temporaries and
stack slots, the console's bus reached by a computed address, the ROM read by address (ROM8..., rom_at: a dump), the
program's data read by an address it works out, through the index of the assets' pieces (DATA8..., data_at: the
address is the data's identity), several fields read at once (AS/AT, or shifted
together), a part of one read by a shift, stores written as several (split_stores.txt, which decompile_program.py
writes: the C's text cannot show them), pointers moved within a page (LINKED, PAGE_ADD, IN_PAGE), results copied back, partial writes, the
registers the whole program shares, the jumps no scenario gave (invalid_jump, the game's; pocket_jumps, the Pocket's side, bios*.c and pocket_*.c, as
the bus's count has it, 0.2.0), the work RAM reached by an address the game works out, through ram.c's accessors
(ram_by_address, 0.2.0), functions without a comment, the checks' trace,
casts, the names made of an address, a routine's address written as a number, and the functions that go on into the
next one (chained_all), by why the next one is a function of its own: a routine the program reaches by address, an
object's state the function sets and runs at once (state_runs), one other functions call or jump to too (shared_entries),
both the original's own and accepted, a helper the function calls before its last line too, or calls
and returns (helper_tails, 0.2.0: the original's own, accepted), and the rest (chained_functions); the ROM's records read through a view
(rom_struct_reads), split into a view at a constant offset of a reference, arithmetic inside a record
(rom_offset_reads), and a held reference converted to the struct it names (rom_ref_reads); a value of the data read at a
reference, at its width (ref_value_reads, ref_u16(src)), and the bus's read at a reference, 32 bits whatever its width
(ref_raw_reads, ref_read16(src)); the cartridge's layout (0.2.2): a table read by its name through its cartridge
address (rom_by_address: ROM_ROW, TABLE8/16/32), and the cartridge's bytes the program holds as C arrays
(rom_array_bytes, rom_data.h's arrays), where the game would load them from its assets; the magic numbers (magic_numbers): a number other than 0
assigned to, compared with, masked into or handed as an argument to a name that holds codes (states, ids, flags:
tools/magic_numbers.py says which, by how the whole C uses the name), where a name of the value would say what it
means; loop bounds, sizes, shifts, offsets and the low bits a mask cuts a value to are not counted; the magic numbers
tools/enums.txt keeps as numbers with a reason (magic_kept: the code does not say what they mean; magic_numbers plus
magic_kept is the raw count of before the split); and the functions
with none of the leftovers, per thousand. A count that went up (clean_functions down)
fails the run; functions, lines, the trace and the bus's accesses at a register's name are measures, not leftovers.

Usage: py tools/noise_report.py [--save] [--src DIR] [--symbols FILE]
"""
import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import magic_numbers  # noqa: E402
import enums  # noqa: E402

# The fixed order of the report keys.
KEY_ORDER = [
	"functions",
	"lines",
	"goto",
	"sub_functions",
	"chained_functions",
	"chained_all",
	"state_runs",
	"shared_entries",
	"helper_tails",
	"unk_names",
	"unk_fields",
	"address_names",
	"rom_names",
	"code_numbers",
	"register_names",
	"bookkeeping_names",
	"flag_names",
	"temp_names",
	"stack_names",
	"bus_access",
	"bus_registers",
	"bus_numbers",
	"bus_made_up",
	"rom_reads",
	"data_reads",
	"wide_access",
	"joined_reads",
	"part_reads",
	"split_stores",
	"whole_bits",
	"page_links",
	"copy_backs",
	"partial_writes",
	"context_registers",
	"scratch_registers",
	"result_pointers",
	"u32_values",
	"address_constants",
	"ram_variables",
	"ram_struct_reads",
	"ram_by_address",
	"rom_struct_reads",
	"rom_offset_reads",
	"rom_ref_reads",
	"ref_value_reads",
	"ref_raw_reads",
	"rom_by_address",
	"rom_array_bytes",
	"invalid_jump",
	"pocket_jumps",
	"uncommented",
	"long_uncommented",
	"trace_calls",
	"casts",
	"magic_numbers",
	"magic_kept",
	"duplicate_tails",
	"duplicate_tails_all",
	"if_chains",
	"loop_forms",
	"nested_depth",
	"clean_functions",
]
FLOW_KEYS = ("duplicate_tails", "duplicate_tails_all", "if_chains", "loop_forms", "nested_depth")
# the two measures (clean_measure, below), per thousand, better higher: one that goes down fails the run, and so does
# one that is not known. clean_lines and the faithful ones are by the core's rule, as in the other games; the strict ones
# are the faithful lines and functions by this meter's own. clean_functions is an older count, by neither: it does not
# look for the partial writes or the shared registers, but it does for the names
MEASURED = ["clean_lines", "faithful_functions", "faithful_lines", "strict_functions", "strict_lines"]

# A function definition: an optional 'static', a return type and name, then '(' args ')'.
FUNC_DEF_RE = re.compile(r"^(?:static )?\w[\w *]*?\b(\w+)\((.*)\)$")

# The names the decompiler leaves for registers, flags, temps, and the stack.
REG_PARAM_RE = re.compile(r"^(?:p_)?x?(?:wa|bc|de|hl)[0-3](?:_\d+)?$")
REG_IDX_RE = re.compile(r"^(?:p_)?x(?:ix|iy|iz)(?:_\d+)?$")
# (0.1.9) a name is a register's when any of its words is one: a register whole or in part, of any bank (xwa0, qwa0,
# wa0, wa, xix, qix, ix, xsp), or one of its bytes (a0, w3, qa0) where a byte is not a value's own cut (angle_b0: byte 0
# of the angle, a bookkeeping name); with a prefix or a suffix (saved_xwa0, passed_qwa0, xbc3_in, qwa0_3, palette_c0,
# comm_main_get_xhl3). The fields a level's object is read from keep their own names (arg_w1: its ArgW1)
REGISTER_WORD_RE = re.compile(r"^(?:[xq]?(?:wa|bc|de|hl)[0-3]?|[xq]?i[xyz]|xsp|q?[wabcdehl][0-3])$")
NOT_REGISTER = {"arg_w1", "arg_w2"}
# bookkeeping_names: a name that tells the machine's story, not the game's: what the code saved or backed up, a
# temporary, a register's or a value's half or byte (hi, lo, high, low, high_word, b0..b3); a register's name is
# counted as one and not here, and a result structure (..._result) is named after its function
# a function this long does several things in a row: each step gets a comment (long_uncommented, 0.1.9)
LONG_FUNCTION = 80
BOOKKEEPING_WORDS = {"saved", "save", "backup", "bak", "tmp", "temp", "hi", "lo", "high", "low", "b0", "b1", "b2", "b3"}


def register_name(name):
	"""Whether a parameter's or local's name says only which register held the value (0.1.9)."""
	if name in NOT_REGISTER:
		return False
	words = name.split("_")
	return any(REGISTER_WORD_RE.match(word) and not (at and re.fullmatch(r"b[0-3]", word))
	           for at, word in enumerate(words))


def bookkeeping_name(name):
	"""Whether a parameter's or local's name tells the machine's bookkeeping instead of what the value is (0.1.9)."""
	if register_name(name) or name.endswith("_result"):
		return False
	return any(word in BOOKKEEPING_WORDS for word in name.split("_"))
BLOCK_COMMENT_RE = re.compile(r"^\s*/\*.*\*/\s*$")
TEMP_RE = re.compile(r"\bt\d+\b")
STACK_RE = re.compile(r"\b(?:stack(?:_\d+)?|pushed\d+)\b")    # (pushed1: a value pushed for the next function, STACK_PASSES)
FLAG_RE = re.compile(r"\b(?:zero|negative|overflow|carry|half_carry|subtract)\b")
GOTO_RE = re.compile(r"\bgoto\b")
SUB_FUNC_RE = re.compile(r"^sub_[0-9A-F]{6}$")
UNK_RE = re.compile(r"\bunk_[0-9A-F]{4,6}\b")
# a field of a record with a name made of its offset (OBJECT(xiz)->unk_3A, a family's own: ->Boss6.unk_3A), distinct
UNK_FIELD_RE = re.compile(r"(?:->|\.)((?:\w+\.)?unk_[0-9A-F]{2})\b")
ROM_RE = re.compile(r"\brom_[0-9A-F]{6}\b")
POCKET_SIDE_FILES = ("bios", "pocket_")
BUS_RE = re.compile(r"\bngp_(?:read|write)(?:8|16|32)\(")
# of the bus's accesses, those at one constant address: a register's name (a measure: they have to stay on the bus), a
# number, and a name made of the address (K2GE_009350)
BUS_REGISTER_RE = re.compile(r"\bngp_(?:read|write)(?:8|16|32)\([A-Z]\w*(?=[,)])")
BUS_NUMBER_RE = re.compile(r"\bngp_(?:read|write)(?:8|16|32)\((?:0x[0-9A-F]+|\d+)u(?=[,)])")
BUS_MADE_UP_RE = re.compile(r"\bngp_(?:read|write)(?:8|16|32)\((?:TMP95C061|BOARD_IO|SOUND_RAM|K2GE)_[0-9A-F]{6}(?=[,)])")
ROM_READ_RE = re.compile(r"\bROM(?:8|16|32)S?\(|\brom_at\(")
# the program's data read by an address it works out or keeps, through the index of the assets' pieces (its identity)
DATA_READ_RE = re.compile(r"\bDATA(?:8|16|32)S?\(|\bdata_at\(|\bref_at\(")
WIDE_RE = re.compile(r"\b(?:AS|AT)(?:8|16|32)\(")
# several fields or variables read at once, as their values shifted together (the core's composed_read), and a part of
# one read by a shift (its part_read): both write the count with a u, the registers' own shifts without one
JOINED_RE = re.compile(r"\(\(uint32_t\)[^;]{1,80}? << (?:8|16|24)u\)")
PART_RE = re.compile(r"\(uint(?:8|16)_t\)\([A-Za-z_][^;=|&+]*? >> (?:8|16|24)u\)")
# a value of the data read at a reference it keeps, at its width (ref.h's ref_u16(src): a table's element walked, which the
# C read before round 8 as the one member of a record, ROMWORD(src)->Value; tools/ref_values.py)
REF_VALUE_RE = re.compile(r"\bref_[us](?:8|16|32)\(")
# the bus's read at a reference (ref.h's ref_read16(src), uint32_t whatever the width: a datum read by its place, not
# by a table's name and its type; round 9, tools/rom_indexes.py)
REF_RAW_RE = re.compile(r"\bref_read(?:8|16|32)\(")
ROM_BY_ADDRESS_RE = re.compile(r"\b(?:ROM_ROW|TABLE(?:8|16|32))\(")
ROM_ARRAY_RE = re.compile(r"^extern const (uint8_t|uint16_t|uint32_t|RomRef) \w+\[0x([0-9A-F]+)\];$", re.M)
ROM_ARRAY_WIDTH = {"uint8_t": 1, "uint16_t": 2, "uint32_t": 4, "RomRef": 4}
PAGE_RE = re.compile(r"\b(?:LINKED|PAGE_ADD|IN_PAGE|ref_link|ref_step)\(")
COPY_BACK_RE = re.compile(r"^\s*\*p_\w+ = ")
PARTIAL_RE = re.compile(r"& ~0x[0-9A-F]+u\) \|")
CTX_RE = re.compile(r"\b(?:xiz|sr_rest|f_alt_rest|memory_sp)\b")
# the typed C's counts (docs/notes-typed-c.md; tools/measure_c.py has them function by function): the registers
# routines leave to each other where a function has them as the global (not a parameter or local of its own), the
# results handed back through a pointer to a register's 32 bits, and the parameters and locals of 32 bits (a measure:
# a batch that takes a register out declares its webs first, and the widths come down after)
SCRATCH = ("xwa0", "xbc0", "xde0", "xhl0", "xix", "xiy")
RESULT_POINTER_RE = re.compile(r"\buint32_t\s*\*\s*p_")
U32_PARAM_RE = re.compile(r"\buint32_t\s+(?!\*)[A-Za-z_]")
U32_DECL_RE = re.compile(r"^\t(?:static\s+)?uint32_t\s+([^;(]*);")
# the memory as the Pocket's address space (notes-typed-c.md's layer 2): an address of the program's written as its
# name's constant (a state, a script, a table), the RAM variables program.h puts at an address (RAM8..., ram_at), the
# reads of a record of the RAM by its address (OBJECT(x), ram_at's macros) and of the ROM (data_at's macros)
ADDRESS_CONSTANT_RE = re.compile(r"\b\w+_ADDRESS\b")
INVALID_RE = re.compile(r"\b(?:ngp_invalid_jump|unreachable|ngp_unknown_call)\(")
# (0.2.0) the work RAM reached by an address the game works out, through ram.c's accessors (spa_read8(address),
# spa_write16(...), and the copies' spa_ram_get8/set8): a reference into the RAM, a buffer the game walks. ram.c's own
# definitions are not counted; its accesses of the bus are bus_access
RAM_ADDRESS_RE = re.compile(r"\bspa_(?:read|write)(?:8|16|32)\(|\bspa_ram_(?:get|set)(?:8|16|32)\(")
TRACE_RE = re.compile(r"ngp_trace_function")
CAST_RE = re.compile(r"\((?:u?int(?:8|16|32)_t)\)")
# a number of six digits, which is a routine's address when symbols.txt has a function or a code label there
CODE_NUMBER_RE = re.compile(r"\b0x([0-9A-F]{6})u\b")
# the numbers that are a code label's address by chance, by function, each with what it is (not counted)
NOT_CODE = {("TitleAnim_Frame", 0x3E0809): "CopyTileMapBlk's three size arguments in one: 9 wide, 8 high and 3Eh, "
                                           "as its neighbours' 0x3E0B14u and 0x3E1314u"}
# (0.2.0) the functions whose last statement calls the next one with a CALR and a RET after it: the code does not run
# on into it, the C's text cannot tell (each read in the listing). With the helpers the function calls before its last
# line too, which it runs on into for the last call (InitAllJoypads -> InitJoypad twice), they are helper_tails: the
# original's own helper called, not a function cut in two
CALLED_LAST = {
	("UpdBossTileMap", "DrawBossTileMap"): "CALR sub_3A07FA at 3A07D7, then RET at 3A07DA",
	("Obj4A_DrawHold", "Obj4A_HoldPlr"): "CALR sub_3D0047 at 3D0043, then RET at 3D0046",
	("r18_Menu_Run", "r18_Menu_Select"): "CALR sub_3D6620 at 3D661C, then RET at 3D661F",
}
# a statement that calls a function by its name, with what it hands back kept or returned (the name is put in)
CALL_STATEMENT = r"^(?:return )?(?:[\w>*().\-\[\]]+ = )?{name}\("


def game_files(src_dir):
	"""The C's files but ram_image.c (tools/ram_variables.py's), which only the check's build has."""
	return sorted(path for path in src_dir.glob("*.c") if path.name != "ram_image.c")


def parse_functions(lines):
	"""Return a list of (name, start, end, params) for every function in the lines."""
	funcs = []
	n = len(lines)
	i = 0
	while i < n:
		line = lines[i].rstrip("\n")
		m = FUNC_DEF_RE.match(line)
		if m and i + 1 < n and lines[i + 1].strip() == "{":
			name = m.group(1)
			params = m.group(2).strip()
			start = i
			depth = 0
			j = i + 1
			while j < n:
				l = lines[j].rstrip("\n")
				depth += l.count("{")
				depth -= l.count("}")
				if depth <= 0:
					break
				j += 1
			end = j
			funcs.append((name, start, end, params))
			i = end + 1
		else:
			i += 1
	return funcs


def function_body_lines(lines, start, end):
	"""Return the non-empty lines strictly inside the function body (between '{' and '}'), but the block comments
	(tools/block_comments.py's, one line each), which are not code (0.1.9)."""
	out = []
	for k in range(start + 2, end):
		l = lines[k].rstrip("\n")
		if l.strip() and not BLOCK_COMMENT_RE.match(l):
			out.append(l)
	return out


def declared_names(params, header_lines):
	"""The names a function declares: its parameters' and its locals' at the head of its body, not what their
	initialisers or array sizes name (0.1.9)."""
	names = set(re.findall(r"(\w+)\s*(?:\[[^\]]*\])?\s*(?=,|$)", params))
	for line in header_lines:
		found = DECLARATION_RE.match(line)
		if not found:
			continue
		for part in top_level(found.group(1), ", "):
			named = re.match(r"\s*\**\s*(\w+)", part)
			if named:
				names.add(named.group(1))
	return {name for name in names if not name[0].isdigit() and name not in ("void",)}


def function_header_lines(lines, start, end):
	"""Return the lines from the opening '{' up to the first statement, for local declarations."""
	result = []
	for k in range(start + 1, end):
		l = lines[k].rstrip("\n")
		if l.strip() in ("{", "}"):
			continue
		if not l.strip():
			continue
		if l.rstrip().endswith(";") or l.rstrip().endswith(","):
			result.append(l)
		else:
			break
	return result


def extract_identifiers(text):
	"""Return all identifiers in the text."""
	return re.findall(r"\w+", text)


def program_routines(symbols):
	"""From symbols.txt: the addresses of its functions and code labels, and for each function the one at the next
	address after it ({name: name}). A program's code is the listing's: a function the next one follows with no jump
	in between goes on into it."""
	addresses, functions = set(), []
	for line in symbols.read_text(encoding="utf-8").splitlines():
		words = line.split()
		if len(words) >= 3 and words[1] in ("func", "code") and re.fullmatch(r"[0-9A-F]{6}", words[0]):
			addresses.add(int(words[0], 16))
			if words[1] == "func":
				functions.append((int(words[0], 16), words[2]))
	functions.sort()
	return addresses, {name: functions[i + 1][1] for i, (_, name) in enumerate(functions[:-1])}


def function_addresses(symbols):
	"""(address, name) of symbols.txt's functions."""
	found = []
	for line in symbols.read_text(encoding="utf-8").splitlines():
		words = line.split()
		if len(words) >= 3 and words[1] == "func" and re.fullmatch(r"[0-9A-F]{6}", words[0]):
			found.append((int(words[0], 16), words[2]))
	return found


def routines_by_address(src_dir):
	"""The routines the program reaches by address (program.h's enum of NAME_ROUTINE, tools/routine_refs.py): the
	objects' states, the handlers, the callbacks."""
	header = src_dir / "program.h"
	if not header.exists():
		return set()
	return set(re.findall(r"^\t(\w+)_ROUTINE,", header.read_text(encoding="ascii"), re.M)) - {"NO"}


def code_line(line):
	"""True for a line of code: not a comment's, a blank one or a brace's (the measure's rule)."""
	return not (line.strip() in ("", "{", "}") or line.startswith(("/*", "   ", " *")))


# ---- the shape of the control flow (duplicate_tails, if_chains, loop_forms, nested_depth) ----
# The C is read back into statements (the generator's layout: one statement a line, a brace on a line of its own at
# the indentation of what it opens, a body of one statement without braces one tab further in), and four things are
# counted that a person would not write:
# - duplicate_tails: a run of statements that ends a list the same way (a return, break or continue, the function's
#   end, or the end of an if's side where both sides meet, an if that is a whole side meeting where that one does:
#   the sides of an "else if" chain all meet at its end, as a switch's cases do) and is written again at another
#   such end of the same function: two statements or more before the end, the same text. Each copy after the first
#   counts. The results a function stores through result_out just before a return are part of that return (what
#   it returns), not of the tail: two returns of different results are two different ends. A copy counts only where
#   the run it shares with one written before is longer than FLOW_SHORT_TAIL statements (an if, a loop or a switch
#   counts with all it holds): a few statements written again before a way out is C as a person writes it, a
#   long one is code the original keeps once (a function of its own says it). duplicate_tails_all counts every
#   copy, short ones too (the measure as round 8 made it).
# - if_chains: three or more tests of one value against constants, as "else if" (or "!=" ifs nested in each other's
#   then side, the cases in the else sides) or as ifs one after another whose sides all leave (return, break,
#   continue): a switch would say it.
# - loop_forms: a loop that says its condition in the middle where a while, a do-while or a for would say it plainly:
#   a for (;;) whose first statement is "if (c) { ...; break; }" or whose last is "if (c) { ...; break; }" (a way
#   out at the top or the bottom), and a counted loop written as while or do-while: a variable set to a constant just
#   before it, stepped by its last statement and tested by its condition, set nowhere else in it.
# - nested_depth: the functions with a statement nested more than five levels deep.
FLOW_DEPTH = 5
FLOW_SHORT_TAIL = 4
FLOW_EXITS = re.compile(r"^(?:return\b.*|break|continue);$")
FLOW_CONST = r"(?:0x[0-9A-F]+u?|\d+u?|[A-Z][A-Z0-9_]*)"
FLOW_TEST_RE = re.compile(r"^(.+?) == " + FLOW_CONST + r"$")
FLOW_OTHER_RE = re.compile(r"^(.+?) != " + FLOW_CONST + r"$")
FLOW_STEP_RE = re.compile(r"^(\w+)(?:\+\+|--| [+-]= \S+| = \1 [+-] \S+);$")
FLOW_SET_RE = re.compile(r"^(\w+) = " + FLOW_CONST + r";$")
FLOW_RESULT_RE = re.compile(r"^result_out->\w+ = .+;$")


def flow_tree(lines, start, end, indent):
	"""The statements of lines[start:end], each at 'indent' tabs: [(kind, text, parts)], kind "stmt", "if" (parts:
	then, else), "loop" (parts: kind, body, the do-while's condition), "switch" (parts: [(labels, body)]) or
	"label"."""
	nodes = []
	i = start
	while i < end:
		node, i = flow_statement(lines, i, end, indent)
		if node is not None:
			nodes.append(node)
	return nodes


def flow_block(lines, i, end, indent):
	"""The body at lines[i]: a braced block at 'indent' tabs or one statement a tab further in. (nodes, next line,
	the closing line's text)."""
	if lines[i].strip() == "{":
		j = i + 1
		while j < end and not (lines[j].startswith("\t" * indent + "}") and not lines[j].startswith("\t" * (indent + 1))):
			j += 1
		return flow_tree(lines, i + 1, j, indent + 1), j + 1, lines[j].strip() if j < end else "}"
	node, j = flow_statement(lines, i, end, indent + 1)
	return [node] if node is not None else [], j, ""


def flow_statement(lines, i, end, indent):
	"""(node, next line) of the statement at lines[i]."""
	text = lines[i].strip()
	if not text or text.startswith(("/*", "*", "//")):
		return None, i + 1
	if text.startswith("if (") and text.endswith(")"):
		then, j, _ = flow_block(lines, i + 1, end, indent)
		otherwise = []
		if j < end and lines[j].strip() == "else":
			otherwise, j, _ = flow_block(lines, j + 1, end, indent)
		elif j < end and lines[j].strip().startswith("else if ("):
			lines[j] = lines[j].replace("else if (", "if (", 1)
			node, j = flow_statement(lines, j, end, indent)
			otherwise = [node]
		return ("if", text[4:-1], (then, otherwise)), j
	if text.startswith(("for (", "while (")) and text.endswith(")"):
		body, j, _ = flow_block(lines, i + 1, end, indent)
		kind = "forever" if text in ("for (;;)", "while (1)") else text.split(" ")[0]
		return ("loop", text, (kind, body, None)), j
	if text == "do":
		body, j, closing = flow_block(lines, i + 1, end, indent)
		return ("loop", "do", ("do", body, closing[len("} while ("):-2])), j
	if text.startswith("switch (") and text.endswith(")"):
		body, j, _ = flow_block(lines, i + 1, end, indent)
		cases = []
		for node in body:
			if node[0] == "label" and node[1].startswith(("case ", "default")):
				if cases and not cases[-1][1]:
					cases[-1][0].append(node[1])
				else:
					cases.append(([node[1]], []))
			elif cases:
				cases[-1][1].append(node)
		return ("switch", text, cases), j
	if text.endswith(":") and not text.endswith("::") and ("case " in text or re.fullmatch(r"\w+:", text) or text == "default:"):
		return ("label", text, None), i + 1
	return ("stmt", text, None), i + 1


def flow_text(node):
	"""The node's text, all of it (two nodes are the same statement when these are)."""
	kind, text, parts = node
	if kind == "if":
		return f"if ({text}){{{';'.join(map(flow_text, parts[0]))}}}else{{{';'.join(map(flow_text, parts[1]))}}}"
	if kind == "loop":
		return f"{text}{{{';'.join(map(flow_text, parts[1]))}}}{parts[2]}"
	if kind == "switch":
		return text + "{" + ";".join(",".join(labels) + ":" + ";".join(map(flow_text, body)) for labels, body in parts) + "}"
	return text


def flow_leaves(nodes):
	"""True when control never runs off the end of 'nodes'."""
	if not nodes:
		return False
	kind, text, parts = nodes[-1]
	if kind == "stmt":
		return bool(FLOW_EXITS.match(text))
	if kind == "if":
		return bool(parts[1]) and flow_leaves(parts[0]) and flow_leaves(parts[1])
	return False


def flow_lists(nodes, ends, context, found):
	"""Every list of statements with how it ends: (list, its end's key) into 'found'. 'ends' is the key of running
	off the end of 'nodes' (None: the code after it, which is no end of its own); 'context' the loop or switch a
	break or continue leaves."""
	if nodes and nodes[-1][0] == "stmt" and FLOW_EXITS.match(nodes[-1][1]):
		text, last = nodes[-1][1], len(nodes) - 1
		if text == "return;":
			# (the results stored just before a return are what it returns: "return (results){...}")
			while last and nodes[last - 1][0] == "stmt" and FLOW_RESULT_RE.match(nodes[last - 1][1]):
				last -= 1
			text = " ".join(node[1] for node in nodes[last:])
		key = text if text.startswith(("return", "result_out")) else (text, context.get(text))
		found.append((nodes[:last], key))
	elif ends is not None:
		found.append((nodes, ends))
	for node in nodes:
		kind, text, parts = node
		if kind == "if":
			# (an if that is the whole side of an if, "else if" among them, meets where that one does)
			whole = len(nodes) == 1 and isinstance(ends, tuple) and ends[0] == "join"
			join = (ends if whole else ("join", id(node))) if parts[1] else None
			flow_lists(parts[0], join, context, found)
			flow_lists(parts[1], join, context, found)
		elif kind == "loop":
			flow_lists(parts[1], None, {"break;": id(node), "continue;": id(node)}, found)
		elif kind == "switch":
			inner = dict(context, **{"break;": id(node)})
			for _, body in parts:
				flow_lists(body, None, inner, found)


def flow_chains(nodes):
	"""The chains of tests of one value against constants in 'nodes', and in what they hold: [length]."""
	found = []
	run_value, run = None, 0
	for node in nodes:
		kind, text, parts = node
		if kind == "if":
			# the "else if" chain that starts here
			# (with "!=", "x != 1 && x != 2", the case is the else side and the chain goes on in the then side)
			tests, link = [], node
			while link is not None:
				equal = " != " not in link[1]
				pattern, joined = (FLOW_TEST_RE, " || ") if equal else (FLOW_OTHER_RE, " && ")
				values = [pattern.match(part) for part in link[1].split(joined)]
				if not all(values) or len({value.group(1) for value in values}) != 1:
					break
				tests.append(values[0].group(1))
				rest = link[2][1] if equal else link[2][0]
				link = rest[0] if len(rest) == 1 and rest[0][0] == "if" else None
			chained = []
			for value in tests:
				if chained and value != chained[0]:
					break
				chained.append(value)
			if len(chained) >= 3:
				found.append(len(chained))
			# ifs one after another whose sides all leave
			value = tests[0] if tests and " != " not in text and flow_leaves(parts[0]) and not parts[1] else None
			if value is not None and value == run_value:
				run += 1
			else:
				if run >= 3:
					found.append(run)
				run_value, run = value, 1 if value is not None else 0
		else:
			if run >= 3:
				found.append(run)
			run_value, run = None, 0
		for inner in flow_inner(node):
			found += flow_chains(inner)
	if run >= 3:
		found.append(run)
	return found


def flow_inner(node):
	"""The lists of statements a node holds (an "else if"'s own if is followed as a list of one)."""
	kind, text, parts = node
	if kind == "if":
		return [parts[0], parts[1]]
	if kind == "loop":
		return [parts[1]]
	if kind == "switch":
		return [body for _, body in parts]
	return []


def flow_loops(nodes):
	"""The loops in 'nodes' that a while, a do-while or a for would say plainly (loop_forms)."""
	found = 0
	for index, node in enumerate(nodes):
		kind, text, parts = node
		if kind == "loop":
			loop_kind, body, condition = parts
			if loop_kind == "forever" and body:
				# (a way out at the bottom with a continue before it, or with statements and another way out, is
				# no do-while: the loop says it as it is)
				breaks, continues = flow_own(body, "break;"), flow_own(body, "continue;")
				for edge, bottom in ((body[0], False), (body[-1], True)):
					if edge[0] == "if" and not edge[2][1] and edge[2][0] and edge[2][0][-1] == ("stmt", "break;", None) \
							and not (bottom and continues) and (len(edge[2][0]) == 1 or breaks == 1):
						found += 1
						break
			elif loop_kind in ("while", "do") and index and body:
				head = text[len("while ("):-1] if loop_kind == "while" else condition
				before = FLOW_SET_RE.match(nodes[index - 1][1]) if nodes[index - 1][0] == "stmt" else None
				step = FLOW_STEP_RE.match(body[-1][1]) if body[-1][0] == "stmt" else None
				if before and step and before.group(1) == step.group(1) and head \
						and re.search(r"\b" + re.escape(step.group(1)) + r"\b", head) \
						and not any(re.search(r"\b" + re.escape(step.group(1)) + r"\b(?: [-+*/|&^]?=[^=]|\+\+|--)", flow_text(other))
						            for other in body[:-1]):
					found += 1
		for inner in flow_inner(node):
			found += flow_loops(inner)
	return found


def flow_own(nodes, text):
	"""How many 'text' statements (break; or continue;) in 'nodes' belong to the loop they are in: none of an inner
	loop's, nor a switch's break."""
	found = 0
	for node in nodes:
		kind, own, parts = node
		if kind == "stmt":
			found += own == text
		elif kind == "if":
			found += flow_own(parts[0], text) + flow_own(parts[1], text)
		elif kind == "switch" and text == "continue;":
			found += sum(flow_own(body, text) for _, body in parts)
	return found


def flow_depth(nodes, depth=0):
	"""How deep the statements in 'nodes' go: an if's side, a loop's body or a switch's case is one level in (an
	"else if" is no level of its own)."""
	deepest = depth
	for node in nodes:
		kind, text, parts = node
		if kind == "if":
			deepest = max(deepest, flow_depth(parts[0], depth + 1))
			otherwise = parts[1]
			if len(otherwise) == 1 and otherwise[0][0] == "if":
				deepest = max(deepest, flow_depth(otherwise, depth))
			else:
				deepest = max(deepest, flow_depth(otherwise, depth + 1))
		else:
			for inner in flow_inner(node):
				deepest = max(deepest, flow_depth(inner, depth + 1))
	return deepest


def flow_counts(lines, start, end):
	"""duplicate_tails, duplicate_tails_all, if_chains, loop_forms and nested (1 or 0) of the function at
	lines[start:end] (its head, its braces)."""
	body = flow_tree(list(lines), start + 2, end, 1)
	ends = []
	flow_lists(body, "return;", {}, ends)
	seen, tails, every = {}, 0, 0
	for nodes, key in ends:
		if len(nodes) < 2:
			continue
		texts = [flow_text(node) for node in nodes]
		tail = (key, texts[-2], texts[-1])
		if tail in seen:
			every += 1
			shared = 0
			for other in seen[tail]:
				run = 0
				while run < min(len(texts), len(other)) and texts[-1 - run] == other[-1 - run]:
					run += 1
				shared = max(shared, sum(flow_size(node) for node in nodes[len(nodes) - run:]))
			tails += shared > FLOW_SHORT_TAIL
		seen.setdefault(tail, []).append(texts)
	return tails, every, len(flow_chains(body)), flow_loops(body), int(flow_depth(body) > FLOW_DEPTH)


def flow_size(node):
	"""How many statements a node writes: an if, a loop or a switch one, and all it holds."""
	kind, text, parts = node
	if kind == "stmt":
		return 1
	if kind == "if":
		return 1 + sum(map(flow_size, parts[0])) + sum(map(flow_size, parts[1]))
	if kind == "loop":
		return 1 + sum(map(flow_size, parts[1]))
	if kind == "switch":
		return 1 + sum(flow_size(node) for _, body in parts for node in body)
	return 0


def count_noise(src_dir, symbols):
	"""Count the noise metrics in all .c files in src_dir, with the routines' addresses of 'symbols' (symbols.txt)."""
	counts = {k: 0 for k in KEY_ORDER}
	routines = program_routines(symbols)[0]
	lasts, naming = {}, {}    # {function: its last line of code}; {name: the functions whose code names it}
	before = {}               # {function: the functions its code calls before its last line}
	order = [name for _, name in sorted((address, name) for address, name in function_addresses(symbols))]
	by_address = routines_by_address(src_dir)
	all_address_names = set()
	all_funcs = []
	all_lines = []
	split_names = listed_names(src_dir, "split_stores.txt")
	whole_names = listed_names(src_dir, "whole_bits.txt")
	all_unk_names = set()
	all_unk_fields = set()
	all_rom_names = set()
	scratch = header_names(src_dir)[0] & set(SCRATCH)
	ram_variables, ram_structs, rom_structs = address_macros(src_dir)
	counts["ram_variables"] = len(ram_variables)
	rom_data_h = Path(src_dir) / "rom_data.h"
	if rom_data_h.exists():
		counts["rom_array_bytes"] = sum(ROM_ARRAY_WIDTH[kind] * int(size, 16)
		                                for kind, size in ROM_ARRAY_RE.findall(rom_data_h.read_text(encoding="ascii")))
	ram_struct_re = re.compile(r"\b(?:" + "|".join(sorted(ram_structs)) + r")\(") if ram_structs else None
	rom_struct_re = re.compile(r"\b(?:" + "|".join(sorted(rom_structs)) + r")\(") if rom_structs else None

	for c_file in game_files(src_dir):
		lines = c_file.read_text().splitlines()
		funcs = parse_functions(lines)
		all_funcs.extend(funcs)
		all_lines.extend(lines)

		# Per-file counts that are not per-function
		file_text = "\n".join(lines)

		counts["goto"] += len(GOTO_RE.findall(file_text))
		# (the bus: the game's own files; the Pocket's side, bios*.c and pocket_*.c, is the hardware, and keeps its
		# accesses by address: tools/hardware.py)
		if not c_file.name.startswith(POCKET_SIDE_FILES):
			counts["bus_access"] += len(BUS_RE.findall(file_text))
			made_up = len(BUS_MADE_UP_RE.findall(file_text))
			counts["bus_registers"] += len(BUS_REGISTER_RE.findall(file_text)) - made_up
			counts["bus_numbers"] += len(BUS_NUMBER_RE.findall(file_text))
			counts["bus_made_up"] += made_up
		counts["rom_reads"] += len(ROM_READ_RE.findall(file_text))
		counts["data_reads"] += len(DATA_READ_RE.findall(file_text))
		counts["wide_access"] += len(WIDE_RE.findall(file_text))
		counts["joined_reads"] += len(JOINED_RE.findall(file_text))
		counts["part_reads"] += len(PART_RE.findall(file_text))
		counts["page_links"] += len(PAGE_RE.findall(file_text))
		counts["ref_value_reads"] += len(REF_VALUE_RE.findall(file_text))
		counts["ref_raw_reads"] += len(REF_RAW_RE.findall(file_text))
		counts["rom_by_address"] += len(ROM_BY_ADDRESS_RE.findall(file_text))
		counts["partial_writes"] += len(PARTIAL_RE.findall(file_text))
		counts["context_registers"] += len(CTX_RE.findall(file_text))
		counts["address_constants"] += len(ADDRESS_CONSTANT_RE.findall(file_text))
		if ram_struct_re:
			counts["ram_struct_reads"] += len(ram_struct_re.findall(file_text))
		if rom_struct_re:
			# (the total, and split as round 7 decided: a view at a constant offset of a reference, `VIEW(ref + 0x4u)`,
			# is arithmetic inside a record; any other is a held reference converted to the struct it names, at its own
			# address, which only references typed where they are stored would take away)
			for found in rom_struct_re.finditer(file_text):
				counts["rom_struct_reads"] += 1
				end = closing(file_text, found.end() - 1)
				offset = end > 0 and at_offset(file_text[found.end():end])
				counts["rom_offset_reads" if offset else "rom_ref_reads"] += 1
		# (0.2.0: the Pocket's side, bios*.c and pocket_*.c, as the bus's count has it: the BIOS's ways that the C has no
		# code for and its switches over the vectors the game writes, pocket_jumps; the game's, invalid_jump)
		counts["pocket_jumps" if c_file.name.startswith(POCKET_SIDE_FILES) else "invalid_jump"] += \
			len(INVALID_RE.findall(file_text))
		if c_file.name != "ram.c":
			counts["ram_by_address"] += len(RAM_ADDRESS_RE.findall(file_text))
		counts["trace_calls"] += len(TRACE_RE.findall(file_text))
		counts["casts"] += len(CAST_RE.findall(file_text))

		# Distinct names across all files
		all_unk_names.update(UNK_RE.findall(file_text))
		all_unk_fields.update(UNK_FIELD_RE.findall(file_text))
		all_rom_names.update(ROM_RE.findall(file_text))

		# Per-function counts
		for name, start, end, params in funcs:
			counts["functions"] += 1
			for key, value in zip(FLOW_KEYS, flow_counts(lines, start, end)):
				counts[key] += value

			# Lines inside the function
			body_lines = function_body_lines(lines, start, end)
			counts["lines"] += len(body_lines)

			# the typed C's counts: the scratch registers used as the global, the result pointers, the 32-bit values
			own = own_names(params, body_lines)
			if scratch:
				counts["scratch_registers"] += sum(1 for found in re.findall(r"\b(" + "|".join(sorted(scratch)) + r")\b",
				                                                             "\n".join(body_lines)) if found not in own)
			counts["result_pointers"] += len(RESULT_POINTER_RE.findall(params))
			counts["u32_values"] += len(U32_PARAM_RE.findall(params)) + len(RESULT_POINTER_RE.findall(params)) + sum(
				len([part for part in found.group(1).split(",") if part.strip()])
				for found in map(U32_DECL_RE.match, lines[start + 2:end]) if found)

			# sub_functions
			if SUB_FUNC_RE.match(name):
				counts["sub_functions"] += 1

			# address_names: the names made of an address on the function's lines of code, its own name and its
			# parameters' too, but the sub_ functions (their own count); distinct, over the whole program
			code = [lines[start]] + [l for l in lines[start + 2:end] if code_line(l)]
			for found in set(re.findall(r"\b[A-Za-z_]\w*\b", "\n".join(code[1:]))):
				naming.setdefault(found, set()).add(name)
			for l in code:
				all_address_names.update(found.group(0) for found in NAME_KINDS["address_names"].finditer(l)
				                         if not SUB_FUNC_RE.match(found.group(0)))

			# code_numbers: a routine's address written as a number (an object's state, a routine handed on), which the
			# listing writes by its name
			for l in code[1:]:
				counts["code_numbers"] += sum(int(found.group(1), 16) in routines
				                              and (name, int(found.group(1), 16)) not in NOT_CODE
				                              for found in CODE_NUMBER_RE.finditer(l))

			# chained_functions: the last statement, at the function's own level, calls the function at the next address:
			# the original's code goes on into it, one piece of code with a second entry
			# (the next one among the C's functions: a name of symbols.txt that only labels code is none)
			lasts[name] = code[-1] if len(code) > 1 else ""
			# (0.2.0: the names on its other lines of code, for the helpers it calls before it runs on into one)
			before[name] = set(re.findall(r"\b([A-Za-z_]\w*)\(", "\n".join(code[1:-1])))

			# uncommented: definition line not right after a line ending in '*/'
			if start == 0 or not lines[start - 1].rstrip().endswith("*/"):
				counts["uncommented"] += 1
			# long_uncommented (0.1.9): a function of LONG_FUNCTION lines or more with no comment inside, before its steps
			# (tools/block_comments.txt)
			if end - start + 1 >= LONG_FUNCTION and not any(l.lstrip().startswith("/*") for l in lines[start + 1:end]):
				counts["long_uncommented"] += 1

			# register_names: from params and local declarations
			# (0.1.9: by register_name, any word of the name; and the bookkeeping names, bookkeeping_name)
			header_lines = function_header_lines(lines, start, end)
			declared = declared_names(params, header_lines)
			# (clean_functions keeps the rule of before, whole register names, so the older count stays comparable)
			reg_names = {ident for ident in extract_identifiers(params + "\n" + "\n".join(header_lines))
			             if REG_PARAM_RE.match(ident) or REG_IDX_RE.match(ident)}
			counts["register_names"] += sum(map(register_name, declared))
			counts["bookkeeping_names"] += sum(map(bookkeeping_name, declared))

			# temp_names: distinct t\d+ in the function
			func_text = "\n".join(l for l in lines[start:end + 1] if not BLOCK_COMMENT_RE.match(l))
			counts["temp_names"] += len(set(TEMP_RE.findall(func_text)))

			# stack_names: distinct stack(?:_\d+)? in the function
			counts["stack_names"] += len(set(STACK_RE.findall(func_text)))

			# flag_names: lines mentioning flags in the function
			flag_lines = 0
			for l in func_text.split("\n"):
				if FLAG_RE.search(l):
					flag_lines += 1
			counts["flag_names"] += flag_lines

			# copy_backs: lines matching ^\s*\*p_\w+ = 
			copy_backs = 0
			for l in lines[start:end + 1]:
				if COPY_BACK_RE.match(l):
					copy_backs += 1
			counts["copy_backs"] += copy_backs

			# Clean function check
			is_clean = True
			# Check for goto
			if GOTO_RE.search(func_text):
				is_clean = False
			# Check for sub_ names
			if SUB_FUNC_RE.match(name):
				is_clean = False
			# Check for unk_ names
			if UNK_RE.search(func_text) or UNK_FIELD_RE.search(func_text):
				is_clean = False
			# Check for rom_ names
			if ROM_RE.search(func_text):
				is_clean = False
			# Check for register names
			if reg_names:
				is_clean = False
			# Check for flag names
			if flag_lines > 0:
				is_clean = False
			# Check for temp names
			if TEMP_RE.search(func_text):
				is_clean = False
			# Check for stack names
			if STACK_RE.search(func_text):
				is_clean = False
			# Check for bus access
			if BUS_RE.search(func_text):
				is_clean = False
			# Check for ROM reads
			if ROM_READ_RE.search(func_text) or DATA_READ_RE.search(func_text):
				is_clean = False
			# Check for AS/AT
			if WIDE_RE.search(func_text) or JOINED_RE.search(func_text) or PART_RE.search(func_text):
				is_clean = False
			# Check for stores split in several (decompile_program.py's list)
			if split_names is not None and name in split_names:
				is_clean = False
			# Check for changes and tests of bits written with another width (its other list)
			if whole_names is not None and name in whole_names:
				is_clean = False
			# Check for copy backs
			if copy_backs > 0:
				is_clean = False
			# Check for invalid_jump
			if INVALID_RE.search(func_text):
				is_clean = False

			if is_clean:
				counts["clean_functions"] += 1

	# the functions that go on into the next one, by why the next one is a function of its own: a routine the program
	# reaches by address (an object's state, which the object loop runs from the next frame on: the function sets it
	# and runs it at once), one that other functions call or jump to too (a shared tail, or an entry in the middle,
	# which the function hands its values to), and the rest, chained_functions
	written = [name for name in order if name in lasts]
	for name, next_one in zip(written, written[1:]):
		last = lasts[name]
		if not (last.startswith("\t") and not last.startswith("\t\t")
		        and re.match(CALL_STATEMENT.format(name=re.escape(next_one)), last.strip())):
			continue
		counts["chained_all"] += 1
		if next_one in by_address:
			counts["state_runs"] += 1
		elif naming.get(next_one, set()) - {name}:
			counts["shared_entries"] += 1
		elif next_one in before.get(name, ()) or (name, next_one) in CALLED_LAST:
			counts["helper_tails"] += 1
		else:
			counts["chained_functions"] += 1

	# the numbers a name would say (tools/magic_numbers.py's rule, in its docstring)
	# split by tools/enums.txt: a name would say them (magic_numbers), or kept as numbers with a reason (magic_kept)
	to_name, kept = enums.split(src_dir)
	counts["magic_numbers"] = len(to_name)
	counts["magic_kept"] = len(kept)

	# Set the distinct name counts
	counts["unk_names"] = len(all_unk_names)
	counts["unk_fields"] = len(all_unk_fields)
	counts["address_names"] = len(all_address_names)
	counts["split_stores"] = None if split_names is None else len(split_names)
	counts["whole_bits"] = None if whole_names is None else len(whole_names)
	counts["rom_names"] = len(all_rom_names)

	# clean_functions per thousand
	if counts["functions"] > 0:
		counts["clean_functions"] = int(counts["clean_functions"] * 1000 / counts["functions"])
	else:
		counts["clean_functions"] = 0

	return counts


def listed_names(src_dir, list_name):
	"""The function of each access a list of decompile_program.py's has, a line each, which the C's text cannot show:
	split_stores.txt, the stores written as several; whole_bits.txt, the changes and tests of bits written on the
	whole variable, with another width than the original's. None of them for a C the program's writer did not
	write (no program.h); None, not known, where it did and left no such list."""
	path = src_dir / list_name
	if path.exists():
		return [line.split()[1] for line in path.read_text(encoding="ascii").splitlines() if line.strip()]
	return None if (src_dir / "program.h").exists() else []


# ======== the faithful measure, and the strict one ========
# The faithful measure is the core's clean_measure (tools/core/noise_report.py) on this project's C, so that its
# numbers mean what the other games' do (CORE_KINDS, CORE_FAITHFUL). It differs only where this CPU or console needs it:
#  - this CPU's: the shared registers (all faithful, as in the core) have the names the functions also give their own
#    variables (xwa0). One is the shared register only in a function with no parameter or variable of that name.
#  - this CPU's: a parameter named after a register (the core's r1) leaves its function out of the functions.
#  - this CPU's: it also writes the second byte of a register (B of BC), the third (QL) and the fourth, and the high
#    half. The core only looks for the low parts ("& ~0xFFu) |"), so it would not see those writes at all. All of
#    them are partial writes here: in place only in the variable the line assigns. The core's other form, a part
#    worked out from the value itself, is still for the low parts alone. Several in one value, one inside the other or
#    with masks one after the other, are read from the innermost one. On every partial write that the core sees in
#    build/r25/f7k, the two rules agree.
#  - this console's: one function reads the registers and the memory (ngp_read8), where the core has io_read8 and
#    mem_read8. At a register's name (a #define of program.h in the hardware's addresses, not a made up one) it is
#    the core's io_read8, which is no leftover. At a number or at an address the code works out it is one. The
#    memory routines' are faithful only at an address the code works out, as mem_read8 is.
# The core's code looks at each line for the kinds that have a pattern. Names after a register, a temporary, a stack
# slot or a function's address have none, so the faithful measure does not look for them on a line.
# The strict measure has all of that and is stricter (a line or function is strict when none of these is left either):
#  - the names after a register, a flag, a temporary, a stack slot or a control variable, on every line, the names made
#    of an address (the listing's byte_4D5A too), and one inside another (saved_xwa0, saved_unk_004D5A); for the
#    function, its own name and its parameters' too
#  - of the shared registers, only XIZ (the running object) is faithful: the others are also what each function works
#    with, the scratch ones (scratch_registers, xwa0 to xiy) and the CPU's state (state_registers)
#  - this project's kinds (joined_reads, part_reads, and the two lists of what the text does not show, split_stores.txt
#    and whole_bits.txt) and the switches on a jump's target (code_switches, which Simpsons' core counts)
# Neither looks for: casts, page_links (they are the core's memory model's), functions with no comment, and the
# decompiler's 'ignored'.

# The routines that work on memory by its address, whatever is there, and why. It has to be all the routine does: one
# that clears or copies as a step among others is not one of these. A name the C has no function of is an error.
# (Bios_ClrObjRec, a clear of a BIOS object's 40h bytes, was here: the C has had no BIOS boot since s2, when the
# runtime's boot took it, so it is not in this list any more.)
MEMORY_ROUTINES = {
	"CalcSRAMChkSum": "a checksum: adds up the bytes from the address it is given (and resets the watchdog, by its number)",
	"CopyZ80Data": "a copy (an LDIR): as many bytes as it is given, from the address it is given to the Z80's RAM",
	"ClearLevelRAM": "a clear: zeroes the first byte at 509A and copies each byte onto the next (an LDIR)",
}

# The block copies: {routine: the listing's LDIR, LDIRW and LDDRW of its lines}. A line that is one copy and nothing
# else, ngp_writeN(A, ngp_readN(B)), is the CPU's block copy of whatever is there. A routine with more such lines than
# it has block copies, or a name the C has no function of, is an error.
BLOCK_COPIES = {
	"ApplyPalettes": "23E1B4", "ApplyWindow": "23E876", "ClearBackground": "23C472", "ClearScrollMap": "23C4AE",
	"Comm_Init": "23C5E2", "CopyNumTiles": "23EE56", "CopyReqTiles": "3C93AB 3C93C2",
	"CopyScr1Buf": "3C93F1", "CopyScr2Buf": "3C93F1", "CopySprToVDP": "23C008 23C024 23C03A",
	"CopySprites": "23C1F1 23C1F5", "CopyTileBlk": "23ED39", "DemoKeys_Init": "23C43C", "DoRingAnimation": "39E725",
	"EntryPoint": "20006E 200081", "LoadFontTiles": "23ED81", "LoadLevelTiles": "2918B4", "LoadPause_Box": "23BD3A",
	"LoadPause_Duel": "23BBDF 23BC21", "MergeTop5Act": "23F21F", "Obj4E_TurnReel": "3D0D73 3D0D8F 3D0DCA 3D0DE6 3D0E21",
	"PickTop5Times": "23F22A 23F232 23F23A 23F242 23F24A", "ReadConfigData": "2376BC", "SRWorkRefresh": "23B7F5",
	"SRWrite_CfgData": "23B80A", "SSTube_CopyTile": "3C9581 3C95C8", "SaveConfigData": "23BADD 23BAE3",
	"SaveTop5Time": "23BA2D 23BA45 23BA45", "SetScrlBands": "3E8558", "r10_LinkRecv": "23F177",
}
COPY_LINE_RE = re.compile(r"^\s*ngp_write(8|16|32)\([^;]+?, ((?:ngp|ref)_read\1\(.+\))\);$")
# The flash chip's own port: {routine: the addresses it reaches the chip by (a name of the C, or a name plus a
# number)}. The command writes (AAh at 5555h, 55h at 2AAAh of the chip), the byte or the block being written and its
# status: the hardware at an address the code works out, as the chip is one of two.
FLASH_ROUTINES = {
	"FlashWriteData": ("chip_base", "source"),          # 3F1F79-3F1FBE
	"FlashWriteByte": ("chip_base", "dest"),            # 3F1FBF-3F1FEB
	"FlashEraseBlk": ("chip_base", "block_addr"),       # 3F2195-3F21F6
	"Bios_GetFlashID": ("chip_base",),                  # FF30F8
	"Bios_FlashReset": ("chip_base",),                  # FF751D
	"Bios_FlashIDCmd": ("chip_base",),                  # FF7530
}
# The routines whose stack stays in the RAM because another routine takes what they push, or because SP is itself
# what they work on: why. Their accesses at memory_sp are the original's stack.
STACK_ROUTINES = {
	"EntryPoint": "sets SP (200048)",
	"Timer0Int": "pushes XWA and jumps to the timer's callback, which pops it (3A59D4)",
	"ScrlBands_Int": "a timer's callback: pops what Timer0Int pushed (3E8578)",
	"PrintNum_Digit": "pushes XDE and XBC and jumps to the digit's drawer (3D7C15-3D7C1D)",
	"PrintNum_Next": "where the drawers go on: pops XBC and XDE (3D7C36-3D7C39)",
	"SSTube_LdTiles1": "pushes XIX and XWA and goes on into the shared copy (3C9535)",
	"SSTube_LdTiles2": "pushes XIX and XWA and goes on into the shared copy (3C950D)",
	"SSTube_CopyTile": "the shared copy: pops them (3C955A)",
	"Bios_PowerInt": "compares SP with its bounds (FF18A1)",
	"Bios_SysCallInt": "pushes the return it takes the system call by (FF2772)",
	"Bios_IdFlash": "pushes and goes on into Bios_IdFlash2B (FF309C)",
	"Bios_IdFlash2": "pushes and goes on into Bios_IdFlash2B (FF3097)",
}
REGISTER = r"(?:x?(?:wa|bc|de|hl)[0-3]|x(?:ix|iy|iz|sp)|sr_rest|f_alt_rest|memory_sp)"
# (each routine was read in the C, and in the listing or the BIOS's disassembly; a name right after . or -> is a field's; p_ is a pointer to a result, saved_ what the stack keeps of a register)
OWN = r"(?<![\w.>])(?:p_|saved_)*"
NAME_KINDS = {
	"register_names": re.compile(rf"{OWN}{REGISTER}(?:_\d+)?\b"),
	"flag_names": re.compile(rf"{OWN}(?:zero|negative|overflow|carry|half_carry|subtract)(?:_\d+)?\b"),
	"temp_names": re.compile(rf"{OWN}t\d+\b"),
	"stack_names": re.compile(rf"{OWN}(?:stack(?:_[0-9A-F]+)?|pushed\d+)\b"),
	"control_names": re.compile(r"\bL_[0-9A-F]{6}\b"),
	# (unk_ and rom_ have kinds of their own, but for one inside another name, and so have the labels and control
	# variables, L_)
	"address_names": re.compile(r"(?<![A-Za-z0-9])(?:(?:byte|word|dword|off|stru|asc|loc|locret|sub)_[0-9A-F]{4,6}"
	                            r"|(?<=_)(?:unk|rom)_[0-9A-F]{4,6}"
	                            r"|nullsub_\d+|(?!L_|unk_|rom_)[A-Za-z][A-Za-z0-9]*_[0-9A-F]{6})(?![0-9A-Za-z])"),
}
LINE_KINDS = {
	"goto": GOTO_RE,
	"unk_names": re.compile(r"(?:(?<!->)(?<!\.)\bunk_[0-9A-F]{4,6}|(?:(?<=->)|(?<=\.))unk_[0-9A-F]{6})"    # (the core's)
	                        r"(?:_ADDRESS)?\b"),
	"unk_fields": UNK_FIELD_RE,
	"rom_names": re.compile(r"(?<!->)(?<!\.)\brom_[0-9A-F]{6}(?:_ADDRESS)?\b"),    # (the core's)
	"rom_reads": ROM_READ_RE,
	"data_reads": DATA_READ_RE,
	"wide_access": WIDE_RE,
	"joined_reads": JOINED_RE,
	"part_reads": PART_RE,
	"invalid_jump": INVALID_RE,
	"control_variables": re.compile(r"^\tbool "),
	"code_switches": re.compile(r"\bjump_target(?:_\d+)? = "),
}
# what the original's own doing leaves in the C, by the strict measure, and by the core's (its FAITHFUL, the registers
# kept as globals and what its clean_measure leaves out); and the kinds the core's looks for on a line
FAITHFUL_KINDS = {"wide_access", "context_registers", "partial_in_place", "memory_routines", "block_copies",
                  "flash_port", "handed_stacks"}
CORE_FAITHFUL = FAITHFUL_KINDS | {"scratch_registers", "state_registers"}
CORE_KINDS = CORE_FAITHFUL | {"goto", "unk_names", "unk_fields", "rom_names", "rom_reads", "data_reads", "invalid_jump",
                              "control_variables", "bus_access", "mixed_partial_writes", "copy_backs"}
# the shared registers that are faithful in both, and those of them that are the CPU's state (the rest are the scratch)
KEPT_REGISTERS = {"xiz"}
STATE_REGISTERS = {"sr_rest", "f_alt_rest", "memory_sp"}
# a result written back through its pointer, whole or the part the function writes (the core's COPY_BACK)
WRITTEN_BACK_RE = re.compile(r"^\t+\*p_(\w+) = (?:\w+|\(\*p_\1 & 0x[0-9A-F]+u\) \| (?:\w+|\(\w+ & 0x[0-9A-F]+u\)));$")
# a partial write, and the value whose other parts it keeps, (VALUE & ~0xFFu) | (the core's PARTIAL_OCCURRENCE, with
# every part: the writer keeps what is under the fourth byte or the high half with 0xFFFFFFu or 0xFFFFu)
PARTIAL_ANY_RE = re.compile(r"& (?:~0x[0-9A-F]+|0xFFFF(?:FF)?)u\) \|")
MASK_RE = re.compile(r"~?0x[0-9A-F]+u")
DECLARATION_RE = re.compile(r"^\t+(?:const )?(?:u?int(?:8|16|32)_t|bool|(?:const )?struct \w+) (.+);$")
# where program.h's hardware names can be: the TMP95C061's registers, the board's, the Z80's RAM and the K2GE
HARDWARE_AREAS = ((0x000000, 0x000100), (0x007000, 0x00C000))


def top_level(text, operator):
	"""'text' split at the operator (" | ", " & ") where no parenthesis is open."""
	parts, depth, start = [], 0, 0
	for position, character in enumerate(text):
		depth += (character in "([") - (character in ")]")
		if not depth and text.startswith(operator, position):
			parts.append(text[start:position])
			start = position + len(operator)
	return parts + [text[start:]]


def kept_value(text):
	"""The value whose other parts an expression keeps: X in "X & ~0xFFu" or "X & ~0x40u & ~0xFF00u", and in what is kept
	of another partial write, "(X & ~0xFFu) | y"."""
	text = text.strip()
	while text.startswith("(") and closing(text, 0) == len(text) - 1:
		text = text[1:-1].strip()
	either = top_level(text, " | ")
	if len(either) == 2 and either[0].startswith("(") and closing(either[0], 0) == len(either[0]) - 1:
		masked = top_level(either[0][1:-1], " & ")
		return kept_value(masked[0]) if len(masked) > 1 and all(map(MASK_RE.fullmatch, masked[1:])) else text
	masked = top_level(text, " & ")
	return kept_value(masked[0]) if len(masked) > 1 and all(map(MASK_RE.fullmatch, masked[1:])) else text


def at_offset(argument):
	"""Whether a view's argument is a reference plus or minus a number, at its top level: `ref + 0x4u`, `p - 2u`."""
	found = re.fullmatch(r"(.+)\s[+-]\s(?:0x[0-9A-Fa-f]+|\d+)u?", argument.strip(), re.S)
	if not found:
		return False
	depth = 0
	for char in found.group(1):
		depth += (char == "(") - (char == ")")
		if depth < 0:
			return False
	return depth == 0


def closing(text, start):
	"""Where the parenthesis that opens at 'start' closes, or -1."""
	depth = 0
	for position in range(start, len(text)):
		depth += (text[position] == "(") - (text[position] == ")")
		if not depth:
			return position
	return -1


def in_place(line):
	"""The core's: True if every partial write on 'line' changes a part of a value and keeps the rest of that same
	value: the variable it assigns ("x = (x & ~0xFFu) | ..."), or a part worked out from the value itself
	("(p & ~0xFFFFu) | (uint16_t)(p + d)")."""
	target = re.match(r"^\s*(\*?[\w>().\-\[\]]+?) = ", line)
	found = False
	for match in PARTIAL_ANY_RE.finditer(line):
		found = True
		end = line.index(")", match.start())
		start = max((position for position in range(match.start()) if line[position] == "("
		             and closing(line, position) == end), default=None)
		if start is None:
			return False
		kept = kept_value(line[start + 1:match.start()])
		if target and kept == target.group(1):
			continue
		if re.match(r"& ~0xF+u\)", match.group(0)) \
				and re.match(r"\s*\(uint\d+_t\)\(\(?" + re.escape(kept) + r"\b", line[match.end():]):
			continue
		return False
	return found


def first_argument(text, start):
	"""The first argument of the call whose '(' is just before 'start'."""
	depth = 0
	for position in range(start, len(text)):
		if text[position] == "(":
			depth += 1
		elif text[position] == ")" and depth:
			depth -= 1
		elif text[position] in ",)" and not depth:
			return text[start:position]
	return text[start:]


def own_names(params, body):
	"""The names of a function's parameters and variables."""
	names = set(re.findall(r"(\w+)(?=\s*(?:,|$))", params))
	for line in body:
		match = DECLARATION_RE.match(line)
		if match is None:
			continue
		depth, part, parts = 0, "", []
		for character in match.group(1):
			depth += (character in "([{") - (character in ")]}")
			if character == "," and not depth:
				parts.append(part)
				part = ""
			else:
				part += character
		for declared in parts + [part]:
			name = re.match(r"[\s*]*(\w+)", declared)
			if name:
				names.add(name.group(1))
	return names


def address_macros(src_dir):
	"""program.h's names over the Pocket's addresses: the RAM variables (RAM8..., ram_at), the macros of a RAM record
	by its address (ram_at) and of a ROM record (data_at)."""
	header = src_dir / "program.h"
	if not header.exists():
		return set(), set(), set()
	text = header.read_text(encoding="ascii")
	variables = set(re.findall(r"^#define (\w+) RAM(?:8|16|32)S?\(", text, re.M)) \
		| set(re.findall(r"^#define (\w+) \(\([\w ]+\*\)ram_at\(", text, re.M))
	ram = set(re.findall(r"^#define (\w+)\(address\) \(\((?:const )?struct \w+ \*\)ram_at\(", text, re.M))
	rom = set(re.findall(r"^#define (\w+)\(address\) \(\((?:const )?struct \w+ \*\)(?:data_at|ref_at)\(", text, re.M))
	return variables, ram, rom


def header_names(src_dir):
	"""The registers the program's functions share (program.h's extern line) and its hardware's real names."""
	shared, hardware = set(), set()
	header = src_dir / "program.h"
	if header.exists():
		text = header.read_text(encoding="ascii")
		for declaration in re.findall(r"^extern uint32_t ([^;*]*);", text, re.M):
			shared |= {name.strip() for name in declaration.split(",") if re.fullmatch(REGISTER, name.strip())}
		for name, address in re.findall(r"^#define (\w+) 0x([0-9A-F]+)u$", text, re.M):
			made_up = NAME_KINDS["address_names"].search(name) or re.fullmatch(r"unk_[0-9A-F]+", name)
			if not name.endswith("_ADDRESS") and not made_up \
					and any(start <= int(address, 16) < end for start, end in HARDWARE_AREAS):
				hardware.add(name)
	return shared, hardware


def copy_line(line):
	"""True where the line is one copy and nothing else: a write of what one read of the same width gives."""
	match = COPY_LINE_RE.match(line)
	return match is not None and closing(match.group(2), match.group(2).index("(")) == len(match.group(2)) - 1


def line_leftovers(lines, index, name, own, shared, hardware):
	"""The kinds of leftover on lines[index], a line of the function 'name': the faithful ones too (FAITHFUL_KINDS)."""
	line = lines[index]
	kinds = {kind for kind, pattern in (LINE_KINDS | NAME_KINDS).items() if pattern.search(line)}
	if "register_names" in kinds:
		found = {match.group(0) for match in NAME_KINDS["register_names"].finditer(line)}
		together = found & (shared - own)
		for kind, names in (("context_registers", KEPT_REGISTERS), ("state_registers", STATE_REGISTERS)):
			if together & names:
				kinds.add(kind)
		if together - KEPT_REGISTERS - STATE_REGISTERS:
			kinds.add("scratch_registers")
		if found == together:
			kinds.discard("register_names")
	copied = name in BLOCK_COPIES and copy_line(line)
	for match in BUS_RE.finditer(line):
		address = first_argument(line, match.end()).strip()
		if address in hardware:
			continue
		worked_out = re.fullmatch(r"\w+", address) is None or not re.match(r"[0-9A-Z]", address)
		if name in MEMORY_ROUTINES and worked_out:
			kinds.add("memory_routines")
		elif copied:
			kinds.add("block_copies")
		elif name in FLASH_ROUTINES and re.fullmatch(rf"(?:{'|'.join(FLASH_ROUTINES[name])})(?: \+ \w+)?", address):
			kinds.add("flash_port")
		elif name in STACK_ROUTINES and re.fullmatch(r"memory_sp(?: [+-] \w+)*", address):
			kinds.add("handed_stacks")
		else:
			kinds.add("bus_access")
	if PARTIAL_ANY_RE.search(line) and not WRITTEN_BACK_RE.match(line):
		kinds.add("partial_in_place" if in_place(line) else "mixed_partial_writes")
	if WRITTEN_BACK_RE.match(line):
		end = index
		while end < len(lines) and WRITTEN_BACK_RE.match(lines[end]):
			end += 1
		# (before an early return only: the function's own last line, 'return carry;' then its closing brace, is its
		# one end, where they are written once, as at the end of a function that returns nothing)
		last = lines[end].startswith("\treturn") and end + 1 < len(lines) and lines[end + 1] == "}" \
			if end < len(lines) else False
		if end < len(lines) and lines[end].strip().startswith("return") and not last:
			kinds.add("copy_backs")
	return kinds


def hidden_lines(src_dir):
	"""{function: how many of its lines have what the text does not show} from decompile_program.py's two lists: each
	store of a split one, and one line for each of whole_bits' (a copy of the code has more). None if a list is
	missing where the program's writer wrote the C."""
	hidden = Counter()
	for list_name, lines_of in (("split_stores.txt", lambda words: int(words[4])), ("whole_bits.txt", lambda words: 1)):
		if listed_names(src_dir, list_name) is None:
			return None
		if (src_dir / list_name).exists():
			for row in (src_dir / list_name).read_text(encoding="ascii").splitlines():
				if row.strip():
					hidden[row.split()[1]] += lines_of(row.split())
	return hidden


def clean_measure(src_dir):
	"""The measures, by function and by line of code (the core's: no comment, blank or brace's line). A dictionary:
	functions, lines; by the core's rule, clean_functions, clean_lines, with no leftover at all, and
	faithful_functions, faithful_lines, with none but CORE_FAITHFUL's (a parameter named after a register leaves its
	function out of both); strict_functions, strict_lines, with none but FAITHFUL_KINDS' (a parameter's name or the
	function's own made of a register, a flag or an address leaves the function out, and so do hidden lines); on_line:
	a Counter of the lines that have each kind; only, strict_only: of those where it is the only one that keeps the
	line from being faithful, or strict; left: {the kinds that keep a line from being faithful: how many lines}; known:
	whether both lists of hidden lines are there (the strict ones need them); missing: the listed routines the C has no
	function of."""
	shared, hardware = header_names(src_dir)
	hidden = hidden_lines(src_dir)
	found, copies = Counter(), Counter()
	on_line, only, strict_only, left_kinds, names = Counter(), Counter(), Counter(), Counter(), set()
	for path in game_files(src_dir):
		text = path.read_text(encoding="ascii", errors="replace").splitlines()
		for name, start, end, params in parse_functions(text):
			names.add(name)
			own = own_names(params, text[start + 2:end])
			clean = faithful = strict = total = 0
			for index in range(start + 2, end):
				line = text[index]
				if line.strip() in ("", "{", "}") or line.startswith(("/*", "   ", " *")) or BLOCK_COMMENT_RE.match(line):
					continue		# (a step's comment inside the body, 0.1.9: not a line of code)
				total += 1
				copies[name] += name in BLOCK_COPIES and copy_line(line)
				kinds = line_leftovers(text, index, name, own, shared, hardware)
				left, strict_left = (kinds & CORE_KINDS) - CORE_FAITHFUL, kinds - FAITHFUL_KINDS
				clean += not kinds & CORE_KINDS
				faithful += not left
				strict += not strict_left
				on_line.update(kinds)
				if left:
					left_kinds[frozenset(left)] += 1
				for one, counter in ((left, only), (strict_left, strict_only)):
					if len(one) == 1:
						counter.update(one)
			params_named = not NAME_KINDS["register_names"].search(params)
			named = not any(pattern.search(f"{name} {params}") for pattern in NAME_KINDS.values())
			apart = min((hidden or {}).get(name, 0), total)
			found["functions"] += 1
			found["lines"] += total
			found["clean_functions"] += params_named and clean == total
			found["faithful_functions"] += params_named and faithful == total
			found["strict_functions"] += named and not apart and strict == total
			found["clean_lines"] += clean
			found["faithful_lines"] += faithful
			found["strict_lines"] += max(strict - apart, 0)
	listed = set(MEMORY_ROUTINES) | set(BLOCK_COPIES) | set(FLASH_ROUTINES) | set(STACK_ROUTINES)
	missing = sorted(listed - names) if (src_dir / "program.h").exists() else []
	missing += [f"copy lines past the block copies of {name}" for name, count in sorted(copies.items())
	            if count > len(BLOCK_COPIES.get(name, "").split())]
	return {**{key: found[key] for key in (
		"functions", "lines", "clean_functions", "clean_lines", "faithful_functions", "faithful_lines",
		"strict_functions", "strict_lines")}, "on_line": on_line, "only": only, "strict_only": strict_only,
		"left": left_kinds, "known": hidden is not None, "missing": missing}


def only_passed(name, body):
	"""Simpsons' core's rule as it is there (its NOISE_PASSED_VALUES), for --passed alone: True if the code ('body',
	the function's lines) only passes the value of variable 'name' along: declared, copied from or to its pointer,
	given to calls (as itself or &name), set by a call, handed back, or kept in part while the code sets its other
	byte ((name & 0xFFu) | ...). The measure does not use it."""
	plain = name[2:] if name.startswith("p_") else name
	word = re.compile(rf"(?<![\w.>])\*?&?{re.escape(name)}\b(?!\()")
	argument = re.compile(rf"\w\((?:[^;]*?(?:\(|, ))?&?{re.escape(name)}(?:,|\))")
	operated = re.compile(rf"[-+*/&|^<>=!]\s*{re.escape(name)}\b|\b{re.escape(name)}\s*[-+*/|^<>!]"
	                      rf"|\({re.escape(name)}\)->|\[{re.escape(name)}\]?")
	kept = re.compile(rf"\(\(?(?:uint\d+_t\))?{re.escape(name)} & 0xFFu\) \| ")
	for line in body:
		text = line.strip()
		if re.match(r"(?:const )?(?:uint\d+_t|int\d+_t|bool|struct \w+ \*?) ", text) or not word.search(text):
			continue
		if re.fullmatch(rf"{plain} = (?:\(uint\d+_t\))?\*p_{plain};|\*?\w+ = {re.escape(name)};|return {re.escape(name)};"
		                rf"|{re.escape(name)} = (?:\(uint\d+_t\))?\*?[a-z_]\w*(?:\(.*\))?;", text):
			continue
		if name.startswith("p_") and re.fullmatch(
				rf"\*{re.escape(name)} = [^;]*;|\w+ = [^;]*\*{re.escape(name)}\b[^;]*;", text) and text.count(name) == 1:
			continue
		rest = kept.sub("", text)
		if argument.search(rest) and not operated.search(rest.replace(f"&{name}", "")):
			continue
		if rest != text and not word.search(rest):
			continue
		return False
	return True


def passed_values(src_dir):
	"""Every parameter and variable named after a register or a flag, as (function, name, kind, whether it is a
	parameter, whether only_passed takes it)."""
	found = []
	for path in game_files(src_dir):
		text = path.read_text(encoding="ascii", errors="replace").splitlines()
		for function, start, end, params in parse_functions(text):
			body = text[start + 2:end]
			given = own_names(params, [])
			for name in sorted(own_names(params, body)):
				kind = next((kind for kind in ("register_names", "flag_names") if NAME_KINDS[kind].fullmatch(name)), None)
				if kind is not None:
					found.append((function, name, kind, name in given, only_passed(name, body)))
	return found


def print_measure(measure, kinds):
	"""The measure's lines, and with 'kinds' the lines that each kind of leftover is on."""
	functions, lines = max(measure["functions"], 1), max(measure["lines"], 1)
	print()
	for what, rule in (("clean", "by the core's rule"), ("faithful", "by the core's rule"), ("strict", "by this meter's own")):
		most = "" if measure["known"] or what != "strict" else ", at most (a list of hidden lines is missing)"
		print(f"{what} ({rule}): {measure[what + '_functions']} of {measure['functions']} functions "
		      f"({measure[what + '_functions'] * 100 / functions:.1f}%), {measure[what + '_lines']} of {measure['lines']} "
		      f"lines of code ({measure[what + '_lines'] * 100 / lines:.1f}%){most}")
	if kinds:
		print("\nfor each kind of leftover, its lines and those where it is the only one, by each rule (-: the rule does not "
		      "look for it)")
		print(f"{'':<24}{'lines':>8}{'faithful':>10}{'strict':>10}")
		for kind, number in measure["on_line"].most_common():
			core = "faithful" if kind in CORE_FAITHFUL else str(measure["only"][kind]) if kind in CORE_KINDS else "-"
			strict = "faithful" if kind in FAITHFUL_KINDS else str(measure["strict_only"][kind])
			print(f"{kind:<24}{number:>8}{core:>10}{strict:>10}")


def print_passed(src_dir):
	"""How many of the names only_passed takes: a number apart, which no measure uses."""
	found = passed_values(src_dir)
	print(f"\n{'only passed along':<24}{'names':>8}{'taken':>8}")
	for kind in ("register_names", "flag_names"):
		for given, what in ((True, "parameters"), (False, "variables")):
			names = [passed for _, _, this, parameter, passed in found if this == kind and parameter == given]
			print(f"{kind + ', ' + what:<28}{len(names):>4}{sum(names):>8}")


def load_baseline(path):
	"""Load the baseline counts from the file."""
	baseline = {}
	if path.exists():
		for line in path.read_text().splitlines():
			line = line.strip()
			if not line:
				continue
			parts = line.split()
			if len(parts) >= 2:
				key = parts[0]
				try:
					value = int(parts[1])
					baseline[key] = value
				except ValueError:
					pass
	return baseline


def save_baseline(path, counts):
	"""Save the counts as the baseline."""
	lines = []
	for key in KEY_ORDER + MEASURED:
		lines.append(f"{key} {counts[key]}")
	path.write_text("\n".join(lines) + "\n")


def main():
	parser = argparse.ArgumentParser(description="Count the decompiler's leftovers in a decompiled C program.")
	parser.add_argument("--src", type=Path, default=Path("build/decompiled"), help="Directory with the .c files")
	parser.add_argument("--save", action="store_true", help="Write the counts as the baseline")
	parser.add_argument("--symbols", type=Path, default=Path("symbols.txt"),
	                    help="The program's names and addresses (symbols.txt): its functions' order and its routines")
	parser.add_argument("--kinds", action="store_true",
	                    help="Also the lines with each kind of leftover, and those where it is the only one")
	parser.add_argument("--passed", action="store_true",
	                    help="Also the names after a register or a flag that only pass a value along, by Simpsons' rule: "
	                         "a number apart, which the measure does not use")
	args = parser.parse_args()

	baseline_path = Path("tools/noise_baseline.txt")

	counts = count_noise(args.src, args.symbols)
	measure = clean_measure(args.src)
	for key in MEASURED:
		total = measure["lines" if key.endswith("lines") else "functions"]
		known = measure["known"] or not key.startswith("strict")
		counts[key] = measure[key] * 1000 // max(total, 1) if known else None
	if measure["missing"]:
		sys.exit(f"the meter's lists of routines: {args.src} has no function {', '.join(measure['missing'])}")

	if args.save:
		for key in ("split_stores", "whole_bits"):
			if counts[key] is None:
				sys.exit(f"{args.src} has no {key}.txt: that count is not known, nothing saved")
		save_baseline(baseline_path, counts)
		print(f"Baseline saved to {baseline_path}")
		return

	baseline = load_baseline(baseline_path)

	# Print the table
	print(f"{'key':<20} {'now':>10} {'baseline':>10} {'change':>10}")
	for key in KEY_ORDER + MEASURED:
		now = counts[key]
		base = baseline.get(key, 0)
		if now is None:
			print(f"{key:<20} {'?':>10} {base:>10} {'?':>10}")
			continue
		change = now - base
		print(f"{key:<20} {now:>10} {base:>10} {change:>10}")

	print_measure(measure, args.kinds)
	if args.passed:
		print_passed(args.src)

	# Check for failure conditions
	if baseline:
		failures = []
		for key in KEY_ORDER:
			if key in ("functions", "lines", "trace_calls", "clean_functions", "bus_registers", "u32_values"):
				continue
			if counts[key] is None:
				failures.append(f"{key} is not known: {args.src} has no {key}.txt")
				continue
			if counts[key] > baseline.get(key, 0):
				failures.append(f"{key} went up from {baseline.get(key, 0)} to {counts[key]}")
		for key in MEASURED:
			if counts[key] is None:
				failures.append(f"{key} is not known: {args.src} has no split_stores.txt or no whole_bits.txt")
			elif counts[key] < baseline.get(key, 0):
				failures.append(f"{key} went down from {baseline[key]} to {counts[key]}")
		if counts["clean_functions"] < baseline.get("clean_functions", 0):
			failures.append(f"clean_functions went down from {baseline.get('clean_functions', 0)} to {counts['clean_functions']}")
		if failures:
			print("\nFailures:")
			for f in failures:
				print(f"  {f}")
			sys.exit(1)


if __name__ == "__main__":
	main()
