"""
Name:        recompile.py
Description: Sonic Pocket Adventure's program translated to C an instruction at a time (console-decomp's
             tlcs900/translate.py): build/generated/translated*.c, from the user's own cartridge
Version:     0.1.0
Created:     28-11-2026
Modified:    28-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The instructions are the listing's (build/asm/cartridge_map.tsv's code rows, tools/listing_map.py), each
translated from the cartridge's bytes and checked against its length there; a case's comment is the listing's
line. The cartridge is the user's (rom/, known by its CRC32): what this writes is the game's code and stays in
build/. CMake builds it into ngpref_translated when build/generated/translated.c is there (CMakeLists.txt),
which runs it beside MAME's core: --check-translated (docs/plan.md, the nineteenth round).
  py tools/recompile.py [--rom rom] [--map build/asm/cartridge_map.tsv] [--listing build/asm/Main.lst]
                        [--out build/generated]
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "console"))
sys.path.insert(0, str(ROOT / "tools"))
from extract_assets import find_rom  # noqa: E402
from tlcs900.translate import translate  # noqa: E402

CARTRIDGE = 0x200000


def main():
	parser = argparse.ArgumentParser(description=__doc__.split("\n")[2].strip())
	parser.add_argument("--rom", default=str(ROOT / "rom"))
	parser.add_argument("--map", default=str(ROOT / "build" / "asm" / "cartridge_map.tsv"))
	parser.add_argument("--listing", default=str(ROOT / "build" / "asm" / "Main.lst"))
	parser.add_argument("--out", default=str(ROOT / "build" / "generated"))
	args = parser.parse_args()
	path = find_rom(args.rom)
	if path is None:
		raise SystemExit(f"no Sonic Pocket Adventure cartridge in {args.rom}")
	image = Path(path).read_bytes()
	listing = Path(args.listing).read_text(encoding="latin-1").splitlines()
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

	def read_byte(address):
		return image[address - CARTRIDGE]

	count, failures = translate(read_byte, instructions, args.out, "Sonic the Hedgehog Pocket Adventure", comments)
	print(f"translated: {count} of {len(instructions)} instructions to {args.out}")
	for address, what in failures[:40]:
		print(f"  {address:06X}: {what}")
	if len(failures) > 40:
		print(f"  ... {len(failures) - 40} more")


if __name__ == "__main__":
	main()
