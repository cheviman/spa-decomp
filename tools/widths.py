"""
Name:        widths.py
Description: the last pass of the C's writer (batch 14 of the typed C, docs/notes-typed-c.md): each value at the width
             it carries. Parameters, results, result pointers and locals declared uint32_t or uint16_t that hold 16 or
             8 bits are declared uint16_t or uint8_t
Version:     0.1.0
Created:     14-12-2026
Modified:    14-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT, ROOT) after object_pointers. (ram.c and ram_image.c are not touched.) The pass is an analysis of the whole program
over the C as written:

  - A storage is a parameter, a local, a function's result or what a result pointer points at. The variables a caller
    passes to a result pointer are one storage with it, since they have to have one type.
  - For each storage, V: the bits of the values put in it (forward, from 0, through calls), and D: the low bits its
    reads take (backward: a comparison takes all, a store to a byte takes 8, the low bits of a sum come from the low bits
    of its terms...). A storage takes the width of min(V, D): with V no read can tell, with D no store that is cut is
    seen.
  - A narrower variable changes the type C works an expression out in (on the Z80 an int has 16 bits, and a uint16_t
    with an int is unsigned): where an operation that was in 32 bits is now in 16 and its result can differ in the bits
    that are read, one operand is cast back.

A routine the runtime or a table names keeps its signature. Addresses (every X_ADDRESS) are 32 bits here: batches 12
and 13 are theirs.
"""
import re
from collections import Counter, defaultdict
from pathlib import Path

from object_pointers import parse_file

COMPARE = frozenset("== != < > <= >=".split())
CAST_BITS = {"uint8_t": (8, False), "int8_t": (8, True), "uint16_t": (16, False), "int16_t": (16, True),
             "uint32_t": (32, False), "int32_t": (32, True), "ObjRef": (16, False), "RomRef": (32, False), "RoutineRef": (32, False), "bool": (1, False)}
SCALARS = frozenset(CAST_BITS) | {"uint64_t", "int64_t", "int", "unsigned", "char", "size_t"}
# the macros that read by address: what they give (their arguments are addresses or offsets, read whole)
MACRO_READS = {f"{name}{bits}{sign}": (bits, bool(sign))
               for name in ("RAM", "DATA") for bits in (8, 16, 32) for sign in ("", "S")}
MACRO_READS.update({f"{name}{bits}{sign}": (bits, bool(sign))
                    for name in ("TABLE", "data") for bits in (8, 16, 32) for sign in ("", "S")})
# (the last run only: what rom_arrays.py and rom_refs.py leave: an element of a table whose index is not proved, a read through a reference)
FINAL_READS = {f"{name}{bits}": (bits, False) for name in ("ROM_AT", "ref_read", "rom_at") for bits in (8, 16, 32)}
# how C works an expression out, as the Z80's compiler has it (int has 16 bits): int, unsigned, long, unsigned long
S16, U16, S32, U32 = range(4)
MODE_CAST = {U32: "uint32_t", S32: "int32_t", U16: "uint16_t"}
BOTTOM = (0, False)


def mode_of(bits, signed):
    if bits > 16:
        return S32 if signed else U32
    return U16 if bits == 16 and not signed else S16


def literal(text):
    """(value, mode) of a number as the C writes it, or None"""
    if not text[0].isdigit():
        return None
    digits = text.rstrip("uUlL")
    value = int(digits, 0)
    suffix = text[len(digits):].lower()
    if "u" in suffix:
        return value, U32 if value > 0xFFFF or "l" in suffix else U16
    if "l" in suffix or value > 0xFFFF:
        return value, S32 if value <= 0x7FFFFFFF else U32
    return value, S16 if value <= 0x7FFF else (U16 if text.startswith("0x") else S32)


def type_words(words):
    """(bits, signed) of the type the words name; None for a pointer, a structure or a float"""
    if "*" in words or "struct" in words:
        return None
    for word in words.split():
        if word in CAST_BITS:
            return CAST_BITS[word]
    return None


class Storage:
    __slots__ = ("key", "bits", "signed", "pinned", "v", "d", "parent", "users", "width", "ctype", "classes", "proved")

    def __init__(self, key, bits, signed):
        self.key, self.bits, self.signed = key, bits, signed
        self.pinned = False
        self.v, self.d = 0, 0
        self.parent = self
        self.users = set()      # the functions whose walk reads this
        self.width = bits
        self.ctype = None       # "RomRef" or "RoutineRef" where the value is only that (Kinds)
        self.classes, self.proved = None, frozenset()

    def root(self):
        node = self
        while node.parent is not node:
            node.parent = node.parent.parent
            node = node.parent
        return node


class Header:
    """program.h and the runtime's headers: the types of what a function names but does not declare"""

    def __init__(self, header, runtime, final=False):
        self.fields = {}        # a member's name -> (bits, signed), the widest of those of that name
        self.field_kinds = defaultdict(set)     # a member's name -> all the (bits, signed) it is declared with
        self.ref_fields, self.u32_fields = set(), set()     # the members declared RomRef; and uint32_t
        self.ref_globals, self.rom_names, self.ref_arrays = set(), set(), set()
        self.globals = {}       # a variable's, an array's or a table's element
        self.defines = {}       # a constant: its value
        self.calls = {}         # a runtime function's: (result, [parameters]), each (bits, signed) or None
        fields_re = r"\b(u?int(?:8|16|32)_t|ObjRef" + ("|RomRef" if final else "") + r"|bool)\s+(\w+)\s*(?:\[[^\]]*\]\s*)*(?=[;,])"
        extern_re = r"extern (" + ("const " if final else "") + r")?(u?int(?:8|16|32)_t|ObjRef|bool) (.*);"
        depth = 0
        pending = False         # (a "struct Name" line, its "{" on the next one: how program.h writes them)
        for line in header.splitlines():
            if pending:
                pending = False
                if final and line.strip() == "{":
                    depth = 1
                    continue
            if re.match(r"(typedef )?(struct|union)\b[^;]*\{?\s*$", line) or depth:
                pending = not depth and "{" not in line
                depth += line.count("{") - line.count("}")
                for found in re.finditer(fields_re, line):
                    self.field(found.group(2), CAST_BITS[found.group(1)])
                    if found.group(1) == "RomRef":
                        self.ref_fields.add(found.group(2))
                    elif found.group(1) == "uint32_t":
                        self.u32_fields.add(found.group(2))
                for found in re.finditer(r"\*\s*(\w+)\s*(?:\[[^\]]*\]\s*)*;", line):
                    self.field(found.group(1), (32, False))
                continue
            if final and (found := re.match(r"extern RomRef (\w+);", line)):
                self.ref_globals.add(found.group(1))
            if found := re.match(extern_re, line):
                for part in found.group(3).split(","):
                    self.globals[part.split("[")[0].strip()] = CAST_BITS[found.group(2)]
            elif found := re.match(r"#define (\w+) RAM(8|16|32)(S?)\(", line):
                self.globals[found.group(1)] = (int(found.group(2)), bool(found.group(3)))
            elif found := re.match(r"#define (\w+) \(\((?:const )?(u?int(?:8|16|32)_t) \*\)", line):
                self.globals[found.group(1)] = CAST_BITS[found.group(2)]
            elif found := re.match(r"#define (\w+) (0x[0-9A-Fa-f]+|\d+)u?\s*(?:/\*.*)?$", line):
                self.defines[found.group(1)] = int(found.group(2), 0)
        for text in runtime:
            for found in re.finditer(r"^(?:static inline )?(?:NGP_NORETURN )?(const )?(\w+)\s*(\**)\s*(\w+)\(([^;{)]*)\)\s*[;{\n]",
                                     text, re.M):
                result = None if found.group(3) else CAST_BITS.get(found.group(2))
                params = []
                for part in found.group(5).split(","):
                    words = part.split()
                    params.append(None if "*" in part or not words else CAST_BITS.get(words[0]))
                self.calls.setdefault(found.group(4), (result, params))

    def field(self, name, kind):
        self.field_kinds[name].add(kind)
        old = self.fields.get(name, (0, False))
        self.fields[name] = (max(old[0], kind[0]), old[1] or kind[1])


