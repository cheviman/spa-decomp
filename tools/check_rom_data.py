"""
Name:        check_rom_data.py
Description: the check of the cartridge's data as C arrays (tools/rom_arrays.py): the PC's build of them is the
             cartridge, and a port's (NGP_REF_PORT) has each pointer inside them as a reference to the array it
             points into, or as the routine's number
Version:     0.2.0
Created:     15-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
  py tools/check_rom_data.py --out OUT --pieces assets/pieces --rom rom/sonic.ngc --bin build/bin [--work FOLDER]
runs rom_data_check (CMake's, the PC's build of OUT/rom_data: every piece is the cartridge's bytes, with the pointers
the Pocket's addresses) and rom_data_dump_port (the same C with NGP_REF_PORT and the references of
OUT/rom_data/port_test: ROM_REF_IN is the array's number and the place in it), and reads both dumps against the
pieces. Of each piece, what is no pointer is the same in both; each pointer of the port's dump decodes, by the arrays'
numbers (rom_ids.h) or the routines' (program.h's list), to the place the PC's holds (a ref16, to its low 16 bits).
The pieces the game loads (rom_arrays.LOADED: the tile sets) are in neither dump: the C holds no array of them, and the
dumps have to be of all the other pieces. Exit 0 and one line when all of them do; 1 and what does not.
"""
import argparse
import bisect
import re
import subprocess
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rom_arrays  # noqa: E402
import routine_refs  # noqa: E402


def read_dump(path):
	data, at, rows = Path(path).read_bytes(), 0, []
	while at < len(data):
		address, size = struct.unpack_from("<II", data, at)
		rows.append((address, data[at + 8:at + 8 + size]))
		at += 8 + size
	return rows


