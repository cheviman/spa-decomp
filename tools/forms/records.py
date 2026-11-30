"""
Name:        records.py
Description: the game's small tables and records (bosses, collision shapes, palette and font lists, menus, the
             puzzle, the special stage's tubes, the sound's setups...) as text lines, each with the layout the
             code that reads it gives it, and back
Version:     0.3.0
Created:     29-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
A table of the cartridge (Sonic Pocket Adventure, Neo Geo Pocket Color) is a section: "LAYOUT NAME", then a line a
row, the row's keyword and its values. The LAYOUTS table gives each layout the rows its reader takes, in order; a row
is a keyword, the bytes it starts with (none for most) and its fields, and the same table decodes and encodes, so
there is no code for one table only. The steps of a layout:
  one(ROW)                   the row, once;
  many(ROW)                  the row as many times as it fits to the section's end;
  until(STEPS, KEYWORD, HEX) the steps again and again until the bytes HEX, which are the line KEYWORD;
  choice(ROWS, LAST...)      the rows told apart by their first bytes (the one with none, if any, when no other
                             fits), until a row whose keyword is in LAST or where none fits;
  values(KEYWORD, TYPE, N)   values to the section's end, N a line.
The steps take all of a section but its last "unread" bytes, the ones its reader never gets to. tools/forms/records.txt
says which table has which layout, how many of its bytes are unread, what it is and what reads it.

The types: u8 s8 u16 s16 u32 (decimal), x8 x16 x32 (hexadecimal), and
  ptr3, ptr4   an address, by the name of what is there (0 none);
  rel          a word from the section's own address, by the name of what is there;
  spr          the low word of a sprite's address, by the sprite's file;
  pal          a palette list's word: LINE:ID, the palette line it is for (its top 6 bits) and the palette's ID;
  font         a font list's word: a letter's code, or the set of letters a negative word stands for;
  time         a time as the ranking keeps it, in BCD: M:SS.CC;
  link         a place in a menu or a grid, FF (none) as "none";
  step         a distance to the ground, 7F (no ground in that column) as "--";
  keys         a pad's byte, by its buttons;
  dir          a direction of the special stage's tube;
  text         a text PrintText prints, its 00 included (as tools/forms/text.py writes one), in quotes;
  ascii N      N bytes of ASCII, in quotes.
"""

import os
import re
from collections import namedtuple

from .text import _bytes_to_s_bytes, _parse_s

NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
TOKENS = re.compile(r'"[^"]*"|[^\s"]+')
HEXADECIMAL = re.compile(r"0x[0-9A-Fa-f]+")
DECIMAL = re.compile(r"-?[0-9]+")
NUMBERS = {"u8": (1, False), "x8": (1, False), "s8": (1, True), "u16": (2, False), "x16": (2, False),
	"s16": (2, True), "u32": (4, False), "x32": (4, False)}
SIZES = {"ptr3": 3, "ptr4": 4, "rel": 2, "spr": 2, "pal": 2, "font": 2, "time": 4, "link": 1, "step": 1, "keys": 1,
	"dir": 1}
# The types that hold a pointer, and what of the address it names ("rel": its distance from the section's start).
POINTERS = {"ptr3": "address", "ptr4": "address", "spr": "low", "rel": "section"}
BUTTONS = ("up", "down", "left", "right", "a", "b", "option", "bit7")
DIRECTIONS = ("straight", "right", "left", "up", "down")
# LoadFontTiles's negative words: the sets of letters it copies, and how it copies the letters after them.
FONT_SETS = {0xFFF1: "digits", 0xFFF2: "capitals", 0xFFF3: "lowercase", 0xFFF4: "katakana", 0xFFF5: "hiragana",
	0xFFF8: "as-they-are", 0xFFF9: "inverted"}
BASE = 0x200000


def row(keyword, fields, start=""):
	"""A row: its keyword, its fields (a list of (name, type)) and the bytes it starts with."""
	parsed = []
	for field in fields.split():
		name, kind = field.split(":")
		parsed.append((name, kind))
	return (keyword, bytes.fromhex(start), parsed)


def one(what):
	return ("one", what)


