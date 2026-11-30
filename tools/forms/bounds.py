"""
Name:        bounds.py
Description: checks that the numbers the game takes from its assets to pick an entry of a table are in that table
Version:     0.1.0
Created:     30-11-2026
Modified:    30-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The program does not check these numbers: with one that is not in the table it reads what comes after it, and the
decompiled program stops there. tools/data_assets.py calls this when it builds the pieces, so that a change in an
asset is told then. It takes the bytes that the forms build, and reads them as the program's code does, but for the
scripts, which are taken from their files (the only ones where a command's start is known), by the line.

What it checks (docs/notes-rom.md, "The indexes that the assets give", has who reads each one, and the ones that do not
come from the assets alone):
  - an act's layout: each object's number, and the kind in the parameter of the bosses, the triangle bumpers, the
    flying robots and the swinging objects;
  - the objects' definitions: a program, or the number of a generic one; a spring's way; a path's kind; and the two
    objects of 5A's table;
  - boss 2's palettes, boss 4's moves, boss 6's attacks and the round bumper's bounces;
  - the texts' control codes;
  - the scripts: where asWriteByte, asWriteWord and asWriteLong write, what asCall calls, and asCondJump's condition.
"""

from forms.script import COMMANDS, _dec_operand

OBJECT_LIST, OBJECTS = 0x39F580, 122
# (the entries after the 13 are two with no layout, and the test stages, which read no layout there)
LAYOUT_LIST, LAYOUTS = 0x39F796, 13
# what an object's program takes from its parameter in the layout: {program: (which of its 4 bytes, how many there
# are, what it is)}
PARAMETERS = {
	0x3A0614: (0, 8, "boss"), 0x3DE2E0: (0, 4, "kind of triangle bumper"),
	0x3E2B9E: (0, 5, "state of the flying robot"), 0x3E2FD8: (1, 6, "kind of swing"),
}
SPRING, PATH, DOOR = 0x39F7DA, 0x39FB34, 0x3E1310
SPRING_WAYS = (0, 1, 2, 3, 4, 6)
PALETTE_SCRIPT, MOVES, ATTACKS, BOUNCES = 0x3A25FF, 0x3A2841, 0x3A41E9, 0x3DE644
BOUNCE_SIDES, BOUNCE_WAYS, MOVE_COUNT, ATTACK_COUNT, ATTACK_BYTES = 7, 4, 6, 4, 32
PALETTE_COMMANDS, PALETTE_JUMPS, SCRIPT_CONDITIONS, TEXT_CODES = 4, (1, 2), 10, 8
OBJECT_SIZE, OBJECT_ROUTINE = 0x4C, 4
# the routines that the scripts call: the targets of 23E5DA in tools/decompile_program.py (game_targets). With
# another one, the program stops at that call
CALLED = frozenset({0x3D1E5C, 0x3D2A8D, 0x3D2B70, 0x3D2EEA, 0x3D2EF4, 0x3D2F24, 0x3E05CB, 0x3E3C92, 0x3E3C97})
WRITES = {"asWriteByte": 1, "asWriteWord": 2, "asWriteLong": 4}


class Missing(Exception):
	"""A byte that no form builds."""


def number(built, address, size):
	"""The number in 'size' bytes of what the forms build ({address: byte})."""
	value = 0
	for offset in range(size):
		if address + offset not in built:
			raise Missing(f"{address + offset:06X}")
		value |= built[address + offset] << 8 * offset
	return value


def check_layouts(built, failures):
	"""The objects of the acts' layouts."""
	for act in range(LAYOUTS):
		layout = number(built, LAYOUT_LIST + 4 * act, 4)
		width, height = number(built, layout, 1), number(built, layout + 1, 1)
		for cell in range(width * height):
			offset = number(built, layout + 2 + 2 * cell, 2)
			if not offset:
				continue
			at = layout + 2 + offset
			for index in range(number(built, at + 1, 1)):
				entry = at + 2 + 10 * index
				kind = number(built, entry, 1)
				where = (f"{entry:06X}: the object {index} of the cell {cell % width} {cell // width} of the layout of act "
				         f"number {act} ({kind:02X})")
				if not 1 <= kind <= OBJECTS:
					failures.append(f"{where}: there are objects 01 to {OBJECTS:02X}")
					continue
				program = number(built, number(built, OBJECT_LIST + 4 * (kind - 1), 4), 3)
				if program in PARAMETERS:
					byte, count, what = PARAMETERS[program]
					value = number(built, entry + 6 + byte, 1)
					if value >= count:
						failures.append(f"{where}: the byte {byte} of its parameter is the {what}, {value:02X}, and they go "
						                f"from 00 to {count - 1:02X}")


