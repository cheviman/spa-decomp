#!/usr/bin/env python3
"""by_part.py - each variable split by the parts that are written apart (the typed C's batch 8).

    Name:        by_part.py
    Description: a pass over the written C: a variable written by parts ((x & ~0xFF00u) | (b << 8)) becomes a
                 variable for each part, joined only where a read takes several; parameters and result pointers
                 split with it, and parts nothing reads go
    Version:     0.3.0
    Created:     14-12-2026
    Modified:    16-12-2026
    Author:      Sebastian Toyos

The C's variables are still the CPU's 32-bit registers where the halves or bytes of one are two values. The pass
reads every function of the C written into OUT (the .c files and program.h), and:

- a variable, parameter or result pointer of 8 to 32 unsigned bits with a partial write gets a cut at each byte
  boundary of the mask; a result pointer and the variables handed to it are one storage, and the cuts its writes give
  are the candidates of each of them;
- every part is a variable of its own; a read of several parts joins them, a read of one takes it alone;
- the cuts of a group are the ones that cost least (choose): a read of bits a cut falls inside of is a join, a part
  written that the cuts do not bound is a mask, a read of bits that are not whole parts a cast, and a 32-bit variable
  not cut at 16 a value held in 32 bits. A group that is written by parts and only read whole stays one variable
  (the writes are masks); the parts live apart only where each is read alone;
- a caller's variable and the callee's pointer it is handed to need not be cut alike: a bridge at the call fills
  the callee's parts from the caller's bits before the line, where the callee may read them, and writes the caller's
  variable from the ones it may write after it (pointer_bits). The choice starts from the storage's cuts, as one
  (batch 8's), and then moves one group at a time where its own cost and its bridges' together come down; a pointer
  kept whole because a caller hands it an address, and a parameter by value that callers hold by parts, may be cut
  the same way where their callers pay for it;
- a read through a pointer takes only the bits its value is used for ((uint8_t)*p_x: 8), so that a bridge, or the
  temporary of a pointer kept whole, is filled with what the callee may read and gives back what it may write;
- the parts of a variable written with one value are written each with its own C where that repeats no work (at most
  one part is more than variables and numbers under the bitwise operators), not through a split temporary;
- a part nothing reads goes, with its writes and its parameters (a copy of a part into another is no read);
- a variable whose address goes anywhere else, or a function called by address, stays whole.

The pass works on the text the writer made, the last one over it: it parses each line's expressions, and writes
again only the ones that name a part or a function whose parameters changed.

Before the cuts, the values of one name that are never read together get names of their own where some are
written by parts and others not (a new object's address and, further down, a byte into the same register). A
parameter by value that a caller hands an address keeps its signature, its parts taken at the start; a result
pointer that takes a variable holding an address stays whole too, and a split variable goes through it joined
before the call and parted after it.

A routine is called as many times as before in every function: a value with a call that the parts would repeat or
lose is worked out once, into a variable, and the pass stops if a function's calls changed.

    py -I tools/by_part.py OUT            rewrites OUT in place and prints what it did
"""

import collections
import itertools
import pathlib
import re
import sys

UNSIGNED = {"uint8_t": 8, "uint16_t": 16, "uint32_t": 32}
# What the cuts of a group cost, against each other (choose): a read of bits a cut falls inside of is a join of the
# parts, a part written that the cuts do not bound is a mask, a read of bits that are not whole parts is a cast, and a
# variable of 32 bits that is not cut at 16 is a value held in 32 bits. A mask is the cheapest: the join is what the
# split meant to take out of the C, and a 32-bit value that is cut at 16 is the Z80's two registers.
JOIN, MASK, CAST, WIDE = 1.0, 0.15, 0.5, 6.0
# A caller's variable and the callee's pointer it is handed to may be cut each its own way, with a bridge at the call
# (None: one storage, one set of cuts, as batch 8 did): what a bridge costs by itself, its lines, over its joins and
# masks (bridge_cost). The choice starts from batch 8's cuts and moves one group at a time where the whole costs less
BRIDGE = 1.0
ROUNDS, SWEEPS = 4, 8      # (the choice's rounds, each with a count of the reads, and its sweeps over the groups)
# Whether a group may take back a cut its storage left out (the bits it reads alone then cost no cast, but each read of
# the whole is a join again: tried, 28 masks fewer for 29 16-bit and 18 32-bit joins more)
ADD_CUTS = False
# Whether a read through a pointer takes only the bits its value is used for ((uint8_t)*p_x reads 8), so that a call's
# bridge fills only what the callee reads (pointer_bits, demanded) and a pointer kept whole is handed only those bits
READ_BITS = True
# Whether the parts of a variable written with one value are written each with its own C where at most one of them is
# more than variables and numbers under the bitwise operators (bitwise), instead of through a split temporary
PART_OPS = True
# Whether the pointers kept whole because a caller hands them an address may be cut, with a bridge at every call
BARRIERS = True
# Whether the parameters by value that callers hold by parts may be cut as they are (value_cost)
VALUES = True
PURE = {"obj_addr", "obj_ref", "obj_from_ref", "ref_read8", "ref_read16", "ref_read32", "ref_step", "ref_link",
        "ref_at", "routine_of", "routine_stored", "if", "while", "for", "switch", "return", "sizeof"}
SIGNED = {"int8_t": 8, "int16_t": 16, "int32_t": 32, "int": 32}
TYPE_WORDS = set(UNSIGNED) | set(SIGNED) | {"bool", "void", "char", "float", "double", "ObjRef", "RomRef", "size_t", "unsigned",
                                             "signed", "long", "short", "struct", "const", "union", "enum",
                                             "uintptr_t", "intptr_t", "uint64_t", "int64_t"}
TOKEN = re.compile(r"""\s*(?:
      (?P<comment>//.*$|/\*.*?\*/)
    | (?P<num>(?:0[xX][0-9A-Fa-f]+|\d+(?:\.\d+)?)[uUlLfF]*)
    | (?P<id>[A-Za-z_]\w*)
    | (?P<str>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')
    | (?P<op><<=|>>=|\.\.\.|->|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||\+=|-=|\*=|/=|%=|&=|\^=|\|=|[-+*/%<>=!~&|^?:;,.(){}\[\]])
    )""", re.VERBOSE)
BINARY = [("||",), ("&&",), ("|",), ("^",), ("&",), ("==", "!="), ("<", ">", "<=", ">="), ("<<", ">>"),
          ("+", "-"), ("*", "/", "%")]
