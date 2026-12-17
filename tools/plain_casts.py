"""
Name:        plain_casts.py
Description: the last pass of the C's writer: the casts to a width that C's own conversions make say nothing go, on
             both compilers the C is for (the PC's, int of 32 bits, and a Z80's SDCC, int of 16)
Version:     0.1.0
Created:     16-12-2026
Modified:    16-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
tools/decompile_program.py calls apply(OUT) last of all, after the names and the form. A cast `(T)e` goes when the
program it leaves does the same on both compilers, which is proved by walking from the cast up to where its value ends:

  - VALUE: e's value fits T (it is not negative and has no more bits than an unsigned T has, or fits a signed one), so
    the cast changes only the type. Each operation above it whose type does not change gives the same; one whose type
    changes gives the same where the values make it so (a comparison of values that are not negative, a bitwise
    operation of such values, a sum that wraps in neither type).
  - LOW n: the cast cuts e to n bits, and nothing above it reads more than the low n bits: the operations whose low bits
    come from their operands' low bits (+ - * & | ^ ~ unary minus, the left side of <<) up to a cast to n bits or less,
    or to a variable, a field, an argument of the program's own function or a result of n bits or less, which C
    converts to its type as the cast did.

An operation whose operands change type may not overflow in its new type where that type is signed (C does not say
what an overflow gives): its value's bound is checked. Nothing goes in an argument of a macro or of the runtime (a port
has its own), in a test of a value cut to fewer bits than it has, or where a type is not known here. A cast of a number
is written as the number it gives (`(uint16_t)0x2200FFFEu` is `0xFFFEu`).

    py -I tools/plain_casts.py OUT       (what tools/decompile_program.py does last; prints what it did)
"""
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from object_pointers import Node, parse_file  # noqa: E402

# the two compilers: the bits of an int
PLATFORMS = (32, 16)
WIDTHS = {"uint8_t": (8, False), "int8_t": (8, True), "uint16_t": (16, False), "int16_t": (16, True),
          "uint32_t": (32, False), "int32_t": (32, True)}
# the types a value can be declared with, as (bits, signed) on the PC and on the Z80
NAMED = dict(WIDTHS)
NAMED.update({"bool": (1, False), "ObjRef": (16, False), "RomRef": (32, False), "char": (8, True)})
# the types a converted value may go into here (ObjRef and RomRef may be something else in a port)
DESTINATIONS = frozenset(WIDTHS) | {"RoutineRef"}
COMPARE = frozenset("== != < > <= >=".split())
LOW_OPS = frozenset("+ - * & | ^".split())
BITWISE = frozenset("& | ^".split())
COMPOUND = {"+=": "+", "-=": "-", "*=": "*", "&=": "&", "|=": "|", "^=": "^"}
PRIMARY = frozenset(("id", "num", "call", "member", "index", "paren"))
TYPE_WORDS = r"u?int(?:8|16|32)_t|ObjRef|RomRef|RoutineRef|bool"
# a join of a register's halves of which only the low 16 bits are read is written as its low half alone
JOINS_DROPPED = True
# SDCC on the Z80 works out a signed operation (+ - * unary minus, <<) with the instructions of the unsigned one and
# does not reason from an overflow (C leaves it undefined): measured on SDCC 4.5, 'g + 1 > g' of an int16_t is worked
# out, not folded, and '-g' is the code of '0u - u'. So there an overflow wraps, as the conversion to a narrower type
# does on both compilers; on the PC (an int of 32 bits) it stays something no change may bring in
Z80_WRAPS = True
# a value read as signed ((int16_t)x) is declared signed, at its width, where every read and write gives the same
SIGNS = True
# a value of which every read takes only the low bits of a narrower type is declared at that type, whatever its writes
# put in it (each is cut to those bits, as before by the reads)
LOW_READS = True
# and, after those, the storage of which only the low bits are read once what it goes on into keeps only them too
LOW_CHAINS = True
# the fields of the program's structs at the sign they are read with: a field every sign-sensitive read of which casts it
# to int<bits>_t is declared so, at the same width (the bytes it holds are the same; a write needs no check). Not a
# field the C by hand names, nor one of a struct the C's data tables are written in
FIELD_SIGNS = True
SIGNED_OF = {"uint8_t": "int8_t", "uint16_t": "int16_t", "uint32_t": "int32_t"}


def named(word, plat):
    """(bits, signed) of a type's name on a compiler"""
    if word == "RoutineRef":
        return (16, False) if plat == 16 else (32, False)
    if word == "int":
        return plat, True
    if word == "unsigned":
        return plat, False
    return NAMED.get(word)


def type_of_words(words):
    """the type the words of a declaration name: a name of NAMED, 'RoutineRef', ('ptr', struct) or None"""
    if "*" in words:
        found = re.search(r"struct (\w+)", words)
        return ("ptr", found.group(1) if found else None)
    if "struct" in words:
        found = re.search(r"struct (\w+)", words)
        return ("struct", found.group(1)) if found else None
    for word in words.split():
        if word in NAMED or word in ("RoutineRef", "int", "unsigned"):
            return word
    return None


def bound(kind):
    """(bits, negative) of the values a type holds"""
    bits, signed = kind
    return (bits - 1, True) if signed else (bits, False)


def fits(value, kind):
    if value is None or kind is None:
        return False
    bits, negative = value
    if kind[1]:
        return bits <= kind[0] - 1
    return not negative and bits <= kind[0]


def promote(kind, plat):
    if kind is None:
        return None
    bits, signed = kind
    if bits < plat or bits == plat and signed:
        return plat, True
    return kind


def convert(a, b):
    """the usual arithmetic conversions of two promoted types"""
    if a is None or b is None:
        return None
    if a == b:
        return a
    if a[1] == b[1]:
        return max(a, b)
    unsigned, signed = (a, b) if not a[1] else (b, a)
    return unsigned if unsigned[0] >= signed[0] else signed


def shifted_out(node, parents, bits):
    """True if 'node' is shifted right by 'bits' or more ('v >> 8' of a v of 8 bits): the value is 0 as before, but
    MSVC warns (C4333) of a shift past the type, so the variable keeps its width."""
    parent = parents.get(id(node))
    while parent is not None and parent[0].kind == "paren":
        node, parent = parent[0], parents.get(id(parent[0]))
    if parent is None or parent[0].kind != "binary" or parent[0].op != ">>" or parent[1] != 0:
        return False
    count = parent[0].kids[1]
    while count.kind == "paren":
        count = count.kids[0]
    return count.kind == "num" and literal(count.op, 32) is not None and literal(count.op, 32)[0] >= bits


def kept_part(node):
    """(kept, new, bits) of a partial write's value '(x & ~0xFFu) | e' (x's bits above the low 'bits' kept, e in
    those), else None"""
    if node.kind != "binary" or node.op != "|":
        return None
    left = node.kids[0]
    while left.kind == "paren":
        left = left.kids[0]
    if left.kind != "binary" or left.op != "&":
        return None
    mask = left.kids[1]
    while mask.kind == "paren":
        mask = mask.kids[0]
    if mask.kind == "unary" and mask.op == "~" and mask.kids[0].kind == "num" and literal(mask.kids[0].op, 32):
        value = ~literal(mask.kids[0].op, 32)[0] & 0xFFFFFFFF
    elif mask.kind == "num" and literal(mask.op, 32) is not None:
        value = literal(mask.op, 32)[0]
    else:
        return None
    # (the mask's low bits are 0: the value's low bits are e's)
    for bits in (16, 8):
        if value and value & ((1 << bits) - 1) == 0:
            return left.kids[0], node.kids[1], bits
    return None


def join_halves(node):
    """(hi, lo) of a join '(uint32_t)hi << 16 | lo' (by_part's of a register's halves), else None"""
    if node.kind != "binary" or node.op != "|":
        return None
    left = node.kids[0]
    while left.kind == "paren":
        left = left.kids[0]
    if left.kind != "binary" or left.op != "<<":
        return None
    amount = left.kids[1]
    if amount.kind != "num" or literal(amount.op, 32) is None or literal(amount.op, 32)[0] != 16:
        return None
    hi = left.kids[0]
    if hi.kind != "cast" or hi.op != "uint32_t":
        return None
    return hi, node.kids[1]


