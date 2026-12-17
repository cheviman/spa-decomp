"""
Name:        object_pointers.py
Description: the last pass of the C's writer (batch 11 of the typed C, docs/notes-addresses.md): the game's objects
             as C pointers. The running object (XIZ) is the global "struct Object *self", every variable that holds
             an object is a "struct Object *", and a link a record or the RAM keeps to another is an ObjRef
Version:     0.1.0
Created:     14-12-2026
Modified:    14-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT) once the C is written. The pass reads OUT's program.h, its .c files and
table.c, works out which variables hold an object's address, and writes them again as pointers. It decides nothing
about what the code does: a number read where a pointer is wanted is OBJECT(number), a pointer read where a number is
wanted is obj_addr(pointer), so a variable taken either way gives the same program. A variable is taken as a pointer
when everything that is put in it is an object: the running one, a link followed, another such variable, a record's
address, 0.

The running object is a global, not a parameter: the object loop calls each routine through its address (call_code),
the interrupts put it aside and back, and the routines that change it (a child's turn, the walk of a list) leave it
changed for what they call. As a parameter it would be in every signature of the ~1,660 routines reached by address.

On the PC an ObjRef is the Pocket's address of the record, so the RAM holds the same bytes as before. A port gives its
own obj_from_ref, obj_ref and obj_addr (on the Game Gear a link is the pointer itself).
"""
import re
from collections import Counter, defaultdict
from pathlib import Path

# the functions where XIZ is no object but a number of their own: an I/O register's place (the interrupt levels'),
# a sprite piece's address in the cartridge, a count. It is a local there; none of them calls what reads the object
XIZ_NUMBER = ("Bios_IntLvSet", "INT_LV_SET", "CopySprites", "CopySprToVDP")
# the fields that keep a link to an object: of struct Object, and of struct PushBox
OBJECT_REF_FIELDS = ("Prev", "Next", "Creator", "StandObj", "SonicLink")
BOX_REF_FIELDS = ("Owner",)
# the RAM's variables that keep one
REF_NAMES = ("FreeObjList", "PlrHolderObj", "RootObj_Prev", "RootObj_Next")
# the records' addresses: the list's head, the pool of 30, the one a failed take hands back, the static ones
RECORDS = frozenset({0x401A, 0x494E, 0x499C, 0x6708, 0x6754} | set(range(0x4066, 0x494E, 0x4C)))
RECORD_NAMES = tuple(f"{name}_ADDRESS" for name in
                     ("RootObject", "NoObject", "GlobalObject", "PlayerObject", "PowerUpObject"))
OBJECT_SIZE = 0x4C
SELF = ("", "xiz")          # the running object's key, and its name in the C
SELF_NAME = "self"
POINTER = "struct Object *"

TOKEN = re.compile(r"""(?P<ws>\s+)|(?P<comment>/\*.*?\*/|//[^\n]*)|(?P<pp>^\#(?:\\\n|[^\n])*)
|(?P<str>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|(?P<num>\d[\w.]*)|(?P<id>[A-Za-z_]\w*)
|(?P<op><<=|>>=|\.\.\.|->|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||\+=|-=|\*=|/=|%=|&=|\^=|\|=|[{}()\[\];,.?:~!%^&*+\-=|<>/])
""", re.S | re.M | re.X)
TYPES = frozenset("uint8_t uint16_t uint32_t uint64_t int8_t int16_t int32_t int64_t bool void char int unsigned "
                  "signed struct const static float double size_t RomRef RoutineRef word16 word32".split())