ASSIGN = {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="}


class ParseError(Exception):
    pass


class Node:
    __slots__ = ("kind", "op", "kids", "start", "end", "src")

    def __init__(self, kind, op, kids, start, end, src):
        self.kind, self.op, self.kids, self.start, self.end, self.src = kind, op, kids, start, end, src

    def text(self):
        return self.src[self.start:self.end]

    def bare(self):
        node = self
        while node.kind == "paren":
            node = node.kids[0]
        return node

    def walk(self):
        stack = [self]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(node.kids)


def synth(kind, op, kids, text):
    return Node(kind, op, kids, 0, len(text), text)


def tokenize(line):
    tokens, position = [], 0
    length = len(line.rstrip())
    while position < length:
        found = TOKEN.match(line, position)
        if not found:
            raise ParseError(f"no token at {line[position:]!r}")
        kind = found.lastgroup
        if kind != "comment":
            tokens.append((kind, found.group(kind), found.start(kind), found.end(kind)))
        position = found.end()
    return tokens


class Parser:
    def __init__(self, src, tokens):
        self.src, self.tokens, self.at = src, tokens, 0

    def peek(self, ahead=0):
        return self.tokens[self.at + ahead][1] if self.at + ahead < len(self.tokens) else None

    def next(self):
        token = self.tokens[self.at]
        self.at += 1
        return token

    def expect(self, text):
        if self.peek() != text:
            raise ParseError(f"wanted {text!r}, found {self.peek()!r} in {self.src!r}")
        return self.next()

    def done(self):
        return self.at >= len(self.tokens)

    def node(self, kind, op, kids, start):
        return Node(kind, op, kids, start, self.tokens[self.at - 1][3], self.src)

    def here(self):
        return self.tokens[self.at][2]

    def expression(self):
        start = self.here()
        left = self.ternary()
        if self.peek() in ASSIGN:
            op = self.next()[1]
            right = self.expression()
            return self.node("assign", op, [left, right], start)
        return left

    def ternary(self):
        start = self.here()
        condition = self.binary(0)
        if self.peek() == "?":
            self.next()
            yes = self.expression()
            self.expect(":")
            no = self.ternary()
            return self.node("ternary", "?", [condition, yes, no], start)
        return condition

    def binary(self, level):
        if level == len(BINARY):
            return self.unary()
        start = self.here()
        left = self.binary(level + 1)
        while self.peek() in BINARY[level]:
            op = self.next()[1]
            right = self.binary(level + 1)
            left = self.node("binary", op, [left, right], start)
        return left

    def type_at(self, ahead):
        """The index after a type's name starting 'ahead' tokens from here if it ends at ')', or None."""
        word = self.peek(ahead)
        if word not in TYPE_WORDS:
            return None
        while self.peek(ahead) in TYPE_WORDS or self.peek(ahead) == "*" \
                or self.peek(ahead - 1) in ("struct", "union", "enum"):
            ahead += 1
        return ahead if self.peek(ahead) == ")" else None

    def unary(self):
        start = self.here()
        word = self.peek()
        if word == "(" and self.type_at(1) is not None:
            end = self.type_at(1)
            self.next()
            kind = self.src[self.here():self.tokens[self.at + end - 2][3]]
            self.at += end - 1
            self.expect(")")
            operand = self.unary()
            return self.node("cast", kind, [operand], start)
        if word in ("!", "~", "-", "+", "*", "&", "++", "--"):
            self.next()
            operand = self.unary()
            return self.node("unary", word, [operand], start)
        if word == "sizeof":
            self.next()
            depth = 0
            while True:
                token = self.next()[1]
                depth += token == "("
                depth -= token == ")"
                if depth == 0:
                    return self.node("num", "sizeof", [], start)
        return self.postfix()

    def postfix(self):
        start = self.here()
        kind, word = self.next()[:2]
        if kind == "num":
            node = self.node("num", word, [], start)
        elif kind == "str":
            node = self.node("str", word, [], start)
        elif kind == "id":
            node = self.node("id", word, [], start)
        elif word == "(":
            inner = self.expression()
            self.expect(")")
            node = self.node("paren", "()", [inner], start)
        elif word == "{":
            items = []
            while self.peek() != "}":
                items.append(self.expression())
                if self.peek() == ",":
                    self.next()
            self.next()
            node = self.node("list", "{}", items, start)
        else:
            raise ParseError(f"unexpected {word!r} in {self.src!r}")
        while True:
            word = self.peek()
            if word == "(":
                self.next()
                arguments = []
                while self.peek() != ")":
                    arguments.append(self.expression() if self.peek() not in TYPE_WORDS else self.type_argument())
                    if self.peek() == ",":
                        self.next()
                self.next()
                node = self.node("call", "()", [node] + arguments, start)
            elif word == "[":
                self.next()
                index = self.expression()
                self.expect("]")
                node = self.node("index", "[]", [node, index], start)
            elif word in (".", "->"):
                self.next()
                name = self.next()[1]
                node = self.node("member", word + name, [node], start)
            elif word in ("++", "--"):
                self.next()
                node = self.node("postfix", word, [node], start)
            else:
                return node

    def type_argument(self):
        start = self.here()
        while self.peek() not in (",", ")"):
            self.next()
        return self.node("num", "type", [], start)


# ---- the program ----

def number(word):
    word = word.rstrip("uUlL")
    return int(word, 16) if word[:2].lower() == "0x" else int(word, 10)


def const_value(node):
    node = node.bare()
    if node.kind == "num":
        if node.op in ("sizeof", "type") or "." in node.op:
            return None
        return number(node.op)
    if node.kind == "unary" and node.op == "~":
        value = const_value(node.kids[0])
        return None if value is None else ~value & 0xFFFFFFFF
    return None


class Function:
    def __init__(self, name, file, start, end, prefix, params):
        self.name, self.file, self.start, self.end = name, file, start, end
        self.prefix = prefix            # "static bool " ...
        self.params = params            # [(type text, pointer depth, name)]
        self.lines = []                 # parsed body lines
        self.types = {}                 # local and parameter name -> (type text, pointer depth)
        self.pointers = set()           # the names of the pointer parameters of integers
        self.identifiers = set()


class Line:
    __slots__ = ("raw", "kind", "indent", "exprs", "data", "tail")

    def __init__(self, raw, kind, indent, exprs=(), data=None, tail=""):
        self.raw, self.kind, self.indent, self.exprs, self.data, self.tail = raw, kind, indent, list(exprs), data, tail


HEADER = re.compile(r"^((?:static |const )*(?:(?:struct|union|enum) )?\w+(?: \*+| )\*?)(\w+)\((.*)\)$")
DECLARATION = re.compile(r"^(?:static |const )*(?:(?:struct|union|enum) \w+|unsigned \w+|\w+)(?= +\**[A-Za-z_])")
NOT_TYPES = {"return", "else", "goto", "case", "if", "while", "for", "switch", "do", "sizeof"}


def split_top(text, sep=","):
    parts, depth, last = [], 0, 0
    for index, char in enumerate(text):
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == sep and depth == 0:
            parts.append(text[last:index])
            last = index + 1
    parts.append(text[last:])
    return parts


def parse_params(text):
    if text.strip() in ("", "void"):
        return []
    found = []
    for part in split_top(text):
        match = re.match(r"^\s*(.*?)\s*(\**)\s*(\w+)\s*((?:\[[^\]]*\])*)\s*$", part)
        if not match:
            return None
        found.append((match.group(1), len(match.group(2)) + bool(match.group(4)), match.group(3)))
    return found


def parse_line(raw):
    indent = raw[:len(raw) - len(raw.lstrip())]
    tokens = tokenize(raw)
    if not tokens:
        return Line(raw, "other", indent)
    words = [token[1] for token in tokens]
    parser = Parser(raw, tokens)
    tail = raw[tokens[-1][3]:]
    first = words[0]
    if first in ("{", "}", "break", "continue", "goto", "case", "default") and not (first == "}" and "while" in words):
        return Line(raw, "other", indent)
    if words[-1] == ":" and len(words) == 2:
        return Line(raw, "other", indent)
    if first in ("if", "while", "switch") or words[:2] == ["else", "if"]:
        lead = 2 if first == "else" else 1
        parser.at = lead
        parser.expect("(")
        condition = parser.expression()
        parser.expect(")")
        if not parser.done() and words[parser.at:] != [";"]:
            raise ParseError(f"more after the condition: {raw!r}")
        return Line(raw, "head", indent, [condition], tail=tail)
    if words[:2] == ["}", "while"]:
        parser.at = 2
        parser.expect("(")
        condition = parser.expression()
        return Line(raw, "head", indent, [condition], tail=tail)
    if first in ("else", "do"):
        if len(words) > 1:
            raise ParseError(f"a statement after {first}: {raw!r}")
        return Line(raw, "other", indent)
    if first == "for":
        parser.at = 1
        parser.expect("(")
        exprs = []
        while parser.peek() != ")":
            if parser.peek() == ";":
                parser.next()
                continue
            if parser.peek() in TYPE_WORDS:
                raise ParseError(f"a declaration in a for: {raw!r}")
            exprs.append(parser.expression())
            while parser.peek() == ",":
                parser.next()
                exprs.append(parser.expression())
        parser.next()
        if not parser.done():
            raise ParseError(f"more after the for: {raw!r}")
        return Line(raw, "for", indent, exprs, tail=tail)
    if words[-1] != ";":
        raise ParseError(f"no semicolon: {raw!r}")
    if first == "return":
        if len(words) == 2:
            return Line(raw, "other", indent)
        parser.at = 1
        value = parser.expression()
        parser.expect(";")
        return Line(raw, "return", indent, [value], tail=tail)
    match = DECLARATION.match(raw.lstrip())
    if match and match.group(0).split()[-1] not in NOT_TYPES:
        kind = match.group(0)
        while parser.here() < len(indent) + len(kind):
            parser.next()
        declarators = []
        while True:
            depth = 0
            while parser.peek() == "*":
                parser.next()
                depth += 1
            name = parser.next()[1]
            dims = ""
            while parser.peek() == "[":
                begin = parser.here()
                while parser.next()[1] != "]":
                    pass
                dims += raw[begin:parser.tokens[parser.at - 1][3]]
            value = None
            if parser.peek() == "=":
                parser.next()
                value = parser.expression()
            declarators.append((depth, name, dims, value))
            if parser.peek() == ",":
                parser.next()
                continue
            parser.expect(";")
            break
        return Line(raw, "declare", indent, [d[3] for d in declarators if d[3] is not None], (kind, declarators), tail)
    value = parser.expression()
    parser.expect(";")
    if not parser.done():
        raise ParseError(f"more than one statement: {raw!r}")
    return Line(raw, "statement", indent, [value], tail=tail)


class Program:
    def __init__(self, out):
        self.out = out
        self.header = (out / "program.h").read_text(encoding="utf-8").split("\n")
        self.files = {path: path.read_text(encoding="utf-8").split("\n") for path in sorted(out.glob("*.c"))}
        self.functions = {}
        self.global_types = {}        # name -> (type text, pointer depth)
        self.fields = {}              # field name -> (widest unsigned bits, or 33 where one is signed or not an integer)
        self.returns = {}             # function name -> return type text
        self.macro_structs = {}       # OBJECT, ANICMD... -> the structure its pointer is of
        self.struct_fields = {}       # (structure, field) -> widest bits
        self.constants = {}           # a #define of one number -> it
        self.scan_header()
        for path, lines in self.files.items():
            self.scan_file(path, lines)

    def field(self, struct, name, kind, depth):
        bits = UNSIGNED.get(kind, 33) if not depth else 33
        self.fields[name] = max(self.fields.get(name, 0), bits)
        self.struct_fields[struct, name] = max(self.struct_fields.get((struct, name), 0), bits)

    def scan_header(self):
        member = re.compile(r"^\s+(?:const |volatile )*((?:struct |union |enum )?\w+)\s+(\**)\s*(\w+)\s*((?:\[[^\]]*\])*)\s*;")
        depth = 0
        struct = None
        for line in self.header:
            code = line.split("//")[0]
            if not depth:
                found = re.match(r"^struct (\w+)", code)
                struct = found.group(1) if found else struct
                found = re.match(r"#define (\w+)\(\w+\) \(\((?:const )?struct (\w+) \*\)", code)
                if found:
                    self.macro_structs[found.group(1)] = found.group(2)
                found = re.match(r"#define (\w+) (0x[0-9A-Fa-f]+|\d+)u?\s*$", code)
                if found:
                    self.constants[found.group(1)] = number(found.group(2))
            if depth:
                found = member.match(code)
                if found:
                    self.field(struct, found.group(3), found.group(1), len(found.group(2)))
                else:
                    other = re.match(r"^\s+(?:const )*(\w+)\s+([\w\s,\[\]]+);", code)
                    if other:
                        for name in other.group(2).split(","):
                            self.field(struct, name.strip().split("[")[0], other.group(1), 0)
            elif re.match(r"^extern ", code):
                found = re.match(r"^extern (?:const )*((?:struct )?\w+)\s+(\**)\s*(\w+)", code)
                if found:
                    self.global_types[found.group(3)] = (found.group(1), len(found.group(2)))
            elif code.startswith("#define"):
                found = re.match(r"#define (\w+) (?:\(\*?\()?\s*(?:\*\(\w+ \*\))?RAM(8|16|32)\(", code)
                if found:
                    self.global_types[found.group(1)] = (f"uint{found.group(2)}_t", 0)
            else:
                found = HEADER.match(code.rstrip().rstrip(";"))
                if found:
                    self.returns[found.group(2)] = found.group(1).replace("static ", "").strip()
            depth += code.count("{") - code.count("}")

    def scan_file(self, path, lines):
        index = 0
        while index < len(lines):
            found = HEADER.match(lines[index]) if index + 1 < len(lines) and lines[index + 1] == "{" else None
            if not found:
                if index + 1 < len(lines) and lines[index + 1] == "{" and lines[index].endswith(")"):
                    raise SystemExit(f"by_part: {path.name}:{index + 1}: a function not understood: {lines[index]!r}")
                top = re.match(r"^(?:static )?(?:const )?((?:struct )?\w+)\s+(\**)\s*(\w+)\s*(?:\[[^\]]*\])*\s*(?:=|;|,)",
                               lines[index])
                if top and top.group(1) not in NOT_TYPES:
                    self.global_types[top.group(3)] = (top.group(1), len(top.group(2)))
                index += 1
                continue
            params = parse_params(found.group(3))
            if params is None:
                raise SystemExit(f"by_part: {path.name}: parameters of {found.group(2)}: {found.group(3)!r}")
            end = index + 2
            while lines[end] != "}":
                end += 1
            function = Function(found.group(2), path, index, end, found.group(1), params)
            for kind, depth, name in params:
                function.types[name] = (kind, depth)
                function.identifiers.add(name)
                if depth == 1 and kind in UNSIGNED:
                    function.pointers.add(name)
            for number_, raw in enumerate(lines[index + 2:end]):
                try:
                    line = parse_line(raw)
                except (ParseError, IndexError) as error:
                    raise SystemExit(f"by_part: {path.name}:{index + 3 + number_}: {error}: {raw!r}")
                if line.kind == "declare":
                    kind, declarators = line.data
                    for depth, name, dims, _ in declarators:
                        kind_ = (kind, depth + bool(dims))
                        if function.types.get(name, kind_) != kind_:
                            function.types[name] = ("mixed", 0)    # (two variables of one name: stays whole)
                        else:
                            function.types[name] = kind_
                        function.identifiers.add(name)
                for expr in line.exprs:
                    for node in expr.walk():
                        if node.kind == "id":
                            function.identifiers.add(node.op)
                function.lines.append(line)
            self.functions[function.name] = function
            self.returns[function.name] = found.group(1).replace("static ", "").strip()
            index = end + 1


# ---- the values of one name apart ----
#
# The writer gives the values of a register that are never read together one variable where their widths match. An
# address handed to a new object and, further down, a byte written into the same register are two variables: split
# first, so that only the one written by parts is split.

def statements(lines):
    """The function's lines as a tree: ("line", index), ("if", index, then, else), ("loop", index, body),
    ("switch", index, body), ("do", index of its while, body), ("block", [them])."""
    code = [index for index, line in enumerate(lines) if line.raw.strip() and not line.raw.lstrip().startswith(("//", "/*"))]

    def one(at):
        index = code[at]
        word = lines[index].raw.strip()
        if word == "{":
            found, at = [], at + 1
            while lines[code[at]].raw.strip() not in ("}", "};"):
                node, at = one(at)
                found.append(node)
            return ("block", found), at + 1
        if word.startswith(("if (", "else if (")):
            then, at = one(at + 1)
            other = None
            if at < len(code):
                following = lines[code[at]].raw.strip()
                if following == "else":
                    other, at = one(at + 1)
                elif following.startswith("else if ("):
                    other, at = one(at)
            return ("if", index, then, other), at
        if word.startswith(("while (", "for (", "switch (")):
            body, at = one(at + 1)
            return ("switch" if word.startswith("switch") else "loop", index, body), at
        if word == "do":
            found, at = [], at + 2
            while not lines[code[at]].raw.strip().startswith("} while"):
                node, at = one(at)
                found.append(node)
            return ("do", code[at], ("block", found)), at + 1
        if word.startswith("goto") or re.match(r"^[A-Za-z_]\w*:(?: ;)?$", word) and word != "default:":
            raise ParseError(f"a flow the webs do not follow: {word!r}")
        return ("line", index), at + 1

    found, at = [], 0
    while at < len(code):
        node, at = one(at)
        found.append(node)
    return ("block", found)


def successors(lines):
    """({line: the lines that run next}, the first line); -1 is the function's end."""
    following = {}

    def build(node, after, out, again):
        kind = node[0]
        if kind == "block":
            for each in reversed(node[1]):
                after = build(each, after, out, again)
            return after
        index = node[1]
        word = lines[index].raw.strip()
        if kind == "do":
            body = build(node[2], index, after, index)
            following[index] = [body, after]
            return body
        if kind == "line":
            following[index] = [-1] if word.startswith("return") else [out] if word == "break;" \
                else [again] if word == "continue;" else [after]
        elif kind == "if":
            following[index] = [build(node[2], after, out, again), build(node[3], after, out, again) if node[3] else after]
        elif kind == "loop":
            body = build(node[2], index, after, index)
            following[index] = [body] if word.startswith("for (;;)") else [body, after]
        else:
            body = node[2]
            build(body, after, after, again)
            entries = [each[1] for each in body[1] if each[0] == "line"
                       and lines[each[1]].raw.strip().startswith(("case ", "default:"))]
            if not any(lines[each].raw.strip().startswith("default:") for each in entries):
                entries.append(after)
            following[index] = entries
        return index

    first = build(statements(lines), -1, -1, -1)
    return following, first


def events(line, names):
    """What a line does to the variables of 'names', in order: (reads [(name, node)], handed [(name, node)],
    writes [(name, node or None, keeps)])."""
    reads, handed, writes = [], [], []
    top = line.exprs[0] if line.kind == "statement" else None
    target = None
    if top is not None and top.kind == "assign" and top.kids[0].bare().kind == "id":
        target = top.kids[0].bare()
    for expr in line.exprs:
        stack = [expr]
        while stack:
            node = stack.pop()
            if node is target and top.op == "=":
                continue
            if node.kind == "unary" and node.op == "&" and node.kids[0].bare().kind == "id":
                inner = node.kids[0].bare()
                if inner.op in names:
                    handed.append((inner.op, inner))
                continue
            if node.kind == "id" and node.op in names:
                reads.append((node.op, node))
            stack.extend(node.kids)
    if target is not None and target.op in names:
        writes.append((target.op, target))
    return reads, handed, writes


def split_values(function):
    """Gives each set of values of a name that are never read together its own name, where some are written by
    parts and others not. Returns the count of names made."""
    partial = set()
    for line in function.lines:
        if line.kind == "statement" and line.exprs[0].kind == "assign":
            top = line.exprs[0]
            name = variable_of(function, top.kids[0])
            if name is not None and top.op == "=" and width_of(function, name) and partial_masks(function, name, top.kids[1]):
                partial.add(name)
    parameters = {name for _, _, name in function.params}
    names = {name for name in partial - parameters - function.pointers if not name.startswith("ignored")}
    if not names:
        return 0
    following, first = successors(function.lines)
    done = {}
    for index, line in enumerate(function.lines):
        if line.kind == "declare":
            done[index] = ([], [], [(name, None) for _, name, _, _ in line.data[1] if name in names])
        else:
            done[index] = events(line, names)
    webs = Union()
    before = {first: {}}
    pending = [first]
    while pending:
        index = pending.pop()
        if index < 0:
            continue
        state = dict(before[index])
        reads, handed, writes = done.get(index, ([], [], []))
        for name, _ in reads + handed:
            for each in state.get(name, ()):
                webs.join(next(iter(state[name])), each)
        for name, _ in handed:
            here = (name, index)
            for each in state.get(name, ()):
                webs.join(here, each)
            webs.find(here)
            state[name] = frozenset([here])
        for name, _ in writes:
            here = (name, index)
            webs.find(here)
            if any(read == name for read, _ in reads):
                for each in state.get(name, ()):
                    webs.join(here, each)
            state[name] = frozenset([here])
        for after in following.get(index, ()):
            old = before.get(after)
            merged = state if old is None else {name: old.get(name, frozenset()) | state.get(name, frozenset())
                                                for name in set(old) | set(state)}
            if old != merged:
                before[after] = dict(merged)
                pending.append(after)
    # (which webs have a partial write)
    parted = set()
    for index, line in enumerate(function.lines):
        for name, _ in done[index][2]:
            if index in before and line.kind == "statement" and partial_masks(function, name, line.exprs[0].kids[1] if line.exprs[0].kind == "assign" else line.exprs[0]):
                parted.add(webs.find((name, index)))
    of_name = {}
    for item in list(webs.parent):
        of_name.setdefault(item[0], set()).add(webs.find(item))
    renamed, added = {}, {}
    declared = {name: index for index, line in enumerate(function.lines) if line.kind == "declare"
                for _, name, _, _ in line.data[1]}
    for name, roots in of_name.items():
        if len(roots) < 2 or not roots & parted or not roots - parted or name not in declared:
            continue
        kept = webs.find((name, declared[name]))
        # (the webs written by parts move to names of their own; the others keep it)
        for root in sorted(roots & parted - {kept}, key=lambda root: root[1]):
            base = re.sub(r"_\d+$", "", name)
            number = 2
            while f"{base}_{number}" in function.identifiers:
                number += 1
            renamed[root] = f"{base}_{number}"
            function.identifiers.add(renamed[root])
            added.setdefault(name, []).append(renamed[root])
    if not renamed:
        return 0
    changes = {}    # line -> [(start, end, new name)]
    for index, line in enumerate(function.lines):
        if index not in before or line.kind == "declare":
            continue
        reads, handed, writes = done[index]
        state = before[index]
        for name, node in reads + handed:
            if state.get(name):
                new = renamed.get(webs.find(next(iter(state[name]))))
                if new is None and (name, node) in handed:
                    new = renamed.get(webs.find((name, index)))
                if new:
                    changes.setdefault(index, []).append((node.start, node.end, new))
            elif (name, node) in handed and renamed.get(webs.find((name, index))):
                changes.setdefault(index, []).append((node.start, node.end, renamed[webs.find((name, index))]))
        for name, node in writes:
            new = renamed.get(webs.find((name, index)))
            if new:
                changes.setdefault(index, []).append((node.start, node.end, new))
    for index, found in changes.items():
        raw = function.lines[index].raw
        for start, end, new in sorted(set(found), reverse=True):    # (x |= y reads and writes one x)
            raw = raw[:start] + new + raw[end:]
        function.lines[index] = parse_line(raw)
    for name, new in added.items():
        index = declared[name]
        line = function.lines[index]
        kind = function.types[name][0]
        raw = line.raw.rstrip()
        assert raw.endswith(";"), raw
        function.lines[index] = parse_line(raw[:-1] + "".join(f", {each} = 0" for each in new) + ";" + line.tail)
        for each in new:
            function.types[each] = function.types[name]
    return len(renamed)


# ---- which variables split, and at which boundaries ----

class Union:
    def __init__(self):
        self.parent = {}

    def find(self, item):
        parent = self.parent.setdefault(item, item)
        while parent != self.parent[parent]:
            parent = self.parent[parent]
        while item != parent:
            self.parent[item], item = parent, self.parent[item]
        return parent

    def join(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.parent[b] = a


def address(program, node):
    """True for a constant that is an address: its number stays whole where the C writes it."""
    node = node.bare()
    if node.kind == "id":
        return node.op.endswith(("_ADDRESS", "_ROUTINE")) or program.constants.get(node.op, 0) > 0xFFFF
    if node.kind == "call":     # (a routine kept in a field or a variable: its address, by name)
        return node.kids[0].bare().kind == "id" and node.kids[0].bare().op == "ROUTINE"
    return node.kind == "num" and (const_value(node) or 0) > 0xFFFF


def whole_parameters(program):
    """(function, parameter) of the parameters by value some caller hands an address: the signature keeps them
    whole, and the body takes their parts."""
    found = set()
    for function in program.functions.values():
        for line in function.lines:
            for expr in line.exprs:
                for node in expr.walk():
                    if node.kind != "call" or node.kids[0].bare().kind != "id":
                        continue
                    target = program.functions.get(node.kids[0].bare().op)
                    if target is None:
                        continue
                    for argument, (kind, depth, name) in zip(node.kids[1:], target.params):
                        if not depth and address(program, argument):
                            found.add((target.name, name))
    return found


def barrier_parameters(program):
    """(function, pointer parameter) that carry no cuts from one caller to another: some caller hands them a
    variable that holds an address and is written by no part, which stays whole. A split variable goes through one
    as a whole value, joined before the call and parted after it."""
    partial, addressed = set(), set()
    for function in program.functions.values():
        for line in function.lines:
            if line.kind == "statement" and line.exprs[0].kind == "assign":
                top = line.exprs[0]
                name = variable_of(function, top.kids[0])
                if name is None or top.op != "=" or not width_of(function, name):
                    continue
                if partial_masks(function, name, top.kids[1]):
                    partial.add((function.name, name))
                elif address(program, top.kids[1]):
                    addressed.add((function.name, name))
    found = set()
    for function in program.functions.values():
        for line in function.lines:
            for expr in line.exprs:
                for node in expr.walk():
                    if node.kind != "call" or node.kids[0].bare().kind != "id":
                        continue
                    target = program.functions.get(node.kids[0].bare().op)
                    if target is None:
                        continue
                    for argument, (kind, depth, name) in zip(node.kids[1:], target.params):
                        argument = argument.bare()
                        if name not in target.pointers or argument.kind != "unary" or argument.op != "&":
                            continue
                        inner = argument.kids[0].bare()
                        if (function.name, inner.op) in addressed - partial and (target.name, name) not in partial:
                            found.add((target.name, name))
    return found


def only_addressed(function):
    """The locals whose only use is their address: the variables calls hand results nothing reads."""
    addressed, read = set(), set()
    for line in function.lines:
        for expr in line.exprs:
            stack = [expr]
            while stack:
                node = stack.pop()
                if node.kind == "unary" and node.op == "&" and node.kids[0].bare().kind == "id":
                    addressed.add(node.kids[0].bare().op)
                    continue
                if node.kind == "id":
                    read.add(node.op)
                stack.extend(node.kids)
    return {name for name in addressed - read if name in function.types and name.startswith("ignored")}


def variable_of(function, node):
    """The name of the variable 'node' is (x, or *p for a pointer parameter), or None."""
    node = node.bare()
    if node.kind == "id":
        return node.op if node.op in function.types and node.op not in function.pointers else None
    if node.kind == "unary" and node.op == "*":
        inner = node.kids[0].bare()
        if inner.kind == "id" and inner.op in function.pointers:
            return inner.op
    return None


def width_of(function, name):
    kind, depth = function.types[name]
    if name in function.pointers:
        return UNSIGNED.get(kind)
    return UNSIGNED.get(kind) if depth == 0 else None


def partial_masks(function, name, value):
    """The masks K of each (name & K) in the chain of ors at the top of 'value'."""
    value = value.bare()
    while value.kind == "cast" and UNSIGNED.get(value.op, 0) >= (width_of(function, name) or 33):
        value = value.kids[0].bare()
    if value.kind != "binary":
        return []
    if value.op == "|":
        return partial_masks(function, name, value.kids[0]) + partial_masks(function, name, value.kids[1])
    if value.op == "&" and variable_of(function, value.kids[0]) == name:
        keep = const_value(value.kids[1])
        return [keep] if keep is not None else []
    return []


def pointer_bits(program):
    """({(function, pointer parameter): the bits its function may read through it}, {...: the bits it may write}):
    what a bridge at the call fills before it and takes back after it. A partial write reads the bits it keeps; any
    other use of the pointer than a whole write through it reads every bit, and handed on to another function's
    pointer it reads and writes what that one does."""
    reads, writes, handed = {}, {}, collections.defaultdict(set)
    for function in program.functions.values():
        for pointer in function.pointers:
            full = mask_of(width_of(function, pointer) or 32)
            read = write = 0
            for line in function.lines:
                exprs = list(line.exprs)
                top = exprs[0] if line.kind == "statement" else None
                uses = sum(1 for expr in exprs for node in expr.walk() if node.kind == "id" and node.op == pointer)
                if not uses:
                    continue
                if top is not None and top.kind == "assign" and variable_of(function, top.kids[0]) == pointer:
                    others = sum(1 for node in top.kids[1].walk() if node.kind == "id" and node.op == pointer)
                    if top.op != "=":
                        read, write = full, full
                        continue
                    keeps = partial_masks(function, pointer, top.kids[1])
                    if not others:
                        write = full
                    elif len(keeps) == others:
                        for keep in keeps:
                            read |= keep & full
                            write |= ~keep & full
                    else:
                        read, write = full, full
                    continue
                for expr in exprs:
                    for node in expr.walk():
                        if node.kind != "call" or node.kids[0].bare().kind != "id":
                            continue
                        target = program.functions.get(node.kids[0].bare().op)
                        for argument, (_, _, param) in zip(node.kids[1:], target.params if target else ()):
                            argument = argument.bare()
                            if argument.kind == "id" and argument.op == pointer and param in target.pointers:
                                handed[function.name, pointer].add((target.name, param))
                                uses -= 1
                if uses and READ_BITS:
                    # (a read through the pointer reads only the bits its value is used for: (uint8_t)*p_x, a
                    # declaration of 8 bits that *p_x starts...; the pointer handed to a call's pointer is above)
                    handed_here = sum(1 for expr in exprs for node in expr.walk()
                                      if node.kind == "id" and node.op == pointer) - uses
                    found, other = 0, -handed_here
                    for expr, top in zip(exprs, tops(function, line, exprs)):
                        bits, rest = demanded(expr, pointer, top & full)
                        found |= bits
                        other += rest
                    if other or found & ~full:
                        read, write = full, full
                    else:
                        read |= found
                elif uses:
                    read, write = full, full
            reads[function.name, pointer], writes[function.name, pointer] = read, write
    changed = True
    while changed:
        changed = False
        for slot, targets in handed.items():
            for target in targets:
                read = reads[slot] | reads.get(target, mask_of(32))
                write = writes[slot] | writes.get(target, mask_of(32))
                if (read, write) != (reads[slot], writes[slot]):
                    reads[slot], writes[slot], changed = read, write, True
    return reads, writes


def tops(function, line, exprs):
    """The bits each of a line's expressions is used for: a declaration's start value or a value put into a variable
    as many as the variable holds, the rest all 32."""
    if line.kind == "declare":
        kind = line.data[0].split()[-1]
        width = UNSIGNED.get(kind) or SIGNED.get(kind)
        values = [(depth, dims) for depth, _, dims, value in line.data[1] if value is not None]
        return [mask_of(width) if width and not depth and not dims else mask_of(32) for depth, dims in values]
    found = []
    for expr in exprs:
        if expr.kind == "assign" and expr.op == "=":
            name = variable_of(function, expr.kids[0])
            width = width_of(function, name) if name is not None and name not in function.pointers else None
            found.append(mask_of(width) if width else mask_of(32))
        else:
            found.append(mask_of(32))
    return found


def demanded(node, pointer, bits):
    """(the bits of *pointer that 'node' uses, where only 'bits' of its own value are used; how many times the
    pointer is used otherwise than read through, or handed to a call: those read every bit)."""
    node = node.bare()
    if node.kind == "unary" and node.op == "*" and node.kids[0].bare().kind == "id" \
            and node.kids[0].bare().op == pointer:
        return bits, 0
    if node.kind == "id":
        return 0, int(node.op == pointer)
    if node.kind == "call" and node.kids[0].bare().kind == "id":
        # (a value handed is used whole; the pointer itself handed is a use of it, which pointer_bits takes back
        # where it goes to a pointer of a function it knows)
        found, other = 0, 0
        for argument in node.kids[1:]:
            got = demanded(argument, pointer, mask_of(32))
            found, other = found | got[0], other + got[1]
        return found, other
    if node.kind == "cast" and (node.op in UNSIGNED or node.op in SIGNED):
        width = UNSIGNED.get(node.op) or SIGNED[node.op]
        return demanded(node.kids[0], pointer, mask_of(width) if bits else 0)
    if node.kind == "assign" and node.op == "=":
        found, other = demanded(node.kids[1], pointer, bits or mask_of(32))
        target = node.kids[0].bare()
        if not (target.kind == "id" or target.kind == "unary" and target.op == "*"):
            got = demanded(node.kids[0], pointer, mask_of(32))
            found, other = found | got[0], other + got[1]
        elif target.kind == "id" and target.op == pointer:
            other += 1
        return found, other
    if node.kind == "binary":
        left, right = node.kids
        shift = const_value(right)
        if node.op == "&":
            keep = const_value(right)
            if keep is not None:
                return demanded(left, pointer, bits & keep)
            keep = const_value(left)
            if keep is not None:
                return demanded(right, pointer, bits & keep)
        if node.op in ("|", "^"):
            a, b = demanded(left, pointer, bits), demanded(right, pointer, bits)
            return a[0] | b[0], a[1] + b[1]
        if node.op == ">>" and shift is not None:
            # (bits shifted in from above the top are its sign where the value is signed: the top bit is read)
            found, other = demanded(left, pointer, bits << shift & mask_of(32) | (1 << 31 if bits >> (32 - shift) else 0)
                                    if 0 <= shift < 32 else mask_of(32))
            return found, other + demanded(right, pointer, mask_of(32))[1]
        if node.op == "<<" and shift is not None:
            found, other = demanded(left, pointer, bits >> shift)
            return found, other + demanded(right, pointer, mask_of(32))[1]
        if node.op in ("+", "-", "*") and bits:
            low = mask_of(bits.bit_length())
            a, b = demanded(left, pointer, low), demanded(right, pointer, low)
            return a[0] | b[0], a[1] + b[1]
    found, other = 0, 0
    for kid in node.kids:
        got = demanded(kid, pointer, mask_of(32))
        found, other = found | got[0], other + got[1]
    return found, other


def bridgeable(function, line):
    """{id(call node): the names of the variables its pointer arguments take} for the calls of 'line' where a caller's
    variable and the callee's pointer may be cut each its own way: the bridge fills the callee's parts before the line
    and takes them back after it, so the line has to be one the bridge can stand around (a statement, a return or an
    if), with only that call handing pointers, not under && || ?:, and the variable named nowhere else in it."""
    if not (line.kind in ("statement", "return") or line.kind == "head" and line.raw.lstrip().startswith("if (")):
        return {}
    handing, counts, guarded = [], collections.Counter(), set()
    for expr in line.exprs:
        stack = [(expr, False)]
        while stack:
            node, under = stack.pop()
            if node.kind == "id":
                counts[node.op] += 1
            if node.kind == "call":
                taken = []
                for argument in node.kids[1:]:
                    argument = argument.bare()
                    if argument.kind == "unary" and argument.op == "&" and argument.kids[0].bare().kind == "id":
                        taken.append(argument.kids[0].bare().op)
                    elif argument.kind == "id" and argument.op in function.pointers:
                        taken.append(argument.op)
                if taken:
                    handing.append((node, taken))
                    if under:
                        guarded.add(id(node))
            inner = under or node.kind == "ternary" or node.kind == "binary" and node.op in ("&&", "||")
            stack.extend((kid, inner) for kid in node.kids)
    if len(handing) != 1 or id(handing[0][0]) in guarded:
        return {}
    node, taken = handing[0]
    return {id(node): {name for name in taken if counts[name] == 1}}


def runs(bits):
    """The (low, high) of each run of set bits of a number."""
    found, low = [], None
    for position in range(34):
        if bits >> position & 1:
            low = position if low is None else low
        elif low is not None:
            found.append((low, position))
            low = None
    return found


def cost(width, reads, writes, chosen, wide=0, each=False):
    """What the cuts 'chosen' cost a group of variables of 'width' bits: 'reads' is {(offset, width): how many times
    those bits are read}, 'writes' [[(low, high)]] the parts each partial write sets, 'wide' the variables of the group
    that are 32 bits; 'each': a read is a join for each cut inside it (the C joins the parts two at a time), not one."""
    bounds = {0, width, *chosen}
    joins = sum(number * (sum(offset < cut < offset + size for cut in chosen) if each else 1)
                for (offset, size), number in reads.items()
                if any(offset < cut < offset + size for cut in chosen))
    casts = sum(number for (offset, size), number in reads.items()
                if not any(offset < cut < offset + size for cut in chosen)
                and not (offset in bounds and offset + size in bounds))
    masks = sum(1 for write in writes if any(low not in bounds or high not in bounds for low, high in write))
    return JOIN * joins + MASK * masks + CAST * casts + (WIDE * wide if width == 32 and 16 not in chosen else 0)


def choose(width, reads, writes, candidates, wide=0):
    """The cuts among 'candidates' that cost least (cost)."""
    best, found = None, ()
    for count in range(len(candidates) + 1):
        for chosen in itertools.combinations(candidates, count):
            spent = cost(width, reads, writes, chosen, wide)
            if best is None or spent < best:
                best, found = spent, chosen
    return found


def bridge_cost(mine, theirs, reads, writes):
    """What a bridge at a call costs between a caller's variable cut at 'mine' and the callee's pointer cut at 'theirs'
    (the bounds, 0 and the width included), where the callee may read the bits 'reads' and write 'writes': each of its
    parts it reads is filled from the caller's (a join where a cut of the caller's falls inside it, a cast where it is
    not whole parts), and each part of the caller's is written back from the ones it writes (a join where it is made
    of two, a mask where they cover it in part). Cut alike, nothing: the parts are handed as they are."""
    if list(mine) == list(theirs):
        return 0.0
    total = BRIDGE
    lanes = list(zip(theirs, theirs[1:]))
    for a, b in lanes:
        if reads & mask_of(b - a) << a:
            if any(a < cut < b for cut in mine):
                total += JOIN * sum(a < cut < b for cut in mine)
            elif a not in mine or b not in mine:
                total += CAST
    back = [(a, b) for a, b in lanes if writes & mask_of(b - a) << a]
    for low, high in zip(mine, mine[1:]):
        pieces = [(max(low, a), min(high, b)) for a, b in back if a < high and b > low]
        if not pieces:
            continue
        if sum(b - a for a, b in pieces) < high - low:
            total += MASK
        if len(pieces) > 1:
            total += JOIN * (len(pieces) - 1)
    return total


def value_cost(mine, theirs):
    """What handing a caller's variable cut at 'mine' to a parameter by value cut at 'theirs' costs: each part of the
    parameter is taken from the variable (a join where a cut of the caller's falls inside it, a cast where it is not
    whole parts)."""
    total = 0.0
    for a, b in zip(theirs, theirs[1:]):
        if any(a < cut < b for cut in mine):
            total += JOIN * sum(a < cut < b for cut in mine)
        elif a not in mine or b not in mine:
            total += CAST
    return total


def analyse(program):
    """(the groups of variables that share their parts, {group: its cuts}, the sinks, the groups kept whole)."""
    barriers = barrier_parameters(program)
    while True:
        groups, splits, sinks, pinned = grouped(program, barriers)
        # (a barrier that splits after all, handed on to a parameter that does, is none)
        split = {each for each in barriers if program.wide.find(each) in program.storage_splits}
        if not split:
            return groups, splits, sinks, pinned
        barriers -= split


def grouped(program, barriers):
    """{slot's group: the cuts (sorted bit positions from 0 to the width)} of the variables that split.

    Two unions: 'wide' joins a caller's variable and the callee's pointer it is handed to, at every call, as one
    storage (the cuts the writes give a group of them are the candidates); 'groups' joins them only where the call
    cannot have a bridge (bridgeable), so that elsewhere each side is cut by its own reads and writes."""
    groups, cuts, pinned = Union(), {}, set()
    wide = Union()
    program.links = []        # [(caller's slot, callee's slot)] of each call with a bridge
    program.barrier_links = []    # [(caller's slot, barrier's slot, whether the call can have a bridge)]
    program.value_links = []      # [(caller's variable, callee's parameter by value)] where it is handed whole
    program.barriers = barriers
    sinks = {}
    program.cleared = {}      # (function, variable): [the runs of bits each of its partial writes sets]
    for function in program.functions.values():
        sinks[function.name] = only_addressed(function)
    for function in program.functions.values():
        called = set()    # ids of the nodes that are a call's function or an argument taken care of

        def pin(name):
            pinned.add((function.name, name))

        for line in function.lines:
            top = line.exprs[0] if line.kind == "statement" else None
            bridges = bridgeable(function, line) if BRIDGE is not None else {}
            if line.kind == "declare":
                for depth, name, dims, value in line.data[1]:
                    if value is not None and width_of(function, name) and partial_masks(function, name, value):
                        raise SystemExit(f"by_part: {function.name}: a partial write in a declaration: {line.raw!r}")
            if top is not None and top.kind == "assign":
                name = variable_of(function, top.kids[0])
                if name is not None and top.op == "=" and width_of(function, name):
                    for keep in partial_masks(function, name, top.kids[1]):
                        bits = cuts.setdefault((function.name, name), set())
                        program.cleared.setdefault((function.name, name), []).append(
                            runs(~keep & mask_of(width_of(function, name))))
                        for cut in (8, 16):    # (a part above 16 bits stays one: the bank writes are two)
                            if (keep >> (cut - 1) & 1) != (keep >> cut & 1) and cut < width_of(function, name):
                                bits.add(cut)
            for expr in line.exprs:
                for node in expr.walk():
                    if node.kind == "call":
                        callee = node.kids[0].bare()
                        target = program.functions.get(callee.op) if callee.kind == "id" else None
                        called.add(id(callee))
                        for index, argument in enumerate(node.kids[1:]):
                            argument = argument.bare()
                            to = None
                            if target is not None and index < len(target.params) and not target.params[index][1] \
                                    and argument.kind == "id" and argument.op in function.types \
                                    and argument.op not in function.pointers \
                                    and width_of(function, argument.op) in (16, 32) \
                                    and width_of(function, argument.op) == width_of(target, target.params[index][2]):
                                program.value_links.append(((function.name, argument.op),
                                                            (target.name, target.params[index][2])))
                            if target is not None and index < len(target.params) and target.params[index][2] in target.pointers:
                                to = (target.name, target.params[index][2])
                            def link(name):
                                bridged = name in bridges.get(id(node), ()) and width_of(function, name) \
                                    and width_of(function, name) == width_of(target, to[1])
                                if to in barriers:
                                    program.barrier_links.append(((function.name, name), to, bool(bridged)))
                                    return
                                wide.join((function.name, name), to)
                                if bridged:
                                    program.links.append(((function.name, name), to))
                                else:
                                    groups.join((function.name, name), to)

                            if argument.kind == "unary" and argument.op == "&":
                                inner = argument.kids[0].bare()
                                if inner.kind == "id" and inner.op in function.types:
                                    called.add(id(inner))
                                    if to is None:
                                        pin(inner.op)
                                    elif inner.op not in sinks[function.name]:
                                        link(inner.op)
                                elif to is not None:
                                    pinned.add(to)
                            elif argument.kind == "id" and argument.op in function.pointers and to is not None:
                                called.add(id(argument))
                                link(argument.op)
                            elif to is not None:
                                pinned.add(to)
                    elif node.kind == "unary" and node.op == "*":
                        inner = node.kids[0].bare()
                        if inner.kind == "id" and inner.op in function.pointers:
                            called.add(id(inner))
                    elif node.kind in ("assign", "unary", "postfix") and node is not top \
                            and (node.kind == "assign" or node.op in ("++", "--")):
                        name = variable_of(function, node.kids[0])
                        if name is not None:
                            pin(name)
                    elif node.kind == "index" and node.kids[0].bare().kind == "id":
                        if node.kids[0].bare().op in function.types:
                            pin(node.kids[0].bare().op)
            for expr in line.exprs:
                for node in expr.walk():
                    if node.kind == "unary" and node.op == "&" and node.kids[0].bare().kind == "id":
                        inner = node.kids[0].bare()
                        if inner.op in function.types and id(inner) not in called:
                            pin(inner.op)
                    if node.kind == "id" and node.op in function.pointers and id(node) not in called:
                        pin(node.op)
            for expr in line.exprs:
                # (ROUTINE(Name) is the number of a routine, as Name_ADDRESS is its address: no use of the function)
                numbered = {id(each.kids[1].bare()) for each in expr.walk() if each.kind == "call"
                            and each.kids[0].bare().kind == "id" and each.kids[0].bare().op == "ROUTINE"}
                for node in expr.walk():
                    # (a function's name used as a value: it is called by address, its parameters stay)
                    if node.kind == "id" and id(node) not in called and id(node) not in numbered \
                            and node.op in program.functions and node.op not in function.types:
                        for kind, depth, name in program.functions[node.op].params:
                            pinned.add((node.op, name))
    for lines in program.files.values():
        for line in lines:
            if line.startswith("\t") and "(" not in line:
                for word in re.findall(r"\b[A-Za-z_]\w*\b", line):
                    if word in program.functions and line.rstrip().endswith(","):
                        for kind, depth, name in program.functions[word].params:
                            pinned.add((word, name))
    pinned_groups = {groups.find(slot) for slot in pinned}
    merged = {}
    for slot, bits in cuts.items():
        if bits:
            merged.setdefault(wide.find(slot), set()).update(bits)
    # (the cuts of each storage as one: batch 8's groups, where the choice starts)
    pinned_wide = {wide.find(slot) for slot in pinned}
    program.storage_splits = {}
    for root, bits in merged.items():
        if root in pinned_wide:
            continue
        width = width_of(program.functions[root[0]], root[1])
        program.storage_splits[root] = [0] + sorted(bits | ({16} if width == 32 else set())) + [width]
    splits = {}
    # (every group of a storage that some write cuts takes its cuts as candidates: one handed a callee's parts
    # through a bridge is written by parts too)
    for slot in set(cuts) | set(groups.parent) | set(wide.parent):
        bits = merged.get(wide.find(slot))
        root = groups.find(slot)
        if not bits or root in pinned_groups or root in splits:
            continue
        width = width_of(program.functions[root[0]], root[1])
        bits = {bit for bit in bits if 0 < bit < width}
        if not bits:
            continue
        bits |= {16} if width == 32 else set()
        splits[root] = [0] + sorted(bits) + [width]
    program.wide = wide
    return groups, splits, sinks, pinned_groups


# ---- the new C ----

REGISTER_NAME = re.compile(r"^x(wa|bc|de|hl|ix|iy|iz)(\d?)((?:_\d+)?)$")
LOW = {"wa": ("a", "w"), "bc": ("c", "b"), "de": ("e", "d"), "hl": ("l", "h"),
       "ix": ("ixl", "ixh"), "iy": ("iyl", "iyh"), "iz": ("izl", "izh")}


def lane_name(name, low, high, width):
    pointer = name.startswith("p_")
    base = name[2:] if pointer else name
    found = REGISTER_NAME.match(base)
    if found:
        register, bank, suffix = found.groups()
        if high - low == 16 and width == 32:
            stem = register + bank if low == 0 else "q" + register + bank
        else:
            stem = ("q" if low >= 16 else "") + LOW[register][low // 8 % 2] + bank
        stem += suffix
    elif high - low == 16 and width == 32:
        stem = base + ("_lo" if low == 0 else "_hi")
    elif width == 16:
        stem = base + ("_lo" if low == 0 else "_hi")
    else:
        stem = base + f"_b{low // 8}"
    return ("p_" if pointer else "") + stem


def mask_of(bits):
    return (1 << bits) - 1


def round_bits(bits):
    return 8 if bits <= 8 else 16 if bits <= 16 else 32


def unsigned(bits):
    return f"uint{round_bits(bits)}_t"


def wrap(text):
    """'text' as an operand."""
    text = text.strip()
    if re.fullmatch(r"\*?[\w.]+(?:->[\w.]+)*", text):
        return text
    if re.fullmatch(r"\w+\((?:[^()]|\([^()]*\))*\)(?:->[\w.]+)?", text):
        return text
    if text.startswith("("):
        depth = 0
        for index, char in enumerate(text):
            depth += char == "("
            depth -= char == ")"
            if depth == 0:
                if index == len(text) - 1:
                    return text
                break
    return f"({text})"


class Value:
    """The C of some bits of an expression: its text and the bits it can have set."""

    def __init__(self, text, bits):
        self.text, self.bits = text, bits


class Rewriter:
    bits_only = False   # (extract: see there)

    def __init__(self, program, groups, splits, sinks, live=None, takes=None, written=None):
        self.program, self.groups, self.splits, self.sinks = program, groups, splits, sinks
        self.live = live          # None: every part is live, and the reads are recorded
        self.takes = takes        # (function, parameter, low): the parts it takes (None: every one)
        self.written = written or set()    # (function, variable, low): the parts a function writes or hands on
        self.used = set()         # ... and (function, variable, low): the parts its text reads or writes
        self.writes = set()
        self.edges = {}           # part -> the parts it is made of
        self.roots = set()        # the parts something reads
        self.sink = None          # the part being written, whose reads are not reads by themselves
        self.changed = {}         # function -> True if its parameters change
        self.whole_params = whole_parameters(program)
        self.names = {}           # (function, variable) -> [(low, high, name)]
        self.typed = {}           # a part's C -> its type
        self.keep = set()         # (function, variable, low): the parts whose variable is declared
        self.reads = collections.defaultdict(collections.Counter)    # group: {(offset, width): reads of those bits}
        self.counting = False     # (the first run counts what is read of each group: choose)
        self.quiet = False        # (a bridge's own reads, counted by it)
        self.alike = lambda a, b: a == b    # (whether two groups are one for the count: a copy within is no read)
        self.dead = {}            # function -> dead_after's
        self.paired = True        # (False: batch 8's count, where a call's reads are the caller's own)
        self.position = None      # (the line being written)
        self.bridges = 0          # (the calls with a bridge, in the last run)
        for function in program.functions.values():
            self.changed[function.name] = any(self.divided(function, name) for _, _, name in function.params)

    # -- parts --

    def cuts(self, function, name):
        if name not in function.types:
            return None
        return self.splits.get(self.groups.find((function.name, name)))

    def divided(self, function, name):
        """The cuts of a parameter whose signature splits."""
        return None if (function.name, name) in self.whole_params else self.cuts(function, name)

    def lanes(self, function, name):
        """[(low, high, name of the part)]"""
        key = (function.name, name)
        found = self.names.get(key)
        if found is None:
            cuts = self.cuts(function, name)
            width = cuts[-1]
            found = []
            for low, high in zip(cuts, cuts[1:]):
                part = lane_name(name, low, high, width)
                bare = part[2:] if name.startswith("p_") else part
                while part in function.identifiers or bare in function.identifiers or part in self.program.global_types:
                    part += "_r"
                    bare += "_r"
                found.append((low, high, part))
            self.names[key] = found
        return found

    def part_key(self, function_name, name, low):
        return self.groups.find((function_name, name)), low

    def is_live(self, function_name, name, low):
        return self.live is None or self.part_key(function_name, name, low) in self.live

    def read(self, key):
        if self.sink is None:
            self.roots.add(key)
        else:
            self.edges.setdefault(self.sink, set()).add(key)

    def takes_part(self, function, name, low):
        """True if the function takes the part of its parameter 'name'."""
        if not self.is_live(function.name, name, low):
            return False
        return self.takes is None or (function.name, name, low) in self.takes

    def part_text(self, function, name, low, part):
        self.used.add((function.name, name, low))
        self.read(self.part_key(function.name, name, low))
        text = "*" + part if name in function.pointers else part
        high = next(high for each, high, _ in self.lanes(function, name) if each == low)
        self.typed[text] = unsigned(high - low)
        return text

    # -- what an expression is --

    def split_name(self, function, node):
        name = variable_of(function, node)
        return name if name is not None and self.cuts(function, name) else None

    def touched(self, function, node):
        """True if the text of 'node' changes: it reads a part, or calls a function whose parameters change."""
        for each in node.walk():
            if each.kind == "id" and each.op in function.types and self.cuts(function, each.op):
                return True
            if each.kind == "call" and self.changed.get(each.kids[0].bare().op):
                return True
        return False

    def max_bits(self, function, node):
        """The bits of a value that can be set (33: a signed value, or not known)."""
        node = node.bare()
        value = const_value(node)
        if value is not None:
            return value.bit_length() if node.kind == "num" else 33
        if node.kind == "id" and node.op in self.program.constants and node.op not in function.types:
            return self.program.constants[node.op].bit_length()
        if node.kind == "id" or node.kind == "unary" and node.op == "*":
            name = variable_of(function, node)
            if name is not None:
                return UNSIGNED.get(function.types[name][0], 33)
            if node.kind == "id":
                kind, depth = self.program.global_types.get(node.op, ("?", 0))
                return UNSIGNED.get(kind, 33) if not depth else 33
            return 33
        if node.kind == "cast":
            bits = UNSIGNED.get(node.op)
            return 33 if bits is None else min(bits, self.max_bits(function, node.kids[0]))
        if node.kind == "member":
            return self.field_bits(node)
        if node.kind == "call":
            callee = node.kids[0].bare()
            if callee.kind == "id":
                sized = re.fullmatch(r"(?:ngp_read|ref_read|DATA|RAM|ROM)(8|16)", callee.op)
                if sized:
                    return int(sized.group(1))
                return UNSIGNED.get(self.program.returns.get(callee.op), 33)
            return 33
        if node.kind == "unary" and node.op == "!":
            return 1
        if node.kind == "binary":
            if node.op in ("==", "!=", "<", ">", "<=", ">=", "&&", "||"):
                return 1
            left, right = self.max_bits(function, node.kids[0]), self.max_bits(function, node.kids[1])
            if node.op == "&":
                return min(left, right)
            if node.op in ("|", "^"):
                return max(left, right)
            shift = const_value(node.kids[1])
            if node.op == ">>" and shift is not None and left <= 32:
                return max(0, left - shift)
            if node.op == "<<" and shift is not None and left <= 32:
                return min(32, left + shift)
            return 33
        if node.kind == "ternary":
            return max(self.max_bits(function, node.kids[1]), self.max_bits(function, node.kids[2]))
        return 33

    def field_bits(self, node):
        """The widest unsigned bits of a member (33: signed, or not an integer)."""
        name = node.op.lstrip("->.")
        base = node.kids[0].bare()
        while base.kind == "member":
            base = base.kids[0].bare()
        struct = None
        if base.kind == "call" and base.kids[0].bare().kind == "id":
            struct = self.program.macro_structs.get(base.kids[0].bare().op)
        elif base.kind == "id" and base.op == "self":
            struct = "Object"
        return self.program.struct_fields.get((struct, name)) or self.program.fields.get(name, 33)

    def has_call(self, node):
        return any(each.kind == "call" and not (each.kids[0].bare().kind == "id"
                                                and each.kids[0].bare().op.isupper()) for each in node.walk())

    # -- the bits of an expression --

    def extract(self, function, node, offset, width):
        """A Value of bits offset..offset+width of 'node', or None where they are zero; no bits above them."""
        if offset < 32:     # (a value has 32 bits: above them there is nothing to take)
            width = min(width, 32 - offset)
        found = self.bits_of(function, node, offset, width)
        if found is None or found.bits <= width or re.fullmatch(r"(?:0x[0-9A-F]+|\d+)u", found.text):
            return found
        # (a C type keeps 8, 16 or 32 bits: any other width, as the 15 of a half shifted down once, is a mask)
        if width in (8, 16, 32):
            return Value(f"({unsigned(width)}){wrap(found.text)}", width)
        return Value(f"({unsigned(width)})({wrap(found.text)} & 0x{mask_of(width):X}u)", width)

    def bits_of(self, function, node, offset, width):
        """'extract' before that cut. A Value's bits say how many its C can have, which may be more than asked."""
        node = node.bare()
        most = self.max_bits(function, node)
        # (bits a value does not have are no bits: asked by an assignment, a call that reaches no part is not
        # written there, and the count of calls below says whether it still is made once)
        if most <= offset and (self.bits_only or not self.has_call(node)):
            return None
        value = const_value(node)
        if value is None and node.kind == "id" and address(self.program, node):
            text = f"{node.text()} >> {offset}" if offset else node.text()
            return Value(f"({unsigned(width)})({text})" if offset else f"({unsigned(width)}){text}", round_bits(width))
        if value is not None and node.kind == "num" and value > 0xFFFF and width < 32:
            text = f"({node.text()} >> {offset})" if offset else node.text()
            return Value(f"({unsigned(width)}){text}", round_bits(width))
        if value is not None:
            found = value >> offset & mask_of(width)
            if not found:
                return None
            if offset == 0 and found == value and node.kind == "num":
                return Value(node.text(), found.bit_length())
            return Value(f"0x{found:X}u" if found > 9 else f"{found}u", found.bit_length())
        name = self.split_name(function, node)
        if name is not None:
            return self.join(function, name, offset, width)
        if node.kind == "binary" and node.op == "<<":
            shift = const_value(node.kids[1])
            if shift is not None:
                if offset + width <= shift:
                    return None
                if offset >= shift and self.max_bits(function, node.kids[0]) <= 32 - shift:
                    return self.extract(function, node.kids[0], offset - shift, width)
        if not self.touched(function, node):
            return self.cut(function, node, node.text(), offset, width)
        if node.kind == "cast":
            bits = UNSIGNED.get(node.op) or SIGNED.get(node.op)
            if node.op in UNSIGNED:
                if offset >= bits:
                    return None
                # ((uint16_t)(a + b) >> 1: the cast value shifted, not bits 1 to 15 of the sum's parts)
                inner = node.kids[0].bare()
                if offset and bits - offset < width and inner.kind != "id" and not self.split_name(function, inner):
                    return self.cut(function, node, self.full(function, node), offset, width)
                return self.extract(function, node.kids[0], offset, min(width, bits - offset))
            if bits and offset + width <= bits:
                return self.extract(function, node.kids[0], offset, width)
        if node.kind == "binary":
            left, right = node.kids
            if node.op == "&":
                keep = const_value(right)
                if keep is not None:
                    keep = keep >> offset & mask_of(width)
                    if not keep:
                        return None
                    found = self.extract(function, left, offset, width)
                    if found is None or keep & mask_of(found.bits) == mask_of(found.bits):
                        return found
                    return Value(f"({wrap(found.text)} & 0x{keep:X}u)", min(found.bits, keep.bit_length()))
            if node.op in ("|", "^"):
                a = self.extract(function, left, offset, width)
                b = self.extract(function, right, offset, width)
                if a is None or b is None:
                    return a or b
                bits = max(a.bits, b.bits)
                return Value(f"({wrap(a.text)} {node.op} {wrap(b.text)})", bits)
            shift = const_value(right)
            if node.op == ">>" and shift is not None and self.max_bits(function, left) <= 32:
                return self.extract(function, left, offset + shift, width)
            if node.op == "<<" and shift is not None:
                if offset >= shift:
                    return self.extract(function, left, offset - shift, width)
                if offset + width <= shift:
                    return None
                found = self.extract(function, left, 0, round_bits(offset + width - shift))
                if found is None:
                    return None
                up = shift - offset
                if found.bits + up <= min(16, width):
                    return Value(f"(uint16_t)((uint16_t){wrap(found.text)} << {up})", found.bits + up)
                return Value(f"({unsigned(width)})((uint32_t){wrap(found.text)} << {up})",
                             min(round_bits(width), found.bits + up))
            if node.op in ("+", "-", "*") and offset == 0 and width < 32:
                a = self.extract(function, left, 0, width)
                b = self.extract(function, right, 0, width)
                a, b = a or Value("0u", 1), b or Value("0u", 1)
                lead = "(uint32_t)" if node.op == "*" and width > 8 else ""
                return Value(f"({unsigned(width)})({lead}{wrap(a.text)} {node.op} {wrap(b.text)})",
                             round_bits(width))
        if node.kind == "ternary":
            condition = self.full(function, node.kids[0])
            a = self.extract(function, node.kids[1], offset, width) or Value("0u", 1)
            b = self.extract(function, node.kids[2], offset, width) or Value("0u", 1)
            return Value(f"({condition} ? {a.text} : {b.text})", max(a.bits, b.bits))
        return self.cut(function, node, self.full(function, node), offset, width)

    def cut(self, function, node, text, offset, width):
        """Bits offset..offset+width of a value already written as 'text'."""
        most = self.max_bits(function, node)
        if offset:
            # (a signed value, or one not known, as the 32 bits it becomes: an int of 16 bits is shifted out)
            found = f"{wrap(text)} >> {offset}" if most <= 32 else f"(uint32_t){wrap(text)} >> {offset}"
            if most <= offset + width and most <= 32:
                return Value(f"({found})", max(0, most - offset))
            return Value(f"({unsigned(width)})({found})", min(round_bits(width), max(0, most - offset)))
        if most <= width:
            return Value(text, most)
        if width >= 32:
            return Value(text, 32)
        return Value(f"({unsigned(width)}){wrap(text)}", min(round_bits(width), most))

    def join(self, function, name, offset, width):
        """The parts of 'name' that hold bits offset..offset+width, joined."""
        pieces, bits = [], 0
        if self.counting and not self.quiet:
            root = self.groups.find((function.name, name))
            if self.sink is None or not self.alike(self.sink[0], root):    # (a part copied into its own group is no read)
                self.reads[root][offset, width] += 1
        for low, high, part in self.lanes(function, name):
            if high <= offset or low >= offset + width:
                continue
            text = self.part_text(function, name, low, part)
            have = high - low
            take_low = max(low, offset)
            take = min(high, offset + width) - take_low
            if take_low > low:
                text, have = f"({unsigned(take)})({text} >> {take_low - low})", min(round_bits(take), high - take_low)
            elif take < have:
                text, have = f"({unsigned(take)}){text}", min(round_bits(take), have)
            pieces.append((take_low - offset, have, text))
        if not pieces:
            return None
        if len(pieces) == 1:
            place, have, text = pieces[0]
            if place:
                return Value(f"((uint32_t){text} << {place})", place + have)
            return Value(text, have)
        total = max(place + have for place, have, _ in pieces)
        if total <= 16:
            parts = [f"{text} << {place}" if place else text for place, _, text in reversed(pieces)]
            return Value(f"(uint16_t)({' | '.join(parts)})", total)
        # (the low half joined first, in 16 bits)
        low = [piece for piece in pieces if piece[0] + piece[1] <= 16]
        high = [piece for piece in pieces if piece[0] + piece[1] > 16]
        parts = [f"(uint32_t){text} << {place}" for place, _, text in reversed(high)]
        if len(low) == 1 and not low[0][0]:
            parts.append(low[0][2])
        elif low:
            inner = [f"{text} << {place}" if place else text for place, _, text in reversed(low)]
            parts.append(f"(uint16_t)({' | '.join(inner)})")
        return Value(f"({' | '.join(parts)})", total)

    def whole(self, function, name):
        """A split variable read whole, as the type it was."""
        kind = function.types[name][0]
        found = self.join(function, name, 0, UNSIGNED[kind])
        if found.text.startswith("(uint32_t)((") or kind == "uint32_t" and found.text.startswith("((uint32_t)"):
            return wrap(found.text)
        if kind == "uint16_t" and found.text.startswith("(uint16_t)("):
            return found.text
        return f"({kind}){wrap(found.text)}"

    def full(self, function, node):
        """The C of 'node', with the same value and type."""
        if not self.touched(function, node):
            return node.text()
        if node.kind == "paren":
            return wrap(self.full(function, node.kids[0]))
        name = self.split_name(function, node)
        if name is not None:
            return self.whole(function, name)
        if node.kind == "cast":
            bits = UNSIGNED.get(node.op) or SIGNED.get(node.op)
            inner = node.kids[0]
            if bits and bits < 32 and self.max_bits(function, inner) <= 33:
                found = self.extract(function, inner, 0, bits)
                if found is None:
                    return f"({node.op})0u"
                if node.op in UNSIGNED and (found.text.startswith(f"({node.op})")
                                            or self.typed.get(found.text) == node.op):
                    return found.text
                return f"({node.op}){wrap(found.text)}"
            return f"({node.op}){wrap(self.full(function, inner))}"
        if node.kind == "binary":
            left, right = node.kids
            keep = const_value(right)
            if node.op == ">>" and keep is not None and self.split_name(function, left):
                name = self.split_name(function, left)
                if function.types[name][0] == "uint32_t":
                    found = self.join(function, name, keep, 32 - keep)
                    if found is None:
                        return "0u"
                    return f"(uint32_t){wrap(found.text)}"
            if node.op == "&" and keep is not None and self.split_name(function, left):
                name = self.split_name(function, left)
                if function.types[name][0] == "uint32_t" and keep.bit_length() <= 16:
                    found = self.join(function, name, 0, round_bits(keep.bit_length()))
                    return f"((uint32_t){wrap(found.text)} & {right.text()})"
        if node.kind == "call":
            return self.call(function, node)
        if node.kind == "unary":
            return node.op + wrap(self.full(function, node.kids[0]))
        # (the node's own text, with its children's)
        pieces, last = [], node.start
        for kid in node.kids:
            pieces.append(node.src[last:kid.start])
            pieces.append(self.full(function, kid))
            last = kid.end
        pieces.append(node.src[last:node.end])
        return "".join(pieces)

    def convert(self, function, node, kind):
        """'node' where it is converted to 'kind': only the bits that stay are read."""
        bits = UNSIGNED.get(kind) or SIGNED.get(kind)
        if not bits or bits >= 32 or not self.touched(function, node):
            return self.full(function, node)
        found = self.extract(function, node, 0, bits)
        if found is None:
            return "0u"
        return converted(found.text, bits)

    def call(self, function, node):
        saved, self.bits_only = self.bits_only, False
        text = self.arguments(function, node)
        self.bits_only = saved
        return text

    def arguments(self, function, node):
        """The call, each argument of a split parameter given by parts."""
        callee = node.kids[0].bare()
        target = self.program.functions.get(callee.op) if callee.kind == "id" else None
        arguments = []
        if target is None:
            narrow = {"ngp_write8": "uint8_t", "ngp_write16": "uint16_t"}.get(callee.op)
            for index, argument in enumerate(node.kids[1:]):
                if index == 1 and narrow:
                    arguments.append(unparen(self.convert(function, argument, narrow)))
                    continue
                arguments.append(self.full(function, argument))
            return f"{node.kids[0].text()}({', '.join(arguments)})"
        for index, (argument, (kind, depth, param)) in enumerate(zip(node.kids[1:], target.params)):
            cuts = self.divided(target, param)
            if not cuts and param in target.pointers:
                bare = argument.bare()
                name = variable_of(function, bare.kids[0]) if bare.kind == "unary" and bare.op == "&" \
                    else bare.op if bare.kind == "id" and bare.op in function.pointers else None
                if name is not None and self.cuts(function, name) and name not in self.sinks[function.name]:
                    linked = ((function.name, name), (target.name, param))
                    arguments.append("&" + self.through(function, name, (node.start, id(node), index, linked)))
                    continue
            bare = argument.bare()
            # (a variable handed whole to a parameter by value: its cost is value_cost's)
            quiet = self.paired and bare.kind == "id" \
                and ((function.name, bare.op), (target.name, param)) in self.program.value_pairs
            if not cuts:
                self.quiet = quiet
                arguments.append(self.convert(function, argument, kind) if not depth else self.full(function, argument))
                self.quiet = False
                continue
            if param in target.pointers:
                mine = bare.kids[0].bare().op if bare.kind == "unary" else bare.op
                if mine not in self.sinks[function.name] \
                        and self.groups.find((function.name, mine)) != self.groups.find((target.name, param)):
                    arguments.extend(self.bridge(function, node, index, target, param, mine))
                    continue
            for low, high, part in self.lanes(target, param):
                if not self.takes_part(target, param, low):
                    continue
                if param in target.pointers:
                    if bare.kind == "unary":
                        inner = bare.kids[0].bare()
                        if inner.op in self.sinks[function.name]:
                            arguments.append("&" + self.spare(high - low, (node.start, id(node), index, low)))
                            continue
                        theirs = self.lanes(function, inner.op)
                        match = [each for each in theirs if each[0] == low]
                        arguments.append("&" + match[0][2])
                        self.used.add((function.name, inner.op, low))
                        self.writes.add((function.name, inner.op, low))
                    else:
                        match = [each for each in self.lanes(function, bare.op) if each[0] == low]
                        arguments.append(match[0][2])
                        self.used.add((function.name, bare.op, low))
                        self.writes.add((function.name, bare.op, low))
                    continue
                saved, self.sink = self.sink, None if self.has_call(argument) else self.part_key(target.name, param, low)
                self.quiet = quiet
                found = self.extract(function, argument, low, high - low)
                self.sink, self.quiet = saved, False
                arguments.append(found.text if found else "0u")
        text = f"{callee.op}({', '.join(arguments)})"
        called = calls_in(node.text())
        if calls_in(text) != called:
            raise SystemExit(f"by_part: {function.name}: {node.text()} would call twice or not at all, as {text}: "
                             "a call in an argument that is split is not held in a variable yet")
        return text

    def through(self, function, name, key):
        """A whole variable that takes a split one through a pointer the call keeps whole: filled before the line
        (self.before) and parted after it (self.after_)."""
        if self.around is None:
            raise SystemExit(f"by_part: {function.name}: {name} goes through a pointer in a line that is no statement")
        if key in self.around:
            return self.around[key]
        kind = function.types[name][0]
        held = f"passed{UNSIGNED[kind]}" + (f"_{len(self.around) + 1}" if self.around else "")
        self.around[key] = held
        self.spares[held] = UNSIGNED[kind]
        pointer = "*" if name in function.pointers else ""
        # (the callee's bits: those it may read are filled, and those it may write taken back; a part it writes only
        # in part is filled too, so that what it keeps is right)
        full = mask_of(UNSIGNED[kind])
        callee = key[3][1]
        reads = self.program.pointer_reads.get(callee, full) if READ_BITS else full
        writes = self.program.pointer_writes.get(callee, full) if READ_BITS else full
        lanes = self.lanes(function, name)
        filled = [(low, high) for low, high, _ in lanes if reads & mask_of(high - low) << low
                  or writes & mask_of(high - low) << low and ~writes & mask_of(high - low) << low]
        if self.held and self.held[0] == name:
            self.before.append(f"{held} = {self.held[1]};")
        elif not filled:
            self.before.append(f"{held} = 0u;")
        else:
            # (a call with a bridge: its cost is bridge_cost's)
            saved, self.sink, self.quiet = self.sink, None, self.paired and key[3] in self.program.bridged_calls
            if filled[0][0] == 0 and filled[-1][1] == UNSIGNED[kind]:
                text = self.whole(function, name)
            else:
                start, end = filled[0][0], filled[-1][1]
                found = self.join(function, name, start, end - start)
                text = f"(uint32_t){wrap(found.text)} << {start}" if start else found.text
            self.before.append(f"{held} = {unparen(text)};")
            self.sink, self.quiet = saved, False
        for low, high, part in lanes:
            if not self.is_live(function.name, name, low):
                continue
            if not writes & mask_of(high - low) << low and (self.held is None or self.held[0] != name):
                continue
            self.after_.append(f"{pointer}{part} = {held} >> {low};" if low else f"{pointer}{part} = {held};")
            self.used.add((function.name, name, low))
            self.writes.add((function.name, name, low))
        return held

    def bridge(self, function, node, index, target, param, name):
        """The arguments of a callee's pointer 'param', cut its own way, for the caller's variable 'name' (a local,
        or a pointer parameter), cut another way or not at all: each part the callee takes is a variable of the call,
        filled from the caller's bits before the line (self.before) where the callee may read it, and the caller's
        variable is written from the ones it may write after it (self.after_). Where both are cut alike the parts go
        as they are."""
        key = (node.start, id(node), index)
        if key in self.bridge_done:
            return self.bridge_done[key]
        mine, theirs = self.cuts(function, name), self.cuts(target, param)
        lanes = [lane for lane in self.lanes(target, param) if self.takes_part(target, param, lane[0])]
        reads = self.program.pointer_reads.get((target.name, param), mask_of(32))
        writes = self.program.pointer_writes.get((target.name, param), mask_of(32))
        filled = [lane for lane in lanes if reads & mask_of(lane[1] - lane[0]) << lane[0]]
        back = [lane for lane in lanes if writes & mask_of(lane[1] - lane[0]) << lane[0]]
        pointer = "*" if name in function.pointers else ""
        found = []
        if mine == theirs:
            # (cut alike: the caller's parts are the callee's, one storage)
            for low, high, part in lanes:
                own = [each for each in self.lanes(function, name) if each[0] == low][0][2]
                found.append(own if pointer else "&" + own)
                self.used.add((function.name, name, low))
                self.writes.add((function.name, name, low))
                for a, b in ((self.part_key(function.name, name, low), self.part_key(target.name, param, low)),
                             (self.part_key(target.name, param, low), self.part_key(function.name, name, low))):
                    self.edges.setdefault(a, set()).add(b)
            self.bridge_done[key] = found
            return found
        if self.around is None:
            raise SystemExit(f"by_part: {function.name}: a bridge for {name} in a line that is no statement")
        self.bridges += 1
        variable = parse_expression(pointer + name)
        temps = {}
        for low, high, part in lanes:
            temp = "passed_" + (part[2:] if part.startswith("p_") else part)
            # (one name, one width: a part named alike in another call may be wider)
            while temp in function.identifiers or temp in self.program.global_types \
                    or self.spares.get(temp, round_bits(high - low)) != round_bits(high - low):
                temp += "_r"
            temps[low] = temp
            self.spares[temp] = round_bits(high - low)
            found.append("&" + temp)
            if (low, high, part) not in filled:
                self.before.append(f"{temp} = 0u;")
                continue
            saved, self.sink, self.quiet = self.sink, self.part_key(target.name, param, low), True
            value = self.extract(function, variable, low, high - low)
            self.sink, self.quiet = saved, False
            self.before.append(f"{temp} = {unparen(converted(value.text, high - low)) if value else '0u'};")
        self.bridge_done[key] = found
        if not back:
            return found
        mine_lanes = [lane for lane in self.lanes(function, name) if self.is_live(function.name, name, lane[0])] \
            if mine else [(0, width_of(function, name), name)]
        if not mine and not pointer and (self.position, name) in self.dead_after(function):
            return found
        for low, high, part in mine_lanes:
            pieces, covered = [], 0     # (place in the part, bits, text)
            for a, b, _ in back:
                if b <= low or a >= high:
                    continue
                c, d = max(a, low), min(b, high)
                text = temps[a]
                if c > a:
                    text = f"({unsigned(d - c)})({text} >> {c - a})"
                elif d - c < b - a:
                    text = f"({unsigned(d - c)}){text}"
                pieces.append((c - low, d - c, text))
                covered |= mask_of(d - c) << (c - low)
            if not pieces:
                continue
            keep = mask_of(high - low) & ~covered
            if mine:
                own = self.part_key(function.name, name, low)
                for a, b, _ in back:
                    if a < high and b > low:
                        self.edges.setdefault(own, set()).add(self.part_key(target.name, param, a))
                if keep:
                    self.edges.setdefault(own, set()).add(own)
                self.used.add((function.name, name, low))
                self.writes.add((function.name, name, low))
            if keep:
                pieces.append((0, high - low, f"({pointer}{part} & 0x{keep:X}u)"))
            if len(pieces) == 1 and not pieces[0][0]:
                value = pieces[0][2]
            else:
                pieces.sort(reverse=True)
                if high - low <= 16:
                    value = " | ".join(f"{text} << {place}" if place else text for place, _, text in pieces)
                    value = f"(uint16_t)({value})" if high - low == 16 else f"(uint8_t)({value})"
                else:
                    value = " | ".join(f"(uint32_t){text} << {place}" if place else text for place, _, text in pieces)
            self.after_.append(f"{pointer}{part} = {value};")
        return found

    def dead_after(self, function):
        """{(line, local)}: the locals nothing reads after a line before they are written again."""
        found = self.dead.get(function.name)
        if found is not None:
            return found
        names = {name for name in function.types if name not in function.pointers and width_of(function, name)}
        # (a local whose address goes anywhere but a call's argument may be read through it: never dead)
        for line in function.lines:
            for expr in line.exprs:
                handed = {id(argument.bare()) for node in expr.walk() if node.kind == "call" for argument in node.kids[1:]}
                for node in expr.walk():
                    if node.kind == "unary" and node.op == "&" and id(node) not in handed \
                            and node.kids[0].bare().kind == "id":
                        names.discard(node.kids[0].bare().op)
        following, _ = successors(function.lines)
        done = {index: events(function.lines[index], names) for index in following}
        live_in = {index: set() for index in following}
        changed = True
        while changed:
            changed = False
            for index in sorted(following, reverse=True):
                reads, handed, writes = done[index]
                out = set().union(*(live_in.get(each, ()) for each in following[index]))
                new = out - {name for name, _ in writes} | {name for name, _ in reads + handed}
                if new != live_in[index]:
                    live_in[index], changed = new, True
        found = set()
        for index in following:
            out = set().union(*(live_in.get(each, ()) for each in following[index]))
            found.update((index, name) for name in names - out)
        self.dead[function.name] = found
        return found

    def spare(self, bits, key):
        """A variable for a part a call hands back and nothing reads: one for each pointer of the call."""
        name = self.spare_used.get(key)
        if name is None:
            count = sum(1 for each in self.spare_used.values() if each.split("_")[0] == f"unread{bits}")
            name = self.spare_used[key] = f"unread{bits}" + (f"_{count + 1}" if count else "")
        self.spares[name] = bits
        return name

    # -- the lines --

    def copied(self, function, name, value):
        """(pointer parameter, local) where 'name' = 'value' copies one of the pair into the other, or None."""
        source = variable_of(function, value)
        if source is None or not self.cuts(function, source):
            return None
        for pointer, local in ((source, name), (name, source)):
            if pointer in function.pointers and local not in function.pointers and pointer == "p_" + local \
                    and self.cuts(function, pointer) == self.cuts(function, local):
                return pointer, local
        return None

    def copy(self, function, pointer, local, low, inward):
        """True if the copy of a part between a pointer parameter and its local stays."""
        if not self.takes_part(function, pointer, low):
            return False
        # (back where nothing wrote the local, the part is what it was: unless a call wrote it through the pointer)
        return inward or (function.name, local, low) in self.written or (function.name, pointer, low) in self.written

    def assign(self, function, indent, name, value):
        """The lines that write the split variable 'name' with 'value'."""
        lanes = [lane for lane in self.lanes(function, name) if self.is_live(function.name, name, lane[0])]
        pair = self.copied(function, name, value)
        if pair:
            pointer_, local = pair
            written = []
            for low, high, part in lanes:
                inward = name == local
                if not self.copy(function, pointer_, local, low, inward):
                    continue
                theirs = [each for each in self.lanes(function, pointer_ if inward else local) if each[0] == low][0][2]
                self.sink = self.part_key(function.name, name, low)
                self.read(self.part_key(function.name, pointer_ if inward else local, low))
                self.sink = None
                written.append(f"{indent}{part} = *{theirs};" if inward else f"{indent}*{part} = {theirs};")
            return written
        called = self.has_call(value)
        if not lanes:
            return [f"{indent}{self.full(function, value)};"] if called else []
        pointer = "*" if name in function.pointers else ""
        written = []    # (the part's C, its new C, the keys it read)
        for low, high, part in lanes:
            key = self.part_key(function.name, name, low)
            saved, self.sink = self.sink, None if called else key
            self.bits_only = True
            found = self.extract(function, value, low, high - low)
            self.bits_only = False
            self.sink = saved
            text = found.text if found else "0u"
            text = converted(text, high - low)
            if text != pointer + part:
                written.append((pointer + part, text))
                self.used.add((function.name, name, low))
                self.writes.add((function.name, name, low))
        if called and calls_in(" ".join(found for _, found in written)) != calls_in(self.full(function, value)):
            return self.once(function, indent, pointer, name, value, lanes)
        if not written:
            return []
        clash = any(re.search(r"(?<![\w>.*])" + re.escape(earlier) + r"(?!\w)", text)
                    for index, (_, text) in enumerate(written) for earlier, _ in written[:index])
        if len(written) == 1 or not clash and (not self.expensive(value) or all(plain(text) for _, text in written)
                                                or PART_OPS and sum(not bitwise(text) for _, text in written) <= 1):
            return [f"{indent}{target} = {unparen(text)};" for target, text in written]
        # (worked out once, over the bits of the parts written)
        targets = [target for target, _ in written]
        chosen = [lane for lane in lanes if pointer + lane[2] in targets]
        start = chosen[0][0]
        span = round_bits(chosen[-1][1] - start)
        saved, self.sink = self.sink, None
        found = self.extract(function, value, start, span)
        self.sink = saved
        source = converted(found.text, span) if found else "0u"
        held = f"split{span}"
        self.spares[held] = span
        lines = [f"{indent}{held} = {source};"]
        for low, high, part in chosen:
            lines.append(f"{indent}{pointer}{part} = {held} >> {low - start};" if low > start
                         else f"{indent}{pointer}{part} = {held};")
        return lines

    def once(self, function, indent, pointer, name, value, lanes):
        """The parts of 'name' written with a value that calls a routine, where each part's own C would call it
        again or not at all: the call made once, and the parts taken from what it gives."""
        most = min(32, self.max_bits(function, value))
        whole = self.full(function, value)
        fed = [lane for lane in lanes if lane[0] < most]
        for low, _, _ in lanes:
            self.used.add((function.name, name, low))
            self.writes.add((function.name, name, low))
        lines, held = [], None
        if not fed:
            lines.append(f"{indent}{whole};")
        elif len(fed) == 1 and not fed[0][0]:
            lines.append(f"{indent}{pointer}{fed[0][2]} = {unparen(converted(whole, fed[0][1]))};")
        else:
            span = round_bits(most)
            held = f"split{span}"
            self.spares[held] = span
            lines.append(f"{indent}{held} = {unparen(converted(whole, span))};")
        for low, _, part in lanes:
            if low >= most:
                lines.append(f"{indent}{pointer}{part} = 0u;")
            elif held:
                lines.append(f"{indent}{pointer}{part} = {held} >> {low};" if low else f"{indent}{pointer}{part} = {held};")
        return lines

    def expensive(self, value):
        """True where a value must be worked out once: it is more than a variable, a field or a number."""
        node = value.bare()
        while node.kind == "cast" or node.kind == "paren":
            node = node.kids[0]
        if node.kind == "binary":
            # (a part of another: a shift by whole bytes of a variable or a field)
            return not (node.op == ">>" and const_value(node.kids[1]) is not None and not self.expensive(node.kids[0]))
        return any(each.kind == "call" and each.kids[0].bare().kind == "id"
                   and not each.kids[0].bare().op.isupper() for each in node.walk()) or node.kind == "ternary"

    def line(self, function, line):
        """The new lines of a line, or [line.raw]."""
        if line.kind == "declare":
            return self.declare(function, line)
        if not any(self.touched(function, expr) for expr in line.exprs):
            return [line.raw]
        indent = line.indent
        if line.kind == "statement":
            expr = line.exprs[0]
            if expr.kind == "assign":
                left, right = expr.kids
                name = self.split_name(function, left)
                if name is not None:
                    value = right
                    if expr.op != "=":
                        operator = expr.op[:-1]
                        text = f"{left.text()} {operator} ({right.text()})"
                        value = parse_expression(text)
                    return self.tail(self.assign(function, indent, name, value), line)
                target = self.full(function, left)
                if expr.op != "=":
                    return [f"{indent}{target} {expr.op} {unparen(self.full(function, right))};{line.tail}"]
                kind = self.kind_of(function, left)
                return [f"{indent}{target} = {unparen(self.convert(function, right, kind))};{line.tail}"]
            if expr.kind in ("postfix", "unary") and expr.op in ("++", "--"):
                name = self.split_name(function, expr.kids[0])
                if name is not None:
                    value = parse_expression(f"{expr.kids[0].text()} {expr.op[0]} 1u")
                    return self.tail(self.assign(function, indent, name, value), line)
            return [f"{indent}{self.full(function, expr)};{line.tail}"]
        if line.kind == "return":
            kind = self.program.returns.get(function.name)
            return [f"{indent}return {unparen(self.convert(function, line.exprs[0], kind))};{line.tail}"]
        # (a head: the conditions' own text, in place)
        pieces, last = [], 0
        for expr in line.exprs:
            pieces.append(line.raw[last:expr.start])
            pieces.append(unparen(self.full(function, expr)))
            last = expr.end
        pieces.append(line.raw[last:])
        return ["".join(pieces)]

    def tail(self, lines, line):
        if lines and line.tail:
            lines[-1] += line.tail
        return lines

    def kind_of(self, function, node):
        node = node.bare()
        name = variable_of(function, node)
        if name is not None:
            return function.types[name][0]
        if node.kind == "id":
            kind, depth = self.program.global_types.get(node.op, (None, 0))
            return None if depth else kind
        if node.kind == "member":
            bits = self.field_bits(node)
            return f"uint{bits}_t" if bits in (8, 16, 32) else None
        return None

    def declare(self, function, line):
        kind, declarators = line.data
        split = [d for d in declarators if not d[0] and not d[2] and self.cuts(function, d[1])]
        if not split and not any(self.touched(function, d[3]) for d in declarators if d[3] is not None):
            return [line.raw]
        lines, pending = [], []    # pending: (type, declarator's text), written together by type

        def flush():
            if pending:
                lines.append(f"{line.indent}{pending[0][0]} {', '.join(text for _, text in pending)};")
                pending.clear()

        def add(type_, text):
            if pending and pending[0][0] != type_:
                flush()
            pending.append((type_, text))

        for depth, name, dims, value in declarators:
            if not depth and not dims and self.cuts(function, name):
                pair = self.copied(function, name, value) if value is not None else None
                for low, high, part in self.lanes(function, name):
                    if not self.is_live(function.name, name, low):
                        continue
                    if pair:
                        if self.copy(function, pair[0], pair[1], low, True):
                            theirs = [each for each in self.lanes(function, pair[0]) if each[0] == low][0][2]
                            self.sink = self.part_key(function.name, name, low)
                            self.read(self.part_key(function.name, pair[0], low))
                            self.sink = None
                            add(unsigned(high - low), f"{part} = *{theirs}")
                        continue
                    if value is not None:
                        self.used.add((function.name, name, low))
                        self.writes.add((function.name, name, low))
                    if value is None:
                        if (function.name, name, low) not in self.keep:
                            continue
                        add(unsigned(high - low), part)
                        continue
                    saved, self.sink = self.sink, None if self.has_call(value) else self.part_key(function.name, name, low)
                    found = self.extract(function, value, low, high - low)
                    self.sink = saved
                    add(unsigned(high - low), f"{part} = {unparen(found.text) if found else 0}")
                continue
            text = "*" * depth + name + dims
            if value is not None:
                text += " = " + unparen(self.convert(function, value, kind) if not depth else self.full(function, value))
            add(kind, text)
        flush()
        if lines and line.tail:
            lines[-1] += line.tail
        return lines

    def params_text(self, function):
        found = []
        for kind, depth, name in function.params:
            if not self.divided(function, name):
                found.append(f"{kind} {'*' * depth}{name}")
                continue
            for low, high, part in self.lanes(function, name):
                if self.takes_part(function, name, low):
                    found.append(f"{unsigned(high - low)} {'*' * depth}{part}")
        return ", ".join(found) if found else "void"

    def handed_address(self, function, line, following):
        """(variable, address) where 'line' puts an address in a split variable that the call of the next line takes
        through a pointer it keeps whole: the address goes there whole, not through the parts."""
        if line.kind != "statement" or following is None or following.kind != "statement":
            return None
        top = line.exprs[0]
        if top.kind != "assign" or top.op != "=" or not address(self.program, top.kids[1]):
            return None
        name = self.split_name(function, top.kids[0])
        if name is None:
            return None
        for node in following.exprs[0].walk():
            if node.kind == "call" and node.kids[0].bare().kind == "id":
                target = self.program.functions.get(node.kids[0].bare().op)
                if target is None:
                    continue
                for argument, (_, _, param) in zip(node.kids[1:], target.params):
                    argument = argument.bare()
                    if param in target.pointers and not self.divided(target, param) and argument.kind == "unary" \
                            and argument.op == "&" and variable_of(function, argument.kids[0]) == name:
                        return name, top.kids[1].text()
        return None

    def body(self, function):
        self.spares, self.spare_used = {}, {}
        lines = []
        previous = None
        self.held = None
        for position, line in enumerate(function.lines):
            self.spare_used = {}
            self.position = position
            handed = self.handed_address(function, line, function.lines[position + 1]
                                         if position + 1 < len(function.lines) else None)
            if handed:
                self.held = handed
                previous = line
                continue
            opens = line.kind == "head" and line.raw.lstrip().startswith("if (")
            self.around = {} if line.kind in ("statement", "return") or opens else None
            self.bridge_done = {}
            self.before, self.after_ = [], []
            new = self.line(function, line)
            if line.kind == "return" and self.after_ and self.program.returns[function.name] == "void":
                value = new[0].strip()[len("return "):].rstrip(";")
                new = [line.indent + each for each in self.before] + [f"{line.indent}{value};"] \
                    + [line.indent + each for each in self.after_] + [f"{line.indent}return;"]
            elif line.kind == "return" and self.after_:
                value = new[0].strip()[len("return "):].rstrip(";")
                self.spares["returned"] = self.program.returns[function.name]
                new = [line.indent + each for each in self.before] + [f"{line.indent}returned = {value};"] \
                    + [line.indent + each for each in self.after_] + [f"{line.indent}return returned;"]
            elif opens and self.after_:
                # (the parts are taken after the condition, before what it opens)
                condition = new[0].strip()[len("if ("):-1]
                self.spares["passed"] = 0
                new = [f"{line.indent}passed = {condition};"]
                after = [line.indent + each for each in self.after_] + [f"{line.indent}if (passed)"]
                new = [line.indent + each for each in self.before] + new + after
            elif self.before or self.after_:
                new = [line.indent + each for each in self.before] + new + [line.indent + each for each in self.after_]
            head = previous is not None and (previous.kind in ("head", "for") or previous.raw.strip() in ("else", "do")) \
                and not previous.raw.rstrip().endswith(";")
            if head and line.raw.strip() != "{" and len(new) != 1:
                indent = previous.indent
                new = [f"{indent}{{"] + new + [f"{indent}}}"]
            lines.extend(new)
            previous = line
            self.held = None
        before = calls_in("\n".join(line.raw for line in function.lines))
        after = calls_in("\n".join(lines))
        if before != after:
            raise SystemExit(f"by_part: {function.name}: the calls changed: {before - after} gone, "
                             f"{after - before} more")
        # (a parameter the signature keeps whole: its parts, taken at the start)
        taken = []
        for kind, depth, name in function.params:
            if (function.name, name) in self.whole_params and self.cuts(function, name):
                for low, high, part in self.lanes(function, name):
                    if (function.name, name, low) in self.used and self.is_live(function.name, name, low):
                        value = f"{name} >> {low}" if low else name
                        taken.append(f"\t{unsigned(high - low)} {part} = {value};")
        lines[0:0] = taken
        if self.spares:
            at = 0
            while at < len(lines) and re.match(r"^\t(?:static |const )*(?:struct \w+|\w+) +\**[A-Za-z_][^()]*;", lines[at]) \
                    and not lines[at].startswith("\treturn"):
                at += 1
            declarations = []
            for bits in sorted(set(self.spares.values()), key=str):
                names = ", ".join(name for name, each in self.spares.items() if each == bits)
                kind = bits if isinstance(bits, str) else f"uint{bits}_t" if bits else "bool"
                declarations.append(f"\t{kind} {names};")
            lines[at:at] = declarations
        return lines


def unparen(text):
    """'text' without the parentheses around the whole of it."""
    while text.startswith("(") and text.endswith(")"):
        if re.match(r"\((?:u?int\d+_t|bool)\)", text):
            break
        depth = 0
        for index, char in enumerate(text):
            depth += char == "("
            depth -= char == ")"
            if depth == 0:
                break
        if index != len(text) - 1:
            break
        text = text[1:-1]
    return text


def calls_in(text):
    """The routines a piece of C calls, each as many times: not the macros, nor the helpers that only work a value
    out (PURE)."""
    code = re.sub(r"/\*.*?\*/|//.*|\"(?:\\.|[^\"])*\"", " ", text)
    return collections.Counter(name for name in re.findall(r"\b([A-Za-z_]\w*)\s*\(", code)
                               if not name.isupper() and name not in PURE)


def plain(text):
    """True for the C of a number, a variable or a field, shifted or cast at most."""
    text = re.sub(r"\((?:u?int\d+_t)\)|>> \d+|->|[()]", " ", text).split()
    return len(text) == 1 and re.fullmatch(r"\*?[\w.]+(?:\[\w+\])?", text[0]) is not None


def bitwise(text):
    """True for the C of variables and numbers put together only by casts and the bitwise operators: each part's
    own C, which repeats no work of the others (a sum's carry, a call, a read of memory)."""
    text = re.sub(r"\((?:u?int\d+_t)\)", " ", text)
    if re.search(r"\w\s*\(", text):
        return False
    tokens = re.findall(r"\s+|[()~&|^]|<<|>>|\*?[A-Za-z_]\w*\b|0x[0-9A-F]+u\b|\d+u?\b", text)
    return sum(map(len, tokens)) == len(text)


def converted(text, bits):
    """'text' without a cast that a conversion to 'bits' bits makes anyway."""
    found = re.match(r"\((uint(?:8|16|32)_t)\)", text)
    constant = "_ADDRESS" in text or re.search(r"0x[0-9A-F]{5,}u", text)    # (a constant cut: said so)
    if found and UNSIGNED[found.group(1)] >= bits and not constant:
        rest = text[found.end():]
        if re.fullmatch(r"\*?[\w.]+(?:->[\w.]+)*", rest) and not rest.endswith("_ADDRESS") or unparen(rest) != rest:
            return unparen(rest)
    return text


def parse_expression(text):
    parser = Parser(text, tokenize(text))
    node = parser.expression()
    if not parser.done():
        raise ParseError(text)
    return node


def rewrite_all(rewriter):
    rewriter.used, rewriter.writes = set(), set()
    found = {}
    for function in rewriter.program.functions.values():
        found[function.name] = (rewriter.params_text(function), rewriter.body(function))
    return found


def apply(out):
    """Splits the variables of the C in 'out' by part, and returns a line of counts."""
    out = pathlib.Path(out)
    program = Program(out)
    values = sum(split_values(function) for function in program.functions.values())
    groups, splits, sinks, pinned = analyse(program)
    program.pointer_reads, program.pointer_writes = pointer_bits(program)
    program.bridged_calls = set(program.links)
    storage = program.wide.find
    kept_whole = whole_parameters(program)    # (a parameter the signature keeps whole is 32 bits, cut or not)
    wide = collections.Counter()
    for slot in set(groups.parent) | set(program.wide.parent):
        if slot[1] in program.functions[slot[0]].types and width_of(program.functions[slot[0]], slot[1]) == 32 \
                and slot not in kept_whole:
            wide[groups.find(slot)] += 1
    writes = collections.defaultdict(list)
    for slot, found in program.cleared.items():
        writes[groups.find(slot)].extend(found)
    candidates = {root: cuts[1:-1] for root, cuts in splits.items()}
    width = {root: cuts[-1] for root, cuts in splits.items()}
    # (a pointer kept whole because a caller hands it an address (barrier_parameters) may be cut too, where every
    # call of it can have a bridge: the caller's address is cut there, and the callers that hold it by parts hand
    # them as they are; its cuts are its callers')
    fresh = set()
    if BRIDGE is not None and BARRIERS:
        calls = collections.defaultdict(list)
        for caller, barrier, bridged in program.barrier_links:
            calls[barrier].append((caller, bridged))
        for barrier, found in calls.items():
            root = groups.find(barrier)
            size = width_of(program.functions[barrier[0]], barrier[1])
            if root in candidates or root in pinned or not all(bridged for _, bridged in found):
                continue
            bits = set()
            for caller, _ in found:
                bits.update(program.storage_splits.get(program.wide.find(caller), [0, 0])[1:-1])
            bits = {bit for bit in bits if 0 < bit < size} | ({16} if size == 32 else set())
            if bits:
                candidates[root], width[root] = sorted(bits), size
                fresh.add(root)
                # (its own 32 bits are no cost: its function reads the address it is handed whole, cut or not, and
                # the cuts pay only where its callers hold it by parts)
                wide[root] = 0
                program.links.extend((caller, barrier) for caller, _ in found)
        program.bridged_calls = set(program.links)
    # (a parameter by value that callers holding the variable by parts hand whole may be cut as they are: the join
    # goes from their calls into the function, once; its own 32 bits are no cost, as a barrier's)
    program.value_pairs = set()
    if BRIDGE is not None and VALUES:
        whole = whole_parameters(program)
        callers = collections.defaultdict(list)
        for caller, param in program.value_links:
            callers[param].append(caller)
        for param, found in callers.items():
            root = groups.find(param)
            if root in pinned or param in whole or groups.find(param) != param:
                continue
            size = width_of(program.functions[param[0]], param[1])
            if root in candidates:
                continue    # (cut by its own writes already: its callers' casts are their own reads, as before)
            if root not in candidates:
                bits = set()
                for caller in found:
                    bits.update(program.storage_splits.get(program.wide.find(caller), [0, 0])[1:-1])
                bits = {bit for bit in bits if 0 < bit < size}
                if not bits:
                    continue
                candidates[root], width[root] = sorted(bits | ({16} if size == 32 else set())), size
                fresh.add(root)
                wide[root] = 0
            program.value_pairs.update((caller, param) for caller in found)
    members = collections.defaultdict(list)    # storage -> its groups that may split
    for root in candidates:
        members[storage(root)].append(root)

    def count(labels, alike=None):
        splits.clear()
        for root, chosen in labels.items():
            if chosen:
                splits[root] = [0, *chosen, width[root]]
        first = Rewriter(program, groups, splits, sinks)
        first.keep = set()
        first.counting = True
        if alike:
            first.alike, first.paired = alike, False
        rewrite_all(first)
        first.counting = False
        return first

    # (the reads of every group with all its cuts: what a group that has none now would read by parts)
    most = count(dict(candidates)).reads
    # (batch 8's choice first: each storage, the groups a call hands it to, cut as one; where the parts are read
    # whole and written one at a time the storage stays one variable, and the parts are masks, not joins)
    shared = dict(program.storage_splits)

    def of_storage():
        labels = {}
        for root in candidates:
            cuts = shared.get(storage(root))
            labels[root] = tuple(cut for cut in cuts[1:-1] if cut < width[root]) if cuts else ()
        return labels

    while True:
        labels = of_storage()
        first = count(labels, lambda a, b: storage(a) == storage(b))
        again = False
        for root, cuts in list(shared.items()):
            reads, written, wides = collections.Counter(), [], 0
            for each in members[root]:
                reads.update(first.reads[each])
                written.extend(writes[each])
                wides += wide[each]
            kept = list(choose(cuts[-1], reads, written, cuts[1:-1], wides))
            if kept != cuts[1:-1]:
                again = True
                if kept:
                    shared[root] = [0] + kept + [cuts[-1]]
                else:
                    del shared[root]
        if not again:
            break
    # (then each group on its own, one at a time, where its own cost and its bridges' together come down: a bridge's
    # cost falls on both of its sides, so a group cuts as its callers and callees do unless its own reads pay for it)
    links = collections.defaultdict(list)    # group -> [(caller's group, callee's group, bits read, bits written)]
    for caller, callee in program.links:
        mine, theirs = groups.find(caller), groups.find(callee)
        found = (mine, theirs, program.pointer_reads.get(callee, mask_of(32)),
                 program.pointer_writes.get(callee, mask_of(32)))
        for each in {mine, theirs}:
            if each in candidates:
                links[each].append(found)
    for caller, callee in sorted(program.value_pairs):
        mine, theirs = groups.find(caller), groups.find(callee)
        for each in {mine, theirs}:
            if each in candidates:
                links[each].append((mine, theirs, None, None))
    fixed = {}

    def bounds(root, labels):
        if root in labels:
            return [0, *labels[root], width[root]]
        if root not in fixed:
            fixed[root] = [0, width_of(program.functions[root[0]], root[1]) or 32]
        return fixed[root]

    def total(root, labels, chosen):
        reads = first.reads[root] if counted[root] else most[root]
        spent = cost(width[root], reads, writes[root], chosen, wide[root], each=True)
        trial = dict(labels)
        trial[root] = chosen
        for mine, theirs, read, written in links[root]:
            if read is None:
                spent += value_cost(bounds(mine, trial), bounds(theirs, trial))
            else:
                spent += bridge_cost(bounds(mine, trial), bounds(theirs, trial), read, written)
        return spent

    if BRIDGE is not None:
        first = count(labels)    # (the reads again, a call's own taken out: they are its bridge's)
    start = dict(labels)
    if not ADD_CUTS:
        most = {root: most[root] if root in fresh else first.reads[root] for root in candidates}
    if BRIDGE is not None:
        for _ in range(ROUNDS):
            counted, new = labels, dict(labels)
            for _ in range(SWEEPS):
                moved = False
                for root in sorted(candidates):
                    allowed = candidates[root] if ADD_CUTS or root in fresh else start[root]
                    options = [chosen for size in range(len(allowed) + 1)
                               for chosen in itertools.combinations(allowed, size)]
                    spent = {chosen: total(root, new, chosen) for chosen in options}
                    best = min(options, key=lambda chosen: (spent[chosen], chosen != new[root]))
                    if best != new[root] and spent[best] < spent[new[root]] - 1e-9:
                        new[root] = best
                        moved = True
                if not moved:
                    break
            if new == labels:
                break
            labels = new
            first = count(labels)
    cut = sum(len(candidates[root]) - len(labels[root]) for root in candidates)
    live, pending = set(first.roots), list(first.roots)
    while pending:
        for each in first.edges.get(pending.pop(), ()):
            if each not in live:
                live.add(each)
                pending.append(each)
    takes, written_parts, keep = set(), set(), set()
    while True:
        second = Rewriter(program, groups, splits, sinks, live, takes, written_parts)
        second.names, second.keep = first.names, keep
        written = rewrite_all(second)
        found = set()
        for function in program.functions.values():
            for _, _, name in function.params:
                if not second.cuts(function, name):
                    continue
                local = name[2:] if name in function.pointers else None
                for low, _, _ in second.lanes(function, name):
                    if (function.name, name, low) in second.used \
                            or local and (function.name, local, low) in second.used:
                        found.add((function.name, name, low))
        if found <= takes and second.writes <= written_parts and second.used <= keep:
            break
        takes |= found
        written_parts |= second.writes
        keep |= second.used
    changed = 0
    for path, lines in program.files.items():
        new, last = [], 0
        for function in sorted((f for f in program.functions.values() if f.file == path), key=lambda f: f.start):
            params, body = written[function.name]
            new.extend(lines[last:function.start])
            if second.changed[function.name]:
                new.append(f"{function.prefix}{function.name}({params})")
                changed += 1
            else:
                new.append(lines[function.start])
            new.append("{")
            new.extend(body)
            last = function.end
        new.extend(lines[last:])
        text = "\n".join(new)
        if text != "\n".join(lines):
            path.write_text(text, encoding="utf-8", newline="\n")
    header = []
    for line in program.header:
        found = HEADER.match(line.rstrip(";")) if line.endswith(");") else None
        name = found.group(2) if found else None
        if name in program.functions and second.changed[name]:
            line = f"{found.group(1)}{name}({written[name][0]});"
        header.append(line)
    (out / "program.h").write_text("\n".join(header), encoding="utf-8", newline="\n")
    slots = sum(1 for function in program.functions.values() for name in function.types
                if second.cuts(function, name))
    return (f"{slots} variables split into parts ({len(splits)} kinds of them), {changed} functions' parameters; "
            f"{sum(1 for root, cuts in splits.items() for low in cuts[:-1] if (root, low) not in live)} parts "
            f"nothing reads; {values} values given names of their own; {cut} cuts left out (joins cost more than masks); "
            f"{second.bridges} calls with a bridge")


if __name__ == "__main__":
    sys.setrecursionlimit(10000)
    print(apply(sys.argv[1]))
