"""
Name:        check_casts.py
Description: the C before tools/plain_casts.py and after it, statement by statement, worked out with random values by
             C's own rules on both compilers (int of 32 bits, the PC's; of 16, a Z80's SDCC): every value a statement
             hands on must be the same
Version:     0.2.0
Created:     16-12-2026
Modified:    16-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause

    py -I tools/check_casts.py BEFORE AFTER [--samples N]

BEFORE is the C as the writer leaves it before plain_casts (decompile_program.py --no-plain-casts), AFTER the same with
it. The statements of each function are paired in order (a declaration's initialisers by name). Each pair that differs
is worked out SAMPLES times with the same values in both: a variable, a field, an element, what a pointer points at and
a call's result are values of their declared type (one that plain_casts narrowed holds a value of its new type, and
the old program has that value converted to the old type, which is what its writes put there: the writes are
statements checked as well). What a statement hands on is checked: the value stored, converted to the type of where it
goes (the new one's converted to the old type must be the old one's), a test's truth, an argument converted to its
parameter's type (of a macro or of the runtime: the value and its type), an index, a result. A signed overflow or a
shift by the width or more in the new where the old had none is a difference too.

The names of enums.h (tools/enums.py) are worked out as the numbers they stand for: where a folder has one, its .c
files are read with each name written out as its define (a field's macro too), so a number the pass wrote by name is
checked like any other change (BEFORE from decompile_program.py --no-enums, AFTER with it, for that pass).

Exit 0 and a line of what was checked; else each difference (file, line, both texts, the values) and exit 1.
"""
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import halves  # noqa: E402
from object_pointers import parse_file  # noqa: E402
from plain_casts import (COMPARE, PLATFORMS, Z80_WRAPS, Header, Unit, convert, literal, promote,  # noqa: E402
                         roots, signatures, type_of_words)

EDGES = (0, 1, 2, 0x7F, 0x80, 0xFF, 0x100, 0x7FFF, 0x8000, 0xFFFF, 0x10000, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)


class UB(Exception):
    pass


def conv(value, kind):
    """'value' converted to the type (bits, signed), as both compilers do (modulo 2**bits)"""
    bits, signed = kind
    if bits == 1:
        return int(value != 0)
    value &= (1 << bits) - 1
    if signed and value >> (bits - 1):
        value -= 1 << bits
    return value


def in_type(value, kind):
    bits, signed = kind
    if signed:
        return -(1 << (bits - 1)) <= value < 1 << (bits - 1)
    return 0 <= value < 1 << bits


def strip(text):
    """the text of a place without the casts to a width and the blanks: the key of the value it holds"""
    text = re.sub(r"\((?:u?int(?:8|16|32)_t)\)", "", text)
    return re.sub(r"[\s()]", "", text)


class World:
    """the values of the places, the same for both programs"""

    def __init__(self, rng):
        self.rng = rng
        self.values = {}

    def raw(self, key):
        if key not in self.values:
            if self.rng.random() < 0.35:
                self.values[key] = self.rng.choice(EDGES) + self.rng.choice((0, 0, 0, -1, 1))
            else:
                self.values[key] = self.rng.getrandbits(32)
        return self.values[key]