def partial_part(cast, parent):
    """True if 'cast' is the new part of a partial write, the right side of '(x & ~0xFFFFu) | (T)(x + d)': the cast
    says which part it is (the core's meter reads the write as one in place by it), so it stays."""
    if parent is None or parent[0].kind != "binary" or parent[0].op != "|" or parent[1] != 1:
        return False
    kept = parent[0].kids[0]
    while kept.kind == "paren":
        kept = kept.kids[0]
    if kept.kind != "binary" or kept.op != "&":
        return False
    mask = kept.kids[1]
    while mask.kind == "paren":
        mask = mask.kids[0]
    return mask.kind == "unary" and mask.op == "~" or mask.kind == "num" and mask.op.upper() in ("0XFFFFU", "0XFFFFFFU")


def literal(text, plat):
    """(value, (bits, signed)) of a number as C reads it on a compiler, or None"""
    if not text[:1].isdigit():
        return None
    digits = text.rstrip("uUlL")
    try:
        value = int(digits, 0)
    except ValueError:
        return None
    suffix = text[len(digits):].lower()
    hexa = digits.lower().startswith("0x") or len(digits) > 1 and digits.startswith("0")
    if "l" in suffix:
        kind = (32, "u" not in suffix and value <= 0x7FFFFFFF)
    elif "u" in suffix:
        kind = (plat, False) if value < 1 << plat else (32, False)
    elif value < 1 << (plat - 1):
        kind = (plat, True)
    elif hexa and value < 1 << plat:
        kind = (plat, False)
    elif value <= 0x7FFFFFFF:
        kind = (32, True)
    elif hexa and value <= 0xFFFFFFFF:
        kind = (32, False)
    else:
        return None
    return value, kind


class Header:
    """the types of what the functions name and do not declare: fields, globals, macros, the runtime's functions"""

    def __init__(self, out, root):
        self.structs = defaultdict(lambda: defaultdict(set))    # struct -> field -> {type}
        self.nested = {}        # "Struct.member" (a named struct or union inside one) -> field -> {type}
        self.fields = defaultdict(set)      # field -> {type} in any struct
        self.globals = {}       # name -> type
        self.macros = {}        # a macro or a runtime function -> its result's type
        self.struct_macros = {}     # a macro that gives a pointer to a struct -> the struct
        self.params = {}        # a function of the program -> [type of each parameter]
        self.member_types = {}  # (struct, member) -> the type it is being tried at (Global)
        texts = [(out / "program.h").read_text(encoding="ascii")]
        texts += [path.read_text(encoding="ascii") for path in sorted(out.glob("*.h")) if path.name != "program.h"]
        texts += [path.read_text(encoding="utf-8", errors="replace")
                  for path in sorted((root / "tools/console/ngp/runtime/include").rglob("*.h"))]
        for text in texts:
            self.read(text)
        for bits in (8, 16, 32):
            for name in ("ROM_AT", "ref_read", "rom_at", "RAM", "DATA", "TABLE", "AT", "data", "ngp_read"):
                self.macros.setdefault(f"{name}{bits}", f"uint{bits}_t")
                self.macros.setdefault(f"{name}{bits}S", f"int{bits}_t")
            # (ref.h's values of the data at a reference, at their width: tools/ref_values.py)
            self.macros.setdefault(f"ref_u{bits}", f"uint{bits}_t")
            self.macros.setdefault(f"ref_s{bits}", f"int{bits}_t")
        self.struct_macros.update({"OBJECT": "Object", "obj_from_ref": "Object"})

    def read(self, text):
        levels = []         # the structs and unions being read, outermost first: [name or None, {field: {type}}]
        pending = None      # a struct's name, its "{" on the next line
        for line in text.splitlines():
            stripped = line.strip()
            if pending is not None:
                if stripped == "{":
                    levels.append([pending, defaultdict(set)])
                    pending = None
                    continue
                pending = None
            if not levels:
                found = re.match(r"(?:typedef )?(?:struct|union) (\w+)\s*(\{)?\s*$", stripped)
                if found:
                    if found.group(2):
                        levels.append([found.group(1), defaultdict(set)])
                    else:
                        pending = found.group(1)
                    continue
            if levels:
                fields = levels[-1][1]
                if stripped == "{" and levels[-1][2:] == ["waiting"]:
                    levels[-1].pop()
                    continue
                if re.match(r"(?:struct|union)(?: \w+)?\s*\{?$", stripped):
                    levels.append([None, defaultdict(set)] + ([] if "{" in stripped else ["waiting"]))
                    continue
                for found in re.finditer(r"\b(" + TYPE_WORDS + r")\s+(\w+)\s*(?:\[[^\]]*\]\s*)*(?=[;,])", line):
                    fields[found.group(2)].add(found.group(1))
                for found in re.finditer(r"\*\s*(\w+)\s*(?:\[[^\]]*\]\s*)*;", line):
                    fields[found.group(1)].add("ptr")
                for found in re.finditer(r"\b(?:struct|union) \w+\s+(\w+)\s*(?:\[[^\]]*\]\s*)*;", line):
                    fields[found.group(1)].add("aggregate")
                if stripped.startswith("}"):
                    found = re.match(r"\}\s*(\w+)?", stripped)
                    name = found.group(1) if found else None
                    level = levels.pop()
                    if levels:
                        parent = levels[-1][1]
                        for field, kinds in level[1].items():
                            parent[field] |= kinds
                        if name:
                            parent[name].add("aggregate")
                            level[0] = name
                            # (a named member's own fields: X.name)
                            path = ".".join(each[0] for each in levels if each[0]) + "." + name
                            self.nested[path] = level[1]
                    else:
                        self.structs[level[0]] = level[1]
                        for field, kinds in level[1].items():
                            self.fields[field] |= kinds
                continue
            if found := re.match(r"extern (?:const )?(?:volatile )?(" + TYPE_WORDS + r") ([^;(]*);", stripped):
                for part in found.group(2).split(","):
                    self.globals[part.split("[")[0].strip()] = found.group(1)
            elif found := re.match(r"extern (?:const )?(?:struct (\w+)|\w+) \*\s*(\w+)", stripped):
                self.globals[found.group(2)] = ("ptr", found.group(1))
            elif found := re.match(r"#define (\w+) \(?\(?(RAM|AT)(8|16|32)(S?)\(", stripped):
                self.globals[found.group(1)] = f"{'' if found.group(4) else 'u'}int{found.group(3)}_t"
            elif found := re.match(r"#define (\w+) \(?\*\s*\(\s*(?:const |volatile )*(u?int(?:8|16|32)_t) \*\)", stripped):
                self.globals[found.group(1)] = found.group(2)
            elif found := re.match(r"#define (\w+)\([^)]*\)\s+\(\((?:const )?struct (\w+) \*\)", stripped):
                self.struct_macros[found.group(1)] = found.group(2)
            elif found := re.match(r"(?:static inline |extern )?(?:const )?(" + TYPE_WORDS + r")\s+(\w+)\(", stripped):
                self.macros.setdefault(found.group(2), found.group(1))
            elif found := re.match(r"(?:static inline )?(?:const )?struct (\w+)\s*\*\s*(\w+)\(", stripped):
                self.struct_macros.setdefault(found.group(2), found.group(1))


