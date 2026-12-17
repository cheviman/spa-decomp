"""
Name:        enums.py
Description: the values a field, a variable or a parameter takes written by name: tools/enums.txt's sets of values
             and of flags, as enums.h's defines, put in the C wherever a number goes to a name that has a set
Version:     0.2.0
Created:     16-12-2026
Modified:    17-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The last pass of tools/decompile_program.py (after the casts). The places are tools/magic_numbers.py's sites: a
number that is the right side of `NAME = N`, `NAME == N`, `NAME != N`, a mask into NAME (& | ^ &= |= ^= & ~N), a
case of a switch over NAME, or a whole argument of a call (NAME the parameter). A site whose NAME is a target of a set
of tools/enums.txt gets the set's name for its number (a target KEY@FUNCTION only in that function, KEY@FAMILY only
in the functions of that object family, families.txt's or their name's up to the first _; KEY/self only where the
name is a member of the object the function runs on, self->Member, KEY/creator where it is its creator's,
obj_from_ref(self->Creator)->Member, and KEY/other where it is another's (the creator's too, after /creator); the most
particular target goes first: KEY@FUNCTION/receiver, KEY@FUNCTION, KEY@FAMILY/receiver, KEY@FAMILY, KEY/receiver, KEY;
where the number masks NAME, each of them as KEY& first, so a local that holds a level and an act in its low bit can
take the act's flags at its masks and the levels' names elsewhere):

- a set of values: the name of the number, when the set has one;
- a set of flags: the names whose bits make the number (a name of several bits first, a field's number as its
  macro, FIELD(n)), joined by |; a mask that clears flags (& or &= with a number that is a byte or a word with a few
  bits clear) as ~ the flags it clears, only on a value whose type is unsigned and no wider than that byte or word,
  where both give the same bits. A mask of more than three bits takes a name only where an entry is that mask whole
  (TIMER_EVERY_8F, never TIMER_TOGGLE_1F | TIMER_STEP_2F_OF_4). A number some bit of which has no name stays a number.

A number the code does not explain stays a number, and enums.txt says why: a set's `keep VALUE...` line (those values
of its targets) or a `keep NAME TARGET...` set (every number of those targets: a register handed on, a local that
holds two things, a layout's kind no code tells apart). split() parts the magic numbers into the ones still to name
and the kept ones, which noise_report.py counts apart (magic_numbers and magic_kept: their sum is the raw count).

A set's `not` targets are left out (a function where the same field holds something else, such as a countdown): no
set's names go there, whatever the less particular targets say.

Every define is the number as the C writes it (0x80u, 6u): unsigned like the number it stands for, so each site
keeps its value and its type on both compilers (int of 32 bits and SDCC's of 16). The pass works each replacement
out again from the defines and stops if one is not the number it took the place of.

Usage (from decompile_program.py): enums.apply(out) -> summary line
       (from noise_report.py): enums.split(src) -> (sites to name, kept sites)
       py tools/enums.py OUT   (the pass on a folder the generator wrote)
"""
import re
import sys
from collections import Counter, defaultdict, namedtuple
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import magic_numbers  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TABLE = ROOT / "tools" / "enums.txt"
HEADER = "enums.h"

Entry = namedtuple("Entry", "value name context comment")
Field = namedtuple("Field", "mask shift name comment")


class Set:
	def __init__(self, name, kind, targets, comment, line):
		self.name = name
		self.kind = kind          # values or flags
		self.targets = targets
		self.comment = comment
		self.line = line
		self.entries = []
		self.fields = []
		self.excluded = []        # the targets where the set's names do not go (another meaning of the same name)
		self.kept = {}            # value: why it stays a number (keep lines; a keep set: every value, None)


def c_number(value):
	"""A number as the C's writer prints it"""
	return f"{value}u" if value < 10 else f"0x{value:X}u"