class Evaluator:
    """one program's statement worked out on one compiler"""

    def __init__(self, typer, text, world, params, outputs, first, loose=None, unions=None, narrowed=None,
                 uncopied=frozenset()):
        self.typer, self.text, self.world, self.params, self.outputs = typer, text, world, params, outputs
        self.loose = loose if loose is not None else Loose()
        self.unions = unions or {}      # (the new program's unions of halves.py: name -> (word, {var: (first, bits)}))
        # (the old program's variables the new one declares narrower by their values: the old reads what the new holds,
        # even in a statement the new no longer reads them in)
        self.narrowed = narrowed or {}
        # (the parameters a union holds, in a statement before their copies into it: the union holds 0 there)
        self.uncopied = uncopied
        self.first = first      # (the new program, worked out first: its places' values are what the old one reads)
        self.plat = typer.plat
        self.calls = 0          # (the calls worked out so far: a call's result is drawn by its function and its place)

    def member_of(self, node):
        """(union, member) when node reads a member of one of halves.py's unions, else None"""
        while node.kind == "paren":
            node = node.kids[0]
        if node.kind == "member" and node.kids[0].kind == "id" and node.kids[0].op in self.unions \
                and node.op in halves.MEMBERS[self.unions[node.kids[0].op][0]]:
            return node.kids[0].op, node.op
        return None

    def whole_of(self, name):
        """a union's value, from the old program's variables it holds (and drawn bits where it holds none)"""
        word, parts = self.unions[name]
        size = halves.MEMBERS[word]["whole"][1]
        value, covered = 0, 0
        for var, (first, bits) in parts.items():
            mask = (1 << bits) - 1 << first
            if var not in self.uncopied:
                value |= self.world.raw(var) << first & mask
            covered |= mask
        rest = (1 << size) - 1 & ~covered
        if rest:
            value |= self.world.raw(f"{name}#rest") & rest
        return value

    def union_read(self, name, member):
        first, bits = halves.MEMBERS[self.unions[name][0]][member]
        return self.whole_of(name) >> first & (1 << bits) - 1, (bits, False)

    def kind_of(self, node):
        found = self.member_of(node)
        if found is not None:
            return (halves.MEMBERS[self.unions[found[0]][0]][found[1]][1], False)
        found = self.typer.type(node)
        if found is None:
            raise LookupError(self.text[node.start:node.end])
        return found

    def key_of(self, node):
        """the key of a place: its text, with the address a macro (OBJECT, ROMWORD...) takes by its value, so a join and
        the member of a union that holds the same address name the same place"""
        base = node
        while base.kind in ("member", "paren"):
            base = base.kids[0]
        if base is not node and base.kind == "call" and base.kids[0].kind == "id" and len(base.kids) == 2 \
                and base.kids[0].op not in self.params:
            held = len(self.outputs)
            try:
                address, _ = self.value(base.kids[1], lambda each: None)
            except (LookupError, UB, ZeroDivisionError):
                address = None
            del self.outputs[held:]
            if address is not None:
                return f"{base.kids[0].op}#{address & 0xFFFFFFFF}" + strip(self.text[base.end:node.end])
        return strip(self.text[node.start:node.end])

    def place(self, node, narrow, key=None):
        """the value of a variable, field, element, pointee or call: a value of its type; the old program's is the new
        one's converted to the old type ('narrow': the type of the place in the new program)"""
        kind = self.kind_of(node)
        if key is None:
            key = self.key_of(node)
        raw = self.world.raw(key)
        if not self.first and node.kind == "id" and node.op in self.narrowed:
            raw = conv(raw, self.narrowed[node.op])
        value = conv(raw, kind)
        if self.first and not self.loose.place(node, self.typer):
            # (a place narrowed by its values: the old program read what the new one holds; one narrowed by the bits
            # its reads take may hold more in the old, and both read their own cut of the same bits)
            self.world.values[key] = value
        return value, kind

    def value(self, node, narrow_of):
        """(value, type)"""
        kind = node.kind
        plat = self.plat
        if kind == "paren":
            return self.value(node.kids[0], narrow_of)
        if kind == "num":
            found = literal(node.op, plat)
            if found is None:
                raise LookupError(node.op)
            return found[0], found[1]
        if kind == "cast":
            target = self.kind_of(node)
            inner, _ = self.value(node.kids[0], narrow_of)
            return conv(inner, target), target
        if kind == "brace":
            return self.value(node.kids[0], narrow_of)
        if kind == "member" and self.member_of(node) is not None:
            return self.union_read(*self.member_of(node))
        if kind in ("id", "member") or kind == "unary" and node.op == "*":
            return self.place(node, narrow_of(node))
        if kind == "index":
            index, index_kind = self.value(node.kids[1], narrow_of)
            self.outputs.append(("index", index))
            # (an element by its array and the index's value, not the text the index is written with)
            base = node.kids[0]
            return self.place(node, narrow_of(node), f"{strip(self.text[base.start:base.end])}[{index}]")
        if kind == "call":
            callee = node.kids[0].op if node.kids[0].kind == "id" else None
            params = self.params.get(callee)
            for place, arg in enumerate(node.kids[1:]):
                if arg.kind == "unary" and arg.op == "&":
                    self.outputs.append(("address", strip(self.text[arg.start:arg.end])))
                    continue
                try:
                    value, arg_kind = self.value(arg, narrow_of)
                except LookupError:
                    self.outputs.append(("opaque", strip(self.text[arg.start:arg.end])))
                    continue
                word = params[place] if params and place < len(params) else None
                target = self.typer.declared(word) if isinstance(word, str) else None
                if target is not None:
                    tag = "argument~" if (callee, place) in self.loose.params else "argument"
                    self.outputs.append((tag, callee, place, conv(value, target), target))
                else:
                    self.outputs.append(("macro", callee, place, value, arg_kind))
            if self.typer.type(node) is None:
                return 0, (plat, True)
            # (the same function called in the same place gives the same: its arguments are compared as outputs, so
            # the text they are written with, a join or its low half, does not draw another result)
            self.calls += 1
            return self.place(node, narrow_of(node), f"call {callee} {self.calls}")
        if kind == "unary":
            if node.op == "&":
                raise LookupError("&")
            value, inner = self.value(node.kids[0], narrow_of)
            if node.op == "!":
                return int(value == 0), (plat, True)
            kind_of = promote(inner, plat)
            value = conv(value, kind_of)
            if node.op == "-":
                result = -value
            elif node.op == "~":
                result = ~value
            else:
                result = value
            return self.wrap(result, kind_of, node.op == "-"), kind_of
        if kind == "binary":
            op = node.op
            if op in ("&&", "||"):
                a, _ = self.value(node.kids[0], narrow_of)
                b, _ = self.value(node.kids[1], narrow_of)
                return (int(bool(a) and bool(b)) if op == "&&" else int(bool(a) or bool(b))), (plat, True)
            a, ka = self.value(node.kids[0], narrow_of)
            b, kb = self.value(node.kids[1], narrow_of)
            pa, pb = promote(ka, plat), promote(kb, plat)
            if op in ("<<", ">>"):
                a = conv(a, pa)
                if b < 0 or b >= pa[0]:
                    raise UB(f"shift by {b} of a {pa[0]}-bit value")
                if op == "<<":
                    if pa[1] and a < 0 and not self.wraps():
                        raise UB("left shift of a negative value")
                    return self.wrap(a << b, pa, True), pa
                return a >> b, pa       # (Python's >> of a negative is arithmetic, as both compilers')
            common = convert(pa, pb)
            a, b = conv(a, common), conv(b, common)
            if op in COMPARE:
                return int({"==": a == b, "!=": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]), (plat, True)
            if op == "+":
                return self.wrap(a + b, common, True), common
            if op == "-":
                return self.wrap(a - b, common, True), common
            if op == "*":
                return self.wrap(a * b, common, True), common
            if op in ("/", "%"):
                if b == 0:
                    raise ZeroDivisionError
                quotient = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
                result = quotient if op == "/" else a - quotient * b
                return self.wrap(result, common, True), common
            if op == "&":
                return conv(a & b, common), common
            if op == "|":
                return conv(a | b, common), common
            if op == "^":
                return conv(a ^ b, common), common
            raise LookupError(op)
        if kind == "choose":
            test, _ = self.value(node.kids[0], narrow_of)
            a, ka = self.value(node.kids[1], narrow_of)
            b, kb = self.value(node.kids[2], narrow_of)
            common = convert(promote(ka, plat), promote(kb, plat))
            return conv(a if test else b, common), common
        if kind == "assign":
            return self.assign(node, narrow_of)
        raise LookupError(kind)

    def wraps(self):
        """a signed overflow wraps on this compiler (SDCC's, plain_casts.Z80_WRAPS)"""
        return Z80_WRAPS and self.plat == 16

    def wrap(self, value, kind, overflow_is_ub):
        if kind[1] and overflow_is_ub and not self.wraps() and not in_type(value, kind):
            raise UB(f"signed overflow of {kind[0]} bits")
        return conv(value, kind)

    def assign(self, node, narrow_of):
        target = node.kids[0]
        dest = self.kind_of(target)
        value, kind = self.value(node.kids[1], narrow_of)
        if node.op != "=":
            current, current_kind = self.value(target, narrow_of)
            operation = node.op[:-1]
            fake = type("N", (), {})()
            a, b = conv(current, promote(current_kind, self.plat)), value
            pa, pb = promote(current_kind, self.plat), promote(kind, self.plat)
            if operation in ("<<", ">>"):
                if b < 0 or b >= pa[0]:
                    raise UB("shift")
                value = self.wrap(a << b, pa, True) if operation == "<<" else a >> b
            else:
                common = convert(pa, pb)
                a, b = conv(a, common), conv(b, common)
                if operation in ("/", "%"):
                    if b == 0:
                        raise ZeroDivisionError
                    quotient = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
                    value = quotient if operation == "/" else a - quotient * b
                else:
                    value = {"+": a + b, "-": a - b, "*": a * b, "&": a & b, "|": a | b, "^": a ^ b}[operation]
                if operation in ("+", "-", "*"):
                    value = self.wrap(value, common, True)
        stored = conv(value, dest)
        member = self.member_of(target)
        if member is not None:
            # (a member of a union: the stores of the old variables it overlaps, with the union's new bits)
            name, which = member
            word, parts = self.unions[name]
            first, bits = halves.MEMBERS[word][which]
            mask = (1 << bits) - 1 << first
            whole = self.whole_of(name) & ~mask | stored << first & mask
            for var, (var_first, var_bits) in sorted(parts.items(), key=lambda each: each[1]):
                if var_first < first + bits and first < var_first + var_bits:
                    tag = "store~" if var in self.loose.names else "store"
                    self.outputs.append((tag, var, whole >> var_first & (1 << var_bits) - 1, (var_bits, False)))
            return stored, dest
        tag = "store~" if self.loose.place(target, self.typer) else "store"
        self.outputs.append((tag, strip(self.text[target.start:target.end]), stored, dest))
        return stored, dest


