"""
Name:        sound_driver.py
Description: the Z80 sound driver (sound/SoundDriver.bin, which LoadSoundDriver copies to the Z80's RAM at 0000) as a
             listing, decoded by tools/core/z80/disassembler.py, and the check of that decoder against MAME's z80dasm
Version:     0.1.0
Created:     28-11-2026
Modified:    28-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The driver is cut from the player's dump (the file in rom/ whose size and CRC32 are the cartridge's) at its
place in assets.txt. Without options, the code reached from the Z80's reset (0000), its interrupt (0038, IM 1) and its NMI
(0066), and from every --entry given, is walked instruction by instruction (jumps, branches and calls followed; a
JP (HL), JP (IX) or JP (IY) ends the walk there, its targets given as --entry or --table), and the listing is
written to build/sound/SoundDriver.lst (game data: build/ is not in the repository): a line an instruction,
ADDR  BYTES  TEXT, a label L_ADDR above every target, and the bytes no walk reached as db lines, 8 a line.
--table ADDR:COUNT reads COUNT little-endian words at ADDR as code addresses (a jump table) and walks them.
With --compare-mame, nothing is written: every offset of the driver (as one image of 4096 bytes, the Z80's RAM,
the driver at 0000 and zeros after it) and of an image of every opcode after every prefix is decoded by ours and by
MAME's (build/bin/oracle_z80, CMakeLists.txt builds it), and the lines must be the same; it exits 1 on any
difference.
  py tools/sound_driver.py [--rom FILE] [--entry ADDR]... [--table ADDR:COUNT]... [--out FILE] [--compare-mame]
"""
import argparse
import os
import subprocess
import sys
import zlib

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, os.path.join(TOOLS, "core"))
sys.path.insert(0, TOOLS)
from z80 import disassembler  # noqa: E402

DRIVER_PATH = "sound/SoundDriver.bin"
CARTRIDGE_BASE = 0x200000
ROM_SIZE = 2097152
ROM_CRC = (0x356F0849, 0x8BD22145)
Z80_RAM_SIZE = 4096
VECTORS = (0x0000, 0x0038, 0x0066)
ORACLE = os.path.join(ROOT, "build", "bin", "oracle_z80.exe" if sys.platform == "win32" else "oracle_z80")


def find_rom(rom_dir):
	"""The file in rom_dir that is the cartridge (its size 2097152, its CRC32 356F0849 or 8BD22145), or None."""
	for name in sorted(os.listdir(rom_dir)):
		path = os.path.join(rom_dir, name)
		if os.path.isfile(path) and os.path.getsize(path) == ROM_SIZE:
			with open(path, "rb") as f:
				if zlib.crc32(f.read()) & 0xFFFFFFFF in ROM_CRC:
					return path
	return None


def read_driver(rom_path):
	"""The driver's bytes, from the dump at the place assets.txt gives sound/SoundDriver.bin."""
	with open(rom_path, "rb") as f:
		rom = f.read()
	with open(os.path.join(ROOT, "assets.txt"), encoding="latin-1") as f:
		for line in f:
			parts = line.split()
			if len(parts) >= 3 and not line.startswith("#") and parts[2] == DRIVER_PATH:
				offset = int(parts[0], 16) - CARTRIDGE_BASE
				return rom[offset:offset + int(parts[1])]
	raise SystemExit(f"{DRIVER_PATH} is not in assets.txt")


def opcode_image():
	"""Every opcode after every prefix (none, CB, ED, DD, FD, DD CB d, FD CB d), each followed by operand bytes,
	once with small positive values and once with values that need a sign; padded with NOPs to a power of two
	(as tools/core/system32/reference/compare_z80_with_mame.py builds it)."""
	sequences = []
	for operands in (b"\x05\x34\x12", b"\x80\xff\x7f"):
		for op in range(256):
			sequences.append(bytes([op]) + operands)
			sequences.append(bytes([0xCB, op]))
			sequences.append(bytes([0xED, op]) + operands)
			for prefix in (0xDD, 0xFD):
				sequences.append(bytes([prefix, op]) + operands)
				sequences.append(bytes([prefix, 0xCB, operands[0], op]))
	image = b"".join(sequences)
	size = 1 << (len(image) - 1).bit_length()
	return image + bytes(size - len(image))


