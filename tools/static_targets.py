"""
Name:        static_targets.py
Description: where the program's jumps and calls through memory or a register go, found in the code and its tables,
             with no trace: the system calls, the vectors in RAM and the BIOS's code they reach, the objects'
             routines, and the jumps through a table or a variable
Version:     0.3.1
Created:     29-11-2026
Modified:    01-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
This module finds those targets in the cartridge's instructions (tools/listing_map.py's map) and in the dumps, for
tools/decompile_program.py. What it cannot tell stops the generation with the address (Unknown): it never guesses, and
it never leaves a target out in silence. What the runs saw (ngpref --jumps) is only a check of what it finds
(check_recorded).

What it looks at:
  - the code, with every way into each instruction (Code): what goes on or jumps to it, its calls, and whether its
    address is taken anywhere as a number or is a target found here;
  - a constant in a register before an instruction (constant): back along the instructions that come right before it
    and go on to it, through LD and LDA of constants and of other registers, up to the first that may change it in
    another way, or that can be got into from anywhere else;
  - the values a register can have before an instruction (Values): back through all the ways into it, as the last one,
    and also through PUSH and POP, the calls (what they leave in it), up to a function's start from its calls, and,
    where it is asked for, through a variable in RAM (what every instruction that names it writes there, and the 0 it
    starts with, less what a comparison on every way to the read leaves out);
  - the objects' routines (object_routines): what every store of a register of 32 bits through another one, at its
    start, or at an object's own address, puts there. A store that may put something else has to be in the caller's
    list, with its reason; one that is not stops the generation;
  - the entries of a table (TableRead), with its length from the listing, and the index's values from the code, or
    the caller's word that the code gives it no bound (then, all of its entries);
  - the entries of a table of jumps (JumpTable), the routines in an object's field (field_targets), the constants in
    a jump's own register (constant_targets), and the routines the scripts call (script_calls);
  - the number of a system call (call_numbers): the constant in W of bank 3 (LD RW3,n) before each SWI 1 or each call
    to the program's own SYSTEM_CALL;
  - the vectors in RAM (vector_targets): every instruction that names one to write it, or names its address. The ones
    it understands are a block copy of a table of the cartridge, a store of a constant, and the stores through a table
    given by the caller (TableWrite, each with its checks). A store through an address worked out in any other way
    does not name a vector, and cannot be seen here;
  - the code reached from some addresses (reach), by the dump's bytes.
"""

import re
from collections import defaultdict, namedtuple

from tlcs900 import disassembler as dis

# A store of a constant through an address the code takes from a table: where it is ('store': LD (reg),reg), what it
# stores, where the code loads the table's address, the table (its entries are addresses of 4 bytes), where the
# index's AND is and its mask, and where the address to store at is in what an entry points at. That the index is
# the same from the AND to the table's load is the caller's to say: it keeps the line by hand, with the reason.
TableWrite = namedtuple("TableWrite", "store value load table masked mask offset")

# A read of an entry of a table: the instruction that reads it, where the code has the table's address, the table, how
# many bytes from one entry to the next, where the target is in one, and how many there are. 'index' is where the
# index is still in its register, before it is scaled: (address, register). Its values there have to be known, or
# the caller says why there is no bound (a text), and all of the table's entries are targets. 'through': the entry is
# the address of a record, and the target is the 3 bytes at its start (0 is none).
# 'tail': the bytes after the last entry, which the listing has under the same label.
TableRead = namedtuple("TableRead", "read load table stride offset entries index through tail", defaults=(False, 0))
# A table of jumps that a jump goes into: where the code has its address, the table, its entries (one or two jumps
# each, the last of them always taken), how many bytes each one has, and why the index has no bound.
JumpTable = namedtuple("JumpTable", "load table stride entries reason")
# A jump or call through a field of the running object: how far the field is, and every store that puts a routine there.
Field = namedtuple("Field", "offset stores")

_REGISTER = re.compile(r"\b([XRQ]*)(WA|BC|DE|HL|IX|IY|IZ|SP|W|A|B|C|D|E|H|L)([LH]?)(\d?)\b")
_PAIRS = {"W": "WA", "A": "WA", "B": "BC", "C": "BC", "D": "DE", "E": "DE", "H": "HL", "L": "HL"}
# the block moves, which change registers they do not name
_BLOCK = {"ldi", "ldir", "ldd", "lddr", "ldiw", "ldirw", "lddw", "lddrw", "cpi", "cpir", "cpd", "cpdr"}
_BLOCK_CHANGES = {"DE", "HL", "BC", "IX", "IY"}
# what reads its first operand and leaves it
_READS = {"cp", "cpw", "bit", "push", "pushw", "ldcf", "andcf", "orcf", "xorcf", "jp", "call"}


class Unknown(SystemExit):
	"""Something in the code this module does not understand: the generation stops, and says where."""


def family(text):
	"""(register pair, bank) of a register as MAME writes it: XWA, WA, A and W are ("WA", ""), RW3 is ("WA", "3")."""
	found = _REGISTER.fullmatch(text.upper())
	return (_PAIRS.get(found.group(2), found.group(2)), found.group(4)) if found else None


def named_registers(text):
	"""The (pair, bank) of every register an instruction's text names."""
	return {(_PAIRS.get(pair, pair), bank) for _, pair, _, bank in _REGISTER.findall(text.upper())}