def check_definitions(built, failures):
	"""The objects' definitions."""
	for kind in range(1, OBJECTS + 1):
		definition = number(built, OBJECT_LIST + 4 * (kind - 1), 4)
		program = number(built, definition, 3)
		where = f"{definition:06X}: the definition of the object {kind:02X}"
		if not program:
			if number(built, definition + 12, 1) >= 4:
				failures.append(f"{where}: it has no program, and its generic one (its byte 12) is "
				                f"{number(built, definition + 12, 1)}: they go from 0 to 3")
		elif program == SPRING:
			if number(built, definition + 10, 1) not in SPRING_WAYS:
				failures.append(f"{where}: a spring's way (its byte 10) is {number(built, definition + 10, 1)}, not one of "
				                + ", ".join(map(str, SPRING_WAYS)))
		elif program == PATH:
			# (the code takes the lowest 6 bits of the three together)
			value = number(built, definition + 10, 1) | number(built, definition + 11, 1) | number(built, definition + 12, 1)
			if value & 0x3F >= 4:
				failures.append(f"{where}: its path's kind (the bytes 10 to 12 together) is {value & 0x3F}, and they go "
				                "from 0 to 3")
		elif program == DOOR and number(built, definition + 10, 1) >= 2:
			failures.append(f"{where}: its byte 10 is {number(built, definition + 10, 1)}, and it can be 0 or 1")


def check_lists(built, failures):
	"""The bosses' lists and the round bumper's bounces."""
	at, seen = PALETTE_SCRIPT, set()
	while at not in seen:
		seen.add(at)
		value = number(built, at, 1)
		if value < 0x80:
			at += 4
			continue
		command = 0xFF - value & 0x3F
		if command >= PALETTE_COMMANDS:
			failures.append(f"{at:06X}: boss 2's palettes: {value:02X} is neither a time (to 7F) nor a command (FC to FF)")
		elif command in PALETTE_JUMPS:
			at = number(built, at + 1, 3)
	at, seen = MOVES, set()
	while at not in seen:
		seen.add(at)
		value = number(built, at, 1)
		if value >= 0x80:
			at = number(built, at + 1, 3)
			continue
		if value >= MOVE_COUNT:
			failures.append(f"{at:06X}: boss 4's move {value:02X}: they go from 00 to {MOVE_COUNT - 1:02X}")
		at += 1
	for at in range(ATTACKS, ATTACKS + ATTACK_BYTES):
		if not 1 <= number(built, at, 1) <= ATTACK_COUNT:
			failures.append(f"{at:06X}: boss 6's attack {number(built, at, 1)}: they go from 1 to {ATTACK_COUNT}")
	last = BOUNCES + 4 * (BOUNCE_SIDES - 1)
	if number(built, last, 1) != 0xFF:
		failures.append(f"{last:06X}: the last side of the round bumper is up to {number(built, last, 1):02X}, not FF")
	for side in range(BOUNCE_SIDES):
		at = number(built, BOUNCES + 4 * side + 1, 3)
		ways = (at + 2,) if not number(built, at, 1) else (at + 3, at + 6, at + 8)
		for way in ways:
			if number(built, way, 1) >= BOUNCE_WAYS:
				failures.append(f"{way:06X}: the way a round bumper's bounce goes is {number(built, way, 1)}: they go from 0 "
				                f"to {BOUNCE_WAYS - 1}")


def check_texts(built, source, failures):
	"""The texts' control codes: what is under 10h picks one, and there are 8. It takes each byte as a character
	by itself, as no text has one of those numbers in anything else."""
	for address in sorted(built):
		if source.get(address) == "text" and TEXT_CODES <= built[address] < 0x10:
			failures.append(f"{address:06X}: the control code {built[address]:02X} in a text: they go from 00 to "
			                f"{TEXT_CODES - 1:02X}")


def check_bytes(built, source):
	"""What is wrong in the bytes that the forms build ({address: byte}, and {address: its subject}), as lines."""
	failures = []
	for part in (check_layouts, check_definitions, check_lists):
		try:
			part(built, failures)
		except Missing as problem:
			failures.append(f"{problem}: {part.__name__} needs it, and no form builds it")
	check_texts(built, source, failures)
	return failures


def check_script(path, lines, addresses):
	"""What is wrong in the lines of a script's file, as lines: 'addresses' are {name: address}."""
	failures = []
	extra = {"sprites": {}, "sections": {}, "addresses": addresses}
	for line_number, line in enumerate(lines, 1):
		words = line.partition("#")[0].split()
		if not words:
			continue
		where = f"{path}:{line_number}: {' '.join(words)}"
		if words[0] == "bytes":
			failures.append(f"{where}: what is written as bytes cannot be checked")
		elif words[0] in WRITES and len(words) > 1:
			offset = _dec_operand("ofs", words[1], extra)
			if offset is not None and not OBJECT_ROUTINE <= offset <= OBJECT_SIZE - WRITES[words[0]]:
				failures.append(f"{where}: it writes at {offset:02X}: the object's own routine is at 00-03, and it ends "
				                f"at {OBJECT_SIZE - 1:02X}")
		elif words[0] == "asCall" and len(words) > 1:
			target = _dec_operand("target", words[1], extra)
			if target not in CALLED:
				failures.append(f"{where}: no script calls that routine in the game, and the program has no case for it")
		elif words[0] == "asCondJump" and len(words) > 2:
			condition = _dec_operand("op", words[2], extra)
			if condition is not None and condition >= SCRIPT_CONDITIONS:
				failures.append(f"{where}: its condition is {condition}: they go from 0 to {SCRIPT_CONDITIONS - 1}")
	return failures