class Loose:
    """the places plain_casts declared narrower by the bits their reads take (OUT/read_bits.txt): what goes there is
    compared on the bits they keep"""

    def __init__(self):
        self.names, self.members, self.results, self.params = set(), set(), set(), set()
        self.function_params, self.locals = {}, {}
        self.own_result = False

    def for_function(self, function):
        """the same, with the locals and parameters of 'function' (a parsed function) as names"""
        found = Loose()
        found.members, found.results, found.params = self.members, self.results, self.params
        found.names = set(self.locals.get(function.name, ()))
        for place in self.function_params.get(function.name, ()):
            found.names.add(function.params[place][2])
        found.own_result = function.name in self.results
        return found

    def place(self, node, typer):
        while node.kind == "paren":
            node = node.kids[0]
        if node.kind == "id":
            return node.op in self.names
        if node.kind == "member":
            return (typer.struct_of(node.kids[0]), node.op) in self.members
        if node.kind == "call" and node.kids[0].kind == "id":
            return node.kids[0].op in self.results
        return False


def read_loose(path):
    """the Loose of a generation, its locals by function"""
    found = Loose()
    if path.exists():
        for line in path.read_text(encoding="ascii").splitlines():
            words = line.split()
            if words[0] == "local":
                found.locals.setdefault(words[1], set()).add(words[2])
            elif words[0] == "param":
                found.params.add((words[1], int(words[2])))
                found.function_params.setdefault(words[1], set()).add(int(words[2]))
            elif words[0] == "result":
                found.results.add(words[1])
            elif words[0] == "member":
                found.members.add((words[1], words[2]))
    return found


