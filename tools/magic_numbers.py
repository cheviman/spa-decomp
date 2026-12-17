"""
Name:        magic_numbers.py
Description: the numbers the decompiled C puts in a field, a variable or a parameter, compares with one or masks
             into one, each with the name it goes to; and which of those names hold codes (values a name would
             say: states, ids, flags) rather than quantities (positions, speeds, timers, counts)
Version:     0.1.0
Created:     16-12-2026
Modified:    16-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
A site is a number other than 0 that is the whole right side of `NAME = N`, the right side of `NAME == N` or
`NAME != N`, a `case N:` of a `switch (NAME)`, a mask (`NAME & N`, `NAME | N`, `NAME ^ N`, `&=`, `|=`, `^=`,
`& ~N`), or a whole argument of a call (the parameter it goes to is the name). NAME is the end of a postfix chain:
`self->Plr.Action` is `Plr.Action` (the family's member), `self->SprFlags` is `*.SprFlags` (an object's or a record's
member), `JoypadPress` a global (program.h's), `sound` a local or parameter of its function (`F:sound`, and a
parameter `F(sound)`, the same key as its callers' arguments).

A name holds codes when, over the whole C, the numbers tested against it (==, !=, case, and masks of a few bits:
three set, or three clear in its byte or word) are at least two different ones and those tests outnumber the
arithmetic done on it (+ - * / % << >> ++ --, and the ordered comparisons, which a quantity takes and a code does
not). A parameter that is not tested so in its function holds codes when its callers hand it at least two different
numbers, its function does no arithmetic on it, and its name says it is an identity (id, number, mode, kind, type,
flags, sound, music, palette, animation, script, state, action, command, group, zone, act, level, character,
event, signal). A shift by 8, 16 or 24 cuts a byte or a word out or puts it in place: no arithmetic. A switch whose
cases are 0, s, 2s, ... (s 2 to 4) is over a table of jumps' offsets, not codes. A name of enums.h (tools/enums.py)
where a number would be is a test or a value of the name all the same, so a name keeps holding codes once its
numbers are named. The magic numbers are the sites whose name holds codes and whose value is a number; loop bounds,
sizes, shifts, offsets and 0 are not sites, and the low runs of bits a mask cuts a value with (0xFF, 0xFFFF, 0xFF00)
are not flags. Each site says whose member its name is (self, the creator, another), for tools/enums.py's targets.

Usage: py tools/magic_numbers.py SRC_DIR [OUT.tsv]   (the census by name)
"""
import re
import sys
from collections import Counter, defaultdict, namedtuple
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TOKEN_RE = re.compile(r"0[xX][0-9A-Fa-f]+[uUlL]*|\d+[uUlL]*|[A-Za-z_]\w*|->|<<=|>>=|\+\+|--|&&|\|\||"
                      r"[<>=!+\-*/%&|^]=|<<|>>|\S")
IDENT_RE = re.compile(r"[A-Za-z_]\w*$")
NUMBER_RE = re.compile(r"(0[xX][0-9A-Fa-f]+|\d+)[uUlL]*$")
CAST_TYPES = {"uint8_t", "int8_t", "uint16_t", "int16_t", "uint32_t", "int32_t", "unsigned", "int", "char", "RomRef",
              "ObjRef"}
KEYWORDS = {"if", "while", "for", "switch", "return", "sizeof", "case", "else", "do", "goto", "break", "continue",
            "default", "static", "const", "struct", "void"}
ARITH = {"+", "-", "*", "/", "%", "<<", ">>", "<", ">", "<=", ">=", "+=", "-=", "*=", "/=", "%=", "<<=", ">>=", "++",
         "--"}
MASK_OPS = {"&", "|", "^", "&=", "|=", "^="}
FUNC_RE = re.compile(r"^[A-Za-z_][\w \*]*?\b(\w+)\(([^;{}]*)\)\s*;?\s*$")
EXTERN_RE = re.compile(r"^(?:extern\s+[\w ]+?\**\s*(\w+)\s*(?:\[[^\]]*\])?\s*;|#define\s+(\w+)\s)")

Token = namedtuple("Token", "text start end")
Site = namedtuple("Site", "file line function key how op value text start end own")