def load(path=TABLE):
	"""The sets of tools/enums.txt, checked: each has a comment, a kind, targets and names unique over all"""
	sets = []
	comment = []
	current = None
	problems = []
	names = {}
	for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
		line = raw.rstrip()
		if not line.strip():
			comment = []
			continue
		if line.startswith("#"):
			comment.append(line[1:].strip())
			continue
		text, _, note = line.partition("#")
		parts = text.split()
		note = note.strip()
		if not parts:
			problems.append(f"{path.name}:{number}: a comment inside an enum (the comments go above it)")
			continue
		if parts[0] == "keep" and not raw.startswith(("\t", " ")):
			# keep NAME TARGET...: the numbers at the targets stay numbers, for the reason the comment above gives
			if len(parts) < 2:
				problems.append(f"{path.name}:{number}: keep NAME TARGET...")
				continue
			if not comment:
				problems.append(f"{path.name}:{number}: keep {parts[1]} has no comment saying why the numbers stay")
			current = Set(parts[1], "keep", parts[2:], " ".join(comment), number)
			current.kept = None
			sets.append(current)
			comment = []
			continue
		if parts[0] == "enum":
			if len(parts) < 4 or parts[2] not in ("values", "flags"):
				problems.append(f"{path.name}:{number}: enum NAME values|flags TARGET...")
				continue
			if not comment:
				problems.append(f"{path.name}:{number}: enum {parts[1]} has no comment saying where its values come from")
			current = Set(parts[1], parts[2], parts[3:], " ".join(comment), number)
			sets.append(current)
			comment = []
			continue
		if current is None or not raw.startswith(("\t", " ")):
			problems.append(f"{path.name}:{number}: an entry outside an enum")
			continue
		if parts[0] == "targets":
			current.targets += parts[1:]
			continue
		if parts[0] == "not":
			current.excluded += parts[1:]
			continue
		if current.kind == "keep":
			problems.append(f"{path.name}:{number}: a keep set has only targets")
			continue
		if parts[0] == "keep":
			# keep VALUE...: values of the set's targets left as numbers, for the reason the line's comment gives
			if len(parts) < 2 or not note:
				problems.append(f"{path.name}:{number}: keep VALUE...  # why it stays a number")
				continue
			for v in parts[1:]:
				current.kept[int(v, 0)] = note
			continue
		if parts[0] == "field":
			if len(parts) != 4:
				problems.append(f"{path.name}:{number}: field MASK SHIFT NAME")
				continue
			entry = Field(int(parts[1], 0), int(parts[2]), parts[3], note)
			current.fields.append(entry)
			name = entry.name
		else:
			if len(parts) not in (2, 3) or (len(parts) == 3 and parts[2] != "mask"):
				problems.append(f"{path.name}:{number}: VALUE NAME [mask]")
				continue
			entry = Entry(int(parts[0], 0), parts[1], parts[2] if len(parts) == 3 else "", note)
			current.entries.append(entry)
			name = entry.name
		if not re.match(r"[A-Z][A-Z0-9_]*$", name):
			problems.append(f"{path.name}:{number}: {name} is not an upper-case name")
		if name in names:
			problems.append(f"{path.name}:{number}: {name} again (line {names[name]})")
		names[name] = number
	targets = {}
	for s in sets:
		if not s.targets:
			problems.append(f"{path.name}:{s.line}: {s.name} has no targets")
		if s.kind != "keep":
			taken = {e.value for e in s.entries}
			for v in s.kept or {}:
				if v in taken:
					problems.append(f"{path.name}:{s.line}: {s.name} keeps {v:#x}, which has a name")
		for t in s.targets + s.excluded:
			if t in targets:
				problems.append(f"{path.name}:{s.line}: {t} is a target of {targets[t]} too")
			targets[t] = s.name
	if problems:
		raise SystemExit("tools/enums.txt:\n" + "\n".join(problems))
	return sets


def header_text(sets):
	"""enums.h: every set's defines under its comment"""
	out = ["/* The values the fields, variables and parameters take, by name (tools/enums.txt, written by",
	       "   tools/enums.py). Each define is the number the C wrote, unsigned as that number was. */",
	       "#ifndef SPA_ENUMS_H", "#define SPA_ENUMS_H", ""]
	for s in sets:
		if s.kind == "keep":
			continue
		width = max([len(e.name) for e in s.entries] + [len(f.name) + 3 for f in s.fields] + [8])
		out.append("/* " + wrap(f"{s.name} ({s.kind} of {', '.join(s.targets)}): {s.comment}", 112, "   ") + " */")
		for f in s.fields:
			text = f"#define {f.name}(n) ((n) * 0x{1 << f.shift:X}u)"
			out.append(text.ljust(len("#define ") + width + 24) + (f" /* {f.comment} */" if f.comment else ""))
		for e in sorted(s.entries, key=lambda e: (s.kind == "flags", -e.value if s.kind == "flags" else e.value)):
			text = f"#define {e.name.ljust(width)} {c_number(e.value).ljust(7)}"
			out.append((text + (f" /* {e.comment} */" if e.comment else "")).rstrip())
		out.append("")
	out += ["#endif", ""]
	return "\n".join(out)


