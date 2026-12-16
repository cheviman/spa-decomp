"""
Name:        check_casts.py
Description: the C before tools/plain_casts.py and after it, statement by statement, worked out with random values by
             C's own rules on both compilers (int of 32 bits, the PC's; of 16, a Z80's SDCC): every value a statement
             hands on must be the same
Version:     0.1.0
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

Exit 0 and a line of what was checked; else each difference (file, line, both texts, the values) and exit 1.
"""
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from object_pointers import parse_file  # noqa: E402
from plain_casts import (COMPARE, PLATFORMS, Header, Unit, convert, literal, promote, roots,  # noqa: E402
                         signatures, type_of_words)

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

    def __init__(self, typer, text, world, params, outputs, first):
        self.typer, self.text, self.world, self.params, self.outputs = typer, text, world, params, outputs
        self.first = first      # (the new program, worked out first: its places' values are what the old one reads)
        self.plat = typer.plat

    def kind_of(self, node):
        found = self.typer.type(node)
        if found is None:
            raise LookupError(self.text[node.start:node.end])
        return found

    def place(self, node, narrow):
        """the value of a variable, field, element, pointee or call: a value of its type; the old program's is the new
        one's converted to the old type ('narrow': the type of the place in the new program)"""
        kind = self.kind_of(node)
        key = strip(self.text[node.start:node.end])
        value = conv(self.world.raw(key), kind)
        if self.first:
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
        if kind in ("id", "member") or kind == "unary" and node.op == "*":
            return self.place(node, narrow_of(node))
        if kind == "index":
            index, index_kind = self.value(node.kids[1], narrow_of)
            self.outputs.append(("index", index))
            return self.place(node, narrow_of(node))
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
                    self.outputs.append(("argument", callee, place, conv(value, target), target))
                else:
                    self.outputs.append(("macro", callee, place, value, arg_kind))
            if self.typer.type(node) is None:
                return 0, (plat, True)
            return self.place(node, narrow_of(node))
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
                    if pa[1] and a < 0:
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

    def wrap(self, value, kind, overflow_is_ub):
        if kind[1] and overflow_is_ub and not in_type(value, kind):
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
        self.outputs.append(("store", strip(self.text[target.start:target.end]), stored, dest))
        return stored, dest


def observe(evaluator, root, context, narrow_of, result_word):
    """what the statement hands on"""
    value, kind = evaluator.value(root, narrow_of)
    where, word = context
    if where == "test":
        evaluator.outputs.append(("test", int(value != 0)))
    elif where in ("return", "init"):
        word = result_word if where == "return" else word
        target = evaluator.typer.declared(word) if isinstance(word, str) else None
        if target is not None:
            evaluator.outputs.append((where, conv(value, target), target))
        else:
            evaluator.outputs.append((where, value, kind))
    return evaluator.outputs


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


def main():
    args = sys.argv[1:]
    before, after = Path(args[0]), Path(args[1])
    samples = int(args[args.index("--samples") + 1]) if "--samples" in args else 200
    root = Path(__file__).resolve().parent.parent
    sides = []
    for out in (before, after):
        paths = [path for path in sorted(out.glob("*.c")) if path.name not in ("ram.c", "ram_image.c")]
        results, params = signatures(paths)
        sides.append((Header(out, root), results, params, {path.name: parse_file(path) for path in paths}))
    (old_header, old_results, old_params, old_files), (new_header, new_results, new_params, new_files) = sides

    def check_file(name):
        problems, checked, skipped = [], 0, 0
        old_text, old_functions = old_files[name]
        new_text, new_functions = new_files[name]
        new_by_name = {function.name: function for function in new_functions}
        for old_function in old_functions:
            new_function = new_by_name[old_function.name]
            old_unit = Unit(old_function, old_header, old_results)
            new_unit = Unit(new_function, new_header, new_results)
            new_statements = {key: (root, context) for key, root, context in statements(new_function)}
            rng = random.Random(old_function.name)
            for key, old_root, old_context in statements(old_function):
                new_root, new_context = new_statements[key]
                if old_text[old_root.start:old_root.end] == new_text[new_root.start:new_root.end] \
                        and old_context == new_context \
                        and leaf_types(old_root, old_unit, old_params) == leaf_types(new_root, new_unit, new_params):
                    continue        # (the same text, and every place in it of the same type)
                checked += 1
                for plat_index, plat in enumerate(PLATFORMS):
                    old_typer, new_typer = old_unit.typers[plat_index], new_unit.typers[plat_index]

                    for sample in range(samples):
                        world = World(random.Random(f"{old_function.name}{key}{plat}{sample}"))
                        try:
                            new_out = observe(Evaluator(new_typer, new_text, world, new_params, [], True), new_root,
                                              new_context, lambda node: None, new_function.returns.split()[-1])
                        except (LookupError, ZeroDivisionError):
                            skipped += 1
                            break
                        except UB as error:
                            try:
                                observe(Evaluator(old_typer, old_text, world, old_params, [], False), old_root, old_context,
                                        lambda node: None, old_function.returns.split()[-1])
                            except UB:
                                continue
                            except (LookupError, ZeroDivisionError):
                                skipped += 1
                                break
                            problems.append((name, old_function.name, old_text[old_root.start:old_root.end],
                                             new_text[new_root.start:new_root.end], plat, f"new: {error}"))
                            break
                        try:
                            old_out = observe(Evaluator(old_typer, old_text, world, old_params, [], False), old_root,
                                              old_context, lambda node: None, old_function.returns.split()[-1])
                        except (LookupError, ZeroDivisionError, UB):
                            continue
                        if not same(old_out, new_out):
                            problems.append((name, old_function.name, old_text[old_root.start:old_root.end],
                                             new_text[new_root.start:new_root.end], plat, f"{old_out} != {new_out}"))
                            break
        return problems, checked, skipped

    with ThreadPoolExecutor(16) as pool:
        done = list(pool.map(check_file, sorted(old_files)))
    problems = [each for found, _, _ in done for each in found]
    checked = sum(each for _, each, _ in done)
    skipped = sum(each for _, _, each in done)
    for name, function, old, new, plat, why in problems:
        print(f"{name} {function} (int of {plat}):\n    before: {old}\n    after:  {new}\n    {why}")
    print(f"check_casts: {checked} statements that differ, {samples} samples on each compiler; {skipped} not worked out "
          f"(a type or an operation this does not know); {len(problems)} differences")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
