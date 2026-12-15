#!/usr/bin/env python3
"""use_names.py - the locals and parameters still named after a register get the name of what they hold (batch 16).

    Name:        use_names.py
    Description: a pass over the written C: a variable named after a register (xwa0, xbc0, xix, xiy...) is renamed
                 where the C itself says what it is: the parameter of a callee it is handed to (or the variable a
                 caller hands to its parameter), the structure whose pointer it is
    Version:     0.1.0
    Created:     15-12-2026
    Modified:    15-12-2026
    Author:      Sebastian Toyos

Not a name written by hand: every name here is one the C already has. A variable is called what the routine it is
passed to calls its parameter (`SetAnimScript(speed, script, obj_anim)` takes the caller's `xix` as `script`), what
the caller calls the variable it hands the parameter (`obj_anim`), or after the structure whose macro reads it
(`ANIWAIT(xix)->Frames`: `ani_wait`). Where the evidence of one variable names two things (a register two webs of
the writer share), it stays as it is. The pass repeats, so that a name goes on to the variables handed it.

    py -I tools/use_names.py OUT            rewrites OUT in place and prints what it did
    py -I tools/use_names.py OUT --dry      only counts
"""

import collections
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import by_part  # noqa: E402
from by_part import ParseError  # noqa: E402

REGISTER_NAME = re.compile(r"^(?:x?(?:wa|bc|de|hl)[0-3]|x(?:ix|iy|iz)|t\d+)(?:_\d+)?$")
# (names that say nothing: registers, their parts, the writer's own temporaries and dummies)
EMPTY_NAME = re.compile(r"^(?:p_)?(?:saved_)?(?:x?(?:wa|bc|de|hl)[0-3]|x(?:ix|iy|iz)|[a-z]\d|q?(?:wa|bc|de|hl)\d?|[abcdehlw]\d?|"
                        r"i[xyz]|unread\d*|ignored\w*|split\d+|stack|t\d+|carry|zero|negative|overflow|half_carry|subtract|left_i[xy]|"
                        r"result|value|temp|tmp)(?:_\d+)?$")
KEYWORDS = {"auto", "break", "case", "char", "const", "continue", "default", "do", "double", "else", "enum", "extern",
            "float", "for", "goto", "if", "inline", "int", "long", "register", "return", "short", "signed", "sizeof",
            "static", "struct", "switch", "typedef", "union", "unsigned", "void", "volatile", "while", "bool", "self",
            "true", "false", "NULL"}


def strip(node):
    node = node.bare()
    while node.kind == "cast":
        node = node.kids[0].bare()
    return node


def snake(name):
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    name = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", "_", name)
    return name.lower()