def many(what):
	return ("many", what)


def until(steps, keyword, end):
	return ("until", steps, (keyword, bytes.fromhex(end), []))


def choice(rows, *last):
	return ("choice", rows, last)


def values(keyword, kind, count):
	return ("values", (keyword, b"", [("values", kind)]), count)


POINT = row("point", "x:s16 y:s16")
OFFSET = row("offset", "x:s8 y:s8")
MAP_AT = "map:ptr3 at:x16 columns:u8 rows:u8"
LAYOUTS = {
	# the lists the loaders read
	"palettes": [until([one(row("palette", "line_id:pal"))], "end", "FFFF")],
	"fonts": [until([one(row("letters", "code:font"))], "end", "F0FF")],
	"palette_cycle": [until([one(row("show", "frames:u16 palette:x16"))], "again", "FFFF")],
	"palette_script": [choice([row("jump", "to:ptr3", "FD"), row("show", "frames:u8 list:ptr3")], "jump")],
	"tileset": [one(row("palettes", "list:ptr3")), until([one(row("tiles", "data:ptr3 base:x16")),
		until([one(row("map", MAP_AT))], "next", "FFFF")], "end", "FFFF")],
	"bands": [one(row("first", "lines:u8")), choice([row("band", "target:u8 speed:s8 x:u8 lines:u8")])],
	"shake": [until([one(row("y", "offset:s8"))], "end", "63")],
	"demo": [many(row("hold", "frames:u8 keys:keys"))],
	"text_at": [until([one(row("at", "map:x16")), one(row("print", "text:text"))], "end", "FFFF")],
	"text16": [one(row("two-bytes", "", "05")), choice([row("end", "", "0000"), row("flags", "flags:x8", "0700"),
		row("line", "", "0100"), row("letter", "code:x16")], "end")],
	"letters": [values("letters", "x16", 8)],
	"letters8": [values("letters", "u8", 16)],
	# the arithmetic
	"sine": [values("sine", "s16", 8)],
	"blend": [values("step", "x8", 16)],
	"angles": [values("angles", "x8", 8)],
	"decimal": [values("power", "u16", 8)],
	"shape": [values("steps", "step", 8)],
	# lists of one thing
	"numbers8": [values("values", "u8", 16)],
	"signed8": [values("values", "s8", 16)],
	"numbers16": [values("values", "u16", 8)],
	"signed16": [values("values", "s16", 8)],
	"bits8": [values("values", "x8", 8)],
	"ids16": [values("ids", "x16", 8)],
	"offsets32": [values("offsets", "x32", 4)],
	"links": [values("links", "link", 8)],
	"map_places": [values("at", "x16", 5)],
	"sprites16": [values("sprite", "spr", 1)],
	"pointers3": [values("to", "ptr3", 1)],
	"pointers4": [values("to", "ptr4", 1)],
	"points": [many(POINT)],
	"offsets8": [many(OFFSET)],
	"palette_pairs": [many(row("palettes", "first:x16 second:x16"))],
	"moves": [choice([row("again", "from:ptr3", "FF"), row("move", "number:u8")], "again")],
	# the limits a value is looked up by
	"limits16": [many(row("below", "limit:u16 value:u16"))],
	"count_steps": [one(row("below", "limit:u16")), many(row("step", "step:u8 below:u16"))],
	"limits_end": [until([one(row("up-to", "limit:u16"))], "end", "FFFF")],
	"time_bonus": [many(row("bonus", "points:u16 frame:u16"))],
	"limits8": [values("limits", "u8", 16)],
	# the objects
	"boss": [one(row("boss", "program:ptr4 map:ptr4 tiles:ptr4 x:u8 y:u8 palettes:ptr4 dead:ptr4"))],
	"flipped_sprites": [many(row("sprites", "list:ptr3 flip:x8"))],
	"platform": [until([one(row("frame", "y:u16 sprite:spr unused:x8 solid:u16"))], "end", "FFFF")],
	"cells": [until([one(row("cells", "x:u8 y:u8 columns:u8 rows:u8 palette:x8"))], "end", "FF")],
	"animals": [many(row("animal", "script:rel palette:x16 palette2:x16"))],
	"rocket": [one(row("offset", "x:s16 y:s16")), one(row("offset", "x:s16 y:s16")),
		one(row("offset", "x:s16 y:s16")), many(row("aim", "frame:u8 angle:x8"))],
	"aims": [many(row("aim", "frame:u8 angle:x8"))],
	"bumper_sides": [one(row("ranges", "count:u8")), many(row("range", "from:x8 to:x8"))],
	"bounce_sides": [many(row("up-to", "angle:x8 bounce:ptr3"))],
	"bounce": [choice([row("face", "angle:x8 way:u8", "00"), row("corners",
		"corner:u8 angle:x8 way:u8 corner2:u8 angle2:x8 way2:u8", "01")], "face", "corners"),
		many(row("else", "angle:x8 way:u8"))],
	"speeds8": [many(row("speed", "x:s8 y:s8"))],
	"falling": [choice([row("hidden", "", "FE"), row("gone", "", "FF"), row("y", "offset:u8")], "gone")],
	"handlers": [values("handler", "ptr3", 1)],
	"handlers4": [values("handler", "ptr4", 1)],
	# the special stage
	"tube": [choice([row("view", "flipped:u8 tiles:ptr4 back_tiles:ptr4 map:ptr4 back_map:ptr4", "00"),
		row("jump-if", "next:dir to:ptr4", "01"),
		row("jump", "skipped:u8 to:ptr4", "02"), row("palettes", "skipped:u8 lists:ptr4", "03"),
		row("direction", "now:x8", "04")], "jump")],
	"message": [until([one(row("letter", "flags:x8 angle:x8 y:u16 x:u16 script:ptr3"))], "end", "FF")],
	# the menus
	"room": [one(row("room", "blink:ptr3 rest:ptr3 room:u8 option:u8 up:link right:link down:link left:link"))],
	"yes_no": [one(row("lists", "x:ptr3 maps:ptr3"))],
	"pick_maps": [many(row("pick", "at:x16 columns:u8 rows:u8 map:ptr3"))],
	"best_times": [one(row("times", "platinum:time gold:time silver:time bronze:time"))],
	"digits": [one(row("size", "width:x16 height:x16 rows:u8")), many(row("digit", "map:ptr4"))],
	"title_tiles": [many(row("act", "map:ptr3 tiles:ptr3"))],
	"map_pairs": [many(row("tab", "first:ptr3 second:ptr3"))],
	"place": [one(row("place", "at:x32"))],
	# the puzzle
	"cursor": [one(row("cursor", "x:u8 y:u8 up:link right:link down:link left:link"))],
	"picture": [many(row("picture", "tiles:ptr3 map:ptr3 palettes:ptr3"))],
	"picture_parts": [one(row("tileset", "list:ptr3 sprites:u8")), many(row("sprite", "sprite:ptr3 palette:x16"))],
	# the machine
	"header": [one(row("license", "text:ascii28"))],
	"driver_commands": [one(row("size", "bytes:u16")), many(row("command", "command:u8 value:u8"))],
	"wave_timer": [one(row("stop", "register:x8 and:x8")), one(row("trigger", "and:x8")),
		one(row("mode", "register:x8 and:x8")), one(row("mode-set", "register:x8 or:x8")),
		one(row("rate", "register:x8 value:u8")), one(row("interrupt", "vector:ptr4 source:u8")),
		one(row("start", "register:x8 or:x8"))],
	"z80_code": [values("to", "x16", 4)],
	"stream_commands": [many(row("command", "bits:u8 handler:x16"))],
	"bits16": [values("values", "x16", 8)],
	"level_registers": [many(row("level", "register:ptr4 copy:ptr4"))],
	"wave_stop": [one(row("stop", "register:x8 and:x8"))],
	"bytes": [values("bytes", "x8", 16)],
}
# A line of records.txt: 'unread' the bytes at its end its reader never gets to, 'unused' whether nothing reads it.
Table = namedtuple("Table", "address length layout unread unused file what")
# The kinds of other forms records.txt gives a label to: tools/forms/text.py's and script.py's.
OTHER_FORMS = ("text", "hitbox")