def wrap(text, width, indent):
	words = text.split()
	lines = [""]
	for w in words:
		if len(lines[-1]) + len(w) + 1 > width:
			lines.append(indent)
		lines[-1] += ("" if lines[-1] in ("", indent) else " ") + w
	return "\n".join(lines)


def bits(value):
	return bin(value).count("1")


def flag_names(s, value, mask_context):
	"""The names whose bits make value (a set of flags), or None"""
	exact = [e for e in s.entries if e.value == value]
	if exact:
		preferred = [e for e in exact if (e.context == "mask") == mask_context] or exact
		return [preferred[0].name]
	parts = []
	left = value
	for f in s.fields:
		if left & f.mask:
			parts.append((left & f.mask, f"{f.name}({(left & f.mask) >> f.shift})"))
			left &= ~f.mask
	entries = sorted(s.entries, key=lambda e: (-bits(e.value), (e.context == "mask") != mask_context, -e.value))
	for e in entries:
		if e.value and e.value & left == e.value:
			parts.append((e.value, e.name))
			left &= ~e.value
	if left:
		return None
	order = {e.name: i for i, e in enumerate(s.entries)}
	return [name for _, name in sorted(parts, key=lambda p: order.get(p[1], -1))]


def type_width(ctype):
	"""(unsigned, bits) of a C integer type, or None"""
	m = re.match(r"(u?)int(8|16|32)_t$", ctype or "")
	if not m:
		return None
	return m.group(1) == "u", int(m.group(2))


class Types:
	"""The declared types of the names the sites go to: the structs' members, the globals and each function's own"""

	def __init__(self, src):
		self.members = defaultdict(dict)
		self.globals = {}
		text = (src / "program.h").read_text(encoding="utf-8", errors="replace")
		stack = []
		pending = None
		for line in text.splitlines():
			stripped = line.strip()
			m = re.match(r"^(?:typedef\s+)?(struct|union)\s*(\w+)?\s*$", stripped)
			if m:
				pending = m.group(2)
				continue
			if stripped == "{":
				stack.append(pending)
				pending = None
				continue
			m = re.match(r"^\}\s*(\w+)?\s*;?$", stripped)
			if m:
				# a struct's or a union's end, or a function's (program.h's inline functions)
				if stack:
					stack.pop()
				continue
			if stack and stack[0]:
				m = re.match(r"^((?:u?int(?:8|16|32)_t))\s+(\w+)\s*;", stripped)
				if m:
					self.members[stack[0]][m.group(2)] = m.group(1)
					# a family's member: Family.Member
				continue
			m = re.match(r"^extern\s+((?:u?int(?:8|16|32)_t))\s+(\w+)\s*;", stripped)
			if m:
				self.globals[m.group(2)] = m.group(1)
			# a variable inside a record of the RAM: #define NAME AT8(record, offset), unsigned of 8, 16 or 32 bits
			m = re.match(r"^#define\s+(\w+)\s+AT(8|16|32)\(", stripped)
			if m:
				self.globals[m.group(1)] = f"uint{m.group(2)}_t"
		self.family_members = {}
		self._families(text)

	def _families(self, text):
		"""The members of Object's families (struct { ... } Family;): Family.Member's type"""
		lines = text.splitlines()
		start = next((i for i, l in enumerate(lines) if l.strip() == "struct Object"), None)
		if start is None:
			return
		depth = 0
		inner = []
		for line in lines[start + 1:]:
			stripped = line.strip()
			if stripped == "{":
				depth += 1
				inner.append([])
				continue
			m = re.match(r"^\}\s*(\w+)?\s*;", stripped)
			if m:
				depth -= 1
				members = inner.pop() if inner else []
				if m.group(1):
					for name, ctype in members:
						self.family_members[f"{m.group(1)}.{name}"] = ctype
				elif inner:
					inner[-1].extend(members)
				if depth == 0:
					break
				continue
			m = re.match(r"^((?:u?int(?:8|16|32)_t))\s+(\w+)\s*;", stripped)
			if m and inner:
				inner[-1].append((m.group(2), m.group(1)))

	def of(self, key, locals_):
		"""The type of a site's key, or None"""
		if "[" in key:
			return None
		if key in self.family_members:
			return self.family_members[key]
		if "." in key:
			struct, member = key.split(".", 1)
			if struct == "*":
				# a record's member through an address: its type where every struct that has it agrees
				found = {m[member] for m in self.members.values() if member in m}
				return found.pop() if len(found) == 1 else None
			return self.members.get(struct, {}).get(member)
		if "(" in key or ":" in key:
			name = re.split(r"[(:]", key)[1].rstrip(")")
			return locals_.get(name)
		return self.globals.get(key)