def main():
	parser = argparse.ArgumentParser()
	parser.add_argument("--out", required=True)
	parser.add_argument("--pieces", required=True)
	parser.add_argument("--rom", required=True)
	parser.add_argument("--bin", required=True)
	parser.add_argument("--work", default=None)
	arguments = parser.parse_args()
	out, work = Path(arguments.out), Path(arguments.work or arguments.out)
	suffix = ".exe" if sys.platform == "win32" else ""
	pc_dump, port_dump = work / "rom_data_pc.bin", work / "rom_data_port.bin"
	for exe, dump in (("rom_data_check", pc_dump), ("rom_data_dump_port", port_dump)):
		run = subprocess.run([str(Path(arguments.bin) / (exe + suffix)), str(dump)], capture_output=True, text=True)
		print(f"{exe}: {run.stdout.strip()}")
		if run.returncode:
			print(run.stderr.strip())
			return 1
	pieces, code, follows = rom_arrays.load(arguments.pieces)
	groups = rom_arrays.groups_of(pieces, follows)
	bases = sorted((int(base, 16), name) for name, base in
	               re.findall(r"^#define ROM_BASE_(\w+) 0x([0-9A-F]+)u$",
	                          (out / "rom_data" / "port_test" / "rom_ids.h").read_text(), re.M))
	starts = [base for base, _ in bases]
	routines = routine_refs.listed((out / "program.h").read_text(encoding="ascii"))
	by_number = {number: address for number, address in enumerate(routines.values(), 1)}
	pc, port = read_dump(pc_dump), read_dump(port_dump)
	if len(pc) != len(port) or [row[0] for row in pc] != [row[0] for row in port]:
		print("the two dumps are not of the same pieces")
		return 1
	by_address = {piece.address: piece for piece in pieces.values()}
	wrong, checked, plain = [], 0, 0
	held = sorted(piece.address for piece in pieces.values() if not piece.group.loaded)
	loaded = len(pieces) - len(held)
	if [row[0] for row in pc] != held:
		print(f"the dumps are not of the {len(held)} pieces the C holds ({len(pc)} rows; {loaded} pieces the game loads)")
		return 1

	# the PC's build is the cartridge, but for what the pieces have as zeros: the byte after a stretch of data (the
	# readers' one past) and the Z80 driver's code (z80_code.txt: FIRST LAST in the Z80's RAM, the driver's image
	# starts at SndDrvData)
	rom = Path(arguments.rom).read_bytes()
	driver = pieces["SndDrvData"].address
	zero = set()
	for line in (Path(arguments.pieces) / "z80_code.txt").read_text().splitlines():
		if line.strip() and not line.startswith("#"):
			first, last = (int(word, 16) for word in line.split())
			zero.update(range(driver + first, driver + last + 1))
	addresses = sorted(by_address)
	differing, padded, driver_zeros = 0, 0, 0
	for at, (address, data) in enumerate(pc):
		piece = by_address[address]
		for place, byte in enumerate(data):
			if byte != rom[address - 0x200000 + place]:
				past = place == len(data) - 1 and (at + 1 == len(pc) or pc[at + 1][0] != address + len(data))
				if not byte and (past or address + place in zero):
					padded += past
					driver_zeros += not past
				else:
					differing += 1
					if differing <= 20:
						wrong.append(f"{piece.name}+{place:#x}: the PC's build has {byte:02X}, the cartridge "
						             f"{rom[address - 0x200000 + place]:02X}")

	def address_of(name, offset):
		return (pieces[name].address if name in pieces else code[name]) + offset

	for (address, one), (_, other) in zip(pc, port):
		piece = by_address[address]
		cursor, marks = 0, bytearray(len(one))
		for item in piece.items:
			size = len(item[1]) if item[0] == "hex" else rom_arrays.SIZES[item[0]]
			if item[0] != "hex":
				marks[cursor:cursor + size] = b"\x01" * size
				if item[0] in ("ref", "ref24", "ref16") and item[1] in pieces or item[0] in ("ref", "ref24") and \
						item[1] in routines:
					checked += 1
					expected = int.from_bytes(one[cursor:cursor + size], "little")
					value = int.from_bytes(other[cursor:cursor + size], "little")
					if item[0] == "ref16":
						# (a place in the sprites' block: its low 16 bits, whatever the array's base)
						ok = value == expected and pieces[item[1]].group.head.address == rom_arrays.BLOCK[0] \
							and value == address_of(item[1], item[2]) - rom_arrays.BLOCK[0]
						decoded = value
					elif item[1] in pieces:
						at = bisect.bisect_right(starts, value) - 1
						if at < 0:
							wrong.append(f"{piece.name}+{cursor:#x}: {value:#x} is in no array")
							cursor += size
							continue
						decoded = pieces[bases[at][1]].address + value - bases[at][0]
						ok = decoded == expected
					else:
						decoded = by_number.get(value)
						ok = decoded == expected
					if not ok:
						wrong.append(f"{piece.name}+{cursor:#x} ({item[0]} {item[1]}): the port's {value:#x} is "
						             f"{decoded and hex(decoded)}, the cartridge's is {expected:#x}")
				else:
					if one[cursor:cursor + size] != other[cursor:cursor + size]:
						wrong.append(f"{piece.name}+{cursor:#x} ({item[0]}): differs and is no reference")
			cursor += size
		for at in range(len(one)):
			if not marks[at]:
				plain += 1
				if one[at] != other[at]:
					wrong.append(f"{piece.name}+{at:#x}: a byte that is no pointer differs")
					break
	for line in wrong[:30]:
		print(line)
	print(f"the PC's build against the cartridge: {differing} bytes differ ({padded} pad bytes after a stretch of data and "
	      f"{driver_zeros} of the Z80 driver's code, which the pieces have as zeros, are left out)")
	print(f"{len(pc)} pieces ({loaded} more the game loads, in no array), {plain} bytes of data the same in both, "
	      f"{checked} pointers decoded: "
	      + (f"{len(wrong)} WRONG" if wrong else "all of them where the cartridge's are"))
	return 1 if wrong else 0


if __name__ == "__main__":
	sys.exit(main())
