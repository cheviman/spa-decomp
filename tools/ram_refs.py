"""
Name:        ram_refs.py
Description: the instructions of AS's listing (build/asm/Main.lst) that read, write or take the address of given
             RAM addresses, or of given offsets from an index register in given functions, with each access's
             direction and width
Version:     0.1.2
Created:     28-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The RAM's names and their types (docs/plan.md, step 7) are checked here against the code: an address's readers and
writers, by the instruction that touches it, and the width the instruction gives it. The width of a memory operand
is the TLCS-900/H's own, from the instruction's first byte (80-8F and C0-C5 a byte, 90-9F and D0-D5 a word, A0-AF
and E0-E5 a long; B0-BF and F0-F5 the destination's, whose width is the operation's: a word's mnemonic ends in w
in AS, or the register's). A record's fields, reached through a register (XIZ is the running object's), are
listed by --field in the functions given. One JSON object a line.
  py tools/ram_refs.py [--listing build/asm/Main.lst] [--symbols symbols.txt] ADDR [ADDR ...]
  py tools/ram_refs.py [--listing ...] [--symbols ...] --field OFF [--reg XIZ] --in FUNC [FUNC ...]
"""
import argparse
import json
import re

# MAME's TLCS-900 mnemonics (dasm900.cpp's s_mnemonic, but db); AS writes a word's operation with a w, and DI
MNEMONICS_BASE = """adc add and andcf bit bs1b bs1f call calr ccf chg cp cpd cpdw cpdr cpdrw cpi cpir cpirw cpiw
	cpl daa dec decf decw div divs djnz ei ex exts extz halt inc incf incw jp jr jrl ld lda ldc ldcf ldd lddr lddrw
	lddw ldf ldi ldir ldirw ldiw ldw ldx link max mdec1 mdec2 mdec4 minc1 minc2 minc4 mirr mul mula muls neg nop
	normal or orcf paa pop popw push pushw rcf res ret retd reti rl rlc rlcw rld rlw rr rrc rrcw rrd rrw sbc scc
	scf set sla slaw sll sllw sra sraw srl srlw stcf sub swi tset unlk xor xorcf zcf""".split()
MNEMONICS = set(MNEMONICS_BASE) | {mnemonic + "w" for mnemonic in MNEMONICS_BASE} | {"di"}

NUMBERED = re.compile(r"^\(\d+\)\s*\d+/\s*([0-9A-F]+) : (.*)$")
LABEL = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):")

REGISTER_SIZES = {}
for names, size in (("A W B C D E H L", 1), ("WA BC DE HL IX IY IZ SP", 2), ("XWA XBC XDE XHL XIX XIY XIZ XSP", 4)):
	for name in names.split():
		REGISTER_SIZES[name] = size
WRITES = {"ld", "pop", "stcf", "ldx"}
CHANGES = {"ex", "inc", "dec", "add", "adc", "sub", "sbc", "and", "or", "xor", "rlc", "rrc", "rl", "rr", "sla",
	"sra", "sll", "srl", "rld", "rrd", "set", "res", "chg", "tset"}
NUMBER = re.compile(r"^(?:([0-9][0-9A-Fa-f]*)[hH]|([0-9]+))$")
NAME_OFFSET = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(?:([+-])\s*([0-9][0-9A-Fa-f]*[hH]|[0-9]+))?$")


def number(text):
	"""A number AS writes: hex with an h, or decimal; None for anything else."""
	match = NUMBER.match(text)
	if not match:
		return None
	return int(match.group(1), 16) if match.group(1) else int(match.group(2))


def load_symbols(path):
	"""symbols.txt's names by address: (address, kind, name), sorted, and name -> address."""
	symbols, names = [], {}
	for line in open(path, encoding="utf-8"):
		text, _, comment = line.partition("#") if not line.startswith("#") else ("", "", "")
		parts = text.split()
		if len(parts) >= 3 and parts[0] not in ("struct", "field", "scoped", "comment", "param", "result", "local"):
			symbols.append((int(parts[0], 16), parts[1], parts[2]))
			# the listing's name of one names.txt renamed (the comment's "Valley Bell's NAME"): the listing's text has it
			listing = re.match(r"\s*Valley Bell's (\w+)", comment)
			if listing:
				names[listing.group(1)] = int(parts[0], 16)
	symbols.sort()
	names.update({name: address for address, kind, name in symbols})
	return symbols, names


def resolve(expression, names):
	"""An expression's value when it is a name, a name and an offset, or a number; None otherwise."""
	expression = expression.strip()
	value = number(expression)
	if value is not None:
		return value
	match = NAME_OFFSET.match(expression)
	if not match or match.group(1) not in names:
		return None
	value = names[match.group(1)]
	if match.group(2):
		offset = number(match.group(3))
		value += offset if match.group(2) == "+" else -offset
	return value


def base_mnemonic(mnemonic):
	"""The operation without AS's word suffix."""
	if mnemonic.endswith("w") and mnemonic[:-1] in MNEMONICS_BASE:
		return mnemonic[:-1]
	return mnemonic


def width_of(first, mnemonic, operands, index):
	"""The width of the memory operand at index, from the instruction's first byte."""
	if 0x80 <= first <= 0x8F or 0xC0 <= first <= 0xC5:
		return 1
	if 0x90 <= first <= 0x9F or 0xD0 <= first <= 0xD5:
		return 2
	if 0xA0 <= first <= 0xAF or 0xE0 <= first <= 0xE5:
		return 4
	if 0xB0 <= first <= 0xBF or 0xF0 <= first <= 0xF5:
		if mnemonic in ("jp", "call"):
			return "code"
		if mnemonic == "lda":
			return "addr"
		if base_mnemonic(mnemonic) != mnemonic:
			return 2
		for other, operand in enumerate(operands):
			if other != index and operand.upper() in REGISTER_SIZES:
				return REGISTER_SIZES[operand.upper()]
		return 1
	if first == 0x08:
		return 1
	if first == 0x0A:
		return 2
	return "unknown"