class Unit:
    """A function: its names' storages"""

    def __init__(self, function):
        self.function = function
        self.names = {}         # a variable's name -> Storage, or None for a pointer
        self.pointees = {}      # a result pointer's name -> what it points at
        self.order = []         # its parameters: ("value", Storage) or ("pointer", Storage) or ("other", None)
        self.result = None      # Storage
        self.sinks = {}         # an "ignored" of the emitter, only results go to it: name -> [(call node, place)]


class Program:
    def __init__(self, functions, header, final=False):
        self.functions = functions
        self.header = header
        self.final = final      # (the last run, over the C as it is written: more is cut, see apply)
        self.units = {}
        for function in functions:
            self.units[function.name] = self.declare(function)

    def declare(self, function):
        unit = Unit(function)
        name = function.name
        kind = type_words(function.returns)
        if kind:
            unit.result = Storage(("result", name), *kind)
        for words, stars, param in function.params:
            kind = type_words(words)
            if stars == "*" and kind:
                unit.pointees[param] = Storage(("pointee", name, param), *kind)
                unit.order.append(("pointer", unit.pointees[param]))
                unit.names[param] = None
            elif not stars and kind:
                unit.names[param] = Storage(("param", name, param), *kind)
                unit.order.append(("value", unit.names[param]))
            else:
                unit.names[param] = None
                unit.order.append(("other", None))
        for what, node in function.body:
            if what == "declaration":
                words, declarators = node[0], node[1]
                kind = type_words(words)
                for stars, local, init, text in declarators:
                    array = "[" in text.split("=")[0]
                    unit.names[local] = Storage(("local", name, local), *kind) if kind and not stars and not array \
                        else None
        return unit

    # ---- what cannot change, and what is one storage ----

    def pin(self, storage):
        if storage is not None:
            storage.root().pinned = True

    def pin_function(self, name):
        unit = self.units[name]
        for _, storage in unit.order:
            self.pin(storage)
        self.pin(unit.result)

    def join(self, a, b):
        a, b = a.root(), b.root()
        if a is b:
            return
        b.parent = a
        a.pinned = a.pinned or b.pinned or (a.bits, a.signed) != (b.bits, b.signed)

    def read_names(self, node, unit, reads):
        """The locals something reads: all but those only written or passed to a result pointer"""
        if node.kind == "id":
            reads.add(node.op)
            return
        if node.kind == "assign" and node.kids[0].kind == "id":
            reads.add(node.kids[0].op)
            self.read_names(node.kids[1], unit, reads)
            return
        if node.kind == "call" and self.callee(node) in self.units:
            order = self.units[self.callee(node)].order
            for place, arg in enumerate(node.kids[1:]):
                if not (place < len(order) and order[place][0] == "pointer" and self.address_of_local(arg, unit)):
                    self.read_names(arg, unit, reads)
            return
        for kid in node.kids:
            self.read_names(kid, unit, reads)

    def callee(self, node):
        inner = node.kids[0]
        return inner.op if inner.kind == "id" else None

    def address_of_local(self, node, unit):
        while node.kind == "paren":
            node = node.kids[0]
        if node.kind == "unary" and node.op == "&" and node.kids[0].kind == "id":
            name = node.kids[0].op
            if unit.names.get(name) is not None:
                return name
        return None

    def link(self, unit):
        """The result pointers' arguments joined with what they point at; what is used otherwise pinned"""
        reads = set()
        for what, node in unit.function.body:
            if what == "declaration":
                for _, _, init, _ in node[1]:
                    if init is not None:
                        self.read_names(init, unit, reads)
            else:
                self.read_names(node, unit, reads)
        for what, node in unit.function.body:
            for root in [init for _, _, init, _ in node[1] if init is not None] if what == "declaration" else [node]:
                self.link_node(root, unit, reads)

    def link_node(self, node, unit, reads):
        if node.kind == "call":
            name = self.callee(node)
            if name in self.units:
                order = self.units[name].order
                if len(node.kids) - 1 != len(order):
                    raise SystemExit(f"widths: {unit.function.name} calls {name} with {len(node.kids) - 1} of {len(order)}")
                for place, (arg, (how, storage)) in enumerate(zip(node.kids[1:], order)):
                    if how != "pointer":
                        self.link_node(arg, unit, reads)
                        continue
                    inner = arg
                    while inner.kind == "paren":
                        inner = inner.kids[0]
                    local = self.address_of_local(inner, unit)
                    if local is not None:
                        if local.startswith("ignored") and local not in reads and unit.names[local].key[0] == "local":
                            unit.sinks.setdefault(local, []).append((node, place))
                        else:
                            self.join(storage, unit.names[local])
                    elif inner.kind == "id" and inner.op in unit.pointees:
                        self.join(storage, unit.pointees[inner.op])
                    else:
                        self.pin(storage)
                        self.link_node(arg, unit, reads)
                return
        if node.kind == "unary" and node.op in ("&", "*") and node.kids[0].kind == "id":
            name = node.kids[0].op
            if node.op == "*" and name in unit.pointees:
                return
            if node.op == "&":
                self.pin(unit.names.get(name))
                self.pin(unit.pointees.get(name))
                return
        if node.kind == "id" and node.op in unit.pointees:
            self.pin(unit.pointees[node.op])    # (the pointer itself used)
        for kid in node.kids:
            self.link_node(kid, unit, reads)


