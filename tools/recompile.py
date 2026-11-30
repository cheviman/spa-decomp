"""
Name:        recompile.py
Description: Sonic Pocket Adventure's program translated to C an instruction at a time (console-decomp's
             tlcs900/translate.py): build/generated/translated*.c, from the user's own cartridge and BIOS
Version:     0.4.0
Created:     28-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The instructions are the listing's (build/asm/cartridge_map.tsv's code rows, tools/listing_map.py), each
translated from the cartridge's bytes and checked against its length there; a case's comment is the listing's
line. The cartridge is the user's (rom/, known by its CRC32): what this writes is the game's code and stays in
build/. CMake builds it into ngpref_translated when build/generated/translated.c is there (CMakeLists.txt),
which runs it beside MAME's core: --check-translated (docs/plan.md, the nineteenth round), or alone from the
hand-over on: --run-translated (the twentieth round).

Besides the cartridge's code, what the program runs of the rest: the BIOS's routines it goes on using (its
interrupt handlers, SWI 1, the system calls through FFFE00), translated from the user's BIOS (rom/, CRC32
6EEB6F40) at every address the scenarios' traces (ngpref --trace) say the TMP95C061 ran there, with the code
those reach by their jumps and calls; and the two routines WRITE_FLASH_RAM and CLR_FLASH_RAM copy to
6E00 and call there (OVERLAYS), as overlays: translated at 6E00 from the cartridge's bytes, each instruction run
only where the RAM holds those bytes.
  py tools/recompile.py [--rom rom] [--map build/asm/cartridge_map.tsv] [--listing build/asm/Main.lst]
                        [--out build/generated] [--trace FILE ...]
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "console"))
sys.path.insert(0, str(ROOT / "tools"))
import re  # noqa: E402
import zlib  # noqa: E402

from extract_assets import find_rom  # noqa: E402
from tlcs900 import disassembler as dis  # noqa: E402
from tlcs900.analysis import Program  # noqa: E402
from tlcs900.functions import translate_functions  # noqa: E402
from tlcs900.translate import translate  # noqa: E402

CARTRIDGE = 0x200000
BIOS = 0xFF0000
BIOS_CRC = 0x6EEB6F40
# The code the program copies into RAM and runs there: (the copy's source in the cartridge, its length, where it
# runs). Both go to 6E00: WRITE_FLASH_RAM's LDIR at 3F1F54 copies sub_3F1F79, CLR_FLASH_RAM's at 3F2032 loc_3F2195.
OVERLAYS = [(0x3F1F79, 0x73, 0x6E00), (0x3F2195, 0x62, 0x6E00)]


def find_bios(folder):
	"""The NGPC BIOS in 'folder' (64 KB, CRC32 6EEB6F40), or None."""
	for path in sorted(Path(folder).iterdir()):
		if path.is_file() and path.stat().st_size == 0x10000 and zlib.crc32(path.read_bytes()) == BIOS_CRC:
			return path
	return None


def bios_instructions(bios, traces):
	"""{address: length} of the BIOS's code: every address of it a trace says ran, and what those reach by their
	jumps, branches and calls (a path stops at an instruction that does not decode, or that would overlap one
	already found); and the number of addresses the traces gave."""
	image = bytearray(0x1000000)
	image[BIOS:] = bios
	memory = dis.FlatMemory(bytes(image), 0xFFFFFF)
	ran = set()
	for trace in traces:
		for line in Path(trace).read_text(encoding="utf-8").splitlines():
			if line and not line.startswith("#") and int(line, 16) >= BIOS:
				ran.add(int(line, 16))
	found = {}
	covered = {}
	work = sorted(ran, reverse=True)
	while work:
		address = work.pop()
		while BIOS <= address < 0x1000000 and address not in found:
			instruction = dis.decode(memory, address)
			span = range(address, address + instruction.length)
			if instruction.flow == dis.FLOW_INVALID or any(at in covered for at in span):
				if address in ran:
					raise SystemExit(f"the BIOS's instruction at {address:06X}, which ran, does not decode or overlaps another")
				break
			found[address] = instruction.length
			for at in span:
				covered[at] = address
			if instruction.target is not None and instruction.flow in (dis.FLOW_JUMP, dis.FLOW_BRANCH, dis.FLOW_CALL):
				work.append(instruction.target)
			if instruction.flow in (dis.FLOW_JUMP, dis.FLOW_RETURN):
				break
			address += instruction.length
	return found, len(ran)


def load_banks(paths):
	"""{address: bank} from ngpref --banks files; an instruction seen in two banks raises (the lift needs one)."""
	banks = {}
	for path in paths:
		for line in Path(path).read_text(encoding="utf-8").splitlines():
			if line and not line.startswith("#"):
				address, found = line.split()
				banks.setdefault(int(address, 16), set()).update(int(bank) for bank in found)
	# an instruction that ran in two banks has none: MAME's operation runs it, on the bank of the moment
	return {address: found.pop() if len(found) == 1 else None for address, found in banks.items()}


def function_banks(program, ran, sources=None):
	"""The bank of every instruction: the one it ran with, else that of the instruction before it in its
	function's body that ran (by address), else the one the function starts in. A function whose own first
	instruction did not run (others that did can be code that it shares with another function) starts in
	the bank of what calls it or goes on to it (the code and the recorded jumps and calls through a register), when
	all that is known of it agrees, and the bank its own LDFs set from there; else 0. 'sources', a dictionary, takes
	how each function's bank is known: "measured", "called" (inferred so), "differ" (what calls it does not agree,
	or runs in more than one bank) or "none" (nothing that calls it is known, or only such functions do)."""
	banks, unknown = {}, {}
	sources = {} if sources is None else sources
	for entry, body in program.bodies.items():
		order = sorted(body)
		if entry not in ran:
			unknown[entry] = order
			continue
		sources[entry] = "measured"
		current = next((ran[address] for address in [entry] + order if ran.get(address) is not None), 0)
		for address in order:
			if address in ran and ran[address] is None:
				banks.setdefault(address, None)
				continue
			current = ran.get(address, current)
			banks.setdefault(address, current)

	def settle(entry, bank, how):
		sources[entry] = how
		for address in unknown.pop(entry):
			instruction = program.instructions[address]
			if address in ran:
				banks.setdefault(address, ran[address])
				continue
			banks.setdefault(address, bank)
			if instruction.mnemonic == "ldf":
				bank = instruction.operands[0].value & 3

	owner = {}
	for entry, body in program.bodies.items():
		for address in body:
			owner.setdefault(address, set()).add(entry)
	while unknown:
		# the ones that what is known calls in one bank; when there are no more, one with nothing known that calls it
		# (bank 0), or the first that what calls it does not agree on, and on from there
		found = {}
		for entry in sorted(unknown):
			callers = [address for address in program.callers.get(entry, ()) if address in banks]
			if callers:
				found[entry] = callers, {program.instructions[address].operands[0].value & 3
				                         if program.instructions[address].mnemonic == "ldf" else banks[address]
				                         for address in callers}
		agreed = {entry: (callers, given) for entry, (callers, given) in found.items()
		          if len(given) == 1 and None not in given}
		for entry, (callers, given) in agreed.items():
			sure = all(sources[caller] in ("measured", "called") for address in callers
			           for caller in owner[address] if caller in sources)
			settle(entry, given.pop(), "called" if sure else "none")
		if not agreed:
			entry = min(unknown.keys() - found.keys(), default=min(unknown))
			settle(entry, 0, "differ" if entry in found else "none")
	return banks


def main():
	parser = argparse.ArgumentParser(description=__doc__.split("\n")[2].strip())
	parser.add_argument("--rom", default=str(ROOT / "rom"))
	parser.add_argument("--map", default=str(ROOT / "build" / "asm" / "cartridge_map.tsv"))
	parser.add_argument("--listing", default=str(ROOT / "build" / "asm" / "Main.lst"))
	parser.add_argument("--out", default=str(ROOT / "build" / "generated"))
	parser.add_argument("--trace", nargs="*", default=[], help="ngpref --trace files: the BIOS's code they ran")
	parser.add_argument("--banks", nargs="*", default=[], help="ngpref --banks files: the register bank each "
	                    "instruction ran with")
	parser.add_argument("--lifted", action="store_true", help="the function form's data instructions as the "
	                    "lift's C (tlcs900/lift.py) instead of MAME's operations")
	parser.add_argument("--jumps", nargs="*", default=[], help="ngpref --jumps files: where the jumps and calls "
	                    "through a register went")
	args = parser.parse_args()
	path = find_rom(args.rom)
	if path is None:
		raise SystemExit(f"no Sonic Pocket Adventure cartridge in {args.rom}")
	image = Path(path).read_bytes()
	# its lines as the map numbers them: split at the line feeds only (the listing holds form feeds and 85h,
	# which splitlines() would split at too)
	with open(args.listing, encoding="latin-1", newline="") as f:
		listing = [line.rstrip("\r") for line in f.read().split("\n")]
	instructions, comments = {}, {}
	for line in Path(args.map).read_text(encoding="utf-8").splitlines():
		if line.startswith("#"):
			continue
		start, length, kind, _label, _crc, source = line.split("\t")
		if kind != "code":
			continue
		address = int(start, 16)
		instructions[address] = int(length)
		# the listing's line: "(1) N/  ADDRESS : BYTES   MNEMONIC OPERANDS ; comment" (the bytes dropped)
		text = listing[int(source) - 1].split(" : ", 1)[-1] if source.isdigit() else ""
		words = text.split(";")[0].split()
		while words and len(words[0]) == 2 and all(ch in "0123456789ABCDEF" for ch in words[0]):
			words.pop(0)
		comments[address] = " ".join(words)[:80]

	bios = find_bios(args.rom)
	if bios is None:
		raise SystemExit(f"no NGPC BIOS (CRC32 {BIOS_CRC:08X}) in {args.rom}")
	bios = bios.read_bytes()
	bios_code, ran = bios_instructions(bios, args.trace)
	cartridge_count = len(instructions)
	instructions.update(bios_code)

	def read_byte(address):
		if address >= BIOS:
			return bios[address - BIOS]
		return image[address - CARTRIDGE]

	overlays = []
	for source, length, base in OVERLAYS:
		code = {base + address - source: size for address, size in instructions.items()
		        if source <= address < source + length}
		if sum(code.values()) != length:
			raise SystemExit(f"the overlay from {source:06X}: the listing's code there is not its {length:X}h bytes")
		notes = {base + address - source: comments[address] for address in instructions
		         if source <= address < source + length and address in comments}

		def overlay_byte(address, source=source, base=base):
			return image[source + address - base - CARTRIDGE]

		overlays.append((f"ram_{source:06X}", overlay_byte, code, notes))

	count, failures = translate(read_byte, instructions, args.out, "Sonic the Hedgehog Pocket Adventure", comments,
	                            overlays)
	total = len(instructions) + sum(len(code) for _, _, code, _ in overlays)
	print(f"translated: {count} of {total} instructions to {args.out} (the cartridge's {cartridge_count}, the BIOS's "
	      f"{len(bios_code)} from {ran} addresses its traces ran, the overlays' "
	      f"{sum(len(code) for _, _, code, _ in overlays)})")
	for address, what in failures[:40]:
		print(f"  {address:06X}: {what}")
	if len(failures) > 40:
		print(f"  ... {len(failures) - 40} more")

	# The function form (tlcs900/functions.py): the program split into functions (tlcs900/analysis.py) from its
	# entries, and each copy in RAM a program of its own
	def read_long(address):
		return sum(read_byte(address + offset) << (8 * offset) for offset in range(4))

	entries = {read_long(0x20001C) & 0xFFFFFF: None}
	for table in (0xFFFF00, 0xFFFE00):
		for index in range(64):
			target = read_long(table + 4 * index) & 0xFFFFFF
			if target in instructions:
				entries.setdefault(target, None)
	names = {}
	for line in (ROOT / "symbols.txt").read_text(encoding="utf-8").splitlines():
		words = line.split("#", 1)[0].split()
		if len(words) >= 3 and words[1] == "func":
			names[int(words[0], 16)] = words[2]
	entries.update({address: name for address, name in names.items() if address in instructions})
	computed = {}
	for jumps in args.jumps:
		for line in Path(jumps).read_text(encoding="utf-8").splitlines():
			if line and not line.startswith("#"):
				origin, target = (int(word, 16) for word in line.split())
				computed.setdefault(origin, []).append(target)
	waits = [int(word, 16) for word in re.findall(r"0x([0-9A-Fa-f]{6})",
	                                                (ROOT / "runtime" / "src" / "frame_waits.c").read_text(encoding="utf-8"))]
	program = Program(read_byte, instructions, entries, computed)
	parts = [(program, read_byte, "", None)]
	for name, overlay_byte, code, _notes in overlays:
		base = min(code)
		overlay = Program(overlay_byte, code, {base: None}, {})
		guard = bytes(overlay_byte(base + offset) for offset in range(sum(code.values())))
		parts.append((overlay, overlay_byte, f"_{name}", guard))
	banks = None
	if args.lifted:
		banks = function_banks(program, load_banks(args.banks))
		for overlay, _byte, _suffix, _guard in parts[1:]:
			banks.update({address: load_banks(args.banks).get(address, 3) for address in overlay.instructions})
	functions, failures = translate_functions(args.out, "Sonic the Hedgehog Pocket Adventure", parts, comments, waits,
	                                          banks)
	print(f"functions: {functions} ({program.summary()}; the overlays' {len(parts) - 1}), {len(failures)} not written")
	for entry, what in failures[:40]:
		print(f"  {entry:06X}: {what}")


if __name__ == "__main__":
	main()