BINARY = {"||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6, "<": 7, ">": 7, "<=": 7, ">=": 7,
          "<<": 8, ">>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10}
ASSIGN = frozenset("= += -= *= /= %= &= |= ^= <<= >>=".split())


class Token:
	__slots__ = ("kind", "text", "start", "end")

	def __init__(self, kind, text, start, end):
		self.kind, self.text, self.start, self.end = kind, text, start, end


def tokens_of(text):
	"""The significant tokens: no blanks, comments or preprocessor lines"""
	found, at = [], 0
	for match in TOKEN.finditer(text):
		if match.start() != at:
			raise SystemExit(f"object_pointers: no token at {text[at:at + 40]!r}")
		at = match.end()
		if match.lastgroup not in ("ws", "comment", "pp"):
			found.append(Token(match.lastgroup, match.group(), match.start(), match.end()))
	if at != len(text):
		raise SystemExit(f"object_pointers: no token at {text[at:at + 40]!r}")
	return found


class Node:
	__slots__ = ("kind", "op", "kids", "start", "end")

	def __init__(self, kind, start, end, op=None, kids=()):
		self.kind, self.op, self.kids, self.start, self.end = kind, op, list(kids), start, end

	def walk(self):
		yield self
		for kid in self.kids:
			yield from kid.walk()


class Parser:
	"""The expressions and statements the writer prints, each node with the characters it covers"""

	def __init__(self, text, tokens, at, end):
		self.text, self.tokens, self.at, self.stop = text, tokens, at, end

	def peek(self, ahead=0):
		at = self.at + ahead
		return self.tokens[at].text if at < self.stop else ""

	def take(self, wanted=None):
		token = self.tokens[self.at]
		if wanted is not None and token.text != wanted:
			line = self.text.count("\n", 0, token.start) + 1
			raise SystemExit(f"object_pointers: line {line}: {token.text!r} where {wanted!r} goes: "
			                 f"{self.text[token.start - 80:token.start + 40]!r}")
		self.at += 1
		return token

	def expression(self):
		left = self.conditional()
		if self.peek() in ASSIGN:
			op = self.take().text
			right = self.expression()
			return Node("assign", left.start, right.end, op, (left, right))
		return left

	def conditional(self):
		node = self.binary(1)
		if self.peek() != "?":
			return node
		self.take()
		yes = self.expression()
		self.take(":")
		no = self.conditional()
		return Node("choose", node.start, no.end, None, (node, yes, no))

	def binary(self, level):
		left = self.unary()
		while BINARY.get(self.peek(), 0) >= level:
			op = self.take().text
			right = self.binary(BINARY[op] + 1)
			left = Node("binary", left.start, right.end, op, (left, right))
		return left

	def unary(self):
		text = self.peek()
		if text in ("!", "~", "-", "+", "*", "&", "++", "--"):
			token = self.take()
			kid = self.unary()
			return Node("unary", token.start, kid.end, text, (kid,))
		if text == "(" and self.peek(1) in TYPES:
			opening = self.take()
			words = []
			while self.peek() != ")":
				words.append(self.take().text)
			self.take(")")
			kid = self.unary()
			return Node("cast", opening.start, kid.end, " ".join(words), (kid,))
		return self.postfix()

	def postfix(self):
		node = self.primary()
		while True:
			text = self.peek()
			if text == "(":
				self.take()
				args = []
				while self.peek() != ")":
					args.append(self.expression())
					if self.peek() == ",":
						self.take()
				closing = self.take(")")
				node = Node("call", node.start, closing.end, None, [node] + args)
			elif text == "[":
				self.take()
				index = self.expression()
				closing = self.take("]")
				node = Node("index", node.start, closing.end, None, (node, index))
			elif text in (".", "->"):
				self.take()
				field = self.take()
				node = Node("member", node.start, field.end, field.text, (node,))
			elif text in ("++", "--"):
				token = self.take()
				node = Node("step", node.start, token.end, text, (node,))
			else:
				return node

	def primary(self):
		token = self.take()
		if token.text == "(":
			inner = self.expression()
			closing = self.take(")")
			return Node("paren", token.start, closing.end, None, (inner,))
		if token.text == "{":
			kids = []
			while self.peek() != "}":
				kids.append(self.expression())
				if self.peek() == ",":
					self.take()
			closing = self.take("}")
			return Node("list", token.start, closing.end, None, kids)
		if token.text == "sizeof":
			self.take("(")
			while self.peek() != ")":
				self.take()
			closing = self.take(")")
			return Node("num", token.start, closing.end, "sizeof")
		if token.kind == "id":
			return Node("id", token.start, token.end, token.text)
		if token.kind in ("num", "str"):
			return Node("num", token.start, token.end, token.text)
		raise SystemExit(f"object_pointers: {token.text!r} starts no expression")

	def statements(self):
		"""[statement] of the body, as a tree: ("block", [..]), ("if", test, then, else), ("while", test, body),
		("do", body, test), ("for", first, test, step, body), ("switch", value, [..]), ("case", node),
		("default",), ("break",), ("continue",), ("return", node or None), ("declaration", ..), ("expression", node)"""
		found = []
		while self.at < self.stop and self.peek() != "}":
			found.append(self.statement())
		return found

	def statement(self):
		text = self.peek()
		if text == "{":
			self.take()
			inner = self.statements()
			self.take("}")
			return ("block", inner)
		if text == ";":
			self.take()
			return ("block", [])
		if text in ("if", "while", "switch"):
			self.take()
			self.take("(")
			test = self.expression()
			self.take(")")
			body = self.statement()
			if text != "if":
				return (text, test, body)
			if self.peek() != "else":
				return ("if", test, body, ("block", []))
			self.take()
			return ("if", test, body, self.statement())
		if text == "do":
			self.take()
			body = self.statement()
			self.take("while")
			self.take("(")
			test = self.expression()
			self.take(")")
			self.take(";")
			return ("do", body, test)
		if text == "for":
			self.take()
			self.take("(")
			parts = []
			for closing in (";", ";", ")"):
				parts.append(self.expression() if self.peek() != closing else None)
				self.take(closing)
			return ("for", *parts, self.statement())
		if text in ("break", "continue"):
			self.take()
			self.take(";")
			return (text,)
		if text == "case":
			self.take()
			value = self.conditional()
			self.take(":")
			return ("case", value)
		if text == "default":
			self.take()
			self.take(":")
			return ("default",)
		if text == "return":
			self.take()
			value = self.expression() if self.peek() != ";" else None
			self.take(";")
			return ("return", value)
		if text in TYPES:
			return ("declaration", self.declaration())
		if text in ("goto", "else") or self.peek(1) == ":" and self.tokens[self.at].kind == "id":
			raise SystemExit(f"object_pointers: {text!r}: a jump or a label, which the lifetimes are not followed through")
		value = self.expression()
		self.take(";")
		return ("expression", value)

	def declaration(self):
		"""(type, [(stars, name, init or None, text)], first character, past the ";")"""
		start = self.tokens[self.at].start
		words = []
		while self.peek() in TYPES or words and words[-1] == "struct":
			words.append(self.take().text)
		declarators = []
		while True:
			first = self.tokens[self.at].start
			stars = ""
			while self.peek() in ("*", "const"):
				stars += "*" if self.take().text == "*" else ""
			name = self.take()
			last = name.end
			while self.peek() == "[":
				self.take()
				if self.peek() != "]":
					self.expression()
				last = self.take("]").end
			init = None
			if self.peek() == "=":
				self.take()
				if self.peek() == "{":
					# (a union's '= { 0 }': tools/halves.py's)
					opening = self.take()
					inner = self.expression()
					last = self.take("}").end
					init = Node("brace", opening.start, last, None, [inner])
				else:
					init = self.expression()
					last = init.end
			declarators.append((stars, name.text, init, self.text[first:last]))
			token = self.take()
			if token.text == ";":
				return " ".join(words), declarators, start, token.end
			if token.text != ",":
				raise SystemExit(f"object_pointers: {token.text!r} in a declaration: {self.text[start:token.end]!r}")


class Function:
	def __init__(self, path, name, returns, params, header, body_start):
		self.path, self.name, self.returns, self.params = path, name, returns, params
		self.header = header            # (first, past the last) characters of "type name(params)"
		self.body_start = body_start    # the character past "{"
		self.tree, self.body = [], []      # the statements as a tree; and what they hold, one after another


def flat(tree):
	"""[(what, node or declarators)] of the statements"""
	for statement in tree:
		what = statement[0]
		if what == "block":
			yield from flat(statement[1])
		elif what == "if":
			yield "test", statement[1]
			yield from flat(statement[2:])
		elif what in ("while", "switch"):
			yield "test", statement[1]
			yield from flat([statement[2]])
		elif what == "do":
			yield from flat([statement[1]])
			yield "test", statement[2]
		elif what == "for":
			yield from (("expression", node) for node in statement[1:4] if node is not None)
			yield from flat([statement[4]])
		elif what == "return" and statement[1] is not None:
			yield "return", statement[1]
		elif what in ("declaration", "expression", "case"):
			yield what, statement[1]


def split_params(text, tokens, opening, closing):
	"""[(type, stars, name)] between the parentheses"""
	params, words = [], []
	for token in tokens[opening + 1:closing + 1]:
		if token.text in (",", ")"):
			if words and words != ["void"]:
				stars = "".join(word for word in words if word == "*")
				names = [word for word in words if word != "*"]
				params.append((" ".join(names[:-1]), stars, names[-1]))
			words = []
		else:
			words.append(token.text)
	return params


def parse_file(path):
	"""[Function] of a .c file the writer wrote"""
	text = path.read_text(encoding="ascii")
	tokens = tokens_of(text)
	functions, at, first = [], 0, 0
	while at < len(tokens):
		token = tokens[at]
		if token.text == "{":
			depth, end = 1, at + 1
			while depth:
				depth += {"{": 1, "}": -1}.get(tokens[end].text, 0)
				end += 1
			if at and tokens[at - 1].text == ")":
				depth, opening = 1, at - 2
				while depth:
					depth += {")": 1, "(": -1}.get(tokens[opening].text, 0)
					opening -= 1
				opening += 1
				name = tokens[opening - 1]
				returns = " ".join(t.text for t in tokens[first:opening - 1] if t.text != "static")
				function = Function(path, name.text, returns, split_params(text, tokens, opening, at - 1),
				                    (tokens[first].start, tokens[at - 1].end), token.end)
				function.tree = Parser(text, tokens, at + 1, end - 1).statements()
				function.body = list(flat(function.tree))
				functions.append(function)
				first = end
			at = end
			continue
		if token.text == ";":
			first = at + 1
		at += 1
	return text, functions


def unwrap(node):
	"""The node inside parentheses and casts to a width"""
	while node.kind == "paren" or node.kind == "cast" and node.op in ("uint16_t", "uint32_t"):
		node = node.kids[0]
	return node


def number_of(node):
	if node.kind == "num" and node.op[0].isdigit():
		return int(node.op.rstrip("uUlL"), 0)
	return None


class Webs:
	"""A function's variables taken apart into the lifetimes that share no value: what one assignment leaves and the
	reads it reaches. So a register's name that holds an object in one place and a number in another is two
	variables to type. webs: {(the place a name is written at): the lifetime's key}"""

	def __init__(self, function, names, program):
		self.function, self.program = function, program
		self.names = {name for name, stars in names.items() if not stars and name != "xiz"}
		if function.name in XIZ_NUMBER:
			self.names.add("xiz")
		self.parents = {}
		self.places = {}              # {place: a definition of the lifetime it reads or writes}
		self.breaks, self.continues = [], []
		self.used = set()             # the definitions some read reaches
		self.taken_back = []          # (definition, lifetime's definition before it): what a callee reads and leaves
		self.lent = []                # (definition, place): what a callee leaves in a variable it only writes
		entry = {name: frozenset({("entry", name)}) for _, stars, name in function.params if not stars}
		self.follow(function.tree, entry)

	def find(self, one):
		while self.parents.get(one, one) != one:
			self.parents[one] = self.parents.get(self.parents[one], self.parents[one])
			one = self.parents[one]
		return one

	def union(self, first, second):
		first, second = self.find(first), self.find(second)
		if first != second:
			if second[0] == "entry":
				first, second = second, first
			self.parents[second] = first

	def use(self, place, name, state):
		reaching = state.get(name)
		if reaching is None:                 # (read with nothing put in it: the declaration's)
			reaching = frozenset({("none", name)})
		self.used |= reaching
		reaching = sorted(reaching, key=repr)
		for other in reaching[1:]:
			self.union(reaching[0], other)
		if place in self.places:
			self.union(self.places[place], reaching[0])
		else:
			self.places[place] = reaching[0]

	def define(self, place, name, state, again=False, lent=False):
		"""'again': the place also reads the name (&v lent to a callee that reads it): what is left there is the same
		variable where something reads it, which is known once the function is followed (keys)"""
		one = ("at", name, place)
		if again:
			self.taken_back.append((one, place))
		else:
			if lent:
				self.lent.append((one, place))
			self.places[place] = one
		state[name] = frozenset({one})

	def evaluate(self, node, state):
		if node.kind == "id":
			if node.op in self.names:
				self.use(node.start, node.op, state)
		elif node.kind == "assign":
			target, value = node.kids
			self.evaluate(value, state)
			if target.kind == "id" and target.op in self.names:
				if node.op == "=":
					self.define(target.start, target.op, state)
				else:                        # (read at the assignment's place, written at the target's)
					self.use(node.end, target.op, state)
					self.define(target.start, target.op, state)
			else:
				self.evaluate(target, state)
		elif node.kind == "step" or node.kind == "unary" and node.op in ("++", "--"):
			target = node.kids[0]
			if target.kind == "id" and target.op in self.names:
				self.use(node.end, target.op, state)
				self.define(target.start, target.op, state)
			else:
				self.evaluate(target, state)
		elif node.kind == "call" and node.kids[0].op in self.program.prototypes:
			callee = self.program.prototypes[node.kids[0].op]
			lent = []
			for (_, stars, param), arg in zip(callee.params, node.kids[1:]):
				if stars and arg.kind == "unary" and arg.op == "&" and arg.kids[0].kind == "id" \
						and arg.kids[0].op in self.names:
					lent.append((param, arg.kids[0]))
				else:
					self.evaluate(arg, state)
			for param, target in lent:
				read = param in self.program.read_by(callee)
				if read:
					self.use(target.start, target.op, state)
				self.define(target.start, target.op, state, read, True)
		elif node.kind == "choose":
			self.evaluate(node.kids[0], state)
			yes, no = dict(state), dict(state)
			self.evaluate(node.kids[1], yes)
			self.evaluate(node.kids[2], no)
			state.clear()
			state.update(self.merge(yes, no))
		elif node.kind == "binary" and node.op in ("&&", "||"):
			self.evaluate(node.kids[0], state)
			right = dict(state)
			self.evaluate(node.kids[1], right)
			merged = self.merge(state, right)
			state.clear()
			state.update(merged)
		elif node.kind == "call":
			for arg in node.kids[1:]:
				self.evaluate(arg, state)
		else:
			for kid in node.kids:
				self.evaluate(kid, state)

	@staticmethod
	def merge(*states):
		"""The definitions that reach a place from any of 'states' (None: no way comes from there)"""
		found = None
		for state in states:
			if state is None:
				continue
			if found is None:
				found = dict(state)
			else:
				for name, one in state.items():
					found[name] = found.get(name, frozenset()) | one
		return found

	def follow(self, tree, state):
		"""The statements from 'state': the state past them, or None where no way goes on"""
		for statement in tree:
			if state is None and statement[0] not in ("case", "default"):
				continue
			state = self.step(statement, state)
		return state

	def step(self, statement, state):
		what = statement[0]
		if what == "block":
			return self.follow(statement[1], state)
		if what == "expression":
			self.evaluate(statement[1], state)
		elif what == "declaration":
			for stars, name, init, _ in statement[1][1]:
				if init is not None:
					self.evaluate(init, state)
					if not stars:
						self.define(("declared", name), name, state)
		elif what == "return":
			if statement[1] is not None:
				self.evaluate(statement[1], state)
			return None
		elif what in ("break", "continue"):
			(self.breaks if what == "break" else self.continues)[-1].append(dict(state))
			return None
		elif what == "if":
			self.evaluate(statement[1], state)
			return self.merge(self.follow([statement[2]], dict(state)), self.follow([statement[3]], dict(state)))
		elif what in ("while", "for", "do"):
			return self.loop(statement, state)
		elif what == "switch":
			return self.switch(statement, state)
		return state

	def loop(self, statement, state):
		what = statement[0]
		if what == "for":
			_, first, test, after, body = statement
			if first is not None:
				self.evaluate(first, state)
		elif what == "while":
			_, test, body = statement
			after = None
		else:
			_, body, test = statement
			after = None
		entry = state
		while True:
			top = dict(entry)
			if what != "do" and test is not None:
				self.evaluate(test, top)
			leaves_by_test = None if test is None else dict(top)
			self.breaks.append([])
			self.continues.append([])
			end = self.follow([body], dict(top))
			back = self.merge(end, *self.continues.pop())
			broke = self.breaks.pop()
			if back is not None:
				if after is not None:
					self.evaluate(after, back)
				if what == "do":
					self.evaluate(test, back)
					leaves_by_test = dict(back)
			elif what == "do":
				leaves_by_test = None
			if what == "do" and test is not None and test.kind == "num" and number_of(test) != 0:
				leaves_by_test = None
			again = self.merge(entry, back)
			if again == entry:
				return self.merge(leaves_by_test, *broke)
			entry = again

	def switch(self, statement, state):
		_, value, body = statement
		self.evaluate(value, state)
		self.breaks.append([])
		current, default = None, False
		for inner in body[1] if body[0] == "block" else [body]:
			if inner[0] in ("case", "default"):
				default = default or inner[0] == "default"
				current = self.merge(current, state)
			elif current is not None:
				current = self.step(inner, current)
		return self.merge(current, None if default else state, *self.breaks.pop())

	def keys(self):
		"""{place: (function, name) for a parameter's first lifetime, (function, name, n) for another}"""
		numbers, found = {}, {}
		self.dead = set()
		for one, place in self.taken_back:
			if one in self.used:
				self.union(self.places[place], one)
			else:
				self.dead.add(place)
		# (and what a callee leaves where nothing reads it)
		self.dead |= {place for one, place in self.lent if one not in self.used}
		for place in self.places:
			root = self.find(self.places[place])
			if root[0] == "entry":
				found[place] = (self.function.name, root[1])
				continue
			name = root[1]
			of_name = numbers.setdefault(name, {})
			found[place] = (self.function.name, name, of_name.setdefault(root, len(of_name)))
		return found


class Program:
	def __init__(self, functions, prototypes):
		self.functions = functions
		self.prototypes = prototypes          # {name: Function}: every function of the C
		self.defs = defaultdict(list)         # {key: [(function, node)]}
		self.links = defaultdict(set)         # {key: the keys a value goes to or from}
		self.seeds, self.never = {SELF}, set()
		self.typed = set()
		self.reads, self.pairs = {}, []     # (the variables and the *p_ they are lent as)
		self.webs, self.dead = {}, {}

	# ---- the variables ----

	def scope(self, function):
		"""{name: stars} of the function's parameters and locals"""
		names = {name: stars for _, stars, name in function.params}
		for what, item in function.body:
			if what == "declaration":
				names.update({name: stars for stars, name, _, _ in item[1]})
		if function.name in XIZ_NUMBER:
			names["xiz"] = ""
		return names

	def read_by(self, callee):
		if callee.name not in self.reads:
			self.reads[callee.name] = read_first(callee)
		return self.reads[callee.name]

	def web(self, function, place, name):
		"""The lifetime's key of the variable 'name' written at 'place'"""
		return self.webs[function.name].get(place, (function.name, name))

	def variable(self, function, node, names):
		"""The key of the variable 'node' is (a local's or a parameter's lifetime, *p_ or the running object), or None"""
		node = unwrap(node)
		if node.kind == "id":
			if names.get(node.op) == "":
				return self.web(function, node.start, node.op)
			return SELF if node.op == "xiz" and node.op not in names else None
		if node.kind == "unary" and node.op == "*" and node.kids[0].kind == "id" and names.get(node.kids[0].op) == "*":
			return function.name, "*" + node.kids[0].op
		return None

	# ---- what an expression is ----

	def is_link(self, function, node, names):
		"""Whether it reads a link a record or the RAM keeps"""
		node = unwrap(node)
		if node.kind == "id":
			return node.op in REF_NAMES
		if node.kind != "member":
			return False
		base = node.kids[0]
		while base.kind == "member" and base.op != "->":
			if base.kids[0].kind != "member":
				break
			base = base.kids[0]
		while base.kind == "member":
			base = base.kids[0]
		if base.kind == "call" and base.kids[0].op == "PUSHBOX":
			return node.op in BOX_REF_FIELDS
		if node.op not in OBJECT_REF_FIELDS:
			return False
		return base.kind == "call" and base.kids[0].op == "OBJECT" or self.variable(function, base, names) is not None

	def is_object(self, function, node, names):
		"""Whether what 'node' gives is an object, with the variables taken as pointers so far"""
		if isinstance(node, tuple):
			return node in self.typed
		node = unwrap(node)
		if (key := self.variable(function, node, names)) is not None:
			return key in self.typed
		if number_of(node) is not None:
			return number_of(node) == 0 or number_of(node) in RECORDS
		if node.kind == "id":
			return node.op in RECORD_NAMES or node.op in REF_NAMES
		if node.kind == "call":
			name, args = node.kids[0].op, node.kids[1:]
			if name == "LINKED":
				return self.is_object(function, args[0], names) and self.is_link(function, args[1], names)
			return name in self.prototypes and (name, "return") in self.typed
		if node.kind == "binary" and node.op == "+" and number_of(node.kids[1]) == OBJECT_SIZE:
			return self.is_object(function, node.kids[0], names)
		return self.is_link(function, node, names)

	# ---- the facts of each function ----

	def define(self, key, function, node, names):
		self.defs[key].append((function, node))
		if (other := self.variable(function, node, names)) is not None:
			self.links[key].add(other)

	def collect(self, function):
		names = self.scope(function)
		returns = (function.name, "return")
		for what, item in function.body:
			if what == "declaration":
				for stars, name, init, _ in item[1]:
					if init is not None and not stars:
						self.define(self.web(function, ("declared", name), name), function, init, names)
						self.visit(function, init, names)
				continue
			if what == "return":
				self.define(returns, function, item, names)
			self.visit(function, item, names)

	def visit(self, function, expression, names):
		for node in expression.walk():
			if node.kind == "assign":
				target, value = node.kids
				key = self.variable(function, target, names)
				if key is not None:
					if node.op == "=":
						self.define(key, function, value, names)
					else:
						self.never.add(key)
				elif node.op == "=" and self.is_link(function, target, names):
					if (source := self.variable(function, value, names)) is not None:
						self.seeds.add(source)
			elif node.kind == "step" or node.kind == "unary" and node.op in ("++", "--"):
				if (key := self.variable(function, node.kids[0], names)) is not None:
					self.never.add(key)
			elif node.kind == "call":
				self.visit_call(function, node, names)

	def visit_call(self, function, node, names):
		name, args = node.kids[0].op, node.kids[1:]
		if name == "OBJECT":
			if (key := self.variable(function, args[0], names)) is not None:
				self.seeds.add(key)
			return
		callee = self.prototypes.get(name)
		if callee is None:
			for arg in args:
				if arg.kind == "unary" and arg.op == "&" and (key := self.variable(function, arg.kids[0], names)):
					self.never.add(key)
			return
		if len(callee.params) != len(args):
			raise SystemExit(f"object_pointers: {function.name}: {name} takes {len(callee.params)}, given {len(args)}")
		for (_, stars, param), arg in zip(callee.params, args):
			if not stars:
				self.define((name, param), function, arg, names)
			elif arg.kind == "unary" and arg.op == "&":
				if (key := self.variable(function, arg.kids[0], names)) is not None:
					self.passed(function, key, (name, "*" + param), callee, param,
					            arg.kids[0].start not in self.dead[function.name])
			elif arg.kind == "id" and names.get(arg.op) == "*":
				self.passed(function, (function.name, "*" + arg.op), (name, "*" + param), callee, param)

	def passed(self, function, key, inner, callee, param, back=True):
		"""The variable 'key' of 'function' lent to 'callee' as *param: it takes what the callee leaves, and the
		callee what it had where the callee reads it"""
		self.pairs.append((key, inner))
		if back:
			self.flow(key, inner, function)
		if param in self.read_by(callee):
			self.flow(inner, key, function)

	def flow(self, target, source, function):
		self.defs[target].append((function, source))
		self.links[target].add(source)

	def solve(self):
		for function in self.functions:
			webs = Webs(function, self.scope(function), self)
			self.webs[function.name] = webs.keys()
			self.dead[function.name] = webs.dead
		for function in self.functions:
			self.collect(function)
		# (where each variable's values come from: a pointer is one that is used as one, and what feeds it)
		edges = defaultdict(set, {key: set(others) for key, others in self.links.items()})
		# (a returned variable and what takes the call's value are one question)
		for key, values in self.defs.items():
			for function, node in values:
				if isinstance(node, tuple):
					continue
				node = unwrap(node)
				if node.kind == "call" and node.kids[0].op in self.prototypes:
					edges[key].add((node.kids[0].op, "return"))
		candidates, pending = set(), list(self.seeds)
		while pending:
			key = pending.pop()
			if key not in candidates:
				candidates.add(key)
				pending.extend(edges[key])
		self.typed = candidates - self.never
		self.typed.add(SELF)
		names = {function.name: self.scope(function) for function in self.functions}
		refused = set(self.never)
		needed = False
		while True:
			wrong = set()
			for key in self.typed - {SELF}:
				# (XIZ where it is a number of its own stays one)
				if key[1] == "xiz" or not all(self.is_object(function, node, names[function.name])
				                              for function, node in self.defs.get(key, ())):
					wrong.add(key)
			if wrong:
				self.typed -= wrong
				refused |= wrong
				continue
			# (what only fed a variable that turned out to be a number is one too)
			if not needed:
				needed = True
				kept, pending = set(), [key for key in self.seeds | {SELF} if key in self.typed]
				while pending:
					key = pending.pop()
					if key not in kept:
						kept.add(key)
						pending.extend(other for other in edges[key] if other in self.typed)
				self.typed = kept
				continue
			# (what takes an object by pointer and is never read as one holds it too, where nothing else is put in it)
			numbers = {key for key, inner in self.pairs if inner not in self.typed}
			more = {key for key, inner in self.pairs if inner in self.typed} - self.typed - refused - numbers
			if not more:
				return
			self.typed |= more


def read_first(function):
	"""The pointer parameters whose value the function takes: their first use is not a plain assignment"""
	wanted = {name for _, stars, name in function.params if stars}
	found, decided = set(), set()

	def visit(node, target=False):
		if node.kind == "assign":
			left = node.kids[0]
			visit(node.kids[1])
			if node.op == "=" and left.kind == "unary" and left.op == "*" and left.kids[0].kind == "id":
				visit(left, True)
			else:
				visit(left)
		elif node.kind == "unary" and node.op == "*" and node.kids[0].kind == "id" and node.kids[0].op in wanted:
			name = node.kids[0].op
			if name not in decided:
				decided.add(name)
				if not target:
					found.add(name)
		elif node.kind == "id" and node.op in wanted:
			decided.add(node.op)
			found.add(node.op)
		else:
			for kid in node.kids:
				visit(kid)

	for what, item in function.body:
		if what == "declaration":
			for _, _, init, _ in item[1]:
				if init is not None:
					visit(init)
		else:
			visit(item)
	return found


class Writer:
	"""One function's text with its pointers: what differs from the C as written, as (first, past, text)"""

	def __init__(self, program, function, text, counts):
		self.program, self.function, self.text, self.counts = program, function, text, counts
		self.names = program.scope(function)
		self.edits = []
		self.lifetimes = program.webs[function.name]
		self.name_of, self.declared_names = self.naming()
		self.temporaries = []

	def naming(self):
		"""{lifetime's key: its name in the C}, and {name as written: [(name, is an object)]}: a name whose lifetimes
		are of one type keeps it; one that holds an object in some and a number in others is two variables"""
		keys = defaultdict(list)
		for place, key in self.lifetimes.items():
			# (a declaration's 0 that no read reaches makes no variable of its own)
			if isinstance(place, int) and key not in keys[key[1]]:
				keys[key[1]].append(key)
		taken = set(self.names)
		name_of, declared = {}, {}
		params = {name for _, stars, name in self.function.params if not stars}
		for name, of_name in keys.items():
			kinds = {self.is_typed(key) for key in of_name}
			# (the name stays with the type the parameter has, or else with the numbers)
			kept = self.is_typed((self.function.name, name)) if name in params else False not in kinds
			other = None
			if len(kinds) == 2:
				register = re.fullmatch(r"(?:xwa|xbc|xde|xhl|xix|xiy|xiz)\d*(?:_\d+)?|ignored(?:_\d+)?", name)
				if kept:
					wanted = f"{name}_value"
				else:
					wanted = "object" if register else f"{name}_object"
				other, number = wanted, 2
				while other in taken or other in self.program.prototypes:
					other, number = f"{wanted}_{number}", number + 1
				taken.add(other)
			for key in self.lifetimes.values():
				if key[1] == name:
					name_of[key] = name if other is None or self.is_typed(key) == kept else other
			declared[name] = [(name, kept)] + ([(other, not kept)] if other else [])
		return name_of, declared

	def named(self, place, name):
		key = self.lifetimes.get(place)
		return name if key is None else self.name_of[key]

	def is_typed(self, key):
		return key is not None and key in self.program.typed

	def pointer(self, node):
		"""Whether the node, as written here, is a pointer"""
		if node.kind == "paren":
			return self.pointer(node.kids[0])
		if node.kind == "cast":
			return False
		if self.is_typed(self.program.variable(self.function, node, self.names)):
			return True
		if node.kind == "assign":
			return self.pointer(node.kids[0])
		return node.kind == "call" and node.kids[0].op in self.program.prototypes \
			and self.is_typed((node.kids[0].op, "return"))

	def plain(self, node):
		return self.text[node.start:node.end]

	def rebuilt(self, node, parts):
		"""The node's text with each child of 'parts' [(child, text)] replaced"""
		out, at = [], node.start
		for kid, new in parts:
			out.append(self.text[at:kid.start])
			out.append(new)
			at = kid.end
		out.append(self.text[at:node.end])
		return "".join(out)

	def number(self, node):
		"""The node where a number is wanted"""
		if self.pointer(node):
			self.counts["pointers read as numbers"] += 1
			return f"obj_addr({self.natural(unwrap(node) if node.kind == 'paren' else node)})"
		return self.natural(node)

	def link(self, node):
		"""The node where a link is kept"""
		inner = unwrap(node)
		if self.pointer(inner):
			return f"obj_ref({self.natural(inner)})"
		return self.number(node)

	def object(self, node):
		"""The node where a pointer to an object is wanted"""
		if self.pointer(node):
			return self.natural(node)
		inner = unwrap(node)
		if self.pointer(inner):
			return self.natural(inner)
		if inner.kind == "call" and inner.kids[0].op == "LINKED" and self.pointer(inner.kids[1]) \
				and self.program.is_link(self.function, inner.kids[2], self.names):
			self.counts["links followed"] += 1
			return f"obj_from_ref({self.number(inner.kids[2])})"
		if self.program.is_link(self.function, inner, self.names):
			self.counts["links followed"] += 1
			return f"obj_from_ref({self.number(inner)})"
		if inner.kind == "binary" and inner.op == "+" and number_of(inner.kids[1]) == OBJECT_SIZE \
				and self.pointer(inner.kids[0]):
			return f"{self.natural(inner.kids[0])} + 1"
		if number_of(inner) == 0:
			return "obj_from_ref(0u)"
		self.counts["numbers made pointers"] += 1
		return f"OBJECT({self.number(inner)})"

	def natural(self, node):
		"""The node as it is, its parts written for what each place wants"""
		kind = node.kind
		if kind == "id":
			if node.op == "xiz" and "xiz" not in self.names:
				return SELF_NAME
			if self.names.get(node.op) == "":
				return self.named(node.start, node.op)
			return node.op
		if kind == "num":
			return self.plain(node)
		if kind == "assign" and node.op != "=" and self.changes_name(node):
			# (the value read and the value left are two variables)
			target, value = node.kids
			before = self.named(node.end, target.op)
			key = self.lifetimes[node.end]
			before = f"obj_addr({before})" if self.is_typed(key) else before
			return f"{self.natural(target)} = {before} {node.op[:-1]} {self.number(value)}"
		if kind == "assign":
			target, value = node.kids
			key = self.program.variable(self.function, target, self.names)
			if self.is_typed(key):
				new = self.object(value)
			elif self.program.is_link(self.function, target, self.names):
				new = self.link(value)
			else:
				new = self.number(value)
			return self.rebuilt(node, [(target, self.natural(target)), (value, new)])
		if kind == "binary" and node.op in ("==", "!="):
			left, right = node.kids
			if self.pointer(left) and self.pointer(right):
				write = self.natural
			elif (self.pointer(unwrap(left)) or self.pointer(unwrap(right))) \
					and (self.program.is_link(self.function, left, self.names)
					     or self.program.is_link(self.function, right, self.names)):
				write = self.link
			else:
				write = self.number
			return self.rebuilt(node, [(left, write(left)), (right, write(right))])
		if kind == "call":
			return self.call(node)
		if kind == "member":
			base = node.kids[0]
			written = self.natural(base)
			# (OBJECT(*p)->field is (*p)->field: the macro's parentheses go with it)
			if base.kind == "call" and (written.startswith("*") or re.fullmatch(r"\w+ \+ 1", written)):
				written = f"({written})"
			return self.rebuilt(node, [(base, written)])
		if kind == "cast":
			kid = node.kids[0]
			if node.op == "uint16_t" and self.pointer(unwrap(kid)):
				return f"obj_ref({self.natural(unwrap(kid))})"
			return self.rebuilt(node, [(kid, self.number(kid))])
		if kind == "unary" and node.op == "&":
			return self.rebuilt(node, [(node.kids[0], self.natural(node.kids[0]))])
		if kind == "unary" and node.op == "*" and self.is_typed(
				self.program.variable(self.function, node, self.names)):
			return self.plain(node)
		if kind == "paren":
			return self.rebuilt(node, [(node.kids[0], self.natural(node.kids[0]))])
		return self.rebuilt(node, [(kid, self.number(kid)) for kid in node.kids])

	def changes_name(self, node):
		target = node.kids[0]
		return target.kind == "id" and self.names.get(target.op) == "" \
			and self.named(node.end, target.op) != self.named(target.start, target.op)

	def call(self, node):
		callee, args = node.kids[0], node.kids[1:]
		name = callee.op
		if name == "OBJECT":
			arg = args[0]
			if self.pointer(arg) or self.pointer(unwrap(arg)):
				return self.natural(unwrap(arg))
			new = self.object(arg)
			return new
		if name in self.program.prototypes:
			parts = []
			for (_, stars, param), arg in zip(self.program.prototypes[name].params, args):
				if stars:
					inner = (name, "*" + param) in self.program.typed
					if arg.kind == "unary" and arg.op == "&" and arg.kids[0].kind == "id" \
							and self.pointer(arg.kids[0]) != inner:
						parts.append((arg, self.lend(arg.kids[0], inner)))
					elif arg.kind == "id" and self.pointer_to(arg) != inner:
						raise SystemExit(f"object_pointers: {self.function.name}: {arg.op} passed on to {name}, "
						                 "one of an object and the other of a number")
					else:
						parts.append((arg, self.natural(arg)))
				elif self.is_typed((name, param)):
					parts.append((arg, self.object(arg)))
				else:
					parts.append((arg, self.number(arg)))
			return self.rebuilt(node, parts)
		return self.rebuilt(node, [(arg, self.number(arg)) for arg in args])

	def pointer_to(self, node):
		"""Whether the pointer parameter 'node' is of an object"""
		return self.is_typed((self.function.name, "*" + node.op))

	def lend(self, target, wanted):
		"""&target where the callee's *p_ is of the other type ('wanted': an object): through a variable of that
		type, which goes back where something reads it"""
		name = self.natural(target)
		value = f"obj_from_ref({name})" if wanted else f"obj_addr({name})"
		kind = "struct Object *" if wanted else "uint32_t "
		if target.start in self.program.dead[self.function.name]:
			self.counts["values lent and not taken back"] += 1
			return f"&({kind.strip()}){{{value}}}"
		if not wanted:
			raise SystemExit(f"object_pointers: {self.function.name}: the object {target.op} lent as a number")
		temporary = "lent" if not self.temporaries else f"lent_{len(self.temporaries) + 1}"
		self.temporaries.append((f"{kind}{temporary} = {value};", f"{name} = obj_addr({temporary});"))
		self.counts["objects lent through a temporary"] += 1
		return "&" + temporary

	def replace(self, first, past, new):
		if new != self.text[first:past]:
			self.edits.append((first, past, new))

	def header(self):
		function = self.function
		typed_result = self.is_typed((function.name, "return"))
		params = []
		for kind, stars, name in function.params:
			if self.is_typed((function.name, stars + name)):
				params.append(f"{POINTER}{stars}{name}")
				self.counts["pointer parameters and results"] += 1
			else:
				params.append(f"{kind} {stars}{name}")
		returns = POINTER if typed_result else function.returns + " "
		old = self.text[function.header[0]:function.header[1]]
		if not typed_result and not any(POINTER in param for param in params):
			return old
		static = "static " if old.startswith("static ") else ""
		return f"{static}{returns}{function.name}({', '.join(params) or 'void'})"

	def run(self):
		function = self.function
		self.replace(*function.header, self.header())
		if function.name in XIZ_NUMBER:
			self.edits.append((function.body_start, function.body_start,
			                   f"\n\tuint32_t xiz = obj_addr({SELF_NAME});"))
		for what, item in function.body:
			if what == "declaration":
				self.declaration(item)
			elif what == "return":
				new = self.object(item) if self.is_typed((function.name, "return")) else self.number(item)
				self.replace(item.start, item.end, new)
			elif what == "test":
				self.replace(item.start, item.end, self.number(item) if self.pointer(item) else self.natural(item))
			else:
				self.replace(item.start, item.end, self.natural(item))
			if self.temporaries:
				if what != "expression":
					raise SystemExit(f"object_pointers: {function.name}: an object lent in a {what}: "
					                 f"{self.plain(item)}")
				self.wrap(item)
				self.temporaries = []

	def wrap(self, item):
		"""The statement in braces, between its temporaries' first and last values"""
		first = self.text.rfind("\n", 0, item.start) + 1
		indent = self.text[first:item.start]
		past = self.text.index(";", item.end) + 1
		statement = self.edits.pop()[2] if self.edits and self.edits[-1][0] == item.start else self.plain(item)
		lines = ["{"] + [f"\t{before}" for before, _ in self.temporaries] + ["", f"\t{statement};"]
		lines += [f"\t{after}" for _, after in self.temporaries] + ["}"]
		self.edits.append((item.start, past, f"\n{indent}".join(lines)))

	def declaration(self, item):
		kind, declarators, first, past = item
		keep, pointers, changed = [], [], False
		for stars, name, init, text in declarators:
			if stars:
				keep.append(text)
				continue
			for new_name, typed in self.declared_names.get(name, [(name, False)]):
				new = new_name + text[len(name):]
				if init is not None:
					if typed:
						value = "0" if number_of(unwrap(init)) == 0 else self.object(init)
					else:
						value = self.number(init)
					new = new[:len(new) - (init.end - init.start)] + value
				changed = changed or typed or new != text
				if typed:
					pointers.append("*" + new)
					self.counts["pointer locals"] += 1
				else:
					keep.append(new)
		if not changed:
			return
		lines = [f"{kind} {', '.join(keep)};"] if keep else []
		if pointers:
			lines.append(f"struct Object {', '.join(pointers)};")
		self.replace(first, past, "\n\t".join(lines))


def edited(text, edits):
	out, at = [], 0
	for first, past, new in sorted(edits, key=lambda edit: edit[:2]):
		if first < at:
			raise SystemExit(f"object_pointers: two changes of one place: {text[first:past]!r}")
		out.append(text[at:first])
		out.append(new)
		at = past
	out.append(text[at:])
	return "".join(out)


HELPERS = """/* The game's objects as pointers. A link a record or the RAM keeps to one is an ObjRef: here the Pocket's address of
   the record, which the RAM holds as the original had it. A value that is no address of the work RAM (0, the free
   list's FFFFh) has a place apart, where it keeps its value. A port gives its own of the three functions. */
struct Object;
typedef uint16_t ObjRef;
extern uint8_t obj_none[0x10000 + 0x4C];
static inline struct Object *obj_from_ref(ObjRef ref)
{
	return (struct Object *)((uint16_t)(ref - 0x4000u) < 0x4000u ? ram_at(ref) : &obj_none[ref]);
}
static inline ObjRef obj_ref(const struct Object *object)
{
	const uintptr_t at = (uintptr_t)object;

	if (at - (uintptr_t)obj_none < sizeof(obj_none))
		return (ObjRef)(at - (uintptr_t)obj_none);
	return object ? (ObjRef)(at - (uintptr_t)ram_at(0x4000u) + 0x4000u) : 0u;
}
/* the Pocket's address of an object, where the program takes it as a number */
static inline uint32_t obj_addr(const struct Object *object)
{
	return obj_ref(object);
}

/* the object running (XIZ) */
extern struct Object *self;
"""

DEFINITIONS = """uint8_t obj_none[0x10000 + 0x4C];
struct Object *self;

/* the running object's address, as the host gives it at the hand-over and prints it */
void ngp_game_set_object(uint32_t address)
{
	self = obj_from_ref((ObjRef)address);
}

/* and the running object's address, for what the host prints */
uint32_t ngp_game_object(void)
{
	return obj_addr(self);
}
"""


def ref_fields(header):
	"""program.h with the fields that keep a link declared ObjRef"""
	counts = Counter()

	def struct(match):
		name, body = match.group(1), match.group(2)
		fields = OBJECT_REF_FIELDS if name == "Object" else BOX_REF_FIELDS if name == "PushBox" else ()
		for field in fields:
			body, found = re.subn(rf"\buint16_t {field};", f"ObjRef {field};", body)
			counts[field] += found
		return f"struct {name}\n{{{body}\n}};"

	header = re.sub(r"^struct (Object|PushBox)\n\{(.*?)\n\};", struct, header, flags=re.S | re.M)
	missing = [field for field in OBJECT_REF_FIELDS + BOX_REF_FIELDS if not counts[field]]
	if missing:
		raise SystemExit(f"object_pointers: program.h has no field {', '.join(missing)} of a link")
	return header


def apply(out):
	"""Writes OUT's C again with the objects as pointers; a line of what it did"""
	out = Path(out)
	paths = sorted(out.glob("*.c"))
	texts, functions = {}, []
	for path in paths:
		texts[path], found = parse_file(path)
		functions += found
	prototypes = {function.name: function for function in functions}
	if missing := [name for name in XIZ_NUMBER if name not in prototypes]:
		raise SystemExit(f"object_pointers: XIZ_NUMBER: no function {', '.join(missing)}")
	program = Program(functions, prototypes)
	program.solve()
	check_numbers(program)
	counts = Counter()
	signatures = {}
	for path in paths:
		edits = []
		for function in functions:
			if function.path != path:
				continue
			writer = Writer(program, function, texts[path], counts)
			signatures[function.name] = writer.header()
			writer.run()
			edits += writer.edits
		text = edited(texts[path], edits)
		if path.name == "table.c":
			text, found = re.subn(r"^uint32_t xiz, ", DEFINITIONS.replace("\\", "\\\\") + "uint32_t ", text, flags=re.M)
			if found != 1:
				raise SystemExit("object_pointers: table.c defines no xiz")
		path.write_text(text, encoding="ascii", newline="\n")

	header_path = out / "program.h"
	header = header_path.read_text(encoding="ascii")
	header, found = re.subn(r"^extern uint32_t xiz, ", "extern uint32_t ", header, flags=re.M)
	if found != 1:
		raise SystemExit("object_pointers: program.h declares no xiz")
	header = header.replace('#include "ngp/game.h"\n', '#include "ngp/game.h"\n\n' + HELPERS, 1)
	header = ref_fields(header)

	def prototype(match):
		new = signatures.get(match.group(2))
		if new is None or POINTER not in new:
			return match.group()
		return new + ";"

	header = re.sub(r"^(?!typedef|extern|static)([A-Za-z_][\w ]*[ *])(\w+)\(([^;{}]*)\);", prototype, header, flags=re.M)
	header_path.write_text(header, encoding="ascii", newline="\n")
	return f"{len(program.typed)} variables are objects; " + ", ".join(f"{count} {what}" for what, count in sorted(counts.items()))


def check_numbers(program):
	"""Stops if a function where XIZ is a number of its own calls one that reads the running object"""
	calls, reads = {}, set()
	for function in program.functions:
		names = program.scope(function)
		nodes = [node for what, item in function.body for node in
		         ([init for _, _, init, _ in item[1] if init is not None] if what == "declaration" else [item])]
		walked = [inner for node in nodes for inner in node.walk()]
		calls[function.name] = {node.kids[0].op for node in walked if node.kind == "call"}
		if function.name not in XIZ_NUMBER and "xiz" not in names \
				and any(node.kind == "id" and node.op == "xiz" for node in walked):
			reads.add(function.name)
	for name in XIZ_NUMBER:
		seen, pending = set(), [name]
		while pending:
			for called in calls.get(pending.pop(), ()):
				if called in reads:
					raise SystemExit(f"object_pointers: XIZ_NUMBER: {name} calls {called}, which reads the object")
				if called in calls and called not in seen:
					seen.add(called)
					pending.append(called)


if __name__ == "__main__":
	import sys

	print(apply(sys.argv[1]))