class Typer:
    """the types and the values' bounds of a function's expressions, on one compiler"""

    def __init__(self, header, env, results, plat):
        self.header, self.env, self.results, self.plat = header, env, results, plat

    def declared(self, word):
        if word is None or isinstance(word, tuple):
            return None
        return named(word, self.plat)

    def struct_of(self, node):
        """the struct a pointer or a struct expression is, or None"""
        while node.kind == "paren":
            node = node.kids[0]
        if node.kind == "id":
            found = self.env.get(node.op, self.header.globals.get(node.op))
            if node.op == "self":
                return "Object"
            return found[1] if isinstance(found, tuple) else None
        if node.kind == "call" and node.kids[0].kind == "id":
            return self.header.struct_macros.get(node.kids[0].op)
        if node.kind == "unary" and node.op == "*":
            return self.struct_of(node.kids[0])
        if node.kind == "member":
            # (a named struct or union inside one: its own fields; else the one it is in, flattened)
            outer = self.struct_of(node.kids[0])
            if outer is not None and f"{outer}.{node.op}" in self.header.nested:
                return f"{outer}.{node.op}"
            return outer
        if node.kind == "index":
            return self.struct_of(node.kids[0])
        if node.kind == "cast":
            found = re.search(r"struct (\w+)", node.op)
            return found.group(1) if found else None
        return None

    def member_word(self, node, original=False):
        struct = self.struct_of(node.kids[0])
        if not original and (struct, node.op) in self.header.member_types:
            return self.header.member_types[struct, node.op]
        fields = self.header.nested.get(struct) if struct is not None and "." in struct else self.header.structs.get(struct)
        kinds = fields.get(node.op) if fields is not None else None
        if not kinds:
            kinds = self.header.fields.get(node.op)
        if kinds and len(kinds) == 1:
            return next(iter(kinds))
        return None

    def word_of(self, node):
        """the declared type of a variable, a field, an element, a pointee, a call's result: a name or None"""
        kind = node.kind
        if kind == "paren":
            return self.word_of(node.kids[0])
        if kind == "id":
            if node.op in self.env:
                return self.env[node.op]
            return self.header.globals.get(node.op)
        if kind == "member":
            return self.member_word(node)
        if kind == "index":
            base = node.kids[0]
            if base.kind == "id":
                found = self.env.get(base.op, self.header.globals.get(base.op))
                if isinstance(found, tuple) and found[0] == "array":
                    return found[1]
                if found in NAMED and base.op not in self.env:
                    return found
                if isinstance(found, tuple) and found[0] == "ptr" and found[1] is None:
                    return None
            if base.kind == "member":
                return self.member_word(base)
            return None
        if kind == "unary" and node.op == "*":
            inner = node.kids[0]
            if inner.kind == "id" and isinstance(self.env.get(inner.op), tuple) and self.env[inner.op][0] == "pointee":
                return self.env[inner.op][1]
            return None
        if kind == "call" and node.kids[0].kind == "id":
            name = node.kids[0].op
            if name in self.results:
                return self.results[name]
            return self.header.macros.get(name)
        return None

    def type(self, node):
        """(bits, signed) of the value of 'node' as C has it on this compiler (an operation's after its conversions); None
        if not known or not a number"""
        kind = node.kind
        plat = self.plat
        if kind == "paren":
            return self.type(node.kids[0])
        if kind == "num":
            found = literal(node.op, plat)
            return found[1] if found else None
        if kind == "cast":
            found = type_of_words(node.op)
            return self.declared(found)
        if kind in ("id", "member", "index", "call") or kind == "unary" and node.op == "*":
            if kind == "id" and node.op in ("true", "false"):
                return 1, False
            return self.declared(self.word_of(node))
        if kind == "unary":
            if node.op == "!":
                return plat, True
            if node.op in ("-", "~", "+"):
                return promote(self.type(node.kids[0]), plat)
            return None
        if kind == "step":
            return self.type(node.kids[0])
        if kind == "binary":
            if node.op in COMPARE or node.op in ("&&", "||"):
                return plat, True
            left, right = (promote(self.type(kid), plat) for kid in node.kids)
            if node.op in ("<<", ">>"):
                return left if right is not None else None
            return convert(left, right)
        if kind == "choose":
            return convert(promote(self.type(node.kids[1]), plat), promote(self.type(node.kids[2]), plat))
        if kind == "assign":
            return self.type(node.kids[0])
        return None

    def constant(self, node):
        while node.kind == "paren":
            node = node.kids[0]
        if node.kind == "num":
            found = literal(node.op, self.plat)
            return found[0] if found else None
        return None

    def raw(self, node):
        """(bits, negative) of the values 'node' takes before its type wraps them; None if not known"""
        kind = node.kind
        if kind == "paren":
            return self.value(node.kids[0])
        if kind == "num":
            found = literal(node.op, self.plat)
            return (found[0].bit_length(), False) if found else None
        if kind == "cast":
            inner = self.value(node.kids[0])
            kind_of = self.type(node)
            if kind_of is None:
                return None
            return inner if fits(inner, kind_of) else bound(kind_of)
        if kind == "binary":
            op = node.op
            if op in COMPARE or op in ("&&", "||"):
                return 1, False
            a, b = (self.value(kid) for kid in node.kids)
            if op == "&":
                nonneg = [each[0] for each in (a, b) if each is not None and not each[1]]
                if nonneg:
                    return min(nonneg), False
                return None
            if a is None or b is None:
                return None
            if op in ("|", "^"):
                return max(a[0], b[0]), a[1] or b[1]
            if op == "+":
                return max(a[0], b[0]) + 1, a[1] or b[1]
            if op == "-":
                return max(a[0], b[0]) + 1, True
            if op == "*":
                return a[0] + b[0], a[1] or b[1]
            if op in ("/", "%"):
                return a[0], a[1] or b[1]
            amount = self.constant(node.kids[1])
            if amount is None:
                return None
            if op == "<<":
                return a[0] + amount, a[1]
            if op == ">>":
                return max(a[0] - amount, 0), a[1]
            return None
        if kind == "unary":
            a = self.value(node.kids[0])
            if node.op == "!":
                return 1, False
            if a is None:
                return None
            if node.op == "-":
                return a[0] + 1, True
            if node.op == "+":
                return a
            return None     # (~: as wide as its type)
        if kind == "choose":
            a, b = self.value(node.kids[1]), self.value(node.kids[2])
            if a is None or b is None:
                return None
            return max(a[0], b[0]), a[1] or b[1]
        kind_of = self.type(node)
        return bound(kind_of) if kind_of is not None else None

    def value(self, node):
        """(bits, negative) of the values 'node' takes as C works it out: what raw() says where it fits the type, the
        type's own bound where it may wrap"""
        kind_of = self.type(node)
        if kind_of is None:
            return None
        found = self.raw(node)
        if found is not None and fits(found, kind_of):
            return found
        return bound(kind_of)


class Unit:
    """a function: its names' types and the statements' expressions"""

    def __init__(self, function, header, results):
        self.function = function
        env = {}
        for words, stars, name in function.params:
            if stars:
                found = type_of_words(words)
                env[name] = ("pointee", found) if found in NAMED or found == "RoutineRef" else type_of_words(words + " *")
            else:
                env[name] = type_of_words(words)
        for what, node in function.body:
            if what == "declaration":
                words = node[0]
                for stars, name, init, text in node[1]:
                    if stars:
                        env[name] = type_of_words(words + " *")
                    elif "[" in text.split("=")[0]:
                        env[name] = ("array", type_of_words(words))
                    else:
                        env[name] = type_of_words(words)
        self.env = env
        self.orig_env = dict(env)       # (the types as written: what the old program converted to)
        self.result = type_of_words(function.returns) if function.returns.split()[-1:] != ["void"] else None
        self.typers = [Typer(header, env, results, plat) for plat in PLATFORMS]