# The rows of one value that go several to a line: (keyword, how many).
JOINED = {"shake": [("y", 16)], "fonts": [("letters", 8)], "text16": [("letter", 8)], "falling": [("y", 8)]}


def size_of(kind):
	"""The bytes a type takes (0: a text, whose length is its own)."""
	if kind.startswith("ascii"):
		return int(kind[5:])
	return NUMBERS[kind][0] if kind in NUMBERS else SIZES.get(kind, 0)


def rows_of(steps):
	"""{keyword: row} of a layout's steps."""
	found = {}
	for step in steps:
		if step[0] == "until":
			found.update(rows_of(step[1]))
			found[step[2][0]] = step[2]
		elif step[0] == "choice":
			found.update({r[0]: r for r in step[1]})
		else:
			found.setdefault(step[1][0], step[1])
	return found


def value_to_text(kind, data, at, names, sprites):
	"""(text, length) of the value of type 'kind' at 'at' of the section 'data' ((address, bytes)), or None."""
	base, raw = data
	if kind == "text":
		end = raw.find(b"\0", at)
		return None if end < 0 else ('"' + "".join(map(_bytes_to_s_bytes, raw[at:end])) + '"', end + 1 - at)
	size = size_of(kind)
	if at + size > len(raw):
		return None
	if kind.startswith("ascii"):
		return '"' + "".join(map(_bytes_to_s_bytes, raw[at:at + size])) + '"', size
	signed = kind in NUMBERS and NUMBERS[kind][1]
	value = int.from_bytes(raw[at:at + size], "little", signed=signed)
	if kind in ("x8", "x16", "x32"):
		return "0x%0*X" % (2 * size, value), size
	if kind in NUMBERS:
		return str(value), size
	if kind in ("ptr3", "ptr4"):
		return "0" if value == 0 else names.get(value, "0x%06X" % value), size
	if kind == "rel":
		return names.get(base + value, "0x%04X" % value), size
	if kind == "spr":
		return sprites.get(BASE + value, "0x%04X" % value), size
	if kind == "pal":
		return "%d:0x%03X" % (value >> 10, value & 0x3FF), size
	if kind == "font":
		return FONT_SETS.get(value, "0x%03X" % value), size
	if kind == "time":
		digits = "%08X" % value
		return ("%s:%s.%s" % (digits[:4].lstrip("0") or "0", digits[4:6], digits[6:]), size) if digits.isdigit() else None
	if kind == "link":
		return "none" if value == 0xFF else str(value), size
	if kind == "dir":
		return DIRECTIONS[value] if value < len(DIRECTIONS) else str(value), size
	if kind == "step":
		return "--" if value == 0x7F else str(value - 256 if value > 127 else value), size
	if kind == "keys":
		return "+".join(name for bit, name in enumerate(BUTTONS) if value >> bit & 1) or "none", size
	return None