class Flow:
    """One walk of a function: V and D carried into the storages"""

    def __init__(self, program, unit, changed):
        self.program, self.unit, self.changed = program, unit, changed
        self.header = program.header
        self.memo = {}

    # ---- storages ----

    def storage(self, name):
        found = self.unit.names.get(name)
        if found is None:
            return None
        return found.root()

    def use(self, storage):
        storage.users.add(self.unit.function.name)
        return storage

    def put(self, storage, value):
        """'value' (bits, may be negative) stored in 'storage'"""
        if storage is None or name_is_sink(storage, self.unit):
            return
        storage = self.use(storage.root())
        bits, negative = value
        bits = storage.bits if negative else min(bits, storage.bits)
        if bits > storage.v:
            storage.v = bits
            self.changed.add(storage)

    def take(self, storage, demand):
        if storage is None:
            return
        storage = self.use(storage.root())
        demand = min(demand, storage.bits)
        if demand > storage.d:
            storage.d = demand
            self.changed.add(storage)

    def held(self, storage):
        storage = self.use(storage.root())
        if storage.pinned:
            return storage.bits, storage.signed
        return (storage.bits, True) if storage.signed else (storage.v, False)

    def demanded(self, storage):
        storage = self.use(storage.root())
        if storage.bits == 1:
            return 32       # (a bool is "not 0": every bit of what is put in it says which)
        return storage.bits if storage.pinned else storage.d

    # ---- forward: (bits, may be negative) ----

    def value(self, node):
        found = self.memo.get(id(node))
        if found is None:
            found = self.memo[id(node)] = self.work(node)
        return found

    def work(self, node):
        kind = node.kind
        if kind == "num":
            found = literal(node.op)
            return (found[0].bit_length(), False) if found else (16, False)
        if kind == "id":
            name = node.op
            if name in self.unit.names:
                storage = self.unit.names[name]
                return self.held(storage) if storage is not None else (32, False)
            if name in self.header.globals:
                bits, signed = self.header.globals[name]
                return bits, signed
            if name in ("true", "false"):
                return 1, False
            if name in self.header.defines and not name.endswith(("_ADDRESS", "_ROUTINE")):
                return self.header.defines[name].bit_length(), False
            return 32, False
        if kind == "paren":
            return self.value(node.kids[0])
        if kind == "cast":
            return cast_value(self.value(node.kids[0]), type_words(node.op))
        if kind == "unary":
            op, kid = node.op, node.kids[0]
            if op == "!":
                return 1, False
            if op == "-":
                bits = self.value(kid)[0]
                return (min(32, bits + 1), True) if bits else BOTTOM
            if op == "~":
                return 32, True
            if op == "+":
                return self.value(kid)
            if op == "*":
                if kid.kind == "id" and kid.op in self.unit.pointees:
                    return self.held(self.unit.pointees[kid.op])
                return self.pointed(kid)
            if op in ("++", "--"):
                return self.stepped(kid)
            return 32, False
        if kind == "step":
            return self.stepped(node.kids[0])
        if kind == "binary":
            return self.operate(node.op, node.kids[0], node.kids[1])
        if kind == "choose":
            a, b = self.value(node.kids[1]), self.value(node.kids[2])
            return max(a[0], b[0]), a[1] or b[1]
        if kind == "assign":
            return self.value(node.kids[0])
        if kind == "call":
            name = self.program.callee(node)
            if name in self.program.units:
                result = self.program.units[name].result
                return self.held(result) if result is not None else (32, False)
            if name in MACRO_READS:
                return MACRO_READS[name]
            if self.program.final and name in FINAL_READS:
                return FINAL_READS[name]
            if name in self.header.calls and self.header.calls[name][0]:
                return self.header.calls[name][0]
            if name is None and is_ref_cast(node):
                return 16, False
            return 32, False
        if kind == "member":
            return self.header.fields.get(node.op, (32, False))
        if kind == "index":
            return self.pointed(node.kids[0])
        return 32, False

    def pointed(self, node):
        """what a load through the pointer 'node' gives"""
        while node.kind == "paren":
            node = node.kids[0]
        if node.kind == "id" and node.op not in self.unit.names and node.op in self.header.globals:
            return self.header.globals[node.op]
        if node.kind == "member" and node.op in self.header.fields:
            return self.header.fields[node.op]
        if node.kind == "cast" and node.op.endswith("*"):
            found = type_words(node.op.rstrip(" *"))
            if found:
                return found
        return 32, False

    def stepped(self, target):
        if target.kind == "id" and target.op in self.unit.names:
            storage = self.unit.names[target.op]
            if storage is not None:
                return self.held(storage)
        return self.value(target)

    def operate(self, op, left, right):
        if op in COMPARE or op in ("&&", "||"):
            return 1, False
        a, b = self.value(left), self.value(right)
        negative = a[1] or b[1]
        if op in ("+", "-"):
            if not a[0] and not b[0]:
                return BOTTOM
            return min(32, max(a[0], b[0]) + 1), negative or op == "-"
        if op == "*":
            return min(32, a[0] + b[0]), negative
        if op == "&":
            fits = [bits for bits, signed in (a, b) if not signed]
            return (min(fits), False) if fits else (max(a[0], b[0]), True)
        if op in ("|", "^"):
            return max(a[0], b[0]), negative
        if op in ("<<", ">>"):
            amount = self.constant(right)
            if op == "<<":
                return min(32, a[0] + (amount if amount is not None else 32)) if a[0] else 0, a[1]
            if a[1]:
                return 32, True
            return max(0, a[0] - (amount or 0)), False
        if op == "/":
            return a[0], negative
        if op == "%":
            return (min(a[0], b[0]) if not negative else a[0]), negative
        return 32, True

    def constant(self, node):
        while node.kind in ("paren", "cast"):
            node = node.kids[0]
        if node.kind == "num":
            found = literal(node.op)
            return found[0] if found else None
        if node.kind == "unary" and node.op == "~":
            inner = self.constant(node.kids[0])
            return None if inner is None else ~inner & 0xFFFFFFFF
        return None

    # ---- backward: the low bits read ----

    def demand(self, node, bits):
        kind = node.kind
        if kind == "num":
            return
        if kind == "id":
            if node.op in self.unit.names:
                self.take(self.unit.names[node.op], bits)
            return
        if kind == "paren":
            self.demand(node.kids[0], bits)
            return
        if kind == "cast":
            found = type_words(node.op)
            if found is None or found[0] == 1:
                self.demand(node.kids[0], 32)
            else:
                self.demand(node.kids[0], min(bits, found[0]))
            return
        if kind == "unary":
            op, kid = node.op, node.kids[0]
            if op in ("-", "~", "+"):
                self.demand(kid, bits)
            elif op in ("++", "--"):
                self.step_of(kid, bits)
            elif op == "*" and kid.kind == "id" and kid.op in self.unit.pointees:
                self.take(self.unit.pointees[kid.op], bits)
            elif op == "&":
                if kid.kind != "id":
                    self.demand(kid, 32)
            else:
                self.demand(kid, 32)
            return
        if kind == "step":
            self.step_of(node.kids[0], bits)
            return
        if kind == "binary":
            self.demand_of(node.op, node.kids[0], node.kids[1], bits)
            return
        if kind == "choose":
            self.demand(node.kids[0], 32)
            self.demand(node.kids[1], bits)
            self.demand(node.kids[2], bits)
            return
        if kind == "assign":
            self.assign(node, bits)
            return
        if kind == "call":
            self.call(node, bits)
            return
        for kid in node.kids:
            self.demand(kid, 32)

    def step_of(self, target, bits):
        if target.kind == "id" and target.op in self.unit.names:
            storage = self.unit.names[target.op]
            if storage is not None:
                self.take(storage, bits)
                self.put(storage, (storage.bits, False))
        else:
            self.demand(target, 32)

    def demand_of(self, op, left, right, bits):
        if op in ("+", "-", "*", "|", "^"):
            self.demand(left, bits)
            self.demand(right, bits)
            return
        if op == "&":
            for one, other in ((left, right), (right, left)):
                mask = self.constant(other)
                if mask is not None:
                    self.demand(one, min(bits, mask.bit_length()))
                else:
                    value = self.value(other)
                    self.demand(one, bits if value[1] else min(bits, value[0]))
            return
        if op in ("<<", ">>"):
            amount = self.constant(right)
            self.demand(right, 32)
            if amount is None:
                self.demand(left, bits if op == "<<" else (32 if bits else 0))
            elif op == "<<":
                self.demand(left, max(0, bits - amount))
            else:
                self.demand(left, min(32, bits + amount) if bits else 0)
            return
        self.demand(left, 32)
        self.demand(right, 32)

    def assign(self, node, bits):
        target, source, op = node.kids[0], node.kids[1], node.op[:-1]
        inner = target
        while inner.kind == "paren":
            inner = inner.kids[0]
        storage = None
        if inner.kind == "id" and inner.op in self.unit.names:
            storage = self.unit.names[inner.op]
        elif inner.kind == "unary" and inner.op == "*" and inner.kids[0].kind == "id" \
                and inner.kids[0].op in self.unit.pointees:
            storage = self.unit.pointees[inner.kids[0].op]
        if storage is not None:
            if bits:
                self.take(storage, bits)
            wanted = self.demanded(storage)
            self.put(storage, self.operate(op, inner, source) if op else self.value(source))
        else:
            wanted = self.value(inner)[0]       # (a field, a variable of the RAM, an element: its own width)
            wanted = 32 if wanted == 1 else wanted
            if inner.kind != "id":
                self.demand(inner, 32)
        if not op or op in ("+", "-", "*", "|", "^", "&"):
            self.demand(source, wanted)
            return
        self.demand(source, 32)
        if storage is None:
            return
        amount = self.constant(source)
        if op == ">>" and wanted:
            self.take(storage, 32 if amount is None else wanted + amount)
        elif op in ("/", "%"):
            self.take(storage, 32)

    def call(self, node, bits):
        name = self.program.callee(node)
        args = node.kids[1:]
        if name in self.program.units:
            unit = self.program.units[name]
            if unit.result is not None and bits:
                self.take(unit.result, bits)
            for arg, (how, storage) in zip(args, unit.order):
                if how == "value":
                    self.put(storage, self.value(arg))
                    self.demand(arg, self.demanded(storage))
                elif how == "other":
                    self.demand(arg, 32)
                elif not (arg.kind == "unary" and arg.op == "&" or arg.kind == "id"):
                    self.demand(arg, 32)
            return
        if name is None:
            if is_ref_cast(node):
                self.demand(args[0], min(bits, 16))
                return
            self.demand(node.kids[0], 32)
        kinds = self.header.calls.get(name, (None, []))[1]
        for place, arg in enumerate(args):
            kind = kinds[place] if place < len(kinds) else None
            self.demand(arg, kind[0] if kind and kind[0] > 1 else 32)

    # ---- a whole function ----

    def run(self):
        for what, node in self.unit.function.body:
            if what == "declaration":
                for _, local, init, _ in node[1]:
                    if init is None:
                        continue
                    storage = self.unit.names.get(local)
                    if storage is None:
                        self.demand(init, 32)
                    else:
                        self.put(storage, self.value(init))
                        self.demand(init, self.demanded(storage))
            elif what == "return":
                result = self.unit.result
                if result is None:
                    self.demand(node, 32)
                else:
                    self.put(result, self.value(node))
                    self.demand(node, self.demanded(result))
            elif what == "test":
                self.demand(node, 32)
            elif what == "expression":
                self.demand(node, 0)