def tokens(line):
	"""The line's tokens with their places; comments and strings blanked"""
	clean = re.sub(r"/\*.*?\*/", lambda m: " " * len(m.group(0)), line)
	clean = re.sub(r'"(\\.|[^"\\])*"', lambda m: '"' + " " * (len(m.group(0)) - 2) + '"', clean)
	cut = clean.find("//")
	if cut >= 0:
		clean = clean[:cut]
	return [Token(m.group(0), m.start(), m.end()) for m in TOKEN_RE.finditer(clean)]


def number(text):
	m = NUMBER_RE.match(text)
	if not m:
		return None
	digits = m.group(1)
	return int(digits, 16) if digits[:2] in ("0x", "0X") else int(digits, 10)


def is_name(text):
	return bool(IDENT_RE.match(text)) and text not in CAST_TYPES and text not in KEYWORDS


def skip_back_group(toks, i, close, open_):
	"""The index of the opening bracket matching the closing one at i"""
	depth = 0
	while i >= 0:
		if toks[i].text == close:
			depth += 1
		elif toks[i].text == open_:
			depth -= 1
			if depth == 0:
				return i
		i -= 1
	return -1


def chain_back(toks, i):
	"""The chain ending at toks[i]: (members, base, first index) or None. members are the names after -> and ., base
	the first name (or None when the chain starts with a call or a group)"""
	members = []
	indexed = False
	while i >= 0:
		t = toks[i].text
		if t == "]":
			j = skip_back_group(toks, i, "]", "[")
			if j < 0:
				return None
			i = j - 1
			if not members:
				indexed = True
			continue
		if t == ")":
			# a call's result: f(...)->M
			j = skip_back_group(toks, i, ")", "(")
			if j <= 0 or not members:
				return None
			call = toks[j - 1].text if j >= 1 else None
			return members, ("self" if call in OBJECT_CALLS else None), j - 1, indexed
		if not is_name(t):
			return None
		if i >= 1 and toks[i - 1].text in ("->", "."):
			members.insert(0, t)
			i -= 2
			continue
		return members, t, i, indexed
	return None


def receiver(toks, chain):
	"""Whose member a chain names: "self" (self->Member), "creator" (obj_from_ref(self->Creator)->Member) or
	"other" (another's)"""
	if chain is None or len(chain[0]) != 1:
		return "other"
	at = chain[2]
	if toks[at].text == "self":
		return "self"
	if toks[at].text == "obj_from_ref" and [t.text for t in toks[at + 1:at + 6]] == ["(", "self", "->", "Creator", ")"]:
		return "creator"
	return "other"


def chain_forward(toks, i):
	"""The chain starting at toks[i] after its casts: (members, base, last index, indexed) or None"""
	while i + 2 < len(toks) and toks[i].text == "(" and toks[i + 1].text in CAST_TYPES and toks[i + 2].text == ")":
		i += 3
	if i >= len(toks) or not is_name(toks[i].text):
		return None
	base = toks[i].text
	members = []
	indexed = False
	j = i + 1
	while j < len(toks):
		t = toks[j].text
		if t in ("->", ".") and j + 1 < len(toks) and is_name(toks[j + 1].text):
			members.append(toks[j + 1].text)
			indexed = False
			j += 2
		elif t == "[":
			depth = 0
			while j < len(toks):
				if toks[j].text == "[":
					depth += 1
				elif toks[j].text == "]":
					depth -= 1
					if depth == 0:
						break
				j += 1
			indexed = True
			j += 1
		elif t == "(":
			if members:
				return None
			# a call: f(...)->M
			depth = 0
			while j < len(toks):
				if toks[j].text == "(":
					depth += 1
				elif toks[j].text == ")":
					depth -= 1
					if depth == 0:
						break
				j += 1
			j += 1
			if j < len(toks) and toks[j].text in ("->", "."):
				base = "self" if base in OBJECT_CALLS else None
				continue
			return None
		else:
			break
	return members, base, j - 1, indexed


OBJECT_BASES = {"self", "PLAYER_OBJECT", "ROOT_OBJECT", "GLOBAL_OBJECT", "NO_OBJECT", "POWERUP_OBJECT"}
OBJECT_CALLS = {"obj_from_ref", "OBJECT"}
POINTER_DECL_RE = re.compile(r"\bstruct\s+(\w+)\s*\*\s*(\w+)")
STRUCT_DECL_RE = re.compile(r"^extern\s+struct\s+(\w+)\s+(\w+)\s*(?:\[[^\]]*\])?\s*;")