def is_int(kind):
    return isinstance(kind, tuple) and len(kind) == 2 and isinstance(kind[0], int) and isinstance(kind[1], bool)


def read_halves(path):
    """halves.py's unions of a generation (OUT/halves.txt): {function: {union: (word, {var: (first, bits)}, [entry
    var])}}"""
    found = {}
    if path.exists():
        for line in path.read_text(encoding="ascii").splitlines():
            function, name, word, *parts = line.split()
            held, entries = {}, []
            for part in parts:
                var, first, bits, came = part.split(":")
                held[var] = (int(first), int(bits))
                if came == "entry" or came == "param" and len(parts) > 1:
                    entries.append(var)
            found.setdefault(function, {})[name] = (word, held, entries)
    return found


def observe(evaluator, root, context, narrow_of, result_word, loose_init=False):
    """what the statement hands on"""
    value, kind = evaluator.value(root, narrow_of)
    where, word = context
    if where == "test":
        evaluator.outputs.append(("test", int(value != 0)))
    elif where in ("return", "init"):
        word = result_word if where == "return" else word
        target = evaluator.typer.declared(word) if isinstance(word, str) else None
        loose = loose_init if where == "init" else getattr(evaluator.loose, "own_result", False)
        if target is not None:
            evaluator.outputs.append((where + ("~" if loose else ""), conv(value, target), target))
        else:
            evaluator.outputs.append((where, value, kind))
    return evaluator.outputs