def name_is_sink(storage, unit):
    return storage.key[0] == "local" and storage.key[2] in unit.sinks


def is_ref_cast(node):
    head = node.kids[0]
    return head.kind == "paren" and head.kids[0].kind == "id" and head.kids[0].op == "ObjRef" and len(node.kids) == 2


def cast_value(value, kind):
    if kind is None:
        return 32, False
    width, signed = kind
    bits, negative = value
    if width == 1:
        return 1, False
    if signed:
        if width == 32:
            return bits, negative or bits >= 32
        return (bits, False) if bits < width and not negative else (width, True)
    if negative:
        return width, False
    return min(bits, width), False



# ---- what a 32-bit value is: a reference to the cartridge's data, or a routine ----

ROM, ROUTINE = "RomRef", "RoutineRef"
BOTH = frozenset((ROM, ROUTINE))
MOVES = frozenset(("LINKED", "PAGE_ADD", "IN_PAGE", "ref_link", "ref_step"))
ROUTINE_FIELDS = frozenset(("State",))


class Kinds:
    """The storages that only ever hold a reference to the cartridge's data (RomRef) or a routine (RoutineRef), by what
    is put in them: the literal 0, what is a reference for certain (a datum's address, a field declared RomRef, a read
    through a reference, a move within a page, ROUTINE(name), the State of an object) or another such storage. A kind
    is one of two: a storage that gets both stays a plain number. On the PC both are 32 bits; the port's RomRef is its
    own, and its RoutineRef is the routine's number"""

    def __init__(self, program):
        self.program, self.header = program, program.header
        self.flows = {}
        self.puts = []      # (storage, the value put in it, the function)
        self.killed = set()
        self.roots = {}     # id -> root, the candidates
        for unit in program.units.values():
            self.collect(unit)

    def candidate(self, storage):
        if storage is None:
            return None
        root = storage.root()
        if root.pinned or root.signed or root.bits != 32 or root.key[0] not in ("local", "param", "result", "pointee"):
            return None
        return root

    def collect(self, unit):
        function = unit.function
        for what, node in function.body:
            if what == "declaration":
                for _, local, init, _ in node[1]:
                    storage = self.candidate(unit.names.get(local))
                    if storage is not None and init is not None and not name_is_sink(storage, unit):
                        self.puts.append((storage, init, unit))
                tops = [init for _, _, init, _ in node[1] if init is not None]
            elif what == "return":
                storage = self.candidate(unit.result)
                if storage is not None:
                    self.puts.append((storage, node, unit))
                tops = [node]
            else:
                tops = [node]
            for top in tops:
                for each in top.walk():
                    self.visit(each, unit)

    def target(self, node, unit):
        while node.kind == "paren":
            node = node.kids[0]
        if node.kind == "id":
            return self.candidate(unit.names.get(node.op))
        if node.kind == "unary" and node.op == "*" and node.kids[0].kind == "id":
            return self.candidate(unit.pointees.get(node.kids[0].op))
        return None

    def visit(self, node, unit):
        program = self.program
        if node.kind == "assign":
            storage = self.target(node.kids[0], unit)
            if storage is not None:
                if node.op == "=":
                    self.puts.append((storage, node.kids[1], unit))
                elif node.op not in ("+=", "-="):
                    self.killed.add(id(storage))
        elif node.kind == "call":
            name = program.callee(node)
            if name in program.units:
                for arg, (how, storage) in zip(node.kids[1:], program.units[name].order):
                    storage = self.candidate(storage) if how == "value" else None
                    if storage is not None:
                        self.puts.append((storage, arg, unit))

    def classes(self, node, unit, strong):
        """the kinds 'node' can be, given what is known of the storages: a set of ROM, ROUTINE; with 'strong', the
        literal 0 is no kind (it is what any may be) and a storage is of the kinds proved of it so far"""
        kind = node.kind
        header = self.header
        if kind == "num":
            if strong:
                return frozenset()
            value = literal(node.op)
            return BOTH if value and value[0] == 0 else frozenset()
        if kind == "paren":
            return self.classes(node.kids[0], unit, strong)
        if kind == "cast":
            found = type_words(node.op)
            return self.classes(node.kids[0], unit, strong) if found and found[0] == 32 else frozenset()
        if kind == "assign":
            return self.classes(node.kids[1], unit, strong) if node.op == "=" else frozenset()
        if kind == "id":
            name = node.op
            if name in unit.names:
                root = self.candidate(unit.names[name])
                return self.of(root, strong)
            if name.endswith("_ADDRESS"):
                return frozenset((ROM,)) if name[:-8] in header.rom_names else frozenset()
            return frozenset((ROM,)) if name in header.ref_globals else frozenset()
        if kind == "member":
            if node.op in header.ref_fields and node.op not in header.u32_fields:
                return frozenset((ROM,))
            if node.op in ROUTINE_FIELDS and header.field_kinds.get(node.op) == {(32, False)}:
                return frozenset((ROUTINE,))
            return frozenset()
        if kind == "index":
            head = node.kids[0]
            return frozenset((ROM,)) if head.kind == "id" and head.op in header.ref_arrays else frozenset()
        if kind == "unary":
            if node.op == "*" and node.kids[0].kind == "id" and node.kids[0].op in unit.pointees:
                return self.of(self.candidate(unit.pointees[node.kids[0].op]), strong)
            return frozenset()
        if kind == "choose":
            return self.classes(node.kids[1], unit, strong) & self.classes(node.kids[2], unit, strong) if not strong \
                else self.classes(node.kids[1], unit, strong) | self.classes(node.kids[2], unit, strong)
        if kind == "call":
            name = self.program.callee(node)
            args = node.kids[1:]
            if name in ("ROUTINE", "routine_stored"):
                return frozenset((ROUTINE,))
            # (rom_refs' ROM_REF(NAME), a datum of the cartridge by name: the reference NAME_ADDRESS is)
            if name == "ROM_REF" and len(args) == 1 and args[0].kind == "id":
                return frozenset((ROM,)) if args[0].op in header.rom_names else frozenset()
            if name in self.program.units:
                return self.of(self.candidate(self.program.units[name].result), strong)
            if name in MOVES and args:
                return self.classes(args[0], unit, strong) & frozenset((ROM,))
            if name in ("ROM_AT32", "TABLE32", "DATA32", "data32") and args:
                head = args[0]
                return frozenset((ROM,)) if name in ("TABLE32", "DATA32", "data32") or head.kind == "id" \
                    and head.op in header.ref_arrays else frozenset()
            if name in ("ref_read32", "ngp_read32") and args:
                return self.classes(args[0], unit, strong) & frozenset((ROM,))
            return frozenset()
        if kind == "binary":
            left, right = node.kids
            op = node.op
            if op in ("+", "-", "|"):
                if self.plain(right, unit):
                    return self.classes(left, unit, strong)
                if op != "-" and self.plain(left, unit):
                    return self.classes(right, unit, strong)
                return frozenset()
            if op == "&":
                for one, other in ((left, right), (right, left)):
                    mask = self.flow(unit).constant(other)
                    if mask is not None and mask > 0xFFFF:
                        return self.classes(one, unit, strong)
            return frozenset()
        return frozenset()

    def of(self, root, strong):
        if root is None or id(root) in self.killed:
            return frozenset()
        return (root.classes if root.classes is not None else BOTH) if not strong else root.proved

    def flow(self, unit):
        found = self.flows.get(unit.function.name)
        if found is None:
            found = self.flows[unit.function.name] = Flow(self.program, unit, set())
        return found

    def plain(self, node, unit):
        """a number, not a reference: a literal or a value of 16 bits or less"""
        return self.flow(unit).value(node)[0] <= 16

    def solve(self):
        roots = {}
        for storage, _, _ in self.puts:
            roots[id(storage)] = storage
        for root in roots.values():
            root.classes, root.proved = BOTH, frozenset()
        for root in roots.values():
            if id(root) in self.killed:
                root.classes = frozenset()
        changed = True
        while changed:
            changed = False
            for storage, node, unit in self.puts:
                found = storage.classes & self.classes(node, unit, False)
                if found != storage.classes:
                    storage.classes = found
                    changed = True
        for root in roots.values():
            root.proved = frozenset()
        changed = True
        while changed:
            changed = False
            for storage, node, unit in self.puts:
                found = (storage.proved | self.classes(node, unit, True)) & storage.classes
                if found != storage.proved:
                    storage.proved = found
                    changed = True
        count = Counter()
        for root in roots.values():
            if len(root.proved) == 1 and root.classes == root.proved:
                root.ctype = next(iter(root.proved))
                count[f"{root.key[0]} {root.ctype}"] += 1
        return count