class Names:
	"""What a chain is called: the key its numbers are counted under"""

	def __init__(self, globals_, params, owners, global_types, enum_names=frozenset()):
		self.enum_names = enum_names    # the names of enums.h: a site of one is a value by name, not a number
		self.globals = globals_
		self.params = params
		self.owners = owners            # member -> the structs that have it
		self.global_types = global_types  # global -> its struct

	def owner(self, member, base, function, local_types):
		"""The struct a single member belongs to, from the member's name or the base's type"""
		structs = self.owners.get(member, set())
		if len(structs) == 1:
			return next(iter(structs))
		if base is None:
			return "Object" if "Object" in structs else None
		if base in local_types.get(function, {}):
			return local_types[function][base]
		if base in OBJECT_BASES:
			return "Object"
		return self.global_types.get(base)

	def key(self, chain, function, local_types=None):
		if chain is None:
			return None
		members, base, _, indexed = chain
		suffix = "[]" if indexed else ""
		if len(members) >= 2:
			return f"{members[-2]}.{members[-1]}{suffix}"
		if members:
			owner = self.owner(members[-1], base, function, local_types or {})
			return f"{owner or '*'}.{members[-1]}{suffix}"
		if base is None:
			return None
		if function and base in self.params.get(function, ()):
			return f"{function}({base}){suffix}"
		if base in self.globals:
			return base + suffix
		return f"{function}:{base}{suffix}"


def struct_members(text):
	"""{member: {struct}} for every struct of a header (a family's struct inside Object is the family's name)"""
	owners = defaultdict(set)
	stack = []
	pending = None
	for line in text.splitlines():
		stripped = line.strip()
		m = re.match(r"^(?:typedef\s+)?(struct|union)\s*(\w+)?\s*$", stripped)
		if m:
			pending = m.group(2) if m.group(2) else None
			continue
		if stripped == "{":
			stack.append(pending)
			pending = None
			continue
		m = re.match(r"^\}\s*(\w+)?\s*;", stripped)
		if m:
			if stack:
				stack.pop()
			if m.group(1) and stack:
				owners[m.group(1)].add(stack[0])
			continue
		if stack:
			m = re.match(r"^[\w ]+?[\s\*]+(\w+)\s*(?:\[[^\]]*\])?\s*(?::\s*\d+)?\s*;", stripped)
			if m and stack[0]:
				owners[m.group(1)].add(stack[0])
	return owners


def header_names(src):
	"""The globals program.h declares or defines and their structs, every struct's members, every function's
	parameters"""
	globals_ = set()
	global_types = {}
	params = {}
	owners = defaultdict(set)
	paths = [src / "program.h", *sorted(src.glob("*.h"))]
	for path in dict.fromkeys(paths):
		if not path.exists():
			continue
		text = path.read_text(encoding="utf-8", errors="replace")
		for line in text.splitlines():
			m = EXTERN_RE.match(line)
			if m:
				globals_.add(m.group(1) or m.group(2))
			m = STRUCT_DECL_RE.match(line)
			if m:
				global_types[m.group(2)] = m.group(1)
		for member, structs in struct_members(text).items():
			owners[member] |= structs
	for path in [src / "program.h", *sorted(src.glob("*.c"))]:
		for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
			m = FUNC_RE.match(line)
			if not m or m.group(1) in KEYWORDS or line.startswith(("\t", " ", "#")):
				continue
			names = []
			for part in m.group(2).split(","):
				part = part.strip()
				if part in ("void", "") or part == "...":
					continue
				names.append(re.findall(r"\w+", part)[-1])
			params.setdefault(m.group(1), names)
	enum_names = set()
	if (src / "enums.h").exists():
		enum_names = set(re.findall(r"^#define\s+([A-Z][A-Z0-9_]*)\b", (src / "enums.h").read_text(encoding="utf-8"), re.M))
	return globals_, params, owners, global_types, frozenset(enum_names)


def local_types_of(lines):
	"""{function: {variable: struct}} from the pointers to a struct each function declares or takes"""
	types = defaultdict(dict)
	function = None
	for line in lines:
		m = FUNC_RE.match(line)
		if m and not line.startswith(("\t", " ", "#")):
			function = m.group(1)
		if function:
			for struct, name in POINTER_DECL_RE.findall(line):
				types[function][name] = struct
	return types