class Pass:
    def __init__(self, header, results, params):
        self.header, self.results, self.params = header, results, params
        # (the types as written, before Global tries others: a value put somewhere is the same where the old program's,
        # converted to the type it had, is the new one's converted to that type)
        self.params_original = {name: list(each) for name, each in params.items()}
        self.results_original = dict(results)
        # (Global's second round: the storage being tried by the bits their reads take, each with the type it is tried
        # at, and the storage each place written by an assignment is; a value going there needs only those bits)
        self.chain, self.dest_key = {}, {}

    def original_word(self, node, typer, unit):
        """the type a place was declared with in the C before this pass"""
        while node.kind == "paren":
            node = node.kids[0]
        if node.kind == "id" and node.op in unit.orig_env:
            return unit.orig_env[node.op]
        if node.kind == "member":
            return typer.member_word(node, original=True)
        return typer.word_of(node)

    def file(self, path):
        text, functions = parse_file(path)
        edits, counts = [], Counter()
        for function in functions:
            unit = Unit(function, self.header, self.results)
            heads = {id(node) for node in switch_heads(function.tree)}
            for root, context in roots(function.tree):
                if id(root) in heads:
                    # (a switch's value is written as its default's stop writes it: ngp_invalid_jump(value + base))
                    continue
                if root.kind == "call" and root.kids[0].kind == "id" and root.kids[0].op == "ngp_invalid_jump":
                    # (and the stop as the switch's value: check_code_targets reads the two together. Kept when the base
                    # is a number; since round 7 it may be routine_address(X_ROUTINE), which the pass took apart)
                    continue
                parents = {}
                self.visit(root, None, unit, context, parents, edits, counts, text)
        return text, edits, counts

    def visit(self, node, parent, unit, context, parents, edits, counts, text):
        parents[id(node)] = parent
        if JOINS_DROPPED and join_halves(node) is not None:
            replaced = self.try_join(node, unit, context, parents, edits, counts)
            if replaced is not None:
                node = replaced
        if JOINS_DROPPED and kept_part(node) is not None:
            replaced = self.try_join(node, unit, context, parents, edits, counts, kept_part(node))
            if replaced is not None:
                node = replaced
        if SIGNS and node.kind == "binary" and node.op == "-" and node.kids[0].kind == "num" \
                and literal(node.kids[0].op, 32) is not None and literal(node.kids[0].op, 32)[0] == 0:
            replaced = self.try_negate(node, unit, context, parents, edits, counts)
            if replaced is not None:
                node = replaced
        while node.kind == "cast" and node.op in WIDTHS:
            replaced = self.try_drop(node, unit, context, parents, edits, counts, text)
            if replaced is None:
                break
            node = replaced
        for place, kid in enumerate(node.kids):
            self.visit(kid, (node, place), unit, context, parents, edits, counts, text)

    def try_drop(self, cast, unit, context, parents, edits, counts, text):
        inner = cast.kids[0]
        folded = None
        target = WIDTHS[cast.op]
        if not target[1]:
            number = inner
            while number.kind == "paren":
                number = number.kids[0]
            if number.kind == "num" and literal(number.op, 32) is not None:
                value = literal(number.op, 32)[0] % (1 << target[0])
                written = f"0x{value:X}u" if number.op.lower().startswith("0x") or value > 9 else f"{value}u"
                folded = Node("num", cast.start, cast.end, written)
        new = folded if folded is not None else inner
        parent = parents.get(id(cast))
        if folded is None and partial_part(cast, parent):
            return None
        # (the expression without the cast, in the tree: then each compiler's walk up from it)
        loose = parent is None or parent[0].kind in ("paren", "call") and parent[1] >= (1 if parent[0].kind == "call" else 0) \
            or parent[0].kind == "index" and parent[1] == 1 or parent[0].kind == "assign" and parent[1] == 1
        strip = folded is None and inner.kind == "paren" and (loose or inner.kids[0].kind in PRIMARY)
        placed = new.kids[0] if strip else new
        self.replace(cast, placed, parent, parents)
        if all(self.holds(cast, placed, typer, unit, context, parents) for typer in unit.typers):
            if folded is not None:
                edits.append((cast.start, cast.end, folded.op))
                counts["numbers cut"] += 1
            else:
                edits.append((cast.start, inner.start, ""))
                if strip:
                    edits.append((inner.start, inner.start + 1, ""))
                    edits.append((inner.end - 1, inner.end, ""))
                counts["casts dropped"] += 1
            if parent is not None and parent[0].kind == "paren" and placed.kind in PRIMARY:
                # (the parentheses the cast had round it say nothing now: (x))
                edits.append((parent[0].start, parent[0].start + 1, ""))
                edits.append((parent[0].end - 1, parent[0].end, ""))
            return placed
        self.replace(placed, cast, parent, parents)
        return None

    def try_join(self, join, unit, context, parents, edits, counts, partial=None):
        """'(uint32_t)hi << 16 | lo' where only its low 16 bits are read (a 16-bit place, a cut, a compound write of
        16 bits): lo alone, whose low 16 bits are the join's. So too a partial write's value '(x & ~0xFFu) | e' where
        only the low 8 bits are read, of an e of 8 bits: e"""
        if partial is not None:
            hi, lo, bits = partial
        else:
            (hi, lo), bits = join_halves(join), 16
        if any(each.kind in ("assign", "step", "call") for each in hi.walk()):
            return None
        for typer in unit.typers:
            kind_of = typer.type(lo)
            value = typer.value(lo)
            if kind_of is None or kind_of[0] > bits and not fits(value, (bits, False)):
                return None
        parent = parents.get(id(join))
        loose = parent is None or parent[0].kind in ("paren", "call") and parent[1] >= (1 if parent[0].kind == "call" else 0) \
            or parent[0].kind == "assign" and parent[1] == 1
        strip = lo.kind == "paren" and (loose or lo.kids[0].kind in PRIMARY)
        placed = lo.kids[0] if strip else lo
        self.replace(join, placed, parent, parents)
        if all(typer.type(placed) is not None and any(each.kind in ("id", "call") for each in placed.walk())
               and self.walk(placed, parent, typer.type(join) if partial else (32, False), ("low", bits), typer,
                             unit, context, parents)
               for typer in unit.typers):
            edits.append((join.start, lo.start, ""))
            edits.append((lo.end, join.end, ""))
            if strip:
                edits.append((lo.start, lo.start + 1, ""))
                edits.append((lo.end - 1, lo.end, ""))
            if parent is not None and parent[0].kind == "paren" and placed.kind in PRIMARY:
                edits.append((parent[0].start, parent[0].start + 1, ""))
                edits.append((parent[0].end - 1, parent[0].end, ""))
            counts["partial writes of what only those bits are read of" if partial else "joins cut to their low half"] += 1
            return placed
        self.replace(placed, join, parent, parents)
        return None

    def try_negate(self, node, unit, context, parents, edits, counts):
        """'0u - e' as '-e' where the bits read of it are the same: C's unsigned subtraction from 0 is the negation"""
        operand = node.kids[1]
        if not (operand.kind in PRIMARY or operand.kind == "cast" or operand.kind == "unary" and operand.op in ("*", "~")):
            return None
        old_types = [typer.type(node) for typer in unit.typers]
        placed = Node("unary", node.start, node.end, "-", [operand])
        parent = parents.get(id(node))
        self.replace(node, placed, parent, parents)
        parents[id(operand)] = (placed, 0)
        if all(old is not None and typer.type(placed) is not None and self.no_overflow(placed, typer)
               and self.walk(placed, parent, old, ("low", 32), typer, unit, context, parents)
               for typer, old in zip(unit.typers, old_types)):
            edits.append((node.start, operand.start, "-"))
            counts["subtractions from 0 written as negations"] += 1
            return placed
        self.replace(placed, node, parent, parents)
        parents[id(operand)] = (node, 1)
        return None

    def replace(self, old, new, parent, parents):
        parents[id(new)] = parent
        if parent is not None:
            parent[0].kids[parent[1]] = new
        else:
            self.root_swap = (old, new)

    def holds(self, cast, placed, typer, unit, context, parents):
        """the program is the same on this compiler with 'placed' where 'cast' was"""
        target = typer.declared(type_of_words(cast.op))
        value = typer.value(placed)
        if value is None:
            return False
        if typer.type(placed) is None:
            return False
        state = ("value", None) if fits(value, target) else ("low", target[0])
        if state[0] == "low" and not any(each.kind == "id" or each.kind == "call" for each in placed.walk()):
            return False
        return self.walk(placed, parents.get(id(cast)), target, state, typer, unit, context, parents)

    def walk(self, placed, parent, old_type, state, typer, unit, context, parents):
        """from 'placed' (of type old_type before) up to where its value ends: the program the same on this compiler"""
        child = placed
        while parent is not None:
            node, place = parent
            if node.kind == "paren":
                child, parent = node, parents.get(id(node))
                continue
            before = state
            state = self.step(node, place, child, old_type, state, typer, unit)
            if state is None:
                self.why = (before[0], node.kind, node.op if isinstance(node.op, str) else "", place)
                return False
            if state == "done":
                return True
            old_type = self.old_type_of(node, place, old_type, typer)
            child, parent = node, parents.get(id(node))
        self.why = (state[0], "end", context[0], 0)
        return self.end(state, context, typer, unit)

    def old_type_of(self, node, place, old_child, typer):
        """the type 'node' had with its child at 'place' of type old_child (the cast's) instead of what it has now"""
        plat = typer.plat
        kind = node.kind
        if kind == "binary":
            if node.op in COMPARE or node.op in ("&&", "||"):
                return plat, True
            kinds = [promote(typer.type(kid), plat) for kid in node.kids]
            kinds[place] = promote(old_child, plat)
            if node.op in ("<<", ">>"):
                return kinds[0] if kinds[1] is not None else None
            return convert(*kinds)
        if kind == "unary":
            if node.op == "!":
                return plat, True
            return promote(old_child, plat)
        if kind == "choose":
            kinds = [None, promote(typer.type(node.kids[1]), plat), promote(typer.type(node.kids[2]), plat)]
            if place:
                kinds[place] = promote(old_child, plat)
            return convert(kinds[1], kinds[2])
        if kind == "cast":
            return typer.type(node)
        return typer.type(node)

    def shift_fits(self, node, typer):
        """a shift by a constant smaller than the bits of its left side's type as it is now"""
        amount = typer.constant(node.kids[1])
        kind_of = typer.type(node)
        return amount is not None and kind_of is not None and amount < kind_of[0]

    def no_overflow(self, node, typer):
        """an arithmetic 'node' cannot overflow a signed type as it is now (on the Z80 an overflow wraps: Z80_WRAPS)"""
        kind_of = typer.type(node)
        if kind_of is None:
            return False
        if not kind_of[1] or Z80_WRAPS and typer.plat == 16:
            return True
        if node.kind == "binary" and node.op == "<<":
            left = typer.value(node.kids[0])
            amount = typer.constant(node.kids[1])
            return left is not None and amount is not None and not left[1] and left[0] + amount <= kind_of[0] - 1
        return fits(typer.raw(node), kind_of)

    def step(self, node, place, child, old_child, state, typer, unit):
        """the state past 'node', whose kid at 'place' (child) changed from type old_child: a state, 'done' (the
        program is the same) or None (it may not be)"""
        what, bits = state
        kind = node.kind
        new_type = typer.type(node)
        old_type = self.old_type_of(node, place, old_child, typer)
        if kind == "call":
            return "done" if self.argument(node, place, bits if what == "low" else None, typer) else None
        if new_type is None or old_type is None:
            return None
        if what == "value":
            if kind == "cast":
                return "done"
            if kind == "binary" and node.op in COMPARE:
                # (a comparison's type is int either way: what tells is the type both sides are converted to)
                kinds = [promote(typer.type(kid), typer.plat) for kid in node.kids]
                common_new = convert(*kinds)
                kinds[place] = promote(old_child, typer.plat)
                if common_new is not None and common_new == convert(*kinds):
                    return "done"
            elif new_type == old_type and kind != "call" and kind != "assign":
                return "done"
            if kind == "binary":
                op = node.op
                if op in ("&&", "||"):
                    return "done"
                if op in COMPARE:
                    a, b = (typer.value(kid) for kid in node.kids)
                    if a is not None and b is not None and not a[1] and not b[1]:
                        return "done"
                    kinds = [promote(typer.type(kid), typer.plat) for kid in node.kids]
                    common_new = convert(*kinds)
                    kinds[place] = promote(old_child, typer.plat)
                    common_old = convert(*kinds)
                    if common_new and common_old and common_new[1] and common_old[1] \
                            and all(fits(each, common_new) and fits(each, common_old) for each in (a, b)):
                        return "done"
                    return None
                if op in BITWISE:
                    a, b = (typer.value(kid) for kid in node.kids)
                    if a is not None and b is not None and not a[1] and not b[1]:
                        return ("value", None)
                    return ("low", min(new_type[0], old_type[0]))
                if op in ("<<", ">>") and place == 0 and not self.shift_fits(node, typer):
                    return None
                if op in ("+", "-", "*", "<<"):
                    if op == "<<" and place == 1:
                        return "done" if new_type == old_type else None
                    raw = typer.raw(node)
                    if fits(raw, new_type) and fits(raw, old_type):
                        return ("value", None)
                    if self.no_overflow(node, typer):
                        return ("low", min(new_type[0], old_type[0]))
                    return None
                if op == ">>":
                    if place == 1:
                        return "done" if new_type == old_type else None
                    a = typer.value(node.kids[0])
                    if a is not None and not a[1]:
                        return ("value", None)
                    return None
                if op in ("/", "%"):
                    a, b = (typer.value(kid) for kid in node.kids)
                    if a is not None and b is not None and not a[1] and not b[1]:
                        return ("value", None)
                    return None
                return None
            if kind == "unary":
                if node.op == "!":
                    return "done"
                if node.op == "~":
                    return ("low", min(new_type[0], old_type[0]))
                if node.op in ("-", "+"):
                    raw = typer.raw(node)
                    if fits(raw, new_type) and fits(raw, old_type):
                        return ("value", None)
                    if self.no_overflow(node, typer):
                        return ("low", min(new_type[0], old_type[0]))
                return None
            if kind == "choose":
                if place == 0:
                    return "done"
                other = typer.value(node.kids[3 - place])
                if fits(other, new_type) and fits(other, old_type):
                    return ("value", None)
                return None
            if kind == "index":
                return "done" if place == 1 else None
            if kind == "call":
                return "done" if self.argument(node, place, None, typer) else None
            if kind == "assign":
                return self.assigned(node, place, state, typer, old_child, unit)
            return None
        # ("low", bits): only the low 'bits' of child are the same; of an operation worked out in fewer bits now (a
        # Z80's int), only those
        state = ("low", min(bits, new_type[0]))
        if kind == "cast":
            target = typer.type(node)
            if node.op in WIDTHS and target is not None and target[0] <= bits:
                return "done"
            return None
        if kind == "binary":
            op = node.op
            if op in BITWISE:
                return state
            if op in ("==", "!=") and self.equal_low(node, place, child, old_child, bits, typer):
                return ("value", None)
            if op == "<<" and place == 0 and not self.shift_fits(node, typer):
                return None
            if op in ("+", "-", "*") or op == "<<" and place == 0:
                return state if self.no_overflow(node, typer) else None
            return None
        if kind == "unary":
            if node.op == "~":
                return state
            if node.op in ("-", "+"):
                return state if self.no_overflow(node, typer) else None
            return None
        if kind == "call":
            return "done" if self.argument(node, place, bits, typer) else None
        if kind == "assign":
            return self.assigned(node, place, state, typer, old_child, unit)
        return None

    def equal_low(self, node, place, child, old_child, bits, typer):
        """'child == c' (or !=) of a number c from 0 to 2**(bits-1) - 1, where only the low 'bits' of child are the same
        and child is a value of 'bits' bits in both programs (signed or not): each side equals c just when its low bits
        do, a negative value never does"""
        other = typer.constant(node.kids[1 - place])
        if other is None or not 0 <= other < 1 << (bits - 1) or old_child is None or old_child[0] > bits:
            return False
        value = typer.value(child)
        return value is not None and (fits(value, (bits, True)) or fits(value, (bits, False)))

    def argument(self, node, place, bits, typer):
        """an argument of the program's own function, which converts it to its parameter's type (that type's bits no
        more than 'bits', where only those are the same)"""
        callee = node.kids[0]
        if place == 0 or callee.kind != "id" or callee.op not in self.params:
            return False
        chained = self.chain.get(("param", callee.op, place - 1))
        if chained is not None and bits is not None and NAMED[chained][0] <= bits:
            return True
        params = self.params[callee.op]
        if place - 1 >= len(params):
            return False
        word = params[place - 1]
        original = self.params_original.get(callee.op, params)[place - 1]
        if word not in DESTINATIONS or original not in DESTINATIONS:
            return False
        return bits is None or named(original, typer.plat)[0] <= bits

    def assigned(self, node, place, state, typer, old_child, unit):
        if place != 1:
            return None
        chained = self.chain.get(self.dest_key.get(id(node.kids[0])))
        if chained is not None and node.op == "=" and state[0] == "low" and NAMED[chained][0] <= state[1]:
            return "done"
        word = self.original_word(node.kids[0], typer, unit)
        if word not in DESTINATIONS or typer.word_of(node.kids[0]) not in DESTINATIONS:
            return None
        dest = named(word, typer.plat)
        what, bits = state
        if node.op == "=":
            return "done" if what == "value" or dest[0] <= bits else None
        if node.op in COMPOUND:
            # (x op= e is x = x op e: the operation in the types it has now, then the conversion to x's)
            operation = Node("binary", node.start, node.end, COMPOUND[node.op], node.kids)
            if not self.no_overflow(operation, typer):
                return None
            operation_type = typer.type(operation)
            if operation_type is None:
                return None
            if what == "low":
                bits = min(bits, operation_type[0])
            if what == "value":
                new_type = typer.type(operation)
                old_type = self.old_type_of(operation, 1, old_child, typer)
                return "done" if new_type is not None and old_type is not None \
                    and dest[0] <= min(new_type[0], old_type[0]) else None
            return "done" if dest[0] <= bits else None
        if node.op in ("<<=", ">>=") and what == "value":
            return "done"
        return None

    def end(self, state, context, typer, unit):
        what, bits = state
        where, word = context
        if where == "expression":
            return True
        if where == "test":
            return what == "value"
        if where == "return":
            chained = self.chain.get(("result", unit.function.name))
            if chained is not None and what == "low" and NAMED[chained][0] <= bits:
                return True
            word = self.results_original.get(unit.function.name)
        if where in ("return", "init"):
            if word not in DESTINATIONS:
                return False
            return what == "value" or named(word, typer.plat)[0] <= bits
        return False