def solve(program):
    """V and D to their least values"""
    pending = list(program.units)
    waiting = set(pending)
    at = 0
    while at < len(pending):
        name = pending[at]
        at += 1
        waiting.discard(name)
        changed = set()
        Flow(program, program.units[name], changed).run()
        for storage in changed:
            for user in storage.users:
                if user not in waiting:
                    waiting.add(user)
                    pending.append(user)


def all_storages(unit):
    for _, storage in unit.order:
        if storage is not None:
            yield storage
    if unit.result is not None:
        yield unit.result
    for name, storage in unit.names.items():
        if storage is not None and storage.key[0] == "local":
            yield storage


def choose(program, counts):
    for unit in program.units.values():
        for storage in all_storages(unit):
            if name_is_sink(storage, unit):
                continue
            root = storage.root()
            storage.width = root.bits
            if root.pinned or root.signed or root.bits not in (16, 32):
                continue
            need = min(root.v, root.d)
            width = 8 if need <= 8 else 16 if need <= 16 else root.bits
            storage.width = width
            storage.ctype = root.ctype if width == 32 else None
            if width != root.bits:
                counts[f"{storage.key[0]} {root.bits}->{width}"] += 1
    # (a local only results go to is as wide as what writes it: one variable for each width, and no call gets one twice)
    for unit in program.units.values():
        if not unit.sinks:
            continue
        by_call = defaultdict(list)
        for name, uses in unit.sinks.items():
            for node, place in uses:
                pointee = program.units[program.callee(node)].order[place][1]
                by_call[id(node)].append((node.kids[1 + place], name, pointee.width, pointee.bits))
        unit.renamed = {}       # id(the argument) -> the sink it is now
        unit.sink_widths = {}   # a sink's name -> its width
        for found in by_call.values():
            taken = Counter()
            for arg, _, width, _ in found:
                stem = "ignored" if width == 32 else f"ignored{width}"
                new = ""
                # (not one a variable that is no sink has already)
                while not new or new in unit.names and new not in unit.sinks:
                    taken[stem] += 1
                    new = stem if taken[stem] == 1 else f"{stem}_{taken[stem]}"
                unit.renamed[id(arg)] = new
                if unit.sink_widths.setdefault(new, width) != width:
                    raise SystemExit(f"widths: {unit.function.name}: two widths for {new}")
        for name in unit.sinks:
            if unit.names[name].bits != 32:
                counts["sinks already narrow"] += 1
        counts["sinks"] += len(unit.sinks)


# ---- the writing ----