def call_of(toks, k):
	"""For the argument that starts after toks[k] ('(' or ','): (function, position) or None"""
	depth = 0
	position = 0
	j = k
	while j >= 0:
		t = toks[j].text
		if t == ")":
			depth += 1
		elif t == "(":
			if depth == 0:
				break
			depth -= 1
		elif t == "," and depth == 0:
			position += 1
		j -= 1
	if j <= 0 or not is_name(toks[j - 1].text):
		return None
	return toks[j - 1].text, position


def scan_file(path, names):
	"""One file's sites, and the arithmetic done on each key"""
	sites = []
	arith = Counter()
	function = None
	switches = []
	depth = 0
	pending = None
	lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
	local_types = local_types_of(lines)
	for line_number, line in enumerate(lines, 1):
		stripped = line.lstrip()
		if stripped.startswith(("/*", "*", "#")):
			continue
		if depth == 0:
			m = FUNC_RE.match(line)
			if m and not line.startswith(("\t", " ")):
				function = m.group(1)
		toks = tokens(line)
		for i, tok in enumerate(toks):
			t = tok.text
			if t == "{":
				depth += 1
				if pending is not None:
					switches.append((pending, depth))
					pending = None
			elif t == "}":
				if switches and switches[-1][1] == depth:
					switches.pop()
				depth -= 1
				if depth == 0:
					function = None if False else function
			elif t == "switch" and i + 1 < len(toks) and toks[i + 1].text == "(":
				chain = chain_forward(toks, i + 2)
				ok = chain is not None and chain[2] + 1 < len(toks) and toks[chain[2] + 1].text == ")"
				pending = names.key(chain, function, local_types) if ok else "?"
			elif t in ARITH:
				if t in ("<<", ">>", "<<=", ">>=") and i + 1 < len(toks) and number(toks[i + 1].text) in (8, 16, 24):
					continue  # a byte or a word cut out or put in place: no arithmetic on the value
				left = names.key(chain_back(toks, i - 1), function, local_types) if i > 0 else None
				right = names.key(chain_forward(toks, i + 1), function, local_types) if i + 1 < len(toks) else None
				for key in (left, right):
					if key:
						arith[key] += 1
		for i, tok in enumerate(toks):
			value = number(tok.text)
			if value is None and tok.text in names.enum_names:
				value = tok.text  # a value by name: a test of its name all the same, never a magic number
			if value is None or value == 0:
				continue
			k = i - 1
			while k >= 2 and toks[k].text == ")" and toks[k - 1].text in CAST_TYPES and toks[k - 2].text == "(":
				k -= 3
			if k < 0:
				continue
			op = toks[k].text
			after = toks[i + 1].text if i + 1 < len(toks) else ""
			key = how = None
			own = "other"
			if op == "case" and switches and after == ":":
				key, how = switches[-1][0], "case"
				if key == "?":
					key = None
			elif op in ("==", "!=", "=", "&=", "|=", "^=", "&", "|", "^"):
				if op in ("==", "!=", "&", "|", "^") and after not in (")", ";", ",", "&&", "||", ":", "?", "]"):
					continue  # the number is not the whole right side
				if op in ("=", "&=", "|=", "^=") and after not in (";", ")", ","):
					continue
				chain = chain_back(toks, k - 1) if k > 0 else None
				key = names.key(chain, function, local_types)
				own = receiver(toks, chain)
				how = "eq" if op in ("==", "!=") else "set" if op == "=" else "mask"
			elif op == "~" and k > 0 and toks[k - 1].text in ("&", "&=") and after in (")", ";", ","):
				chain = chain_back(toks, k - 2) if k > 1 else None
				key = names.key(chain, function, local_types)
				own = receiver(toks, chain)
				how = "notmask"
			elif op in ("(", ",") and after in (",", ")"):
				call = call_of(toks, k)
				if call and call[0] in names.params and call[1] < len(names.params[call[0]]):
					key, how = f"{call[0]}({names.params[call[0]][call[1]]})", "arg"
			if key:
				sites.append(Site(path.name, line_number, function, key, how, op, value, tok.text, tok.start, tok.end, own))
	return sites, arith


def scan(src):
	"""Every site of the C in src (its .c files but the RAM's image), and the arithmetic on every key"""
	src = Path(src)
	names = Names(*header_names(src))
	files = [p for p in sorted(src.glob("*.c")) if p.name != "ram_image.c"]
	with ThreadPoolExecutor(16) as pool:
		results = list(pool.map(lambda p: scan_file(p, names), files))
	sites = []
	arith = Counter()
	for s, a in results:
		sites += s
		arith.update(a)
	return sites, arith


