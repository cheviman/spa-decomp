"""
Name:        lift_check.py
Description: the lift's check on Sonic Pocket Adventure's program: build/lift/lift_check.c (console-decomp's
             tlcs900/lift_check.py), the lifted C against MAME's operation for each form of instruction
Version:     0.1.0
Created:     29-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The instructions are tools/recompile.py's (the listing's, and the BIOS's the traces ran), each in the register bank
the scenarios ran it with (ngpref --banks; 0 where no scenario ran it). CMake builds build/lift/lift_check.c into
lift_check when it is there; it prints each instruction whose lifted C differs from MAME's operation.
  py tools/lift_check.py [--trace FILE ...] [--banks FILE ...]
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "console"))
sys.path.insert(0, str(ROOT / "tools"))
from extract_assets import find_rom  # noqa: E402
import recompile  # noqa: E402
from tlcs900.lift_check import write_check  # noqa: E402


def load_banks(paths):
	banks = {}
	for path in paths:
		for line in Path(path).read_text(encoding="utf-8").splitlines():
			if line and not line.startswith("#"):
				address, found = line.split()
				banks.setdefault(int(address, 16), set()).update(int(bank) for bank in found)
	return {address: min(found) for address, found in banks.items()}


def main():
	parser = argparse.ArgumentParser(description=__doc__.split("\n")[2].strip())
	parser.add_argument("--rom", default=str(ROOT / "rom"))
	parser.add_argument("--trace", nargs="*", default=[])
	parser.add_argument("--banks", nargs="*", default=[])
	parser.add_argument("--out", default=str(ROOT / "build" / "lift" / "lift_check.c"))
	args = parser.parse_args()
	image = Path(find_rom(args.rom)).read_bytes()
	bios = recompile.find_bios(args.rom).read_bytes()

	def read_byte(address):
		return bios[address - recompile.BIOS] if address >= recompile.BIOS else image[address - recompile.CARTRIDGE]

	rows = [line.split("\t") for line in (ROOT / "build" / "asm" / "cartridge_map.tsv").read_text(encoding="utf-8").splitlines()
	        if not line.startswith("#")]
	instructions = {int(row[0], 16): int(row[1]) for row in rows if row[2] == "code"}
	bios_code, _ = recompile.bios_instructions(bios, args.trace)
	instructions.update(bios_code)
	Path(args.out).parent.mkdir(parents=True, exist_ok=True)
	forms, checked, unsupported = write_check(read_byte, instructions, load_banks(args.banks), args.out)
	print(f"lift check: {forms} forms, {checked} instructions written to {args.out}, {len(unsupported)} not lifted")
	seen = set()
	for address, what in unsupported:
		kind = what.split(":")[0].split(" ")[0]
		if kind not in seen:
			seen.add(kind)
			print(f"  {address:06X} {what}")


if __name__ == "__main__":
	main()