NARROWER = {"uint32_t": ("int8_t", "uint8_t", "int16_t", "uint16_t", "int32_t"),
            "int32_t": ("int8_t", "uint8_t", "int16_t", "uint16_t"),
            "uint16_t": ("int8_t", "uint8_t", "int16_t"), "uint8_t": ("int8_t",)}


class Narrow(Pass):
    """the locals declared wider than their values, or unsigned where they hold signed ones, declared at the width and
    sign of what is put in them, where every read of them gives the same program (as for a cast: walked up)"""

    def file(self, path):
        text, functions = parse_file(path)
        edits, counts = [], Counter()
        for function in functions:
            self.function(function, text, edits, counts)
        return text, edits, counts

    def function(self, function, text, edits, counts):
        unit = Unit(function, self.header, self.results)
        parents, contexts = {}, {}
        all_roots = list(roots(function.tree))
        for root, context in all_roots:
            self.index(root, None, parents)
            for node in root.walk():
                contexts[id(node)] = context
        declared = {}       # a local this may narrow -> its declaration statement
        for what, node in function.body:
            if what == "declaration" and node[0] in NARROWER:
                for stars, name, init, decl in node[1]:
                    if not stars and "[" not in decl.split("=")[0]:
                        declared[name] = node
        if not declared:
            return
        writes, reads, bad = defaultdict(list), defaultdict(list), set()
        for root, context in all_roots:
            for node in root.walk():
                if node.kind == "assign" and node.kids[0].kind == "id" and node.kids[0].op in declared:
                    if node.op == "=":
                        writes[node.kids[0].op].append(node.kids[1])
                    else:
                        bad.add(node.kids[0].op)
                elif node.kind in ("step", "unary") and node.op in ("++", "--", "&") and node.kids[0].kind == "id":
                    bad.add(node.kids[0].op)
                elif node.kind == "id" and node.op in declared:
                    parent = parents.get(id(node))
                    if not (parent and parent[0].kind == "assign" and parent[1] == 0):
                        reads[node.op].append(node)
        for what, node in function.body:
            if what == "declaration":
                for stars, name, init, decl in node[1]:
                    if init is not None and name in declared:
                        writes[name].append(init)
        chosen = {}
        for name, statement in declared.items():
            if name in bad or "static" in statement[0].split():
                continue
            old = statement[0]
            for word in NARROWER[old]:
                if self.fits_all(name, old, word, writes[name], reads[name], unit, parents, contexts):
                    unit.env[name] = word
                    chosen[name] = word
                    break
        if not chosen:
            return
        counts.update(f"local {old_word(declared[name])}->{word}" for name, word in chosen.items())
        done = set()
        for name in chosen:
            statement = declared[name]
            if id(statement) in done:
                continue
            done.add(id(statement))
            words, declarators, start, end = statement
            line_start = text.rfind("\n", 0, start) + 1
            indent = text[line_start:start]
            kept = [decl for stars, each, init, decl in declarators if each not in chosen]
            moved = defaultdict(list)
            for stars, each, init, decl in declarators:
                if each in chosen:
                    moved[chosen[each]].append(decl)
            lines = ([f"{words} {', '.join(kept)};"] if kept else []) + \
                [f"{word} {', '.join(decls)};" for word, decls in sorted(moved.items(), key=lambda item: NARROW_ORDER.index(item[0]))]
            edits.append((start, end, ("\n" + indent).join(lines)))

    def index(self, node, parent, parents):
        parents[id(node)] = parent
        for place, kid in enumerate(node.kids):
            self.index(kid, (node, place), parents)

    def fits_all(self, name, old, word, writes, reads, unit, parents, contexts):
        saved = unit.env[name]
        try:
            for typer in unit.typers:
                new_kind = typer.declared(word)
                old_kind = typer.declared(old)
                values = []
                for value in writes:
                    unit.env[name] = word
                    found = typer.value(value)
                    if not fits(found, new_kind):
                        if DEBUG is not None:
                            DEBUG.append((name, old, word, typer.plat, "write", value.kind))
                        return False
                    values.append(found)
                if new_kind[1] and not any(each[1] for each in values):
                    return False        # (signed only for a value that is: a counter stays as it is)
                exact = all(fits(each, old_kind) for each in values)
                for node in reads:
                    if shifted_out(node, parents, new_kind[0]):
                        return False
                    unit.env[name] = word
                    state = ("value", None) if exact else ("low", old_kind[0])
                    if not self.walk(node, parents.get(id(node)), old_kind, state, typer, unit, contexts[id(node)], parents):
                        if DEBUG is not None:
                            DEBUG.append((name, old, word, typer.plat, "read", self.why))
                        return False
            return True
        finally:
            unit.env[name] = saved