def bits(value):
	return bin(value).count("1")


def low_run(value):
	"""0x3, 0x7, 0xF ...: the low bits a value is cut to (a modulo), not flags"""
	return value > 1 and value & (value + 1) == 0


def flag_mask(value):
	"""A mask of a few flags: three bits set at most (not a run of low bits), or three bits clear at most in its byte
	or word (a mask that clears flags); not 0xFF, 0xFFFF, 0xFF00 or the like, which cut a byte or a word out"""
	if value in (0xFF, 0xFFFF, 0xFFFFFFFF, 0xFF00, 0xFFFF0000, 0xFFFFFF00):
		return False
	if bits(value) <= 3 and not low_run(value):
		return True
	for width in (0xFF, 0xFFFF):
		if value <= width and bits(width ^ value) <= 3:
			return True
	return False


def counted(site):
	"""Whether a site's number can be a code at all (a mask's number must be a few flags; a value by name is one)"""
	if isinstance(site.value, str):
		return True
	if site.how in ("mask", "notmask"):
		return flag_mask(site.value) if site.how == "mask" else bits(site.value) <= 3
	return True


PARAM_HINT_RE = re.compile(r"(?:^|_)(?:id|ids|num|number|no|mode|kind|type|flags?|bits|sound|snd|music|bgm|pal|"
                           r"anim|ani|script|state|action|cmd|command|group|zone|act|level|lvl|char|letter|event|"
                           r"signal)(?:$|_|\d)",
                           re.IGNORECASE)


def table_offsets(values):
	"""A switch's cases that are a table of jumps' offsets: 0, s, 2s, ... for a stride s of 2 to 4"""
	values = sorted(values | {0})
	for stride in (2, 3, 4):
		if len(values) >= 3 and values == list(range(0, stride * len(values), stride)):
			return True
	return False


def code_keys(sites, arith):
	"""The keys that hold codes (the module's rule)"""
	tests = defaultdict(set)
	test_count = Counter()
	cases = defaultdict(set)
	args = defaultdict(set)
	for s in sites:
		if not counted(s):
			continue
		if s.how in ("eq", "case", "mask", "notmask"):
			tests[s.key].add(s.value)
			test_count[s.key] += 1
			if s.how == "case":
				cases[s.key].add(s.value)
		elif s.how == "arg":
			args[s.key].add(s.value)
	codes = set()
	for key, values in tests.items():
		if cases[key] and cases[key] == values and all(isinstance(v, int) for v in values) and table_offsets(values):
			continue
		if len(values) >= 2 and test_count[key] > arith.get(key, 0):
			codes.add(key)
	for key, values in args.items():
		if key in codes or arith.get(key, 0):
			continue
		param = key[key.index("(") + 1:key.index(")")]
		if len(values) >= 2 and PARAM_HINT_RE.search(param):
			codes.add(key)
	return codes


def magic_sites(src):
	"""The magic numbers: the sites whose name holds codes"""
	sites, arith = scan(src)
	codes = code_keys(sites, arith)
	return [s for s in sites if s.key in codes and counted(s) and not isinstance(s.value, str)], sites, arith, codes


def main():
	src = sys.argv[1]
	magic, sites, arith, codes = magic_sites(src)
	print(f"{len(sites)} sites, {len(magic)} magic numbers under {len(codes)} names")
	if len(sys.argv) > 2:
		by_key = defaultdict(list)
		for s in sites:
			by_key[s.key].append(s)
		rows = []
		for key, ss in by_key.items():
			hows = Counter(s.how for s in ss)
			values = Counter(s.value for s in ss if not isinstance(s.value, str))
			magic_n = sum(1 for s in ss if key in codes and counted(s) and not isinstance(s.value, str))
			rows.append((magic_n, len(ss), key, arith.get(key, 0), " ".join(f"{h}:{n}" for h, n in hows.most_common()),
			             " ".join(f"{v:#x}:{n}" for v, n in sorted(values.items()))))
		rows.sort(key=lambda r: (-r[0], -r[1], r[2]))
		with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as f:
			f.write("magic\tsites\tkey\tarith\thows\tvalues\n")
			for r in rows:
				f.write("\t".join(map(str, r)) + "\n")


if __name__ == "__main__":
	main()