class Writer:
    """The casts a narrower operand needs, and the casts that say nothing now, as edits of the text"""

    def __init__(self, program, unit, text, counts):
        self.program, self.unit, self.text, self.counts = program, unit, text, counts
        self.header = program.header
        self.flow = Flow(program, unit, set())
        self.edits = []     # (first, past, text)
        self.modes = {}
        self.zeros = set()  # the expressions written 0u

    def width_of(self, name, new):
        storage = self.unit.names.get(name)
        if storage is None:
            return None
        return (storage.width if new else storage.bits), storage.signed

    def pointee_kind(self, name, new):
        storage = self.unit.pointees[name]
        return (storage.width if new else storage.bits), storage.signed

    def mode(self, node):
        """(how it was worked out, how it is now)"""
        found = self.modes.get(id(node))
        if found is None:
            found = self.modes[id(node)] = self.find_mode(node)
        return found

    def both(self, kind):
        return mode_of(*kind), mode_of(*kind)

    def find_mode(self, node):
        kind = node.kind
        if kind == "num":
            found = literal(node.op)
            return (found[1], found[1]) if found else (U16, U16)
        if kind == "id":
            name = node.op
            if name in self.unit.names:
                if self.unit.names[name] is None:
                    return U32, U32
                return mode_of(*self.width_of(name, False)), mode_of(*self.width_of(name, True))
            if name in self.header.globals:
                return self.both(self.header.globals[name])
            if name in self.header.defines:
                value = self.header.defines[name]
                return (U32, U32) if value > 0xFFFF else (U16, U16)
            return self.both((32, False))
        if kind == "paren":
            return self.mode(node.kids[0])
        if kind == "cast":
            found = type_words(node.op)
            return self.both(found or (32, False))
        if kind == "unary":
            if node.op == "!":
                return S16, S16
            if node.op == "*":
                kid = node.kids[0]
                if kid.kind == "id" and kid.op in self.unit.pointees:
                    return mode_of(*self.pointee_kind(kid.op, False)), mode_of(*self.pointee_kind(kid.op, True))
                return self.both(self.flow.pointed(kid))
            if node.op == "&":
                return U32, U32
            return self.mode(node.kids[0])
        if kind == "step":
            return self.mode(node.kids[0])
        if kind == "binary":
            if node.op in COMPARE or node.op in ("&&", "||"):
                return S16, S16
            a, b = self.mode(node.kids[0]), self.mode(node.kids[1])
            if node.op in ("<<", ">>"):
                return a
            return max(a[0], b[0]), max(a[1], b[1])
        if kind == "choose":
            a, b = self.mode(node.kids[1]), self.mode(node.kids[2])
            return max(a[0], b[0]), max(a[1], b[1])
        if kind == "assign":
            return self.mode(node.kids[0])
        if kind == "call":
            name = self.program.callee(node)
            if name in self.program.units:
                result = self.program.units[name].result
                if result is None:
                    return U32, U32
                return mode_of(result.bits, result.signed), mode_of(result.width, result.signed)
        return self.both(self.flow.value(node) if kind in ("call", "member", "index") else (32, False))

    def cast(self, node, mode):
        """'node' cast to what 'mode' is"""
        word = MODE_CAST[mode]
        inner = self.text[node.start:node.end]
        self.counts["casts added"] += 1
        if node.kind in ("binary", "choose", "assign"):
            self.edits.append((node.start, node.start, f"({word})("))
            self.edits.append((node.end, node.end, ")"))
        else:
            self.edits.append((node.start, node.start, f"({word})"))
        self.modes[id(node)] = (self.mode(node)[0], mode)

    def exact(self, node, new_mode):
        """the value fits an int of the Z80 (or its unsigned): the same worked out in 16 bits"""
        bits, negative = self.flow.value(node)
        return not negative and bits <= (16 if new_mode == U16 else 15)

    def visit(self, node, demand, direct=False):
        """the operands first, then the operation: 'demand' the low bits of it that are read; 'direct': the value goes
        as it is into a variable, a field, an argument or a result, which converts it to its own type"""
        kind = node.kind
        if kind == "paren":
            self.visit(node.kids[0], demand, direct)
            if id(node.kids[0]) in self.zeros:      # ((x >> 16)) written 0u: no parentheses round it
                self.zeros.add(id(node))
                self.edits.append((node.start, node.start + 1, ""))
                self.edits.append((node.end - 1, node.end, ""))
            return
        if kind == "cast":
            found = type_words(node.op)
            self.visit(node.kids[0], min(demand, found[0]) if found and found[0] > 1 else 32)
            if found and id(node.kids[0]) in self.zeros and self.program.final:
                # ((uint8_t)0u: the value has no more bits than any type)
                self.zeros.add(id(node))
                self.edits.append((node.start, node.kids[0].start, ""))
                self.modes[id(node)] = self.mode(node)[0], U16
                self.counts["casts dropped"] += 1
                return
            if found and not found[1] and (self.redundant(node.kids[0], found[0])
                                           or self.program.final and self.goes(node, found[0], demand, direct)):
                inner = node.kids[0]
                if direct and inner.kind == "paren":
                    # (the whole expression: its parentheses say nothing now)
                    self.edits.append((node.start, inner.start + 1, ""))
                    self.edits.append((inner.end - 1, inner.end, ""))
                else:
                    self.edits.append((node.start, inner.start, ""))
                self.modes[id(node)] = self.mode(node)[0], self.mode(inner)[1]
                self.counts["casts dropped"] += 1
            return
        if kind == "binary":
            self.visit_binary(node, demand)
            return
        if kind == "unary":
            kid = node.kids[0]
            if node.op in ("-", "~", "+"):
                self.visit(kid, demand)
                old, new = self.mode(node)
                if new < old and demand > 16 and not self.exact(node, new):
                    self.cast(kid, old)
                    self.modes[id(node)] = old, old
            elif not (node.op == "*" and kid.kind == "id"):
                self.visit(kid, 32)
            return
        if kind == "choose":
            self.visit(node.kids[0], 32)
            self.visit(node.kids[1], demand)
            self.visit(node.kids[2], demand)
            old, new = self.mode(node)
            if new < old and demand > 16 and not self.exact(node, new):     # (a ? v : -1, its -1 cut)
                self.cast(node.kids[1] if self.mode(node.kids[1])[0] == old else node.kids[2], old)
                self.modes[id(node)] = old, old
            return
        if kind == "assign":
            self.visit_assign(node, demand)
            return
        if kind == "call":
            self.visit_call(node)
            return
        for kid in node.kids:
            self.visit(kid, 32)

    def exact_type(self, node):
        """(bits, signed) of what 'node' is in C, now that the variables have their widths; None if not known"""
        while node.kind == "paren":
            node = node.kids[0]
        kind = node.kind
        if kind == "id":
            if node.op in self.unit.names:
                return self.width_of(node.op, True) if self.unit.names[node.op] is not None else None
            return self.header.globals.get(node.op)
        if kind == "unary" and node.op == "*" and node.kids[0].kind == "id" and node.kids[0].op in self.unit.pointees:
            return self.pointee_kind(node.kids[0].op, True)
        if kind == "member":
            found = self.header.field_kinds.get(node.op)
            return next(iter(found)) if found and len(found) == 1 else None
        if kind == "cast":
            found = type_words(node.op)
            return found if found and found[0] > 1 else None
        if kind == "call":
            name = self.program.callee(node)
            if name in self.program.units:
                result = self.program.units[name].result
                return (result.width, result.signed) if result is not None else None
            if name in MACRO_READS:
                return MACRO_READS[name]
            if self.program.final and name in FINAL_READS:
                return FINAL_READS[name]
            if name in self.header.calls and self.header.calls[name][0]:
                return self.header.calls[name][0]
        return None

    def goes(self, node, width, demand, direct):
        """an unsigned cast to 'width' that says nothing: its operand already is that type; or it only widens an
        unsigned value, where a context converts it anyway ('direct') or reads no bit it adds; or its value fits"""
        inner = node.kids[0]
        kind = self.exact_type(inner)
        if kind is not None and kind == (width, False):
            return True
        bits, negative = self.flow.value(inner)
        if negative or bits > width:
            return False
        if direct:
            return True
        return kind is not None and not kind[1] and kind[0] < width and demand <= kind[0]

    def pure(self, node):
        return not any(each.kind in ("call", "assign", "step") or each.kind == "unary" and each.op in ("++", "--")
                       for each in node.walk())

    def redundant(self, node, width):
        """an unsigned cast to the width its operand already has"""
        while node.kind == "paren":
            node = node.kids[0]
        if node.kind == "id" and self.unit.names.get(node.op) is not None:
            old, new = self.width_of(node.op, False), self.width_of(node.op, True)
        elif node.kind == "unary" and node.op == "*" and node.kids[0].kind == "id" and node.kids[0].op in self.unit.pointees:
            old, new = self.pointee_kind(node.kids[0].op, False), self.pointee_kind(node.kids[0].op, True)
        else:
            return False
        return new == (width, False) and old != new

    def visit_binary(self, node, demand):
        op, (left, right) = node.op, node.kids
        if op == ">>" and self.program.final:
            # (a shift of a value by as many bits as it has gives 0: written so, as a variable of 8 bits shifted by 8
            # is no C on the Z80 and the compiler says so)
            amount = self.flow.constant(right)
            if amount is not None:
                bits, negative = self.flow.value(left)
                if left.kind == "id" and self.unit.names.get(left.op) is not None:
                    # (a variable narrowed to the width or less: nothing reads the bits it cut, or it would not be)
                    narrowed = self.width_of(left.op, True)
                    if narrowed[0] <= amount and not narrowed[1]:
                        bits, negative = min(bits, narrowed[0]), False
                if not negative and bits <= amount and self.pure(left):
                    self.edits.append((node.start, node.end, "0u"))
                    self.zeros.add(id(node))
                    self.modes[id(node)] = self.mode(node)[0], U16
                    self.counts["shifts to 0"] += 1
                    return
        if op in ("+", "-", "*", "|", "^"):
            wanted = demand, demand
        elif op == "&":
            wanted = [demand, demand]
            for side, other in ((0, right), (1, left)):
                mask = self.flow.constant(other)
                if mask is not None:
                    wanted[side] = min(demand, mask.bit_length())
                else:
                    value = self.flow.value(other)
                    wanted[side] = demand if value[1] else min(demand, value[0])
        elif op in ("<<", ">>"):
            amount = self.flow.constant(right)
            if amount is None:
                wanted = demand if op == "<<" else (32 if demand else 0), 32
            else:
                wanted = max(0, demand - amount) if op == "<<" else (min(32, demand + amount) if demand else 0), 32
        else:
            wanted = 32, 32
        self.visit(left, wanted[0])
        self.visit(right, wanted[1])
        if op in ("&&", "||"):
            return
        a, b = self.mode(left), self.mode(right)
        if op in ("<<", ">>"):
            old, new = a
            amount = self.flow.constant(right)
            # (a shift by 16 or more of a 16-bit int is no C; >> of an int brings its sign in)
            wide = new < S32 and old >= S32 and (amount is None or amount >= 16) and demand
            if op == "<<":
                need = demand > 16 and not self.exact(node, new)
            else:
                need = demand and new == S16 and not self.exact(left, new)
            if new < old and (wide or need):
                self.cast(left, old)
                self.modes[id(node)] = old, old
            return
        old, new = max(a[0], b[0]), max(a[1], b[1])
        if new >= old:
            return
        if op in COMPARE or op in ("/", "%"):
            # (the operands are exact each; a negative one against an unsigned one is what changes)
            need = self.flow.value(left)[1] or self.flow.value(right)[1]
            if op in ("/", "%"):
                need = need or demand > 16 and not self.exact(node, new)
        else:
            need = demand > 16 and not self.exact(node, new)
        if need:
            self.cast(left if a[0] == old else right, old)
            if op not in COMPARE:
                self.modes[id(node)] = old, old

    def visit_assign(self, node, demand):
        target, source = node.kids
        inner = target
        while inner.kind == "paren":
            inner = inner.kids[0]
        storage = None
        if inner.kind == "id":
            storage = self.unit.names.get(inner.op)
        elif inner.kind == "unary" and inner.op == "*" and inner.kids[0].kind == "id":
            storage = self.unit.pointees.get(inner.kids[0].op)
        if storage is not None:
            wanted = self.flow.demanded(storage)
        else:
            self.visit(inner, 32)
            wanted = self.flow.value(inner)[0]
            wanted = 32 if wanted == 1 else wanted
        if node.op in ("<<=", ">>=", "/=", "%="):
            wanted = 32
        self.visit(source, wanted, node.op == "=")

    def visit_call(self, node):
        name = self.program.callee(node)
        args = node.kids[1:]
        if name in self.program.units:
            for arg, (how, storage) in zip(args, self.program.units[name].order):
                if how == "value":
                    self.visit(arg, self.flow.demanded(storage), True)
                elif how == "pointer":
                    renamed = getattr(self.unit, "renamed", {}).get(id(arg))
                    if renamed is not None and self.text[arg.start:arg.end] != f"&{renamed}":
                        self.edits.append((arg.start, arg.end, f"&{renamed}"))
                else:
                    self.visit(arg, 32)
            return
        if name is None:
            if is_ref_cast(node):
                self.visit(args[0], 16)
                return
            self.visit(node.kids[0], 32)
        kinds = self.header.calls.get(name, (None, []))[1]
        for place, arg in enumerate(args):
            kind = kinds[place] if place < len(kinds) else None
            self.visit(arg, kind[0] if kind and kind[0] > 1 else 32, kind is not None)

    def body(self):
        for what, node in self.unit.function.body:
            if what == "declaration":
                for _, local, init, _ in node[1]:
                    if init is not None:
                        storage = self.unit.names.get(local)
                        self.visit(init, self.flow.demanded(storage) if storage is not None else 32, storage is not None)
            elif what == "return":
                result = self.unit.result
                self.visit(node, 32 if result is None else self.flow.demanded(result), result is not None)
            elif what == "test":
                self.visit(node, 32)
            elif what == "expression":
                self.visit(node, 0)
        self.declarations()

    # ---- the declarations ----

    def declarations(self):
        """each variable's line by its width: lines of plain zeros that touch are written again together"""
        run = []
        statements = [node for what, node in self.unit.function.body if what == "declaration"]
        sinks = getattr(self.unit, "sink_widths", {})
        sunk = set(self.unit.sinks)
        missing = dict(sinks)
        for node in statements:
            words, declarators, start, end = node
            scalar = words in ("uint8_t", "uint16_t", "uint32_t", "RomRef", "RoutineRef") and all(
                self.unit.names.get(local) is not None for _, local, _, _ in declarators)
            plain = scalar and all(init is None or init.kind == "num" for _, _, init, _ in declarators)
            if run and (not plain or self.text[run[-1][3]:start].strip()):
                self.write_run(run, missing)
                run = []
            if plain:
                run.append(node)
            elif scalar:
                lines = self.lines(declarators, words, sunk, missing)
                self.replace(start, end, lines, [node])
        if run:
            self.write_run(run, missing)
        if missing:
            where = statements[-1][3] if statements else self.unit.function.body_start
            lines = self.lines([], "", set(), missing)
            self.edits.append((where, where, "".join(f"\n\t{line}" for line in lines)))

    def lines(self, declarators, words, sunk, missing):
        by_width = defaultdict(list)
        for _, local, _, text in declarators:
            if local in sunk:
                continue
            width = self.unit.names[local].width
            missing.pop(local, None)
            if width != self.unit.names[local].bits:
                text = re.sub(r"= \(uint\d+_t\)(?=\*p_\w+$)", "= ", text) \
                    if self.redundant_copy(text, width) else text
            by_width[(width, self.unit.names[local].ctype or "")].append(text)
        for name, width in list(missing.items()):
            if words == "" or width == CAST_BITS.get(words, (0,))[0]:
                by_width[(width, "")].append(f"{name} = 0")
                del missing[name]
        return grouped(by_width)

    def redundant_copy(self, text, width):
        found = re.search(r"= \(uint(\d+)_t\)\*(p_\w+)$", text)
        return bool(found) and int(found.group(1)) == width and found.group(2) in self.unit.pointees \
            and self.unit.pointees[found.group(2)].width == width

    def write_run(self, run, missing):
        sunk = set(self.unit.sinks)
        declarators = [each for node in run for each in node[1]]
        stored = {local for _, local, _, _ in declarators if local in sunk}
        if not stored and all(self.unit.names[local].width == self.unit.names[local].bits
                              and not self.unit.names[local].ctype for _, local, _, _ in declarators):
            return
        widths = defaultdict(list)
        for node in run:
            for _, local, _, text in node[1]:
                if local in sunk:
                    continue
                widths[(self.unit.names[local].width, self.unit.names[local].ctype or "")].append(text)
                missing.pop(local, None)
        for name, width in list(missing.items()):
            widths[(width, "")].append(f"{name} = 0")
            del missing[name]
        lines = grouped(widths)
        self.replace(run[0][2], run[-1][3], lines, run)

    def replace(self, start, end, lines, nodes):
        """the statements from 'start' to 'end' as 'lines', if that is not what they say already"""
        inside = [edit for edit in self.edits if start <= edit[0] and edit[1] <= end]
        if inside:      # (an initialiser with casts of its own: only its type changes)
            words, declarators = nodes[0][0], nodes[0][1]
            storage = self.unit.names[declarators[0][1]]
            wanted = storage.ctype or f"uint{storage.width}_t"
            if len(declarators) == 1 and words != wanted:
                self.edits.append((start, start + len(words), wanted))
            return
        new = "\n\t".join(lines)
        if new != self.text[start:end]:
            if not new:
                start = self.text.rfind("\n", 0, start)
            self.edits.append((start, end, new))