class Names:
    def __init__(self, out):
        self.out = pathlib.Path(out)
        self.program = by_part.Program(self.out)
        self.taboo = set(KEYWORDS)
        depth = 0
        for line in self.program.header:
            code = line.split("//")[0]
            found = by_part.HEADER.match(code.rstrip().rstrip(";")) if code.rstrip().endswith(");") else None
            if found:
                self.taboo.add(found.group(2))
            elif not depth or code.startswith(("#define", "struct ", "union ", "enum ", "typedef", "extern")):
                # (a structure's members are no names of this scope; its tag, the macros, the globals are)
                self.taboo.update(re.findall(r"[A-Za-z_]\w*", code))
            depth += code.count("{") - code.count("}")
        self.taboo.update(self.program.functions)
        for path, lines in self.program.files.items():
            for text in lines:
                if text and not text[0].isspace() and not by_part.HEADER.match(text) and not text.startswith(("/*", " ", "{", "}")):
                    self.taboo.update(re.findall(r"[A-Za-z_]\w*", text.split("//")[0]))
        self.macro_names = {macro: snake(struct) for macro, struct in self.program.macro_structs.items()}
        self.callers = collections.defaultdict(list)       # callee -> [(caller, node)]
        for caller, function in self.program.functions.items():
            for line in function.lines:
                for expr in line.exprs:
                    for node in expr.walk():
                        if node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in self.program.functions:
                            self.callers[node.kids[0].op].append((caller, node))

    def candidates(self, function):
        """The variables of a function named after a register: by-value parameters and locals."""
        found = []
        pointer_names = {name[2:] for name in function.pointers}
        for name, (kind, depth) in function.types.items():
            if depth or kind == "mixed" or not REGISTER_NAME.match(name) or name in pointer_names:
                continue
            found.append(name)
        return found

    def votes(self, function, current):
        """{variable: Counter of the names its evidence gives}; 'current' holds the names given already."""
        names = sorted(set(self.candidates(function)))
        found = {name: collections.Counter() for name in names}
        parameter_index = {name: index for index, (_, _, name) in enumerate(function.params)}
        for line in function.lines:
            if line.kind == "statement" and line.exprs[0].kind == "assign" and line.exprs[0].op == "=":
                left, right = (strip(each) for each in line.exprs[0].kids)
                if left.kind == "id" and left.op in found and right.kind == "id" and right.op.endswith("_ADDRESS") \
                        and len(right.op) > 10:
                    found[left.op][snake(right.op[:-len("_ADDRESS")])] += 1
                elif left.kind == "id" and left.op in found and right.kind == "member":
                    found[left.op][snake(right.op[1:] if right.op[0] == "." else right.op[2:])] += 1
                elif right.kind == "id" and right.op in found and left.kind == "member":
                    found[right.op][snake(left.op[1:] if left.op[0] == "." else left.op[2:])] += 1
            for expr in line.exprs:
                for node in expr.walk():
                    if node.kind != "call" or node.kids[0].kind != "id":
                        continue
                    callee = node.kids[0].op
                    macro = self.macro_names.get(callee)
                    if macro is not None and len(node.kids) == 2:
                        inner = node.kids[1].bare()
                        if inner.kind == "id" and inner.op in found:
                            found[inner.op][macro] += 1
                        continue
                    target = self.program.functions.get(callee)
                    if target is None:
                        continue
                    for argument, (kind, depth, parameter) in zip(node.kids[1:], target.params):
                        inner = argument.bare()
                        if inner.kind == "unary" and inner.op == "&":
                            inner = inner.kids[0].bare()
                            parameter = parameter[2:] if parameter.startswith("p_") else parameter
                        if inner.kind == "id" and inner.op in found:
                            given = current.get((callee, parameter), parameter)
                            if not EMPTY_NAME.match(given):
                                found[inner.op][given] += 1
        for name in sorted(set(names) & set(parameter_index)):
            if function.params[parameter_index[name]][1]:
                continue
            for caller, node in self.callers.get(function.name, ()):
                arguments = node.kids[1:]
                at = parameter_index[name]
                if at < len(arguments):
                    inner = arguments[at].bare()
                    if inner.kind == "id":
                        given = current.get((caller, inner.op), inner.op)
                        if not EMPTY_NAME.match(given) and inner.op in self.program.functions[caller].types:
                            found[name][given] += 1
        return found

    def choose(self, counter):
        if not counter:
            return None
        best = counter.most_common()
        if len(best) > 1 and best[0][1] < 3 * best[1][1]:
            return None
        return best[0][0]

    def run(self, rounds=4):
        current = {}            # (function, variable) -> its new name
        for _ in range(rounds):
            grew = 0
            for function in self.program.functions.values():
                votes = self.votes(function, {(f, v) if False else (f, v): n for (f, v), n in current.items()})
                used = {new for (f, _), new in current.items() if f == function.name}
                for name, counter in votes.items():
                    if (function.name, name) in current:
                        continue
                    new = self.choose(counter)
                    if new is None or not re.fullmatch(r"[A-Za-z_]\w*", new):
                        continue
                    new = self.unique(function, new, used)
                    if new is None:
                        continue
                    current[function.name, name] = new
                    used.add(new)
                    grew += 1
            if not grew:
                break
        return current

    def unique(self, function, new, used):
        if new in self.taboo and new not in function.identifiers:
            return None
        base, count = new, 1
        while new in function.identifiers or new in used or new in self.taboo:
            count += 1
            new = f"{base}_{count}"
            if count > 9:
                return None
        return new


def rename(text, mapping):
    for old, new in mapping.items():
        text = re.sub(r"(?<![\w.>])" + re.escape(old) + r"\b", new, text)
    return text


def apply(out, dry=False):
    names = Names(out)
    given = names.run()
    if dry:
        by_name = collections.Counter(new for new in given.values())
        return f"{len(given)} variables would be named; the commonest: {by_name.most_common(8)}"
    program = names.program
    per_function = collections.defaultdict(dict)
    for (function, old), new in given.items():
        per_function[function][old] = new
    changed = 0
    for path, lines in program.files.items():
        new_lines, last = [], 0
        for function in sorted((f for f in program.functions.values() if f.file == path), key=lambda f: f.start):
            mapping = per_function.get(function.name)
            if not mapping:
                continue
            new_lines.extend(lines[last:function.start])
            new_lines.append(rename(lines[function.start], mapping))
            new_lines.extend(lines[function.start + 1:function.start + 2])
            new_lines.extend(rename(line, mapping) for line in lines[function.start + 2:function.end])
            last = function.end
            changed += 1
        new_lines.extend(lines[last:])
        text = "\n".join(new_lines)
        if text != "\n".join(lines):
            path.write_text(text, encoding="utf-8", newline="\n")
    header = []
    for line in program.header:
        found = by_part.HEADER.match(line.rstrip(";")) if line.endswith(");") else None
        name = found.group(2) if found else None
        if name in per_function:
            line = rename(line, per_function[name])
        header.append(line)
    (names.out / "program.h").write_text("\n".join(header), encoding="utf-8", newline="\n")
    return f"{len(given)} variables of {changed} functions named after what they hold instead of a register"


if __name__ == "__main__":
    sys.setrecursionlimit(10000)
    print(apply(sys.argv[1], dry="--dry" in sys.argv))