DEBUG = None
NARROW_ORDER = ["int8_t", "uint8_t", "int16_t", "uint16_t", "int32_t"]


def old_word(statement):
    return statement[0]


class Global(Narrow):
    """the members of the structs the functions hand back their results in, the parameters and the results of the
    program's functions, at the width and sign of what is put in them, where every read of them gives the same program:
    the locals' rule over all the functions at once"""

    def __init__(self, header, results, params, outside, tables=frozenset()):
        super().__init__(header, results, params)
        self.outside = outside
        self.rule = {}      # storage -> "value" or "reads": which rule let it take the type it was last tried at
        self.chained = False
        self.fields = set()     # the members of the program's structs (FIELD_SIGNS): a change of sign only, by the reads
        self.tables = tables

    def run(self, parsed):
        """{path: [(first, past, text)]} of the edits, program.h's text, the counts"""
        units, parents, contexts = {}, {}, {}
        for path, (text, functions) in parsed.items():
            for function in functions:
                unit = Unit(function, self.header, self.results)
                unit.path = path
                units[function.name] = unit
                for root, context in roots(function.tree):
                    self.index(root, None, parents)
                    for node in root.walk():
                        contexts[id(node)] = context
        # storage -> (writes, reads, [bad], updates): each (unit, node); an update is a compound write or a step
        # (x += e, x++), which only a change of sign at the same width may take
        sites = defaultdict(lambda: ([], [], [False], []))
        for unit in units.values():
            names = {name: place for place, (_, stars, name) in enumerate(unit.function.params) if not stars}
            locals_ = {}
            for what, node in unit.function.body:
                if what == "declaration":
                    for stars, name, init, decl in node[1]:
                        if not stars and "[" not in decl.split("=")[0]:
                            locals_[name] = node
                            if init is not None:
                                sites["local", unit.function.name, name][0].append((unit, init))
                            if "static" in node[0].split():
                                sites["local", unit.function.name, name][2][0] = True
            unit.declared = locals_
            typer = unit.typers[0]
            for root, context in roots(unit.function.tree):
                if context[0] == "return":
                    sites["result", unit.function.name][0].append((unit, root))
                for node in root.walk():
                    parent = parents.get(id(node))
                    key = None
                    if node.kind == "member":
                        struct = typer.struct_of(node.kids[0])
                        if struct is not None and struct.endswith("_Result"):
                            key = ("member", struct, node.op)
                        elif FIELD_SIGNS and struct is not None and node.op not in self.outside \
                                and struct.split(".")[0] not in self.tables:
                            key = ("member", struct, node.op)
                            self.fields.add(key)
                    elif node.kind == "id" and node.op in locals_:
                        key = ("local", unit.function.name, node.op)
                    elif node.kind == "id" and node.op in names:
                        key = ("param", unit.function.name, names[node.op])
                    elif node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in self.params:
                        callee = node.kids[0].op
                        for place, arg in enumerate(node.kids[1:]):
                            sites["param", callee, place][0].append((unit, arg))
                        sites["result", callee][1].append((unit, node))
                        continue
                    if key is None:
                        continue
                    if parent is not None and parent[0].kind == "assign" and parent[1] == 0:
                        self.dest_key[id(node)] = key
                        if parent[0].op == "=":
                            sites[key][0].append((unit, parent[0].kids[1]))
                        elif parent[0].op in COMPOUND:
                            sites[key][3].append((unit, parent[0]))
                        else:
                            sites[key][2][0] = True
                    elif parent is not None and (parent[0].kind == "step" or parent[0].kind == "unary"
                                                 and parent[0].op in ("++", "--")):
                        sites[key][3].append((unit, parent[0]))
                    elif parent is not None and parent[0].kind == "unary" and parent[0].op == "&":
                        sites[key][2][0] = True
                    else:
                        sites[key][1].append((unit, node))
        # (a greatest fixpoint for each type, narrowest first: every storage that may take it takes it, and those
        # whose writes or reads do not hold with the others as they are go back, until none does)
        olds, candidates = {}, []
        for key in sorted(sites, key=str):
            writes, reads, bad, _ = sites[key]
            old = self.declared_word(key, units)
            if bad[0] or old not in NARROWER or not writes and key not in self.fields:
                continue
            if key[0] in ("param", "result") and (key[1] in self.outside or key[1] not in units):
                continue
            if key[0] == "member" and key[1] in self.outside:
                continue
            olds[key] = old
            candidates.append(key)
        chosen, counts = {}, Counter()
        with ThreadPoolExecutor(16) as pool:
            for word in NARROW_ORDER:
                trying = [key for key in candidates if key not in chosen and word in NARROWER[olds[key]]
                          and (key not in self.fields or word == SIGNED_OF.get(olds[key]))]
                for key in trying:
                    self.set_word(key, word, units)
                while trying:
                    holds = list(pool.map(lambda key: self.fits_sites(key, olds[key], word, *sites[key][:2], parents, contexts, sites[key][3]),
                                          trying))
                    failed = [key for key, ok in zip(trying, holds) if not ok]
                    for key in failed:
                        self.set_word(key, olds[key], units)
                    trying = [key for key, ok in zip(trying, holds) if ok]
                    if not failed:
                        break
                for key in trying:
                    chosen[key] = (olds[key], word)
                    counts[f"{key[0]} {olds[key]}->{word}"] += 1
            if LOW_CHAINS:
                # (a second round, by the bits read only: a value that goes on into storage tried at the same time
                # needs only the bits that storage keeps, so a register handed from call to call and back, of which
                # nothing reads more than its low half, is narrowed all along)
                self.chained = True
                for word in NARROW_ORDER:
                    trying = [key for key in candidates if key not in chosen and word in NARROWER[olds[key]]
                          and (key not in self.fields or word == SIGNED_OF.get(olds[key]))]
                    for key in trying:
                        self.set_word(key, word, units)
                        self.chain[key] = word
                    while trying:
                        holds = list(pool.map(lambda key: self.fits_sites(key, olds[key], word, *sites[key][:2], parents,
                                                                          contexts, sites[key][3]), trying))
                        failed = [key for key, ok in zip(trying, holds) if not ok]
                        for key in failed:
                            self.set_word(key, olds[key], units)
                            del self.chain[key]
                        trying = [key for key, ok in zip(trying, holds) if ok]
                        if not failed:
                            break
                    for key in trying:
                        chosen[key] = (olds[key], word)
                        counts[f"{key[0]} {olds[key]}->{word} (chained)"] += 1
                self.chained = False
        return chosen, units, counts

    def declared_word(self, key, units):
        if key[0] == "local":
            return units[key[1]].declared[key[2]][0]
        if key[0] == "member":
            kinds = (self.header.structs.get(key[1]) or self.header.nested.get(key[1]) or {}).get(key[2])
            return next(iter(kinds)) if kinds and len(kinds) == 1 else None
        if key[0] == "param":
            params = self.params.get(key[1])
            return params[key[2]] if params and key[2] < len(params) else None
        return self.results.get(key[1])

    def set_word(self, key, word, units):
        if key[0] == "local":
            units[key[1]].env[key[2]] = word
        elif key[0] == "member":
            self.header.member_types[key[1], key[2]] = word
        elif key[0] == "param":
            self.params[key[1]][key[2]] = word
            unit = units[key[1]]
            unit.env[unit.function.params[key[2]][2]] = word
        else:
            self.results[key[1]] = word

    def fits_sites(self, key, old, word, writes, reads, parents, contexts, updates=()):
        """the storage 'key' may be declared 'word' instead of 'old': by its values (every write fits it), or by the bits
        its reads take (each read uses only the low bits of 'word', which every write leaves the same: both compilers
        convert a value to a narrower type modulo 2**bits)"""
        if not updates and not self.chained and key not in self.fields \
                and self.by_value(old, word, writes, reads, parents, contexts):
            self.rule[key] = "value"
            return True
        self.rule[key] = "reads"
        if not LOW_READS:
            return False
        bits, signed = NAMED[word]
        if signed and not NAMED[old][1] and not (SIGNS and any(signed_use(node, parents, bits) for _, node in reads)):
            return False        # (signed only for a value read as signed: (int16_t)x; else a counter stays unsigned)
        if not reads:
            return False
        for plat in range(len(PLATFORMS)):
            for unit, node in updates:
                if not self.update_holds(node, unit.typers[plat]):
                    return False
            for unit, node in reads:
                typer = unit.typers[plat]
                if shifted_out(node, parents, typer.declared(word)[0]):
                    return False
                if not self.walk(node, parents.get(id(node)), typer.declared(old), ("low", bits), typer, unit,
                                 contexts[id(node)], parents):
                    return False
        return True

    def by_value(self, old, word, writes, reads, parents, contexts):
        for plat in range(len(PLATFORMS)):
            values = []
            for unit, node in writes:
                typer = unit.typers[plat]
                found = typer.value(node)
                if not fits(found, typer.declared(word)):
                    return False
                values.append((found, typer.declared(old)))
            if typer.declared(word)[1] and not any(found[1] for found, _ in values):
                return False
            exact = all(fits(found, old_kind) for found, old_kind in values)
            for unit, node in reads:
                typer = unit.typers[plat]
                if shifted_out(node, parents, typer.declared(word)[0]):
                    return False
                old_kind = typer.declared(old)
                state = ("value", None) if exact else ("low", old_kind[0])
                if not self.walk(node, parents.get(id(node)), old_kind, state, typer, unit, contexts[id(node)], parents):
                    return False
        return True

    def update_holds(self, node, typer):
        """x op= e or x++ of an x whose sign changes: the same low bits where the operation keeps only its operands'
        low bits and cannot overflow"""
        if node.kind == "assign":
            if COMPOUND.get(node.op) not in LOW_OPS:
                return False
            operation = Node("binary", node.start, node.end, COMPOUND[node.op], node.kids)
            return self.no_overflow(operation, typer)
        one = Node("num", node.start, node.start, "1")
        return self.no_overflow(Node("binary", node.start, node.end, "+", [node.kids[0], one]), typer)