def text_to_value(kind, token, base, addresses, sprites):
	"""The bytes a value's text stands for, or None."""
	if kind == "text" or kind.startswith("ascii"):
		if len(token) < 2 or token[0] != '"' or token[-1] != '"':
			return None
		parsed = _parse_s(token[1:-1])
		if parsed is None:
			return None
		if kind == "text":
			return None if 0 in parsed else bytes(parsed) + b"\0"
		return bytes(parsed) if len(parsed) == size_of(kind) else None
	size = size_of(kind)
	signed = kind in NUMBERS and NUMBERS[kind][1]
	value = None
	if kind in ("ptr3", "ptr4") and token in addresses:
		value = addresses[token]
	elif kind == "rel" and token in addresses:
		value = addresses[token] - base
	elif kind == "spr" and token in sprites:
		value = sprites[token] - BASE
	elif kind == "pal":
		line, colon, palette = token.partition(":")
		if colon and DECIMAL.fullmatch(line) and HEXADECIMAL.fullmatch(palette) \
				and 0 <= int(line) < 64 and int(palette, 16) < 0x400:
			value = int(line) << 10 | int(palette, 16)
	elif kind == "font" and token in FONT_SETS.values():
		value = next(word for word, name in FONT_SETS.items() if name == token)
	elif kind == "time":
		m = re.fullmatch(r"([0-9]{1,4}):([0-9]{2})\.([0-9]{2})", token)
		value = int(m.group(1) + m.group(2) + m.group(3), 16) if m else None
	elif kind == "link" and token == "none":
		value = 0xFF
	elif kind == "dir" and token in DIRECTIONS:
		value = DIRECTIONS.index(token)
	elif kind == "step":
		if token == "--":
			value = 0x7F
		elif DECIMAL.fullmatch(token) and -128 <= int(token) < 127:
			value = int(token) & 0xFF
	elif kind == "keys":
		buttons = [] if token == "none" else token.split("+")
		if len(set(buttons)) == len(buttons) and all(button in BUTTONS for button in buttons):
			value = sum(1 << BUTTONS.index(button) for button in buttons)
	elif HEXADECIMAL.fullmatch(token):
		value = int(token, 16)
	elif DECIMAL.fullmatch(token):
		value = int(token)
	if value is None:
		return None
	try:
		return value.to_bytes(size, "little", signed=signed)
	except OverflowError:
		return None