def pc_agrees(typer, text, world, params, loose, narrowed, root, context, function, key, new_out):
    """the old statement on the PC's int, on the same values, gives what the new one gives on the Z80's"""
    try:
        pc_out = observe(Evaluator(typer, text, world, params, [], False, loose, None, narrowed), root, context,
                         lambda node: None, function.returns.split()[-1], key[0] == "init" and key[1] in loose.names)
    except (LookupError, ZeroDivisionError, UB):
        return False
    # (the kinds differ by the int's width; the values are compared each converted to the new one's type)
    return len(pc_out) == len(new_out) and all(
        a[0] == b[0] and (conv(a[-2], b[-1]) == b[-2] if len(a) > 2 and isinstance(b[-1], tuple) else a == b)
        for a, b in zip(pc_out, new_out))


def same(old, new):
    """the new program's outputs agree with the old one's"""
    if len(old) != len(new):
        return False
    for a, b in zip(old, new):
        if a[0] != b[0]:
            return False
        if a[0] in ("store", "argument", "init", "return"):
            # (a narrowed place: the new value converted to the old type)
            if conv(b[-2], a[-1]) != a[-2]:
                return False
        elif a[0] in ("store~", "argument~", "init~", "return~"):
            # (a place narrowed by the bits its reads take: the old value cut to the bits the new one keeps)
            if conv(a[-2], b[-1]) != b[-2]:
                return False
        elif a[0] == "macro":
            if a[1:] != b[1:]:
                return False
        elif a != b:
            return False
    return True


def leaf_types(root, unit, params):
    """the types of the places a statement reads or writes, on both compilers"""
    found = []
    for node in root.walk():
        if node.kind in ("id", "member", "index", "call") or node.kind == "unary" and node.op == "*":
            found.append(tuple(typer.type(node) for typer in unit.typers))
            if node.kind == "call" and node.kids[0].kind == "id":
                found.append(str(params.get(node.kids[0].op)))
    return found


def statements(function):
    """[(key, root, context)]: the initialisers by the variable's name, the rest in order"""
    found, count = [], 0
    for root, context in roots(function.tree):
        if context[0] == "init":
            continue
        found.append((("statement", count), root, context))
        count += 1
    from object_pointers import flat
    for what, node in flat(function.tree):
        if what == "declaration":
            for stars, name, init, text in node[1]:
                if init is not None:
                    found.append((("init", name), init, ("init", None if stars else type_of_words(node[0]))))
    return found


