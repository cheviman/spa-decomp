"""
Name:        ref_values.py
Description: a value of the cartridge's data read at a reference as the value it is (ref_u16(src)), not as the one
             member of a record (ROMWORD(src)->Value)
Version:     0.1.0
Created:     16-12-2026
Modified:    16-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT) after the walks. symbols.txt types a register that walks a table of
bytes, words or longs as a pointer to a record of one member, Value (RomByte, RomWord, ScriptByte...), so the C read
each element as `ROMWORD(src)->Value`, and the walks took a pointer to it once (`rom_word = ROMWORD(src);
... rom_word->Value`). There is no record there: it is a value of the data at a reference. This pass writes it so:

  VIEW(ref)->Value                        -> ref_u16(ref)  (ref.h: ref_read16 at the member's width and sign)
  const struct RomWord *p = 0; p = VIEW(ref); ... p->Value
                                          -> uint16_t p = 0; p = ref_u16(ref); ... p

The value is read where the pointer was taken, not where its member was read: the data is the cartridge's, which
nothing writes (ref_at finds only the cartridge's pieces; a RAM address there faults). A pointer used any other way
(passed on, compared, stepped) is left as it is. The records of one member with a name of their own (PalSpec's
PalNum, RankTime's Time) are records, and stay.

OUT/ref_values.txt lists the pointers left, and why.
"""
import re
from collections import Counter
from pathlib import Path

# (the member's type) -> the reader ref.h gets
READERS = {"uint8_t": "ref_u8", "int8_t": "ref_s8", "uint16_t": "ref_u16", "int16_t": "ref_s16",
           "uint32_t": "ref_u32", "int32_t": "ref_s32"}
READER_LINES = """/* a value of the data a reference points at, at its own width and sign (tools/ref_values.py: a table's element
   that the C read as the one member of a record) */
#define ref_u8(ref)  ((uint8_t)ref_read8(ref))
#define ref_s8(ref)  ((int8_t)ref_read8(ref))
#define ref_u16(ref) ((uint16_t)ref_read16(ref))
#define ref_s16(ref) ((int16_t)ref_read16(ref))
#define ref_u32(ref) ((uint32_t)ref_read32(ref))
#define ref_s32(ref) ((int32_t)ref_read32(ref))

"""
DECLARATION = re.compile(r"^\tconst struct (\w+) \*(\w+) = 0;\n", re.M)


def closing(text, at):
	"""The place past the parenthesis that closes the one at 'at'"""
	depth = 0
	for place in range(at, len(text)):
		depth += {"(": 1, ")": -1}.get(text[place], 0)
		if not depth:
			return place + 1
	return -1


def value_views(header):
	"""{VIEW: (struct, reader)} of the cartridge's records whose one member is Value"""
	structs = {name: body for name, body in re.findall(r"^struct (\w+)\n\{\n(.*?)^\};", header, re.M | re.S)}
	found = {}
	for view, struct in re.findall(r"^#define (\w+)\(address\) \(\(const struct (\w+) \*\)(?:data_at|ref_at)"
	                               r"\(address\)\)", header, re.M):
		members = re.findall(r"^\t(\w+) (\w+);$", structs.get(struct, ""), re.M)
		if len(members) == 1 and members[0][1] == "Value" and members[0][0] in READERS:
			found[view] = (struct, READERS[members[0][0]], members[0][0])
	return found


def in_place(text, views, counts):
	"""VIEW(ref)->Value -> reader(ref)"""
	pattern = re.compile(r"\b(" + "|".join(sorted(views)) + r")\(")
	out, at = [], 0
	for found in pattern.finditer(text):
		if found.start() < at:
			continue
		end = closing(text, found.end() - 1)
		if end < 0 or not text.startswith("->Value", end) or re.match(r"\w", text[end + 7:end + 8] or " ") \
				or re.match(r"\s*(?:[-+*/%&|^]|<<|>>)?=(?!=)|\s*(?:\+\+|--)", text[end + 7:]) \
				or re.search(r"&\s*$", text[:found.start()]):
			continue
		inner = in_place(text[found.end():end - 1], views, counts)
		out.append(text[at:found.start()])
		out.append(f"{views[found.group(1)][1]}({inner})")
		at = end + 7
		counts["VIEW(ref)->Value read as a value"] += 1
	out.append(text[at:])
	return "".join(out)