def compare(name, image, work):
	"""Decode every offset of image with ours and with MAME's; the number of lines that differ."""
	image_path = os.path.join(work, f"z80_{name}.bin")
	mame_path = os.path.join(work, f"mame_z80_{name}.txt")
	with open(image_path, "wb") as f:
		f.write(image)
	subprocess.run([ORACLE, image_path, "0", hex(len(image)), mame_path], check=True)
	mem = disassembler.FlatMemory(image, len(image) - 1)
	differences = 0
	compared = 0
	with open(mame_path, encoding="ascii") as f:
		for offset, mame_line in zip(range(len(image)), f):
			mame_line = mame_line.rstrip("\n")
			instruction = disassembler.decode(mem, offset)
			ours = f"{offset:05X} {instruction.length} {instruction.text}"
			compared += 1
			if ours != mame_line:
				differences += 1
				if differences <= 20:
					print(f"MAME: {mame_line}\nOURS: {ours}\n")
	differences += len(image) - compared
	print(f"{name}: {compared} offsets compared, {differences} differences")
	return differences


def walk(mem, entries, size):
	"""The instructions reached from entries, inside the driver (0 to size): {address: Instruction}, and the
	targets (the addresses to label)."""
	code = {}
	targets = set(entries)
	pending = list(entries)
	while pending:
		address = pending.pop()
		while 0 <= address < size and address not in code:
			instruction = disassembler.decode(mem, address)
			if instruction.flow == disassembler.FLOW_INVALID:
				break
			code[address] = instruction
			if instruction.target is not None:
				targets.add(instruction.target)
				pending.append(instruction.target)
			if instruction.flow in (disassembler.FLOW_JUMP, disassembler.FLOW_RETURN):
				break
			address += instruction.length
	return code, targets


def listing(driver, entries):
	"""The listing's lines: the code walked from entries, the rest as db lines."""
	image = driver + bytes(Z80_RAM_SIZE - len(driver))
	mem = disassembler.FlatMemory(image, 0xFFFF)
	code, targets = walk(mem, entries, len(driver))
	covered = set()
	for address, instruction in code.items():
		covered.update(range(address, address + instruction.length))
	lines = []
	address = 0
	while address < len(driver):
		if address in targets:
			lines.append(f"L_{address:04X}:")
		if address in code:
			instruction = code[address]
			data = " ".join(f"{b:02X}" for b in driver[address:address + instruction.length])
			lines.append(f"{address:04X}  {data:<12}  {instruction.text}")
			address += instruction.length
			continue
		end = address + 1
		while end < len(driver) and end not in covered and end not in targets and end - address < 8:
			end += 1
		data = ", ".join(f"{b:02X}h" for b in driver[address:end])
		lines.append(f"{address:04X}  {'':<12}  db {data}")
		address = end
	return lines, len(code), sum(i.length for i in code.values())


def main():
	parser = argparse.ArgumentParser(description="The Z80 sound driver as a listing, and the check of its decoder against MAME's.")
	parser.add_argument("--rom", help="the cartridge dump (default: the one in rom/)")
	parser.add_argument("--entry", action="append", default=[], help="another code address to walk from (hex)")
	parser.add_argument("--table", action="append", default=[], help="ADDR:COUNT, a table of COUNT code addresses")
	parser.add_argument("--out", default=os.path.join(ROOT, "build", "sound", "SoundDriver.lst"))
	parser.add_argument("--compare-mame", action="store_true", help="check the decoder against MAME's z80dasm")
	args = parser.parse_args()

	rom_path = args.rom or find_rom(os.path.join(ROOT, "rom"))
	if not rom_path:
		raise SystemExit("no cartridge dump in rom/")
	driver = read_driver(rom_path)

	if args.compare_mame:
		if not os.path.exists(ORACLE):
			raise SystemExit(f"{ORACLE} not found (CMakeLists.txt builds it with the reference tools)")
		work = os.path.join(ROOT, "build", "sound")
		os.makedirs(work, exist_ok=True)
		image = driver + bytes(Z80_RAM_SIZE - len(driver))
		differences = compare("driver", image, work) + compare("opcodes", opcode_image(), work)
		sys.exit(1 if differences else 0)

	entries = list(VECTORS) + [int(e, 16) for e in args.entry]
	for table in args.table:
		at, count = table.split(":")
		at = int(at, 16)
		if at + 2 * int(count) > len(driver):
			raise SystemExit(f"--table {table}: past the driver's end ({len(driver)} bytes)")
		for i in range(int(count)):
			entries.append(driver[at + 2 * i] | driver[at + 2 * i + 1] << 8)
	lines, count, length = listing(driver, entries)
	os.makedirs(os.path.dirname(args.out), exist_ok=True)
	with open(args.out, "w", encoding="ascii", newline="\n") as f:
		f.write(f"; {DRIVER_PATH}: {len(driver)} bytes, {count} instructions ({length} bytes) walked from "
			+ ", ".join(f"{e:04X}" for e in entries) + "\n")
		f.write("\n".join(lines) + "\n")
	print(f"{args.out}: {count} instructions, {length} of {len(driver)} bytes")


if __name__ == "__main__":
	main()