def enums_written_out(out):
    """out itself, or (with an enums.h) a copy of it whose .c files have every name of enums.h written out as its
    define: the numbers by name worked out as numbers"""
    header = out / "enums.h"
    if not header.exists():
        return out
    import shutil
    import tempfile
    text = header.read_text(encoding="ascii")
    values = dict(re.findall(r"^#define\s+([A-Z][A-Z0-9_]*)\s+(\w+)", text, re.M))
    fields = dict(re.findall(r"^#define\s+([A-Z][A-Z0-9_]*)\(n\)\s+\(\(n\) \* (0x[0-9A-F]+u)\)", text, re.M))
    copy = Path(tempfile.mkdtemp(prefix="check_casts_"))
    for path in out.iterdir():
        if path.is_file():
            shutil.copy(path, copy / path.name)
    pattern = re.compile(r"\b(" + "|".join(sorted(values, key=len, reverse=True)) + r")\b") if values else None
    for path in copy.glob("*.c"):
        body = path.read_text(encoding="ascii")
        for name, unit in fields.items():
            body = re.sub(rf"\b{name}\((\d+)\)", lambda m: f"(({m.group(1)}) * {unit})", body)
        if pattern:
            body = pattern.sub(lambda m: values[m.group(1)], body)
        path.write_text(body, encoding="ascii", newline="\n")
    return copy


