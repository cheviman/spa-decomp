"""
Name:        cast_census.py
Description: every cast to a width in the generated C (the meter's `casts`) sorted by why it is there
Version:     0.1.0
Created:     16-12-2026
Modified:    16-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause

    py -I tools/cast_census.py OUT [--examples N] [--list FILE]

A cast `(T)e` is put in one class by where it stands and what it casts (the first rule that fits):

  split       `(uint16_t)x, (x >> 16)`: a 32-bit value handed to a callee in two parameters (batch 8's cut)
  pointer     what is cast is an address: a routine's (ROUTINE, RoutineRef), an object's, a pointer, an _ADDRESS
  chained     what is cast is a cast
  store       the whole right side of `=` (a local, a parameter, a field, a RAM variable)
  argument    a whole argument of a call
  return      the whole value of a return
  compare     an operand of == != < > <= >=
  shift       the left operand of >> (signed: an arithmetic shift)
  index       an array's index or a term of an address (ref_read32(base + (int8_t)i))
  operand     inside other arithmetic

and, within each, by what the cast does to the value: `narrow` (what is cast is wider than T), `sign` (the same
width, the other signedness), `widen` (narrower), `same` (the same type), `unknown` (the type of what is cast is not
known to this script). A store, an argument or a return whose destination is no wider than T is marked `redundant`:
C's own conversion at the assignment does the same.
"""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from object_pointers import parse_file  # noqa: E402

BITS = {"uint8_t": (8, False), "int8_t": (8, True), "uint16_t": (16, False), "int16_t": (16, True),
        "uint32_t": (32, False), "int32_t": (32, True), "ObjRef": (16, False), "RomRef": (32, False),
        "RoutineRef": (32, False), "bool": (1, False), "int": (32, True), "unsigned": (32, False)}
WIDTH = frozenset(("uint8_t", "int8_t", "uint16_t", "int16_t", "uint32_t", "int32_t"))
COMPARE = frozenset("== != < > <= >=".split())
POINTERISH = re.compile(r"ROUTINE|_ADDRESS\b|obj_addr|obj_ref|OBJECT|&|ROM_DATA|spa_rec_addr|uintptr")


def type_of_words(words):
    if "*" in words or "struct" in words:
        return "ptr"
    for word in words.split():
        if word in BITS:
            return BITS[word]
    return None


class Types:
    def __init__(self, out):
        self.fields, self.globals, self.results, self.params = defaultdict(set), {}, {}, {}
        texts = [(out / "program.h").read_text(encoding="ascii")]
        texts += [p.read_text(encoding="utf-8", errors="replace") for p in
                  sorted((Path(__file__).resolve().parent / "console/ngp/runtime/include").rglob("*.h"))]
        texts += [p.read_text(encoding="ascii") for p in sorted(out.glob("*.h")) if p.name != "program.h"]
        for text in texts:
            depth = 0
            for line in text.splitlines():
                if re.match(r"\s*(typedef )?(struct|union)\b[^;(]*$", line) or depth:
                    depth += line.count("{") - line.count("}")
                    for found in re.finditer(r"\b(u?int(?:8|16|32)_t|ObjRef|RomRef|RoutineRef|bool)\s+(\w+)\s*(?:\[[^\]]*\]\s*)*(?=[;,])", line):
                        self.fields[found.group(2)].add(BITS[found.group(1)])
                    for found in re.finditer(r"\*\s*(\w+)\s*(?:\[[^\]]*\]\s*)*;", line):
                        self.fields[found.group(1)].add("ptr")
                    continue
                if found := re.match(r"extern (?:const )?(u?int(?:8|16|32)_t|ObjRef|RomRef|RoutineRef|bool) (.*);", line):
                    for part in found.group(2).split(","):
                        self.globals[part.split("[")[0].strip()] = BITS[found.group(1)]
                elif found := re.match(r"extern .*\*\s*(\w+)", line):
                    self.globals[found.group(1)] = "ptr"
                elif found := re.match(r"#define (\w+) \(?\(?RAM(8|16|32)(S?)\(", line):
                    self.globals[found.group(1)] = (int(found.group(2)), bool(found.group(3)))
                elif found := re.match(r"#define (\w+) \(?\*?\(\((?:const |volatile )*(u?int(?:8|16|32)_t) \*\)", line):
                    self.globals[found.group(1)] = BITS[found.group(2)]
                elif found := re.match(r"#define (\w+) AT(8|16|32)(S?)\(", line):
                    self.globals[found.group(1)] = (int(found.group(2)), bool(found.group(3)))
                elif found := re.match(r"#define (\w+_ADDRESS) ", line):
                    self.globals[found.group(1)] = "ptr"
            for found in re.finditer(r"^(?:static inline |extern )?(?:NGP_NORETURN )?(?:const )?(\w+(?:\s*\*)?)\s*(\**)\s*(\w+)\(([^;{)]*)\)\s*[;{\n]",
                                     text, re.M):
                result = "ptr" if found.group(2) or "*" in found.group(1) else BITS.get(found.group(1).strip())
                self.results.setdefault(found.group(3), result)
                params = []
                for part in found.group(4).split(","):
                    params.append(type_of_words(part.rsplit(None, 1)[0]) if len(part.split()) > 1 else None)
                self.params.setdefault(found.group(3), params)
        for bits in (8, 16, 32):
            for name in ("ROM_AT", "ref_read", "rom_at", "RAM", "DATA", "TABLE", "AT"):
                self.results[f"{name}{bits}"] = (bits, False)
                self.results[f"{name}{bits}S"] = (bits, True)
        for name in ("OBJECT", "obj_from_ref", "PUSHBOX", "ram_at"):
            self.results[name] = "ptr"