def read_row(what, data, at, names, sprites):
	"""(line, the place after it) of the row at 'at', or None when it does not fit."""
	keyword, start, fields = what
	if data[1][at:at + len(start)] != start:
		return None
	at += len(start)
	tokens = [keyword]
	for _, kind in fields:
		found = value_to_text(kind, data, at, names, sprites)
		if found is None:
			return None
		tokens.append(found[0])
		at += found[1]
	return (" ".join(tokens), at) if at <= len(data[1]) else None


def read_steps(steps, data, at, names, sprites, lines):
	"""Append the lines the steps read from 'at' on; the place after them, or None when one does not fit."""
	for step in steps:
		if step[0] == "one":
			found = read_row(step[1], data, at, names, sprites)
			if found is None:
				return None
			lines.append(found[0])
			at = found[1]
		elif step[0] == "many":
			while at < len(data[1]):
				found = read_row(step[1], data, at, names, sprites)
				if found is None:
					break
				lines.append(found[0])
				at = found[1]
		elif step[0] == "until":
			while True:
				end = read_row(step[2], data, at, names, sprites)
				if end is not None:
					lines.append(end[0])
					at = end[1]
					break
				if at >= len(data[1]):
					return None
				at = read_steps(step[1], data, at, names, sprites, lines)
				if at is None:
					return None
		elif step[0] == "choice":
			while at < len(data[1]):
				rows = sorted(step[1], key=lambda r: not r[1])
				found = next((f for f in ((r, read_row(r, data, at, names, sprites)) for r in rows) if f[1]), None)
				if found is None:
					break
				lines.append(found[1][0])
				at = found[1][1]
				if found[0][0] in step[2]:
					break
		else:
			keyword, _, ((_, kind),) = step[1]
			size, count = size_of(kind), (len(data[1]) - at) // size_of(kind)
			for first in range(0, count, step[2]):
				tokens = [value_to_text(kind, data, at + size * k, names, sprites)[0]
					for k in range(first, min(first + step[2], count))]
				lines.append(" ".join([keyword] + tokens))
			at += size * count
	return at


def record_to_text(layout, name, address, data, unread, names, sprites):
	"""The lines of the section of a table ("LAYOUT NAME", then its rows), or None when its bytes but the last
	'unread' ones are not what its layout takes, or do not come back the same."""
	lines = []
	taken = len(data) - unread
	at = read_steps(LAYOUTS[layout], (address, data[:taken]), 0, names, sprites, lines)
	if at != taken:
		return None
	for keyword, count in JOINED.get(layout, ()):
		lines = join_rows(lines, keyword, count)
	for first in range(taken, len(data), 16):
		lines.append("unread " + " ".join("0x%02X" % byte for byte in data[first:first + 16]))
	lines = [f"{layout} {name}"] + ["	" + line for line in lines]
	addresses = {label: place for place, label in names.items()}
	addresses[name] = address
	paths = {path: place for place, path in sprites.items()}
	return lines if record_from_lines(lines, address, addresses, paths) == data else None