def grouped(by_width):
    """a line for each width (and each kind of reference), the names in the emitter's order"""
    return [(ctype or f"uint{width}_t") + " " + ", ".join(sorted(by_width[(width, ctype)],
                                                                key=lambda each: each.split(" ")[0])) + ";"
            for width, ctype in sorted(by_width)]


def header_types(text, unit):
    """'text', a function's header or prototype, with its types"""
    changes = []
    for name, storage in unit.names.items():
        if storage is not None and storage.key[0] == "param" and (storage.width != storage.bits or storage.ctype):
            changes.append((rf"\buint{storage.bits}_t( ){name}\b(?=\s*[,)])", storage, name))
    for name, storage in unit.pointees.items():
        if storage.width != storage.bits or storage.ctype:
            changes.append((rf"\buint{storage.bits}_t( \*){name}\b", storage, name))
    for pattern, storage, name in changes:
        text, found = re.subn(pattern, rf"{storage.ctype or f'uint{storage.width}_t'}\g<1>{name}", text)
        if found != 1:
            raise SystemExit(f"widths: {name} not in {text!r}")
    result = unit.result
    if result is not None and (result.width != result.bits or result.ctype):
        text, found = re.subn(rf"\buint{result.bits}_t(?= {unit.function.name}\()",
                              result.ctype or f"uint{result.width}_t", text)
        if found != 1:
            raise SystemExit(f"widths: no result type in {text!r}")
    return text