def literal(text):
    if not text[:1].isdigit():
        return None
    digits = text.rstrip("uUlL")
    try:
        value = int(digits, 0)
    except ValueError:
        return None
    if "u" in text[len(digits):].lower():
        return (32, False) if value > 0xFFFF else (16, False)
    return (32, True) if value > 0x7FFF else (16, True)


class Census:
    def __init__(self, types):
        self.types = types
        self.counts = Counter()
        self.examples = defaultdict(list)
        self.listing = []

    def run(self, path):
        text, functions = parse_file(path)
        for function in functions:
            env = {}
            for words, stars, name in function.params:
                env[name] = "ptr" if stars else type_of_words(words)
            for what, node in function.body:
                if what == "declaration":
                    for stars, name, init, decl in node[1]:
                        env[name] = "ptr" if stars or "[" in decl.split("=")[0] else type_of_words(node[0])
            result = type_of_words(function.returns) if function.returns.strip() != "void" else None
            for what, node in function.body:
                roots = [(init, ("init", env.get(name))) for _, name, init, _ in node[1] if init is not None] \
                    if what == "declaration" else [(node, ("return", result) if what == "return" else (what, None))]
                for root, context in roots:
                    self.visit(root, None, context, env, text, function.name, path.name)

    def type_of(self, node, env):
        kind = node.kind
        if kind == "paren":
            return self.type_of(node.kids[0], env)
        if kind == "cast":
            return type_of_words(node.op)
        if kind == "id":
            if node.op in env:
                return env[node.op]
            if node.op in ("true", "false"):
                return (1, False)
            if node.op == "self":
                return "ptr"
            return self.types.globals.get(node.op)
        if kind == "num":
            return literal(node.op)
        if kind == "member":
            kinds = self.types.fields.get(node.op)
            return next(iter(kinds)) if kinds and len(kinds) == 1 else None
        if kind == "call":
            inner = node.kids[0]
            return self.types.results.get(inner.op) if inner.kind == "id" else None
        if kind == "index":
            base = node.kids[0]
            if base.kind == "id":
                found = env.get(base.op, self.types.globals.get(base.op))
                return found if found != "ptr" else None
            return None
        if kind == "unary":
            if node.op == "&":
                return "ptr"
            if node.op == "!":
                return (1, False)
            return self.type_of(node.kids[0], env) if node.op != "*" else None
        if kind == "binary":
            if node.op in COMPARE or node.op in ("&&", "||"):
                return (1, False)
            left, right = (self.type_of(kid, env) for kid in node.kids)
            if "ptr" in (left, right) and node.op in "+-":
                return "ptr"
            if node.op in ("<<", ">>"):
                return promote(left)
            if left is None or right is None or "ptr" in (left, right):
                return None
            return arith(promote(left), promote(right))
        if kind == "assign":
            return self.type_of(node.kids[0], env)
        if kind == "choose":
            return self.type_of(node.kids[1], env)
        return None

    def visit(self, node, parent, context, env, text, function, file):
        if node.kind == "cast" and node.op in WIDTH:
            self.classify(node, parent, context, env, text, function, file)
        for place, kid in enumerate(node.kids):
            self.visit(kid, (node, place), context, env, text, function, file)

    def classify(self, node, parent, context, env, text, function, file):
        target = BITS[node.op]
        inner = node.kids[0]
        while inner.kind == "paren":
            inner = inner.kids[0]
        source = self.type_of(inner, env)
        inner_text = text[inner.start:inner.end]
        redundant = False
        # where it stands
        up, place = parent if parent else (None, None)
        while up is not None and up.kind == "paren" and parent is not None:
            break
        if up is not None and up.kind == "call" and place >= 1 and place + 1 < len(up.kids) and node.op == "uint16_t" \
                and re.fullmatch(r"\(?" + re.escape(inner_text) + r" >> 16\)?", text[up.kids[place + 1].start:up.kids[place + 1].end]):
            where = "split"
        elif source == "ptr" or POINTERISH.search(inner_text) and inner.kind in ("call", "id", "unary", "binary") \
                and not inner_text.startswith("OBJECT(") and "->" not in inner_text:
            where = "pointer"
        elif inner.kind == "cast":
            where = "chained"
        elif up is None:
            what, dest = context
            if what == "init" or what == "return":
                where = "store" if what == "init" else "return"
                redundant = dest not in (None, "ptr") and dest[0] <= target[0] and dest[0] > 1
            elif what == "test":
                where = "operand"
            else:
                where = "operand"
        elif up.kind == "assign" and place == 1:
            where = "store"
            if up.op == "=":
                dest = self.type_of(up.kids[0], env)
                redundant = dest not in (None, "ptr") and dest[0] <= target[0] and dest[0] > 1
        elif up.kind == "call" and place >= 1:
            where = "argument"
            callee = up.kids[0].op if up.kids[0].kind == "id" else None
            params = self.types.params.get(callee) or ()
            dest = params[place - 1] if place - 1 < len(params) else None
            redundant = dest not in (None, "ptr") and dest[0] <= target[0] and dest[0] > 1
        elif up.kind == "binary" and up.op in COMPARE:
            where = "compare"
        elif up.kind == "binary" and up.op == ">>" and place == 0:
            where = "shift"
        elif up.kind == "index" and place == 1:
            where = "index"
        else:
            where = "operand"
        if source is None or source == "ptr":
            does = "unknown" if source is None else "pointer"
        elif source == target:
            does = "same"
        elif source[0] > target[0]:
            does = "narrow"
        elif source[0] == target[0]:
            does = "sign"
        else:
            does = "widen"
        key = (where, does, node.op, redundant)
        self.counts[key] += 1
        line = text.count("\n", 0, node.start) + 1
        snippet = text[text.rfind("\n", 0, node.start) + 1:text.find("\n", node.end)].strip()
        self.examples[key].append(f"{file}:{line} {function}: {snippet}")
        self.listing.append(f"{where}\t{does}\t{node.op}\t{int(redundant)}\t{file}:{line}\t{function}\t{snippet}")