class Code:
	"""Decoded instructions, and every way into each one: 'ways' ({address: the instructions that go on or jump to
	it}), 'calls' ({address: the fixed calls to it}), 'taken' ({address: the instructions with it as a number}), and
	'targets' (the addresses the caller knows that are jumped to or called some other way)."""

	def __init__(self, image, instructions, targets=(), last=None):
		self.image, self.targets = image, set(targets)
		self.instructions = {address: last.instructions[address] if last and address in last.instructions
		                     else dis.decode(image, address) for address in instructions}
		self.ways, self.calls, self.taken = defaultdict(list), defaultdict(list), defaultdict(list)
		for address, instruction in self.instructions.items():
			for following in successors(instruction):
				self.ways[following].append(address)
			if instruction.target is not None:
				if instruction.flow == dis.FLOW_CALL:
					self.calls[instruction.target & 0xFFFFFF].append(address)
				continue
			for operand in instruction.operands:
				if operand.value in instructions and (operand.mode == "address" and operand.form == "absolute"
				                                      or operand.mode == "immediate" and operand.size == 32):
					self.taken[operand.value].append(address)

	def entered(self, address):
		"""Whether something other than its fixed calls, and what goes on or jumps to it, may get into an
		instruction."""
		return address in self.targets or address in self.taken

	def before(self, address):
		"""The instruction that ends right before 'address' and goes on to it, or None when there is none, or when
		anything else can get into 'address'."""
		ways = self.ways.get(address, ())
		if self.entered(address) or address in self.calls or len(ways) != 1:
			return None
		instruction = self.instructions[ways[0]]
		return instruction if instruction.flow == dis.FLOW_NORMAL else None


def successors(instruction):
	"""Where execution goes on after an instruction, with no call's target nor a jump's through a register."""
	found = []
	if instruction.flow in (dis.FLOW_NORMAL, dis.FLOW_CALL, dis.FLOW_BRANCH):
		found.append((instruction.address + instruction.length) & 0xFFFFFF)
	if instruction.flow in (dis.FLOW_JUMP, dis.FLOW_BRANCH) and instruction.target is not None:
		found.append(instruction.target & 0xFFFFFF)
	return found


def constant(code, address, register, limit=12):
	"""The constant a register has when the instruction at 'address' starts, or None."""
	wanted = family(register)
	for _ in range(limit):
		instruction = code.before(address)
		if instruction is None:
			return None
		address = instruction.address
		if instruction.mnemonic in ("ld", "lda") and instruction.operands[0].mode == "register":
			first, second = instruction.operands[0], instruction.operands[1]
			if family(first.reg) == wanted:
				if first.reg.upper() != register.upper():
					return None
				if second.mode == "immediate" or (instruction.mnemonic == "lda" and second.form == "absolute"):
					return second.value
				if instruction.mnemonic == "ld" and second.mode == "register" and second.size == first.size:
					register, wanted = second.reg, family(second.reg)
					continue
				return None
		if may_change(instruction, register):
			return None
	return None


# what writes its first operand, and only reads the rest; and what writes its last one
_FIRST = {"ld", "ldw", "lda", "add", "adc", "sub", "sbc", "and", "or", "xor", "addw", "subw", "andw", "orw", "xorw",
          "mul", "muls", "div", "divs", "neg", "cpl", "exts", "extz", "daa"}
_LAST = {"inc", "dec", "incw", "decw", "sll", "sla", "srl", "sra", "rl", "rlc", "rr", "rrc", "set", "res", "chg",
         "scc", "stcf"}
_NONE = {"cp", "cpw", "bit", "push", "pushw", "ldcf", "andcf", "orcf", "xorcf", "nop", "scf", "rcf", "ccf", "zcf", "ei",
         "di", "jp", "jr", "jrl", "ret", "ldc"}
# the highest byte of each register of 32 bits
_TOPS = {"XWA": "QW", "XBC": "QB", "XDE": "QD", "XHL": "QH", "XIX": "QIXH", "XIY": "QIYH", "XIZ": "QIZH"}
_HALVES = {("W", "A"), ("B", "C"), ("D", "E"), ("H", "L")}


def may_change(instruction, register):
	"""Whether an instruction that is no call may change a register: it does, unless it is known not to."""
	wanted = family(register)
	if instruction.mnemonic in _BLOCK:
		return wanted[0] in _BLOCK_CHANGES or wanted in named_registers(instruction.text)
	if instruction.mnemonic in ("ldf", "incf", "decf", "ex", "exx", "link", "unlk", "swi") or \
			instruction.text.lower() in ("pop sr", "ret sr"):
		return True
	if wanted not in named_registers(instruction.text):
		return False
	if any(operand.form in ("postincrement", "predecrement") and family(operand.reg) == wanted
	       for operand in instruction.operands):
		return True
	if instruction.mnemonic in _NONE:
		return False
	if instruction.mnemonic in ("and", "or") and instruction.operands[0].mode == "register" 			and instruction.operands[0].text == instruction.operands[1].text:
		return False       # (a test of its value)
	if instruction.mnemonic == "ld" and instruction.operands[0].reg.upper() == _TOPS.get(register.upper()) 			and instruction.operands[1].mode == "immediate" and instruction.operands[1].value == 0:
		return False       # (an address has 24 bits, and this only clears the others)
	written = (instruction.operands[:1] if instruction.mnemonic in _FIRST else
	           instruction.operands[-1:] if instruction.mnemonic in _LAST else None)
	if written is None or not written:
		return True
	if written[0].mode != "register" or family(written[0].reg) != wanted:
		return False
	# (MUL and DIV write the whole pair; a half alone leaves the other one)
	halves = {written[0].reg.upper(), register.upper()}
	return instruction.mnemonic in ("mul", "muls", "div", "divs") or len(halves) == 1 or \
		tuple(sorted(halves, reverse=True)) not in _HALVES | {(b, a) for a, b in _HALVES}