DECL_RE = re.compile(r"\b(u?int(?:8|16|32)_t)\s+([^;(]*)")


def local_declarations(lines):
	"""{function: {name: type}} from the declarations and the parameters of each function (integer types only)"""
	types = defaultdict(dict)
	function = None
	for line in lines:
		m = magic_numbers.FUNC_RE.match(line)
		if m and not line.startswith(("\t", " ", "#")):
			function = m.group(1)
			for part in m.group(2).split(","):
				pm = re.match(r"\s*(u?int(?:8|16|32)_t)\s+(\w+)\s*$", part)
				if pm:
					types[function][pm.group(2)] = pm.group(1)
			continue
		if function and line.startswith("\t") and re.match(r"\t(?:const\s+)?u?int(?:8|16|32)_t\s", line):
			for ctype, rest in DECL_RE.findall(line):
				for piece in rest.split(","):
					name = re.match(r"\s*\**\s*(\w+)", piece)
					if name and "*" not in piece.split("=")[0]:
						types[function].setdefault(name.group(1), ctype)
	return types


def replacement(s, site, ctype):
	"""The text for a site of a set, or None (the number stays)"""
	value = site.value
	if s.kind == "keep":
		return None
	if s.kind == "values":
		if site.how in ("mask", "notmask"):
			return None
		for e in s.entries:
			if e.value == value:
				return e.name
		return None
	mask_context = site.how == "notmask" or site.op in ("&", "&=")
	# a mask of more than three bits is a set of flags only where the set names it whole (a mask entry)
	exact = bits(value) > 3 and site.how == "mask" and any(e.value == value for e in s.entries)
	names = flag_names(s, value, mask_context) if bits(value) <= 3 or site.how != "mask" or exact else None
	if names is None and site.how == "mask" and site.op in ("&", "&="):
		# a mask that clears flags: ~ the flags it clears, on an unsigned value no wider than its byte or word
		tw = type_width(ctype)
		for width in (8, 16):
			full = (1 << width) - 1
			if value <= full and bits(full ^ value) <= 3 and tw and tw[0] and tw[1] <= width:
				cleared = flag_names(s, full ^ value, True)
				if cleared:
					inner = " | ".join(cleared)
					return f"~{inner}" if len(cleared) == 1 else f"~({inner})"
				break
		return None
	if names is None:
		return None
	text = " | ".join(names)
	if len(names) > 1 and site.how not in ("set", "arg") and not (site.how == "mask" and site.op in ("|=", "&=", "^=")):
		text = f"({text})"
	return text


def evaluate(text, defines, fields):
	"""The value of a replacement, worked out from the defines (32 bits, unsigned)"""
	expr = text
	for name, (mask, shift) in fields.items():
		expr = re.sub(rf"\b{name}\((\d+)\)", lambda m: f"({int(m.group(1))} * {1 << shift})", expr)
	expr = re.sub(r"\b[A-Z][A-Z0-9_]*\b", lambda m: str(defines[m.group(0)]), expr)
	# only numbers, parentheses, | and *, ~: nothing else is evaluated
	if not re.fullmatch(r"[\d\s()|*~]+", expr):
		raise SystemExit(f"enums: cannot work out {text!r}")
	return eval(expr, {"__builtins__": {}}) & 0xFFFFFFFF


def families(out):
	"""{function: family}: build/decompiled/families.txt's functions whose family is not their name's"""
	found = {}
	path = out / "families.txt"
	if path.exists():
		for line in path.read_text(encoding="utf-8").splitlines():
			parts = line.split()
			if len(parts) >= 3:
				found[parts[1]] = parts[2]
	return found


def family_of(function, overrides):
	"""The object family a function runs on: families.txt's, else its name up to the first _"""
	if function is None:
		return None
	return overrides.get(function, function.split("_")[0])