def main():
    args = sys.argv[1:]
    before, after = Path(args[0]), Path(args[1])
    samples = int(args[args.index("--samples") + 1]) if "--samples" in args else 200
    root = Path(__file__).resolve().parent.parent
    sides = []
    for out in (enums_written_out(before), enums_written_out(after)):
        paths = [path for path in sorted(out.glob("*.c")) if path.name not in ("ram.c", "ram_image.c")]
        results, params = signatures(paths)
        sides.append((Header(out, root), results, params, {path.name: parse_file(path) for path in paths}))
    (old_header, old_results, old_params, old_files), (new_header, new_results, new_params, new_files) = sides
    loose_all = read_loose(after / "read_bits.txt")
    halves_all = read_halves(after / "halves.txt")

    def check_file(name):
        problems, checked, skipped, fixed = [], 0, 0, []
        old_text, old_functions = old_files[name]
        new_text, new_functions = new_files[name]
        new_by_name = {function.name: function for function in new_functions}
        for old_function in old_functions:
            new_function = new_by_name[old_function.name]
            old_unit = Unit(old_function, old_header, old_results)
            new_unit = Unit(new_function, new_header, new_results)
            loose = loose_all.for_function(new_function)
            unions = {name: (word, held) for name, (word, held, _) in halves_all.get(new_function.name, {}).items()}
            held_vars = {var for _, held in unions.values() for var in held}
            narrowed = []
            for plat_index in range(len(PLATFORMS)):
                old_typer, new_typer = old_unit.typers[plat_index], new_unit.typers[plat_index]
                found = {}
                for name, word in new_typer.env.items():
                    old_word = old_typer.env.get(name)
                    if name in loose.names or not isinstance(word, str) or not isinstance(old_word, str):
                        continue
                    kind, old_kind = new_typer.declared(word), old_typer.declared(old_word)
                    if is_int(kind) and is_int(old_kind) and kind[0] < old_kind[0]:
                        found[name] = kind
                narrowed.append(found)
            # (the copies of the parameters into their unions, first of the new function's statements, are not the old
            # program's: the old reads the parameter where the new reads its member)
            entries = sum(len(each[2]) for each in halves_all.get(new_function.name, {}).values())
            copied_vars = {var for each in halves_all.get(new_function.name, {}).values() for var in each[2]}
            copies_at = None        # (where the copies into the unions are)
            new_statements, count = {}, 0
            for key, root, context in statements(new_function):
                if key[0] == "statement":
                    if entries:
                        entries -= 1
                        copies_at = root.start if copies_at is None else min(copies_at, root.start)
                        continue
                    key = ("statement", count)
                    count += 1
                new_statements[key] = (root, context)
            rng = random.Random(old_function.name)
            for key, old_root, old_context in statements(old_function):
                if key not in new_statements and key[0] == "init" and key[1] in held_vars:
                    continue        # (a variable now held in a union, which starts with its value)
                new_root, new_context = new_statements[key]
                if old_text[old_root.start:old_root.end] == new_text[new_root.start:new_root.end] \
                        and old_context == new_context \
                        and leaf_types(old_root, old_unit, old_params) == leaf_types(new_root, new_unit, new_params):
                    continue        # (the same text, and every place in it of the same type)
                checked += 1
                uncopied = copied_vars if copies_at is not None and new_root.start < copies_at else frozenset()
                for plat_index, plat in enumerate(PLATFORMS):
                    old_typer, new_typer = old_unit.typers[plat_index], new_unit.typers[plat_index]

                    for sample in range(samples):
                        world = World(random.Random(f"{old_function.name}{key}{plat}{sample}"))
                        try:
                            new_out = observe(Evaluator(new_typer, new_text, world, new_params, [], True, loose, unions, None, uncopied), new_root,
                                              new_context, lambda node: None, new_function.returns.split()[-1],
                                              key[0] == "init" and key[1] in loose.names)
                        except (LookupError, ZeroDivisionError):
                            skipped += 1
                            break
                        except UB as error:
                            try:
                                observe(Evaluator(old_typer, old_text, world, old_params, [], False, loose, None, narrowed[plat_index]), old_root, old_context,
                                        lambda node: None, old_function.returns.split()[-1],
                                        key[0] == "init" and key[1] in loose.names)
                            except UB:
                                continue
                            except (LookupError, ZeroDivisionError):
                                skipped += 1
                                break
                            problems.append((name, old_function.name, old_text[old_root.start:old_root.end],
                                             new_text[new_root.start:new_root.end], plat, f"new: {error}"))
                            break
                        try:
                            old_out = observe(Evaluator(old_typer, old_text, world, old_params, [], False, loose, None, narrowed[plat_index]), old_root,
                                              old_context, lambda node: None, old_function.returns.split()[-1],
                                              key[0] == "init" and key[1] in loose.names)
                        except (LookupError, ZeroDivisionError, UB):
                            continue
                        if not same(old_out, new_out):
                            if plat == 16 and pc_agrees(old_unit.typers[0], old_text, world, old_params, loose,
                                                        narrowed[0], old_root, old_context, old_function, key, new_out):
                                # (the old C gave the Z80 another value than the PC, ~0xFFFFu being 0 in a 16-bit int;
                                # the new gives both the PC's)
                                fixed.append((name, old_function.name))
                                break
                            problems.append((name, old_function.name, old_text[old_root.start:old_root.end],
                                             new_text[new_root.start:new_root.end], plat, f"{old_out} != {new_out}"))
                            break
        return problems, checked, skipped, fixed

    with ThreadPoolExecutor(16) as pool:
        done = list(pool.map(check_file, sorted(old_files)))
    problems = [each for found, _, _, _ in done for each in found]
    checked = sum(each[1] for each in done)
    skipped = sum(each[2] for each in done)
    fixed = [each for _, _, _, found in done for each in found]
    for name, function in fixed:
        print(f"{name} {function}: the old C differs on the Z80 from the PC; the new gives both the PC's value")
    for name, function, old, new, plat, why in problems:
        print(f"{name} {function} (int of {plat}):\n    before: {old}\n    after:  {new}\n    {why}")
    print(f"check_casts: {checked} statements that differ, {samples} samples on each compiler; {skipped} not worked out "
          f"(a type or an operation this does not know); {len(fixed)} where the old C was the PC's only; "
          f"{len(problems)} differences")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