def direction_of(mnemonic, index):
	"""Whether the memory operand at index is read, written or both."""
	base = base_mnemonic(mnemonic)
	if mnemonic in ("jp", "call"):
		return "x"
	if mnemonic == "lda":
		return "addr"
	if base in ("inc", "dec", "set", "res", "chg", "tset", "stcf"):
		return "rw"
	if index == 0 and base in WRITES:
		return "w"
	if index == 0 and base in CHANGES:
		return "rw"
	return "r"


def instructions(path):
	"""Every instruction of the listing: (address, line number, mnemonic, operands, first byte, text)."""
	with open(path, encoding="latin-1") as listing:
		for line_number, line in enumerate(listing, 1):
			line = line.rstrip("\r\n")
			if "symbol table (* = unused):" in line:
				break
			match = NUMBERED.match(line)
			if not match:
				continue
			field, source = match.group(2)[:20], match.group(2)[20:].strip()
			named = LABEL.match(source)
			if named:
				source = source[named.end():]
			code = source.split(";")[0].strip()
			words = code.split(None, 1)
			if not words or words[0].lower() not in MNEMONICS or not field.split():
				continue
			mnemonic = words[0].lower()
			operands = [operand.strip() for operand in words[1].split(",")] if len(words) > 1 else []
			yield (int(match.group(1), 16), line_number, mnemonic, operands, int(field.split()[0], 16),
				" ".join(code.split()))


def covers(start, width, wanted):
	"""Whether an access at start of that width touches the wanted address."""
	if isinstance(width, int):
		return start <= wanted < start + width
	return start == wanted


def operand_access(operand, index, mnemonic, operands, first, value_of):
	"""(value, direction, width) of an operand value_of resolves, or None."""
	if operand.startswith("(") and operand.endswith(")"):
		value = value_of(operand[1:-1], True)
		if value is None:
			return None
		return value, direction_of(mnemonic, index), width_of(first, mnemonic, operands, index)
	value = value_of(operand, False)
	if value is None:
		return None
	return value, "addr", "addr"


def containing(symbols, address):
	"""The func or code label at or below the address."""
	found = None
	for symbol_address, kind, name in symbols:
		if symbol_address > address:
			break
		if kind in ("func", "code"):
			found = name
	return found


def find(listing, symbols, wanted, value_of, inside):
	"""The accesses to each wanted value: wanted -> list of accesses."""
	result = {value: [] for value in wanted}
	for address, line_number, mnemonic, operands, first, text in instructions(listing):
		if not inside(address):
			continue
		accesses = [operand_access(operand, index, mnemonic, operands, first, value_of)
			for index, operand in enumerate(operands)]
		for value in wanted:
			for access in accesses:
				if access and covers(access[0], access[2], value):
					result[value].append({"at": "%06X" % address, "line": line_number,
						"func": containing(symbols, address), "text": text, "dir": access[1], "width": access[2]})
					break
	return result


def main():
	parser = argparse.ArgumentParser(description=__doc__.split("\n")[2].strip())
	parser.add_argument("--listing", default="build/asm/Main.lst")
	parser.add_argument("--symbols", default="symbols.txt")
	parser.add_argument("--field")
	parser.add_argument("--reg", default="XIZ")
	parser.add_argument("--in", dest="inside", nargs="+")
	parser.add_argument("addresses", nargs="*")
	args = parser.parse_args()
	symbols, names = load_symbols(args.symbols)
	if args.field is not None:
		offset = int(args.field, 16)
		register = re.compile(r"^" + re.escape(args.reg) + r"\s*(?:([+-])\s*([0-9][0-9A-Fa-f]*[hH]|[0-9]+))?$",
			re.IGNORECASE)
		ranges = []
		for text in args.inside:
			start = int(text, 16)
			ends = [address for address, kind, name in symbols if address > start and kind in ("func", "data")]
			ranges.append((start, min(ends) if ends else 0x400000))

		def value_of(expression, parenthesized):
			if not parenthesized:
				return None
			match = register.match(expression.strip())
			if not match:
				return None
			if not match.group(1):
				return 0
			value = number(match.group(2))
			return value if match.group(1) == "+" else -value

		found = find(args.listing, symbols, [offset], value_of,
			lambda address: any(start <= address < end for start, end in ranges))
		print(json.dumps({"addr": "+%X" % offset, "reg": args.reg, "in": args.inside, "accesses": found[offset]}))
		return
	wanted = [int(text, 16) for text in args.addresses]
	found = find(args.listing, symbols, wanted, lambda expression, parenthesized: resolve(expression, names),
		lambda address: True)
	for value in wanted:
		below = [symbol for symbol in symbols if symbol[0] <= value and symbol[1] not in ("func", "code", "data")]
		exact = [symbol for symbol in below if symbol[0] == value]
		symbol = exact[0] if exact else (below[-1] if below else (value, None, None))
		name = symbol[2] if exact or symbol[2] is None else "%s+%X" % (symbol[2], value - symbol[0])
		print(json.dumps({"addr": "%06X" % value, "symbol": name, "symbol_addr": "%06X" % symbol[0],
			"kind": symbol[1], "label": bool(exact), "accesses": found[value]}))


if __name__ == "__main__":
	main()
