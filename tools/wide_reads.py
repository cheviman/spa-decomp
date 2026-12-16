# license:BSD-3-Clause
# copyright-holders:Sebastian Toyos
"""
Name:        wide_reads.py
Description: a read of a record's field wider than the field, of which the C keeps only the field's own bits, as the
             field itself (round 7)
Version:     0.2.0
Created:     16-12-2026
Modified:    16-12-2026
Author:      Sebastian Toyos

The original loads a word or a long where the field is a byte (SoundTest_Main's LD WA,(XIZ+38h) for a byte it then
prints, the next bytes taken along), and the C keeps the load's width: AS16(self->SoundTest.MusicNum) & 0xFFu. The
mask leaves the field's bits, which are the low ones (the Pocket is little-endian): the read is the field's.
A cast to the field's width does the same ((uint16_t)AS32(box->Owner): ChkPushHbTop's LD XDE for a word).
apply() writes it so where the mask or the cast is exactly the field's width (a signed field cast to its unsigned
type, as the mask made it); every other wide access stays as it is. The field's type comes from program.h's records:
the view's struct (NAME.FIELD), an Object's own field (->FIELD) or, for a pointer the file declares as one record's
(struct PushBox *box), that record's (box->FIELD).
"""
import re
from pathlib import Path

# (with the parentheses around it, if they are not a call's: the field needs none)
WIDE_MASKED = re.compile(r"(?<![\w\]])(\()?\bAS(16|32)\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))+)\) & 0x(FF|FFFF)u\b(?(1)\))")
WIDE_CAST = re.compile(r"\(uint(8|16)_t\)AS(16|32)\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))+)\)")
POINTER = re.compile(r"\bstruct (\w+) \*(\w+)\b")
MEMBER = re.compile(r"^\t+((?:u?int(?:8|16|32)_t|RomRef|ObjRef|RoutineRef))\s+(\w+);", re.M)
BITS = {"uint8_t": 8, "int8_t": 8, "uint16_t": 16, "int16_t": 16, "uint32_t": 32, "int32_t": 32, "ObjRef": 16}


def records(header):
	"""{record or view name: {field: type}} of program.h's structs: each struct's fields, the anonymous structs and
	unions inside it counted as its own, a named one also as a name of its own."""
	found, stack = {}, []
	for line in header.splitlines():
		stripped = line.strip()
		if stripped in ("struct", "union") or re.fullmatch(r"(?:struct|union) \w+", stripped):
			name = stripped.split()[1] if " " in stripped else None
			stack.append((name, {}))
			continue
		if stack and stripped.startswith("}"):
			name, members = stack.pop()
			closing = re.fullmatch(r"\}\s*(\w+)?(?:\[[^\]]*\])?;", stripped)
			name = (closing.group(1) if closing and closing.group(1) else None) or name
			if name:
				found.setdefault(name, {}).update(members)
			if stack and not (closing and closing.group(1)):
				stack[-1][1].update(members)
			continue
		if stack:
			member = MEMBER.match(line)
			if member:
				stack[-1][1][member.group(2)] = member.group(1)
	return found


def field_type(expression, records, pointers=None):
	"""The type of the field 'expression' names (VIEW.FIELD, ->FIELD of an Object, or NAME->FIELD of a pointer
	'pointers' gives the record of), or None."""
	match = re.search(r"\.(\w+)\.(\w+)$", expression) or re.search(r"->(\w+)\.(\w+)$", expression)
	if match and match.group(1) in records:
		return records[match.group(1)].get(match.group(2))
	match = re.fullmatch(r"(\w+)->(\w+)", expression)
	if match and pointers and match.group(1) in pointers:
		return records.get(pointers[match.group(1)], {}).get(match.group(2))
	match = re.search(r"->(\w+)$", expression)
	if match:
		return records.get("Object", {}).get(match.group(1))
	return None


def apply(out):
	"""Rewrites out's .c files; the log's line."""
	out = Path(out)
	known = records((out / "program.h").read_text(encoding="utf-8"))
	count = 0
	for path in sorted(out.glob("*.c")):
		if path.name in ("ram.c", "ram_image.c", "table.c"):
			continue
		text = path.read_text(encoding="utf-8")

		def one(match):
			nonlocal count
			kind = field_type(match.group(3).strip(), known)
			if kind not in BITS or BITS[kind] != 4 * len(match.group(4)) or BITS[kind] >= int(match.group(2)):
				return match.group(0)
			count += 1
			return f"(u{kind}){match.group(3)}" if kind.startswith("int") else match.group(3)

		def cast(match):
			nonlocal count
			# (a pointer's record: the declaration of the name nearest before the read, its function's)
			pointers = {name: record for record, name in POINTER.findall(text, 0, match.start())}
			kind = field_type(match.group(3).strip(), known, pointers)
			if kind not in BITS or BITS[kind] != int(match.group(1)) or BITS[kind] >= int(match.group(2)):
				return match.group(0)
			count += 1
			return f"(u{kind}){match.group(3)}" if kind.startswith("int") else match.group(3)
		new = WIDE_CAST.sub(cast, WIDE_MASKED.sub(one, text))
		if new != text:
			path.write_text(new, encoding="utf-8", newline="\n")
	return f"{count} wide reads masked or cast to their field as the field"