def signed_use(node, parents, bits):
    """'node' is read as a signed value of 'bits': it is the operand of a cast to int<bits>_t"""
    parent = parents.get(id(node))
    while parent is not None and parent[0].kind == "paren":
        parent = parents.get(id(parent[0]))
    return parent is not None and parent[0].kind == "cast" and parent[0].op == f"int{bits}_t"


def write_read_bits(out, chosen, rule):
    """OUT/read_bits.txt: the storage declared narrower by the bits its reads take (LOW_READS), whose writes may put
    more in it than it holds: tools/check_casts.py compares what goes there on the bits it keeps"""
    lines = []
    for key, (old, word) in sorted(chosen.items(), key=str):
        if rule.get(key) == "reads":
            lines.append(" ".join(str(each) for each in key) + f" {old} {word}")
    (out / "read_bits.txt").write_text("".join(line + "\n" for line in lines), encoding="ascii", newline="\n")


def global_edits(out, parsed, chosen, units):
    """the declarations of what Global chose: the structs' members in program.h, the parameters and results in the
    functions' headers and their prototypes"""
    header_path = out / "program.h"
    header = header_path.read_text(encoding="ascii")
    lines = header.splitlines(keepends=True)
    struct, levels, written = None, [], set()
    for number, line in enumerate(lines):
        found = re.match(r"(?:struct|union) (\w+)$", line.strip())
        if found and not line.startswith("\t"):
            struct, levels = found.group(1), [[]]
        elif struct is not None and line.startswith("};"):
            for member_line, names, member in levels[0]:
                path = ".".join([struct] + names[::-1])
                if ("member", path, member) in chosen:
                    old, word = chosen["member", path, member]
                    field = re.match(r"(\t+)(\w+) (\w+);$", lines[member_line])
                    if field.group(2) != old:
                        raise SystemExit(f"plain_casts: {path}.{member} is {field.group(2)}, not {old}")
                    lines[member_line] = f"{field.group(1)}{word} {member};\n"
                    written.add(("member", path, member))
            struct, levels = None, []
        elif struct is not None and line.strip() == "{" and line.startswith("\t"):
            levels.append([])
        elif struct is not None and re.match(r"\t+\}\s*(\w*);$", line):
            name = re.match(r"\t+\}\s*(\w*);$", line).group(1)
            inner = levels.pop()
            levels[-1].extend((each[0], each[1] + [name] if name else each[1], each[2]) for each in inner)
        elif struct is not None:
            member = re.match(r"\t+(\w+) (\w+);$", line)
            if member:
                levels[-1].append((number, [], member.group(2)))
    missing = [key for key in chosen if key[0] == "member" and key not in written]
    if missing:
        raise SystemExit(f"plain_casts: members not found in program.h: {missing[:5]}")
    header = "".join(lines)
    texts = {}
    for path, (text, _) in parsed.items():
        edits = declaration_edits(text, chosen, units, path)
        for first, past, written in sorted(edits, reverse=True):
            text = text[:first] + written + text[past:]
        texts[path] = text
    functions = defaultdict(list)
    for key, (old, word) in chosen.items():
        if key[0] in ("param", "result"):
            functions[key[1]].append((key, old, word))

    def signature(match):
        name = match.group(2)
        text = match.group(0)
        for key, old, word in functions.get(name, ()):
            if key[0] == "result":
                text, found = re.subn(rf"^(static )?{old}(?= {name}\()", rf"\g<1>{word}", text)
            else:
                param = units[name].function.params[key[2]][2]
                text, found = re.subn(rf"\b{old} {param}\b(?=\s*[,)])", f"{word} {param}", text)
            if found != 1:
                raise SystemExit(f"plain_casts: {key} not in {text!r}")
        return text

    pattern = re.compile(r"^(static )?[A-Za-z_][\w ]*?\b(\w+)\([^\n]*\)(?=;|\n)", re.M)
    header = pattern.sub(lambda m: signature(m) if m.group(2) in functions else m.group(0), header)
    header_path.write_text(header, encoding="ascii", newline="\n")
    for path, (text, _) in parsed.items():
        new = pattern.sub(lambda m: signature(m) if m.group(2) in functions else m.group(0), texts[path])
        if new != text:
            path.write_text(new, encoding="ascii", newline="\n")