def promote(kind):
    if kind is None or kind == "ptr":
        return kind
    return (32, True) if kind[0] < 32 else kind


def arith(a, b):
    if a[0] > b[0]:
        return a
    if b[0] > a[0]:
        return b
    return (a[0], a[1] and b[1])


def main():
    args = sys.argv[1:]
    out = Path(args[0])
    examples = int(args[args.index("--examples") + 1]) if "--examples" in args else 0
    census = Census(Types(out))
    for path in sorted(out.glob("*.c")):
        if path.name in ("ram.c", "ram_image.c"):
            continue
        census.run(path)
    total = sum(census.counts.values())
    by_where, by_does = Counter(), Counter()
    for (where, does, _, redundant), count in census.counts.items():
        by_where[where + (" (redundant)" if redundant else "")] += count
        by_does[does] += count
    print(f"casts: {total}")
    for what, count in by_where.most_common():
        print(f"  {what:<24}{count:>6}")
    print("by what it does:")
    for what, count in by_does.most_common():
        print(f"  {what:<24}{count:>6}")
    print("by where, what it does, type:")
    for key, count in census.counts.most_common():
        print(f"  {key[0]:<10}{key[1]:<9}{key[2]:<10}{'redundant' if key[3] else '':<10}{count:>6}")
        for example in census.examples[key][:examples]:
            print(f"      {example}")
    if "--list" in args:
        Path(args[args.index("--list") + 1]).write_text("\n".join(census.listing) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