def join_rows(lines, keyword, count):
	"""The lines with up to 'count' of the one-value rows 'keyword' in a row as one line."""
	joined = []
	for line in lines:
		words = line.split()
		if joined and words[0] == keyword and joined[-1].split()[0] == keyword and len(joined[-1].split()) <= count:
			joined[-1] += " " + words[1]
		else:
			joined.append(line)
	return joined


def record_from_lines(lines, address, addresses, sprites, refs=None):
	"""The bytes of a section from its lines (its header first), or None on any error. refs, a list, takes (address,
	bytes, how) of each pointer given by a name, as data.py's data_from_text has them."""
	header = lines[0].split()
	if len(header) != 2 or header[0] not in LAYOUTS:
		return None
	rows = rows_of(LAYOUTS[header[0]])
	built = bytearray()
	for line in lines[1:]:
		tokens = TOKENS.findall(line)
		if "".join(tokens) != re.sub(r'\s+(?=(?:[^"]*"[^"]*")*[^"]*$)', "", line):
			return None
		keyword, given = tokens[0], tokens[1:]
		if keyword == "unread":
			fields, start, kinds = None, b"", ["x8"] * len(given)
		elif keyword in rows:
			_, start, fields = rows[keyword]
			kinds = [kind for _, kind in fields]
			if len(kinds) == 1 and len(given) > 1:
				kinds = kinds * len(given)
		else:
			return None
		if len(kinds) != len(given) or (keyword == "unread" and not given):
			return None
		built += start
		for kind, token in zip(kinds, given):
			value = text_to_value(kind, token, address, addresses, sprites)
			if value is None:
				return None
			if refs is not None and kind in POINTERS and not (HEXADECIMAL.fullmatch(token) or DECIMAL.fullmatch(token)):
				refs.append((address + len(built), len(value), address if kind == "rel" else POINTERS[kind]))
			built += value
	return bytes(built)


def read_sections(path):
	"""{NAME: its lines, the header first} of a tables file, comments out; None on a line before any section or a
	name twice."""
	sections, current = {}, None
	with open(path, encoding="utf-8") as f:
		for line in f:
			line = line.partition("#")[0].rstrip()
			if not line:
				continue
			if line[0] not in " \t":
				words = line.split()
				if len(words) != 2 or words[1] in sections:
					return None
				current = sections[words[1]] = []
			if current is None:
				return None
			current.append(line.strip())
	return sections


def fields_line(layout):
	"""What the rows of a layout hold, as a comment: each row's keyword and its fields."""
	parts = []
	for keyword, (_, _, fields) in rows_of(LAYOUTS[layout]).items():
		if fields and not (len(fields) == 1 and fields[0][0] == "values"):
			parts.append(keyword + " " + " ".join(name.upper() for name, _ in fields))
	return "; ".join(parts)


def read_records(path=None):
	"""records.txt: its tables, the bytes no table holds and nothing reads, the code the program copies to the RAM,
	and the Z80's driver, the last three (address, length, what); each by address."""
	path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "records.txt")
	tables, others = [], {"none": [], "copied": [], "z80": []}
	group = None
	with open(path, encoding="utf-8") as f:
		for number, line in enumerate(f, 1):
			text, _, what = line.partition("#")
			words = text.split()
			if not words:
				continue
			if words[0] == "file" and len(words) == 2:
				group = words[1]
				continue
			if len(words) not in (3, 4) or group is None or words[2] not in (*LAYOUTS, *OTHER_FORMS,
					*others):
				raise ValueError(f"{path}:{number}: not ADDRESS LENGTH LAYOUT [UNREAD] after a file line")
			address, length = int(words[0], 16), int(words[1])
			if words[2] in others:
				others[words[2]].append((address, length, what.strip()))
			else:
				tail = words[3] if len(words) == 4 else "0"
				unused = tail == "unused"
				tables.append(Table(address, length, words[2], 0 if unused else int(tail), unused, group, what.strip()))
	return sorted(tables), sorted(others["none"]), sorted(others["copied"]), sorted(others["z80"])