def declaration_edits(text, chosen, units, path):
    """[(first, past, text)] of the declarations of the file's functions with the locals chosen moved: each into the
    function's own declaration of its new type where it has one (both at the top of the body), else into one of its
    own on the line after where it was"""
    moved = defaultdict(dict)       # function -> {local: new type}
    for key, (old, word) in chosen.items():
        if key[0] == "local" and units[key[1]].path == path:
            moved[key[1]][key[2]] = word
    edits = []
    for name, words in moved.items():
        unit = units[name]
        top = [statement[1] for statement in unit.function.tree if statement[0] == "declaration"]
        by_type = {}
        for statement in top:
            if "static" not in statement[0].split():
                by_type.setdefault(statement[0], statement)
        touched = {}        # id -> [statement, kept declarators, appended, new lines after]
        for local, word in words.items():
            statement = unit.declared[local]
            entry = touched.setdefault(id(statement), [statement, None, [], defaultdict(list)])
            target = by_type.get(word) if any(statement is each for each in top) else None
            decl = next(decl for _, each, _, decl in statement[1] if each == local)
            if target is not None:
                touched.setdefault(id(target), [target, None, [], defaultdict(list)])[2].append(decl)
            else:
                entry[3][word].append(decl)
        for statement, _, appended, after in touched.values():
            words_, declarators, first, past = statement
            kept = [decl for _, each, _, decl in declarators if each not in words] + appended
            line_start = text.rfind("\n", 0, first) + 1
            indent = text[line_start:first]
            lines = ([f"{words_} {', '.join(kept)};"] if kept else []) + \
                [f"{word} {', '.join(decls)};" for word, decls in sorted(after.items(), key=lambda item: NARROW_ORDER.index(item[0]))]
            if lines:
                edits.append((first, past, ("\n" + indent).join(lines)))
            else:
                edits.append((line_start, past + 1 if text[past:past + 1] == "\n" else past, ""))
    return edits


def switch_heads(tree):
    """the value of each switch in 'tree' (the statements as object_pointers.flat walks them)"""
    for statement in tree:
        what = statement[0]
        if what == "block":
            yield from switch_heads(statement[1])
        elif what == "if":
            yield from switch_heads(statement[2:])
        elif what in ("while", "switch"):
            if what == "switch":
                yield statement[1]
            yield from switch_heads([statement[2]])
        elif what == "do":
            yield from switch_heads([statement[1]])
        elif what == "for":
            yield from switch_heads([statement[4]])


def roots(tree):
    """(expression, (where, the type it goes into)) of the statements: 'expression' (its value unused), 'test',
    'return', 'init', 'case'"""
    from object_pointers import flat
    for what, node in flat(tree):
        if what == "declaration":
            words = node[0]
            for stars, name, init, text in node[1]:
                if init is not None:
                    yield init, ("init", None if stars or "[" in text.split("=")[0] else type_of_words(words))
        elif what == "return":
            yield node, ("return", None)
        elif what == "test":
            yield node, ("test", None)
        elif what == "expression":
            yield node, ("expression", None)
        elif what == "case":
            yield node, ("case", None)


def signatures(paths):
    """the result's and the parameters' types of each function of the program"""
    results, params = {}, {}
    for path in paths:
        _, functions = parse_file(path)
        for function in functions:
            result = type_of_words(function.returns) if function.returns.split()[-1:] != ["void"] else None
            results[function.name] = result
            params[function.name] = [None if stars else type_of_words(words) for words, stars, _ in function.params]
    return results, params


def outside_names(out, root, functions):
    """the functions and structs something names other than by a call of the generated C: the C written by hand (a
    port's own may call them too, by the prototypes it follows), a table, a pointer"""
    from widths import named_outside
    found = named_outside(root)
    for path in sorted(out.glob("*.c")):
        text = path.read_text(encoding="ascii")
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        for match in re.finditer(r"\b([A-Za-z_]\w*)\b(?!\s*\()", text):
            if match.group(1) in functions:
                found.add(match.group(1))
    return found


def table_structs(out):
    """the structs the C's data is written in (const struct X name[] = {...}): their fields keep their sign, the
    numbers of the data being written for it"""
    found = set()
    for path in sorted(out.glob("*.c")) + [out / "program.h"]:
        found |= set(re.findall(r"\bstruct (\w+) \w+(?:\[[^\]]*\])*\s*=", path.read_text(encoding="ascii")))
    return found


def apply(out, root=None):
    out = Path(out)
    root = Path(root) if root else Path(__file__).resolve().parent.parent
    header = Header(out, root)
    paths = [path for path in sorted(out.glob("*.c")) if path.name not in ("ram.c", "ram_image.c")]
    results, params = signatures(paths)
    total = Counter()
    for phase in (Pass, Global, Pass):
        if phase is Global:
            parsed = {path: parse_file(path) for path in paths}
            work = Global(Header(out, root), results, params, outside_names(out, root, results), table_structs(out))
            chosen, units, counts = work.run(parsed)
            global_edits(out, parsed, chosen, units)
            write_read_bits(out, chosen, work.rule)
            total.update(counts)
            for key, (old, word) in sorted(chosen.items(), key=str):
                if key[0] != "member":
                    results.setdefault(key[1], None)
            # (the types as they are now: the next phases read them again)
            header = Header(out, root)
            results, params = signatures(paths)
            continue
        work = phase(header, results, params)

        def one(path):
            text, edits, counts = work.file(path)
            return path, text, edits, counts

        with ThreadPoolExecutor(16) as pool:
            done = list(pool.map(one, paths))
        for path, text, edits, counts in done:
            total.update(counts)
            if edits:
                new = text
                for first, past, written in sorted(set(edits), reverse=True):
                    new = new[:first] + written + new[past:]
                path.write_text(new, encoding="ascii", newline="\n")
    return ", ".join(f"{count} {what}" for what, count in sorted(total.items()))


if __name__ == "__main__":
    print(apply(sys.argv[1]))