def write_of(instruction):
	"""(the operand in memory that an instruction writes, its bytes), or (None, 0)."""
	if not instruction.operands or instruction.mnemonic in _READS or instruction.flow != dis.FLOW_NORMAL:
		return None, 0
	target = instruction.operands[-1] if instruction.mnemonic in _LAST else instruction.operands[0]
	if instruction.mnemonic == "ex":
		target = next((operand for operand in instruction.operands if operand.mode == "memory"), target)
	if target.mode != "memory":
		return None, 0
	if instruction.mnemonic in ("ld", "ldw"):
		return target, (instruction.operands[1].size or instruction.size or 32) // 8
	return target, instruction.size // 8 or (2 if instruction.mnemonic.endswith("w") else 1)


def whole(register):
	"""A register's name, and those of the ones that it is the low part of, or a half of (A: A, WA, XWA)."""
	name = register.upper()
	pair = _PAIRS.get(name, name)
	return {name, pair, "X" + pair} if name in _PAIRS or name == pair else {name}


class Values:
	"""What registers can have, through all the ways into an instruction. of() gives ({constant: the places that load
	it}, {the places that load it from memory}, {(place, why) it cannot follow})."""

	def __init__(self, code):
		self.code = code
		self.left, self.busy = {}, set()
		self.written = None

	def of(self, address, register, variables=False):
		constants, loads, unknown, _ = self._search(address, register.upper(), None, None)
		if variables:
			for place in sorted(loads):
				source = self.code.instructions[place].operands[1]
				if source.form == "absolute" and source.value < 0x8000:
					found, why = self.variable(source.value, source.size)
					out = self.left_out(place, source.value)
					for value, places in found.items():
						if value not in out:
							constants[value] |= places
					unknown |= why
					loads = loads - {place}
		return constants, loads, unknown

	def _search(self, address, register, entry, body):
		"""of(), inside a function's 'body' when there is one, with the registers it has at its 'entry' and leaves
		as they are."""
		constants, loads, unknown, through = defaultdict(set), set(), set(), set()
		seen, work = set(), [(address, register, None)]
		while work:
			state = work.pop()
			if state in seen:
				continue
			seen.add(state)
			at, register, depth = state      # 'depth': how many bytes are pushed over it, or it is in a register
			code = self.code
			if at == entry:
				if depth is not None:
					unknown.add((at, "the stack of who calls it"))
				else:
					through.add(register)
			elif at in code.calls:
				if depth is not None:
					unknown.add((at, "the stack of who calls it"))
				else:
					work += [(call, register, None) for call in code.calls[at]]
			if code.entered(at) and at != entry:
				unknown.add((at, "it can be got into some other way"))
			ways = [way for way in code.ways.get(at, ()) if body is None or way in body]
			if not ways and not code.entered(at) and at not in code.calls and at != entry:
				unknown.add((at, "no way into it is known"))
			for way in ways:
				work += self._back(way, register, depth, constants, loads, unknown)
		return constants, loads, unknown, through

	def _back(self, way, register, depth, constants, loads, unknown):
		"""The states before the instruction at 'way', with the one after it."""
		instruction = self.code.instructions[way]
		operands = instruction.operands
		if isinstance(depth, tuple):
			return self._stack(way, register, depth, unknown)
		if instruction.flow == dis.FLOW_CALL:
			if instruction.target is None or instruction.mnemonic == "swi":
				unknown.add((way, "a call that is not fixed"))
				return []
			found, places, why, through = self.leaves(instruction.target & 0xFFFFFF, register)
			for value, at in found.items():
				constants[value] |= at
			loads |= places
			unknown |= why
			states = [(way, kept, None) for kept in through]
			return states + ([(way, register, None)] if instruction.condition not in (None, "T") else [])
		if instruction.mnemonic == "pop" and operands and operands[0].mode == "register" \
				and family(operands[0].reg) == family(register):
			if operands[0].reg.upper() not in whole(register) or not operands[0].size:
				unknown.add((way, instruction.text))
				return []
			return [(way, register, (0, operands[0].size // 8, operands[0].reg.upper()))]
		if instruction.mnemonic in ("ld", "lda") and operands[0].mode == "register" \
				and family(operands[0].reg) == family(register) and may_change(instruction, register):
			first, second = operands
			if first.reg.upper() != register:
				unknown.add((way, instruction.text))
			elif second.mode == "immediate" or (instruction.mnemonic == "lda" and second.form == "absolute"):
				constants[second.value].add(way)
			elif instruction.mnemonic == "ld" and second.mode == "register" and second.size == first.size:
				return [(way, second.reg.upper(), None)]
			elif instruction.mnemonic == "ld" and second.mode == "memory" and second.form != "predecrement":
				loads.add(way)
			else:
				unknown.add((way, instruction.text))
			return []
		if instruction.mnemonic in ("sub", "xor") and operands[0].mode == "register" \
				and operands[0].text == operands[1].text and operands[0].reg.upper() in whole(register):
			constants[0].add(way)
			return []
		if may_change(instruction, register):
			unknown.add((way, instruction.text))
			return []
		return [(way, register, None)]

	def _stack(self, way, register, depth, unknown):
		"""_back() for a value on the stack: (the bytes pushed over it, its bytes, the register that POP gives it
		to, which may be more than the one asked for: then, it has to be the same one that was pushed). A call leaves
		the stack as it was."""
		instruction, (over, size, popped) = self.code.instructions[way], depth
		operand = instruction.operands[0] if instruction.operands else None
		if instruction.mnemonic in ("push", "pop") and operand.mode == "register" and operand.size:
			width = operand.size // 8
			if instruction.mnemonic == "pop":
				return [(way, register, (over + width, size, popped))]
			if over >= width:
				return [(way, register, (over - width, size, popped))]
			if over == 0 and width == size:
				if popped == register:
					return [(way, operand.reg.upper(), None)]
				if operand.reg.upper() == popped:
					return [(way, register, None)]
		elif instruction.mnemonic not in ("push", "pop", "pushw", "popw", "link", "unlk", "swi", "ret", "retd", "reti") \
				and "SP" not in {pair for pair, _ in named_registers(instruction.text)}:
			return [(way, register, depth)]
		unknown.add((way, instruction.text))
		return []

	def leaves(self, entry, register):
		"""_search() for what a call of the function at 'entry' leaves in a register, at all of its returns."""
		key = (entry, register)
		if key in self.left:
			return self.left[key]
		if key in self.busy:
			return {}, set(), {(entry, "it calls itself")}, set()
		self.busy.add(key)
		body, pending, returns = set(), [entry], []
		constants, loads, unknown, through = defaultdict(set), set(), set(), set()
		while pending:
			at = pending.pop()
			if at in body:
				continue
			if at not in self.code.instructions:
				unknown.add((at, "no instruction"))
				continue
			body.add(at)
			instruction = self.code.instructions[at]
			if instruction.mnemonic in ("ret", "retd", "reti"):
				returns.append(at)
			elif instruction.flow == dis.FLOW_JUMP and instruction.target is None:
				unknown.add((at, "a jump that is not fixed"))
			pending += successors(instruction)
		for at in returns:
			for mine, its in zip((loads, unknown, through), self._search(at, register, entry, body)[1:]):
				mine |= its
			for value, places in self._search(at, register, entry, body)[0].items():
				constants[value] |= places
		self.busy.discard(key)
		self.left[key] = constants, loads, unknown, through
		return self.left[key]

	def variable(self, address, size):
		"""({value: where}, {(place, why)}) of what a variable of the work RAM can have: what every instruction that
		names it writes there, and 0 (the RAM's clearing). A store through an address worked out in the code is not
		seen."""
		if self.written is None:
			self.written = defaultdict(list)
			for place, instruction in self.code.instructions.items():
				for position, operand in enumerate(instruction.operands):
					if operand.value < 0x4000 or operand.value >= 0x8000:
						continue
					if operand.mode == "memory" and operand.form == "absolute" or operand.mode == "address" and \
							operand.form == "absolute" and instruction.target is None or \
							operand.mode == "immediate" and operand.size == 32:
						self.written[operand.value].append((place, position))
		constants, unknown = defaultdict(set), set()
		constants[0].add(0)
		if ("variable", address) in self.busy:
			return constants, {(address, "it goes back into itself")}
		self.busy.add(("variable", address))
		for start in range(address - 3, address + size // 8):
			for place, position in self.written.get(start, ()):
				instruction = self.code.instructions[place]
				operand = instruction.operands[position]
				if operand.mode != "memory":
					if start >= address:
						unknown.add((place, "takes its address"))
					continue
				target, width = write_of(instruction)
				if target is not operand or start + width <= address:
					continue
				source = instruction.operands[1] if instruction.mnemonic in ("ld", "ldw") else None
				if source is None or start != address or width != size // 8 or source.mode not in ("register", "immediate"):
					unknown.add((place, instruction.text))
				elif source.mode == "immediate":
					constants[source.value].add(place)
				else:
					found, loads, why = self.of(place, source.reg, variables=True)
					for value, places in found.items():
						constants[value] |= places
					unknown |= why | {(at, "from memory") for at in loads}
		self.busy.discard(("variable", address))
		return constants, unknown

	def left_out(self, address, variable, seen=()):
		"""The values that a variable cannot have when the instruction at 'address' starts: the ones that a
		comparison with a constant, and the jump on its result, leave out on every way to it, with nothing in
		between that writes or calls."""
		code, found = self.code, None
		if address in seen or code.entered(address) or address in code.calls:
			return set()
		for way in code.ways.get(address, ()):
			instruction, out = code.instructions[way], set()
			before = code.before(way) if instruction.flow == dis.FLOW_BRANCH else None
			if instruction.mnemonic in ("jr", "jrl", "jp") and instruction.condition in ("Z", "NZ") and before is not None \
					and before.mnemonic == "cp" and before.operands[0].form == "absolute" \
					and before.operands[0].value == variable and before.operands[1].mode == "immediate":
				jumps = instruction.target & 0xFFFFFF == address
				if jumps != ((way + instruction.length) & 0xFFFFFF == address) and \
						jumps == (instruction.condition == "NZ"):
					out.add(before.operands[1].value)
				out |= self.left_out(before.address, variable, (*seen, address))
			elif instruction.flow in (dis.FLOW_BRANCH, dis.FLOW_JUMP) or instruction.flow == dis.FLOW_NORMAL and (
					instruction.mnemonic in _READS or not instruction.operands
					or instruction.mnemonic in _FIRST and instruction.operands[0].mode == "register"):
				out = self.left_out(way, variable, (*seen, address))
			found = out if found is None else found & out
		return found or set()


def call_number(code, address):
	"""The number of the system call that the SWI 1, or the call to SYSTEM_CALL, at 'address' makes: the constant in W
	of bank 3, or None."""
	for _ in range(12):
		instruction = code.before(address)
		if instruction is None:
			return None
		address = instruction.address
		if (instruction.mnemonic == "ld" and instruction.operands[0].reg.upper() == "RW3"
				and instruction.operands[1].mode == "immediate"):
			return instruction.operands[1].value
		if ("WA", "3") in named_registers(instruction.text):
			# (LD RA3,n changes the other half of the pair)
			if not (instruction.mnemonic == "ld" and instruction.operands[0].reg.upper() == "RA3"):
				return None
	return None


def call_numbers(code, entry):
	"""{address: number} of every call to the function 'entry', the program's own system call; one with no constant
	stops the generation, and so does any other instruction that names the function, as it could be a call too."""
	numbers = {}
	for address, instruction in sorted(code.instructions.items()):
		if instruction.target is not None and instruction.target & 0xFFFFFF == entry:
			numbers[address] = call_number(code, address)
			if instruction.mnemonic not in ("call", "calr") or numbers[address] is None:
				raise Unknown(f"{address:06X}: {instruction.text}, a system call with no number the code gives it")
		elif any(operand.mode in ("immediate", "address") and operand.value == entry for operand in instruction.operands):
			raise Unknown(f"{address:06X}: {instruction.text} takes the address of the system call, {entry:06X}")
	return numbers


def read_long(image, address):
	"""The 4 bytes at an address, as a number."""
	return sum(image.r8(address + offset) << (8 * offset) for offset in range(4))


def table_places(code, write):
	"""{where it is read: the address} of the addresses a TableWrite's table gives to store in, one for each entry the
	index's mask lets in. Every part of it is checked, in the code and in the table."""
	image, instructions = code.image, code.instructions
	store, load = dis.decode(image, write.store), dis.decode(image, write.load)
	if not (write.store in instructions and store.mnemonic == "ld" and store.operands[0].form == "register"
			and store.operands[1].mode == "register"):
		raise Unknown(f"{write.store:06X}: {store.text}, not a store of a register through another")
	if constant(code, write.store, store.operands[1].reg) != write.value:
		raise Unknown(f"{write.store:06X}: {store.text} does not store {write.value:06X}")
	if not (write.load in instructions and load.mnemonic == "ld" and load.operands[1].mode == "immediate"
			and load.operands[1].value == write.table):
		raise Unknown(f"{write.load:06X}: {load.text} does not load the table {write.table:06X}")
	masked = dis.decode(image, write.masked)
	if not (write.masked in instructions and write.masked < write.load and masked.mnemonic == "and"
			and masked.operands[1].mode == "immediate" and masked.operands[1].value == write.mask
			and not write.mask & (write.mask + 1)):
		raise Unknown(f"{write.masked:06X}: {masked.text}, not the AND of the table's index with {write.mask:X}h")
	# what the entry points at, read one byte or more at a time (the base's post-increments), up to the address
	base, offset, read, at = load.operands[0].reg, 0, None, write.load + load.length
	while at < write.store:
		instruction = dis.decode(image, at)
		if at not in instructions or instruction.flow != dis.FLOW_NORMAL:
			raise Unknown(f"{at:06X}: {instruction.text}, between the table's load and the store")
		for operand in instruction.operands:
			if operand.form == "postincrement" and operand.reg == base:
				if instruction.operands[0].reg == store.operands[0].reg and instruction.operands[0].size == 32:
					read = offset
				offset += operand.size // 8
		at += instruction.length
	if read != write.offset or offset != read + 4:
		raise Unknown(f"{write.store:06X}: the address it stores at is read from byte {read} of what the table points "
		              f"at, with {offset} read in all, not from byte {write.offset} and no more")
	places = [(read_long(image, write.table + 4 * entry) & 0xFFFFFF) + write.offset for entry in range(write.mask + 1)]
	return {place: read_long(image, place) & 0xFFFFFF for place in places}


def vector_targets(code, vectors, table_writes=(), data=(), scan=None):
	"""{vector: {target: [where it is written]}} of the vectors in RAM (their addresses, 4 bytes each). 'data' are the
	program's tables ((start, length) of each): a vector's address in one, with no TableWrite that reads it there,
	stops the generation, as a store through it would not name the vector. 'scan' is the memory that search reads all
	of the tables through (default: the code's), apart from what the TableWrites read."""
	image = scan or code.image
	found = {vector: defaultdict(list) for vector in vectors}
	first, last = min(vectors), max(vectors) + 4

	def put(vector, target, address):
		if vector not in found:
			raise Unknown(f"{address:06X}: writes {vector:06X}, the middle of a vector")
		found[vector][target & 0xFFFFFF].append(address)

	places = {}
	for write in table_writes:
		for place, vector in table_places(code, write).items():
			places[place] = vector
			put(vector, write.value, write.store)
	for start, length in data:
		for address in range(start, start + length - 3):
			if read_long(image, address) in found and address not in places:
				raise Unknown(f"{address:06X}: the address of the vector {read_long(image, address):04X} in a table, "
				              "which no TableWrite reads")
	for address, instruction in sorted(code.instructions.items()):
		for position, operand in enumerate(instruction.operands):
			if not first <= operand.value < last or operand.mode not in ("memory", "address", "immediate"):
				continue
			if operand.mode == "memory":
				if operand.form != "absolute" or position or instruction.mnemonic in _READS:
					continue
				value = None
				if instruction.mnemonic == "ld" and instruction.operands[1].mode == "register" \
						and instruction.operands[1].size == 32:
					value = constant(code, address, instruction.operands[1].reg)
				if value is None:
					raise Unknown(f"{address:06X}: {instruction.text} writes a vector with no constant the code gives it")
				put(operand.value, value, address)
			elif operand.mode == "immediate" and operand.size < 16:
				continue
			else:
				copy = block_copy(code, address, operand.value)
				if copy is None:
					raise Unknown(f"{address:06X}: {instruction.text} takes the address of a vector, and is no copy "
					              "of a table of the cartridge")
				source, length = copy
				if operand.value != first or length != last - first:
					raise Unknown(f"{address:06X}: a copy of {length} bytes to {operand.value:06X}, not of the vectors")
				for offset in range(0, length, 4):
					put(first + offset, read_long(image, source + offset), address)
	return {vector: dict(targets) for vector, targets in found.items()}


def block_copy(code, address, target):
	"""(source, bytes) of the block copy (LDIR, LDIRW) whose destination the instruction at 'address' loads, with the
	three registers constants, or None."""
	at = address
	for _ in range(6):
		at += code.instructions[at].length
		if at not in code.instructions:
			return None
		instruction = code.instructions[at]
		if instruction.mnemonic in ("ldir", "ldirw") and not instruction.operands:
			values = [constant(code, at, register) for register in ("XDE", "XHL", "BC")]
			if values[0] != target or None in values:
				return None
			return values[1], values[2] * (2 if instruction.mnemonic == "ldirw" else 1)
		if instruction.flow != dis.FLOW_NORMAL:
			return None
	return None


def reach(image, starts, low, cuts=(), jumps=None):
	"""{address: length} of the code from 'low' on that is reached from the addresses 'starts', by the bytes: through
	each jump, branch and call with a target, both ways of a condition, and the targets that 'jumps' gives for the
	ones through a register or a pushed address ({address: targets}). It stops at 'cuts', whose instruction it has.
	What it does not know where it goes, or does not decode, stops the generation."""
	jumps = jumps or {}
	found, pending = {}, [start & 0xFFFFFF for start in starts]
	while pending:
		address = pending.pop()
		while low <= address <= 0xFFFFFF and address not in found:
			instruction = dis.decode(image, address)
			if instruction.flow == dis.FLOW_INVALID:
				raise Unknown(f"{address:06X}: the code reached there does not decode")
			found[address] = instruction.length
			if address in cuts:
				break
			pending += [target & 0xFFFFFF for target in jumps.get(address, ())]
			if instruction.target is not None:
				pending.append(instruction.target & 0xFFFFFF)
			elif instruction.flow in (dis.FLOW_CALL, dis.FLOW_JUMP) and instruction.mnemonic != "swi" \
					and address not in jumps:
				raise Unknown(f"{address:06X}: {instruction.text}, with no target known")
			if instruction.flow not in (dis.FLOW_NORMAL, dis.FLOW_CALL, dis.FLOW_BRANCH):
				break
			address = (address + instruction.length) & 0xFFFFFF
	covered = {}
	for address, length in found.items():
		for at in range(address, address + length):
			if covered.setdefault(at, address) != address:
				raise Unknown(f"{address:06X}: the instruction there and the one at {covered[at]:06X} overlap")
	return found


def table_targets(code, values, read, lengths):
	"""({target: the entries that have it}, the indexes, or None when they have no bound) of a TableRead. 'lengths'
	are the bytes of each table in the listing: one that is not its entries' stops the generation."""
	image = code.image
	load, reading = code.instructions.get(read.load), code.instructions.get(read.read)
	if load is None or not any(operand.value == read.table for operand in load.operands):
		raise Unknown(f"{read.load:06X}: does not have the table {read.table:06X}")
	if reading is None or reading.mnemonic != "ld" or reading.operands[0].size != 32 or \
			reading.operands[1].mode != "memory":
		raise Unknown(f"{read.read:06X}: not a read of an entry of the table {read.table:06X}")
	if lengths.get(read.table) != read.stride * read.entries + read.tail or read.tail >= read.stride:
		raise Unknown(f"{read.table:06X}: {lengths.get(read.table)} bytes in the listing, not {read.entries} entries of "
		              f"{read.stride}" + (f" and {read.tail}" if read.tail else ""))
	if isinstance(read.index, str):
		indexes = None
	else:
		at, register = read.index
		found, loads, unknown = values.of(at, register, variables=True)
		if loads or unknown or not found:
			raise Unknown(f"{read.read:06X}: the index of the table {read.table:06X} cannot be followed at "
			              + " ".join(f"{place:06X}" for place in sorted(loads | {place for place, _ in unknown})))
		if max(found) >= read.entries:
			raise Unknown(f"{read.read:06X}: the index {max(found)} of the table {read.table:06X}, which has "
			              f"{read.entries} entries")
		check_scale(code, read, at, register)
		indexes = sorted(found)
	targets = defaultdict(list)
	for index in range(read.entries) if indexes is None else indexes:
		target = read_long(image, read.table + read.stride * index + read.offset)
		if target in (0, 0xFFFFFFFF):       # (no target: it stops if it gets there)
			continue
		target &= 0xFFFFFF
		if read.through:
			target = read_long(image, target) & 0xFFFFFF
		if target and target not in code.instructions:
			raise Unknown(f"{read.table:06X}: the target of its entry {index}, {target:06X}, is no instruction")
		if target:
			targets[target].append(index)
	return dict(targets), indexes


def check_scale(code, read, at, register):
	"""Stops unless the index in 'register' at 'at' is multiplied by the table's stride, and by nothing else, in the
	instructions from there to the one that uses it in an address, and no other way in up to the read."""
	scales, used = [], False
	while at != read.read:
		instruction = code.instructions[at]
		if instruction.flow != dis.FLOW_NORMAL or len(scales) > 1:
			raise Unknown(f"{at:06X}: {instruction.text}, between the index of the table {read.table:06X} and its read")
		adds = instruction.mnemonic == "add" and any(operand.value == read.table for operand in instruction.operands)
		if not used and not adds and may_change(instruction, register):
			number = instruction.operands[0 if instruction.mnemonic == "sll" else 1]
			scales.append((1 << number.value if instruction.mnemonic == "sll" else number.value)
			              if instruction.mnemonic in ("sll", "mul") and number.mode == "immediate" else None)
		used |= adds or any(operand.form == "register_register" and family(operand.index) == family(register)
		                    for operand in instruction.operands)
		at += instruction.length
		if at != read.read and (code.entered(at) or at in code.calls or len(code.ways[at]) != 1):
			raise Unknown(f"{at:06X}: another way in, between the index of the table {read.table:06X} and its read")
	if scales != [read.stride]:
		raise Unknown(f"{read.read:06X}: the index of the table {read.table:06X} is not multiplied by {read.stride}")


def variable_targets(code, values, jump, variable):
	"""{target: where it is loaded} of a jump or a call through a register that has the routine kept in a variable of
	the RAM; the 0 the variable starts with is no target."""
	instruction = code.instructions[jump]
	register = instruction.operands[-1].reg
	_, loads, unknown = values.of(jump, register)
	if unknown or {(code.instructions[place].operands[1].form, code.instructions[place].operands[1].value)
	               for place in loads} != {("absolute", variable)}:
		raise Unknown(f"{jump:06X}: {instruction.text} is not through the variable {variable:04X} alone")
	found, why = values.variable(variable, 32)
	if why:
		raise Unknown(f"{variable:04X}: a routine is kept there, and it cannot be followed at "
		              + " ".join(f"{place:06X}" for place, _ in sorted(why)))
	targets = {target: sorted(places) for target, places in found.items() if target}
	for target in targets:
		if target not in code.instructions:
			raise Unknown(f"{target:06X}: it is kept in the variable {variable:04X}, and is no instruction")
	return targets


def constant_targets(code, values, jump):
	"""{target: where it is loaded} of a jump or a call whose register only has constants. A target that nothing
	else goes to, but what takes its address to put it there, is got into with its own address in that register."""
	constants, loads, unknown = values.of(jump, code.instructions[jump].operands[-1].reg)
	for target, places in constants.items():
		if target not in code.instructions:
			raise Unknown(f"{jump:06X}: it can go to {target:06X}, which is no instruction")
	for place, why in sorted(unknown):
		own = place in constants and place not in code.calls and not code.ways.get(place) \
			and set(code.taken.get(place, ())) <= constants[place]
		if not own:
			raise Unknown(f"{jump:06X}: it does not only go to constants: {place:06X} ({why})")
	if loads or not constants:
		raise Unknown(f"{jump:06X}: it does not only go to constants: "
		              + " ".join(f"{place:06X}" for place in sorted(loads)))
	return {target: sorted(places) for target, places in constants.items()}


def jump_table_targets(code, jump, table, lengths):
	"""{target: its entry} of a jump into a table of jumps (JumpTable): each entry of the table."""
	load = code.instructions.get(table.load)
	base = code.instructions[jump].operands[-1].reg
	if load is None or not any(operand.value == table.table for operand in load.operands) \
			or load.operands[0].reg != base:
		raise Unknown(f"{table.load:06X}: does not have the table {table.table:06X} in {base}")
	if lengths.get(table.table) != table.stride * table.entries:
		raise Unknown(f"{table.table:06X}: {lengths.get(table.table)} bytes in the listing, not {table.entries} entries of "
		              f"{table.stride}")
	targets = {}
	for entry in range(table.entries):
		at = start = table.table + table.stride * entry
		while at < start + table.stride:
			instruction = code.instructions.get(at)
			if instruction is None or instruction.flow not in (dis.FLOW_JUMP, dis.FLOW_BRANCH) or \
					(instruction.flow == dis.FLOW_JUMP) != (at + instruction.length == start + table.stride):
				raise Unknown(f"{at:06X}: not a jump of the entry {entry} of the table {table.table:06X}")
			at += instruction.length
		targets[start] = [entry]
	return targets


def field_targets(code, values, jump, field, reads, lengths):
	"""{target: where it comes from} of a jump or a call through a field of the running object (Field)."""
	_, loads, unknown = values.of(jump, code.instructions[jump].operands[-1].reg)
	for place in loads:
		source = code.instructions[place].operands[1]
		if source.form != "register_disp" or source.reg.upper() != "XIZ" or source.disp != field.offset:
			unknown.add((place, code.instructions[place].text))
	if unknown or not loads:
		raise Unknown(f"{jump:06X}: it does not go through the field +{field.offset:02X}h alone")
	targets = defaultdict(list)
	for store in field.stores:
		instruction = code.instructions.get(store)
		target, width = write_of(instruction) if instruction else (None, 0)
		if width != 4 or target.form != "register_disp" or target.reg.upper() != "XIZ" or target.disp != field.offset:
			raise Unknown(f"{store:06X}: not a store in the field +{field.offset:02X}h")
		constants, loads, unknown = values.of(store, instruction.operands[1].reg)
		unknown |= {(place, "a load") for place in loads if place not in reads}
		if unknown or not (constants or loads):
			raise Unknown(f"{store:06X}: the routine it stores is not known")
		for value, places in constants.items():
			if value not in code.instructions:
				raise Unknown(f"{store:06X}: it can store {value:06X}, which is no instruction")
			targets[value] += [f"{place:06X}" for place in sorted(places)]
		for place in sorted(loads):
			for value, _ in table_targets(code, values, reads[place], lengths)[0].items():
				targets[value].append(f"the table {reads[place].table:06X}, read at {place:06X}")
	return dict(targets)


def field_constants(code, values):
	"""{store: the field} of the stores of 4 bytes in a field (not at the start) that can put there an address of the
	code, as a constant."""
	found = {}
	for address, instruction in code.instructions.items():
		target, width = write_of(instruction)
		if width == 4 and instruction.mnemonic == "ld" and target.form == "register_disp" and target.disp \
				and any(value in code.instructions for value in values.of(address, instruction.operands[1].reg)[0]):
			found[address] = target.disp
	return found


def script_calls(image, rows, instructions):
	"""{routine: the scripts' commands} of the routines that the scripts call (asCall: 9 and an address of 3 bytes),
	in the listing's data: a line of 1 byte, and one of 3 right after it with the address of an instruction. 'rows'
	are those lines, as (address, length)."""
	found, lengths = defaultdict(list), dict(rows)
	for address, length in rows:
		if length == 1 and image.r8(address) == 9 and lengths.get(address + 1) == 3:
			target = read_long(image, address + 1) & 0xFFFFFF
			if target in instructions:
				found[target].append(address)
	return dict(found)


def object_stores(code, objects, records, changes):
	"""The instructions that write 4 bytes where an object's routine can be, as [(address, instruction,
	base)]: 'base' is the register it goes through (at its start, or one that moves), or None for one of the fixed
	'objects'. A store at a fixed address of the 'records' of the others stops the generation. 'changes' are the instructions that change XIZ inside a PUSH and a POP of it: a store through XIZ
	that can run in between stops the generation, as it is not the running object's. So does one that writes less
	than the 4 bytes of a routine through XIZ, outside of them."""
	other = set()
	for start in changes:
		if start not in code.instructions or ("IZ", "") not in named_registers(code.instructions[start].operands[0].text):
			raise Unknown(f"{start:06X}: it is no instruction that changes XIZ")
		pending = [start]
		while pending:
			at = pending.pop()
			if at in other or at not in code.instructions:
				continue
			other.add(at)
			instruction = code.instructions[at]
			if instruction.text.lower() == "pop xiz":
				continue
			pending += successors(instruction)
			if instruction.flow == dis.FLOW_CALL and instruction.target is not None:
				pending.append(instruction.target & 0xFFFFFF)
	found = []
	for address, instruction in sorted(code.instructions.items()):
		target, width = write_of(instruction)
		if target is None:
			continue
		start = target.form == "register" or target.form == "register_disp" and target.disp == 0
		moves = target.form in ("postincrement", "predecrement")
		long = width == 4
		if long and (start or moves):
			if target.reg.upper() == "XIZ" and address in other:
				raise Unknown(f"{address:06X}: {instruction.text}, where XIZ may not be the running object")
			found.append((address, instruction, target.reg.upper()))
		elif target.form == "absolute" and (target.value in records
		                                     or any(base <= target.value < base + 4 for base in objects)):
			if not long or target.value not in objects:
				raise Unknown(f"{address:06X}: {instruction.text}, a part of an object's routine")
			found.append((address, instruction, None))
		elif target.form.startswith("register") and target.form != "register_register" \
				and target.reg.upper() == "XIZ" and -4 < target.disp < 4 and address not in other:
			raise Unknown(f"{address:06X}: {instruction.text}, a part of the running object's routine")
	return found


def object_routines(code, values, objects, records, bases, reads, others, changes, lengths):
	"""({routine: {where it comes from}}, [what has no bound]): every routine the program can put in an object, for
	the object loop to call. 'objects' are the fixed addresses of the ones that have a place of their own, 'records'
	where the others are; 'bases' the stores through a register that is an object's address by the caller's reason;
	'reads' the TableReads that a routine can come from; 'others' the stores that put no routine in an object, each
	with its reason; 'changes' as object_stores' is. A line of the lists that is not used stops the generation."""
	routines, loose, tables = defaultdict(set), [], {read.read: read for read in reads}
	used, places = set(), set()

	def follow(address, register, what):
		constants, loads, unknown = values.of(address, register)
		for place in sorted(loads):
			if place not in tables:
				unknown.add((place, code.instructions[place].text))
		if unknown:
			raise Unknown(f"{address:06X}: {what} is not known, for " + "; ".join(
				f"{place:06X} ({why})" for place, why in sorted(unknown)))
		for place in loads:
			used.add(place)
			targets, indexes = table_targets(code, values, tables[place], lengths)
			if indexes is None:
				loose.append(f"{tables[place].table:06X}, read at {place:06X}: {tables[place].index}")
			for target in targets:
				routines[target].add(f"the table {tables[place].table:06X}, read at {place:06X}")
		for value, where in constants.items():
			if value not in code.instructions:
				if value != 0xFFFFFFFF:     # (RemoveObject's mark of one that is not in use)
					raise Unknown(f"{address:06X}: {what} can be {value:06X}, which is no instruction")
				continue
			for place in where:
				routines[value].add(f"{place:06X}")

	for address, instruction, base in object_stores(code, objects, records, changes):
		if address in others:
			places.add(address)
			continue
		if address in bases:
			places.add(address)
		elif base not in (None, "XIZ"):
			starts, loads, unknown = values.of(address, base)
			if loads or unknown or not set(starts) <= set(objects):
				raise Unknown(f"{address:06X}: {instruction.text} may store in an object, and it is not known: "
				              + " ".join(f"{place:06X}" for place in sorted(loads | {place for place, _ in unknown}))
				              + " ".join(f" {value:04X}" for value in sorted(starts)))
		if instruction.mnemonic != "ld" or instruction.operands[1].mode != "register":
			raise Unknown(f"{address:06X}: {instruction.text} may change an object's routine")
		follow(address, instruction.operands[1].reg, "the routine it stores")
	for left, what in ((set(others) - places, "no store of 32 bits that may be in an object, and it is in the list of "
	                    "the others"), (set(bases) - places, "no store through a register, and it is in the list of "
	                    "the objects' bases"), (set(tables) - used, "no routine comes from this table's read")):
		if left:
			raise Unknown(f"{min(left):06X}: {what}")
	for target in routines:
		if target not in code.instructions:
			raise Unknown(f"{target:06X}: an object's routine, from {sorted(routines[target])[0]}, and is no instruction")
	return {target: sorted(sources) for target, sources in sorted(routines.items())}, loose


def check_recorded(what, recorded, targets):
	"""Stops if a run went where the code does not say it can (the traces are only a check)."""
	for target in sorted(set(recorded)):
		if target not in targets:
			raise Unknown(f"{what}: a run went to {target:06X}, which is not one of the targets found in the code")