def set_of(site, sets_by_target, overrides):
	"""The set a site's number goes to, by its most particular target, or None (no set, or a target left out)"""
	family = family_of(site.function, overrides)
	# whose member: self, the creator (which is another too) or another
	receivers = ("creator", "other") if site.own == "creator" else (site.own,)
	# a mask into the name goes first to the targets of its masks, KEY& (bits kept beside a value: a palette's)
	keys = (f"{site.key}&", site.key) if site.how in ("mask", "notmask") else (site.key,)
	for key in keys:
		for target in ([f"{key}@{site.function}/{r}" for r in receivers] + [f"{key}@{site.function}"]
				+ [f"{key}@{family}/{r}" for r in receivers] + [f"{key}@{family}"]
				+ [f"{key}/{r}" for r in receivers] + [key]):
			if target in sets_by_target:
				return sets_by_target[target]  # None: a target left out
	return None


def apply_file(path, names, sets_by_target, types, defines, fields, overrides):
	"""One file's sites by name; returns (count by set, sites left by key)"""
	lines = path.read_text(encoding="utf-8").split("\n")
	sites, _ = magic_numbers.scan_file(path, names)
	decls = local_declarations(lines)
	done = Counter()
	edits = defaultdict(list)
	for site in sites:
		s = set_of(site, sets_by_target, overrides)
		if s is None or isinstance(site.value, str):
			continue
		ctype = types.of(site.key, decls.get(site.function, {}))
		text = replacement(s, site, ctype)
		if text is None:
			continue
		# the check: the same number (the ~ of a byte or a word is that byte's or word's bits)
		got = evaluate(text, defines, fields)
		want = site.value
		if text.startswith("~"):
			width = 8 if want <= 0xFF else 16
			got &= (1 << width) - 1
		if got != want:
			raise SystemExit(f"enums: {path.name}:{site.line}: {text} is {got:#x}, not {want:#x}")
		edits[site.line].append((site.start, site.end, text))
		done[s.name] += 1
	for number, changes in edits.items():
		line = lines[number - 1]
		for start, end, text in sorted(changes, reverse=True):
			line = line[:start] + text + line[end:]
		lines[number - 1] = line
	if edits:
		path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
	return done


def apply(out, table=TABLE):
	"""The pass over the C in out: enums.h written, program.h including it, the sites by name"""
	out = Path(out)
	sets = load(table)
	(out / HEADER).write_text(header_text(sets), encoding="utf-8", newline="\n")
	program = out / "program.h"
	text = program.read_text(encoding="utf-8")
	include = f'#include "{HEADER}"\n'
	if include not in text:
		# after the first #include of program.h (its own headers), so every file that has program.h has the names
		m = re.search(r"^#include [^\n]*\n", text, re.M)
		at = m.end() if m else 0
		text = text[:at] + include + text[at:]
		program.write_text(text, encoding="utf-8", newline="\n")
	sets_by_target = {t: s for s in sets for t in s.targets}
	sets_by_target.update({t: None for s in sets for t in s.excluded})
	defines = {e.name: e.value for s in sets for e in s.entries}
	fields = {f.name: (f.mask, f.shift) for s in sets for f in s.fields}
	names = magic_numbers.Names(*magic_numbers.header_names(out))
	types = Types(out)
	files = [p for p in sorted(out.glob("*.c")) if p.name != "ram_image.c"]
	with ThreadPoolExecutor(16) as pool:
		overrides = families(out)
		results = list(pool.map(lambda p: apply_file(p, names, sets_by_target, types, defines, fields, overrides), files))
	total = Counter()
	for r in results:
		total.update(r)
	return (f"{sum(total.values())} numbers by name, {len(sets)} sets, {len(defines) + len(fields)} names "
	        f"({HEADER})")


def split(src, table=TABLE):
	"""(to name, kept): src's magic numbers (tools/magic_numbers.py) that a name would say, and those that
	tools/enums.txt keeps as numbers with a reason (a keep set's targets, a set's keep values)"""
	src = Path(src)
	sets = load(table)
	sets_by_target = {t: s for s in sets for t in s.targets}
	sets_by_target.update({t: None for s in sets for t in s.excluded})
	overrides = families(src)
	to_name, kept = [], []
	for site in magic_numbers.magic_sites(str(src))[0]:
		s = set_of(site, sets_by_target, overrides)
		if s is not None and (s.kept is None or site.value in s.kept):
			kept.append(site)
		else:
			to_name.append(site)
	return to_name, kept


if __name__ == "__main__":
	print(apply(sys.argv[1]))