def edited(text, edits):
    """'text' with the edits, applied from the end; those at one place in the order they were made"""
    pieces, last = [], 0
    for _, (first, past, new) in sorted(enumerate(edits), key=lambda each: (each[1][0], each[1][1], each[0])):
        if first < last:
            raise SystemExit(f"widths: two edits of {text[first - 40:past + 40]!r}")
        pieces += [text[last:first], new]
        last = past
    pieces.append(text[last:])
    return "".join(pieces)


def named_outside(root):
    """the words of the C written by hand that is built with the generated one"""
    words = set()
    for folder in ("runtime", "game", "tests", "tools/console/ngp/runtime", "tools/console/ngp/game",
                   "tools/console/ngp/reference"):
        for path in (root / folder).rglob("*"):
            if path.suffix in (".c", ".h", ".cpp"):
                words |= set(re.findall(r"[A-Za-z_]\w*", path.read_text(encoding="utf-8", errors="replace")))
    return words


def apply(out, root, final=False):
    """Writes OUT's C again with each value at its width; a line of what it did. 'final': the run over the finished C
    (after rom_arrays and ram_records), which also reads the structures of program.h written with their brace on the
    next line, drops the casts that say nothing and writes a shift by as many bits as the value has as 0"""
    out, root = Path(out), Path(root)
    texts, functions = {}, []
    for path in sorted(out.glob("*.c")):
        texts[path], found = parse_file(path)
        functions += found
    header_path = out / "program.h"
    header_text = header_path.read_text(encoding="ascii")
    runtime = [path.read_text(encoding="utf-8", errors="replace")
               for path in sorted((root / "tools/console/ngp/runtime/include").rglob("*.h"))]
    program = Program(functions, Header(header_text, runtime, final), final)
    if len(program.units) != len(functions):
        counted = Counter(function.name for function in functions)
        raise SystemExit("widths: two functions of one name: " + " ".join(n for n, c in counted.items() if c > 1))

    # (a routine something names without calling it, here or in the C by hand, keeps its signature)
    outside = named_outside(root)
    for path, text in texts.items():
        for found in re.finditer(r"/\*.*?\*/|\b([A-Za-z_]\w*)\b(?!\s*\()", text, re.S):
            if found.group(1) in program.units:
                outside.add(found.group(1))
    called = {program.callee(node) for function in functions for what, root in function.body
              for each in ([init for _, _, init, _ in root[1] if init is not None] if what == "declaration" else [root])
              for node in each.walk() if node.kind == "call"}
    for name, unit in program.units.items():
        # (ram.c's and ram_image.c's are the host's way to the variables, and keep their signatures; a routine no call
        # reaches has no data flow to prove a width of its parameters by)
        if name in outside or name not in called or unit.function.path.name.startswith("ram"):
            program.pin_function(name)
    for unit in program.units.values():
        program.link(unit)
    solve(program)
    counts = Counter()
    if final:
        header = program.header
        rom_refs = out / "rom_refs.h"
        header.rom_names = set(re.findall(r"#define (\w+)_ADDRESS ROM_DATA\(", rom_refs.read_text(encoding="ascii"))) \
            if rom_refs.exists() else set()
        rom_data = out / "rom_data.h"
        header.ref_arrays = set(re.findall(r"extern const RomRef (\w+)\[", rom_data.read_text(encoding="ascii"))) \
            if rom_data.exists() else set()
        counts.update(Kinds(program).solve())
    choose(program, counts)

    for path, text in texts.items():
        edits = []
        for function in functions:
            if function.path != path:
                continue
            unit = program.units[function.name]
            writer = Writer(program, unit, text, counts)
            writer.body()
            first, past = function.header
            head = header_types(text[first:past], unit)
            if head != text[first:past]:
                writer.edits.append((first, past, head))
            edits += writer.edits
        if path.name in ("ram.c", "ram_image.c"):
            continue
        new = edited(text, edits)
        if new != text:
            path.write_text(new, encoding="ascii", newline="\n")

    def prototype(match):
        unit = program.units.get(match.group(1))
        return header_types(match.group(0), unit) if unit else match.group(0)

    new = re.sub(r"^(?!#|static inline|extern)[A-Za-z_][^\n(=]*?\b(\w+)\([^\n]*\);", prototype, header_text, flags=re.M)
    if final and any(each.ctype == ROUTINE for unit in program.units.values() for each in all_storages(unit)) \
            and "typedef uint32_t RoutineRef;" not in new:
        # (what a variable keeps of a routine: the number in the Game Gear's build, the Pocket's address on the PC)
        new, found = re.subn(r"^#ifdef NGP_ROUTINE_NUMBERS\n(?=#define ROUTINE\(name\))",
                             "#ifdef NGP_ROUTINE_NUMBERS\ntypedef uint16_t RoutineRef;     /* a routine's number */\n#else\n"
                             "typedef uint32_t RoutineRef;     /* its address on the Pocket (the PC's build) */\n#endif\n"
                             "#ifdef NGP_ROUTINE_NUMBERS\n", new, count=1, flags=re.M)
        if found != 1:
            raise SystemExit("widths: no ROUTINE() in program.h to put RoutineRef before")
    header_path.write_text(new, encoding="ascii", newline="\n")
    return ", ".join(f"{count} {what}" for what, count in sorted(counts.items()))


if __name__ == "__main__":
    import sys

    print(apply(sys.argv[1], Path(__file__).resolve().parent.parent, "--final" in sys.argv[2:]))
