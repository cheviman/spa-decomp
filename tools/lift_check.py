"""
Name:        lift_check.py
Description: the lift's check on Sonic Pocket Adventure's program: build/lift/lift_check.c (console-decomp's
             tlcs900/lift_check.py), the lifted C against MAME's operation for each form of instruction
Version:     0.1.0
Created:     29-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The instructions and the register bank of each are the ones tools/decompile_program.py writes the C from (its
load_program: the listing's and the BIOS's the traces ran; the bank the scenarios ran an instruction with, ngpref
--banks, and the one tools/recompile.py's function_banks infers for the rest from the instructions around it in its
function), so it needs that tool's --jumps too. It prints how many instructions have a measured bank, how many an
inferred one, and how many of each it checks. CMake builds build/lift/lift_check.c into lift_check when it is there;
it prints each instruction whose lifted C differs from MAME's operation.
  py tools/lift_check.py [--trace FILE ...] [--jumps FILE ...] [--banks FILE ...]
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "console"))
sys.path.insert(0, str(ROOT / "tools"))
from extract_assets import find_rom  # noqa: E402
import decompile_program  # noqa: E402
import recompile  # noqa: E402
from tlcs900 import disassembler as dis  # noqa: E402
from tlcs900 import lift  # noqa: E402
from tlcs900.lift_check import write_check  # noqa: E402


def measured_banks(paths):
	"""The addresses the scenarios ran in one bank, with the source of the code the program copies into RAM where
	its copy ran (decompile_program.load_program's own rule)."""
	ran = recompile.load_banks(paths)
	for source, length, base in recompile.OVERLAYS:
		for offset in range(length):
			if base + offset in ran:
				ran.setdefault(source + offset, ran[base + offset])
	return {address for address, bank in ran.items() if bank is not None}


def bank_free(instruction):
	"""Whether the lift of an instruction is the same in every bank (it uses none of a bank's registers)."""
	found = []
	for bank in range(4):
		lifter = lift.Lifter(bank)
		if not lift.lift_data(lifter, instruction):
			return False
		found.append(repr((lifter.statements, lifter.repeat)))
	return len(set(found)) == 1


def main():
	parser = argparse.ArgumentParser(description=__doc__.split("\n")[2].strip())
	parser.add_argument("--rom", default=str(ROOT / "rom"))
	parser.add_argument("--trace", nargs="*", default=[])
	parser.add_argument("--jumps", nargs="*", default=[])
	parser.add_argument("--banks", nargs="*", default=[])
	parser.add_argument("--out", default=str(ROOT / "build" / "lift" / "lift_check.c"))
	args = parser.parse_args()
	image = Path(find_rom(args.rom)).read_bytes()
	bios = recompile.find_bios(args.rom).read_bytes()

	def read_byte(address):
		return bios[address - recompile.BIOS] if address >= recompile.BIOS else image[address - recompile.CARTRIDGE]

	program, banks, _ = decompile_program.load_program(args)
	instructions = {address: instruction.length for address, instruction in program.instructions.items()}
	data = {address for address, instruction in program.instructions.items() if instruction.flow == dis.FLOW_NORMAL}
	missing = sorted(data - set(banks))
	if missing:
		raise SystemExit(f"{len(missing)} instructions in no function, with no bank, the first {missing[0]:06X}")
	# one that ran in two banks has no bank in the C either: it has to be the same in all of them
	several = sorted(address for address in data if banks[address] is None)
	for address in several:
		if not bank_free(program.instructions[address]):
			raise SystemExit(f"{address:06X} {program.instructions[address].text}: ran in two banks and uses their registers")
	used = {address: 0 if bank is None else bank for address, bank in banks.items()}
	measured = measured_banks(args.banks)
	Path(args.out).parent.mkdir(parents=True, exist_ok=True)
	forms, checked, unsupported = write_check(read_byte, instructions, used, args.out)
	print(f"lift check: {forms} forms (each bank apart), {len(checked)} instructions written to {args.out}, "
	      f"{len(unsupported)} not lifted")
	for name, addresses in (("of the program", data), ("checked", set(checked))):
		kinds = Counter("two banks" if address in several else "measured" if address in measured else "inferred"
		                for address in addresses)
		places = Counter(used[address] for address in addresses)
		print(f"  {name}: {len(addresses)} data instructions, bank " + ", ".join(
			f"{kind} {kinds[kind]}" for kind in ("measured", "inferred", "two banks")) + "; by bank "
			+ ", ".join(f"{bank}: {count}" for bank, count in sorted(places.items())))
	seen = set()
	for address, what in unsupported:
		kind = what.split(":")[0].split(" ")[0]
		if kind not in seen:
			seen.add(kind)
			print(f"  {address:06X} {what}")


if __name__ == "__main__":
	main()