def function_spans(text):
	"""[(start of the body, end)] of the functions of a .c file the writer wrote ("{" and "}" alone at column 0)"""
	spans = []
	for found in re.finditer(r"\)\n\{\n", text):
		end = text.find("\n}", found.end() - 1)
		if end >= 0:
			spans.append((found.start() + 2, end + 2))
	return spans


def pointers_as_values(body, views, counts, left, failed=None):
	"""The locals that point at a one-member record, and only take a view and read its member, as values"""
	failed = set() if failed is None else failed
	by_struct = {}
	for view, (struct, reader, kind) in views.items():
		by_struct.setdefault(struct, []).append((view, reader, kind))
	for found in list(DECLARATION.finditer(body)):
		struct, name = found.groups()
		if struct not in by_struct or name in failed:
			continue
		uses = [use for use in re.finditer(r"\b" + name + r"\b", body) if use.start() != found.start(2)]
		taken = [(use, re.match(r"\s*=\s*(\w+)\(", body[use.end():])) for use in uses]
		ok, edits = True, []
		for use, assignment in taken:
			if body.startswith("->Value", use.end()) and not re.match(r"\w", body[use.end() + 7:use.end() + 8] or " ") \
					and not re.match(r"\s*(?:[-+*/%&|^]|<<|>>)?=(?!=)|\s*(?:\+\+|--)", body[use.end() + 7:]):
				edits.append((use.start(), use.end() + 7, name))
			elif assignment and assignment.group(1) in dict((view, 0) for view, _, _ in by_struct[struct]) \
					and re.match(r"\s*$", body[body.rfind("\n", 0, use.start()) + 1:use.start()]):
				call = use.end() + assignment.end() - 1
				end = closing(body, call)
				if end < 0 or body[end:end + 2] != ";\n":
					ok = False
					break
				view = assignment.group(1)
				reader = next(reader for each, reader, _ in by_struct[struct] if each == view)
				edits.append((use.end() + assignment.start(1) - 0, end, f"{reader}({body[call + 1:end - 1]})"))
			else:
				ok = False
				break
		if not ok:
			left[f"{struct} {name}"] += 1
			failed.add(name)
			continue
		kind = by_struct[struct][0][2]
		edits.append((found.start(), found.end(), f"\t{kind} {name} = 0;\n"))
		for first, past, new in sorted(edits, reverse=True):
			body = body[:first] + new + body[past:]
		counts["pointers to a one-member record as values"] += 1
		counts["their reads"] += sum(1 for _, _, new in edits if new == name)
		return pointers_as_values(body, views, counts, left, failed)      # (the places moved: look again)
	return body


def apply(out):
	"""Writes OUT's C again with the one-member records' values read as values; a line of what it did"""
	out = Path(out)
	header = (out / "program.h").read_text(encoding="ascii")
	views = value_views(header)
	counts, left = Counter(), Counter()
	for path in sorted(out.glob("*.c")):
		text = path.read_text(encoding="ascii")
		new, at = [], 0
		for first, past in function_spans(text):
			new.append(text[at:first])
			body = pointers_as_values(text[first:past], views, counts, left)
			new.append(in_place(body, views, counts))
			at = past
		new.append(text[at:])
		new = "".join(new)
		if new != text:
			path.write_text(new, encoding="ascii", newline="\n")
	ref_h = out / "ref.h"
	text = ref_h.read_text(encoding="ascii")
	if "#define ref_u8(" not in text:
		last = text.rindex("#endif")
		ref_h.write_text(text[:last] + READER_LINES + text[last:], encoding="ascii", newline="\n")
	(out / "ref_values.txt").write_text("".join(f"{key}\tleft: a use that is not a view's read\n"
	                                            for key in sorted(left)), encoding="ascii", newline="\n")
	return ", ".join(f"{key} {value}" for key, value in sorted(counts.items())) + f", pointers left {sum(left.values())}"
