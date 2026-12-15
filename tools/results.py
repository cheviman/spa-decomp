#!/usr/bin/env python3
"""results.py - the results no caller reads, out of the C (the typed C's batch 16, the values functions hand back).

    Name:        results.py
    Description: a pass over the written C: a result pointer (uint8_t *p_a0 ...) that no caller reads after the
                 call, directly or through the pointers it is handed on to, is no result: the parameter goes with
                 its copy-backs and the argument of every call; where the body also reads it (the caller's value
                 comes in) it stays a parameter by value
    Version:     0.1.0
    Created:     15-12-2026
    Modified:    15-12-2026
    Author:      Sebastian Toyos

by_part splits a result into its parts and gives a part a pointer where some caller reads it; the data flow's
"unread" (the caller's dummy: &unread8) leaves the rest to the callers that pass a real variable. A real variable
is no proof of a read: the caller may only copy it into its own result pointer (`*p_a0 = a0`), or hand it on to a
function that does not read it. This pass follows those chains to a fixed point, over the whole program:

- a call's variable is READ if some path after the call reads it before writing it (a read in a `*p_x = v` copy-back
  counts only if that function's p_x is read; a variable handed on counts if the callee reads that pointer);
- a result pointer is read if some call site reads it, or hands its own pointer on to a pointer that is read;
- the ones that are not: out of the prototype, out of the calls, the body's writes through it out of the body.
  A pointer the body reads (the caller's value comes in) becomes a parameter by value: `&v` at a call is `v`.

Routines the C reaches by address, and pointers handed on to a routine that keeps its own, are left as they are.

    py -I tools/results.py OUT            rewrites OUT in place and prints what it did
"""

import collections
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import by_part  # noqa: E402
from by_part import UNSIGNED, ParseError  # noqa: E402

COPY = re.compile(r"^\s*\*(p_\w+) = ")
DUMMY = re.compile(r"^(?:unread|ignored)")


class Edits:
    """The replacements of one line's text, applied from the right."""

    def __init__(self, raw):
        self.raw, self.items = raw, []

    def replace(self, start, end, text):
        self.items.append((start, end, text))

    def text(self):
        out = self.raw
        for start, end, text in sorted(self.items, key=lambda each: -each[0]):
            out = out[:start] + text + out[end:]
        return out


def calls_of(line):
    for expr in line.exprs:
        for node in expr.walk():
            if node.kind == "call" and node.kids[0].kind == "id":
                yield node


def uses(line, var):
    """What a line does with variable 'var': [("read",), ("handed", callee, argument index)]."""
    found = []
    target = None
    if line.kind == "statement" and line.exprs[0].kind == "assign" and line.exprs[0].op == "=":
        inner = line.exprs[0].kids[0].bare()
        if inner.kind == "id":
            target = inner
    for expr in line.exprs:
        stack = [expr]
        while stack:
            node = stack.pop()
            if node is target:
                continue
            if node.kind == "call" and node.kids[0].kind == "id":
                for index, argument in enumerate(node.kids[1:]):
                    inner = argument.bare()
                    if inner.kind == "unary" and inner.op == "&" and inner.kids[0].bare().kind == "id" \
                            and inner.kids[0].bare().op == var:
                        found.append(("handed", node.kids[0].op, index))
                    else:
                        stack.append(argument)
                continue
            if node.kind == "unary" and node.op == "&" and node.kids[0].bare().kind == "id" and node.kids[0].bare().op == var:
                found.append(("handed", None, None))
                continue
            if node.kind == "id" and node.op == var:
                found.append(("read",))
            stack.extend(node.kids)
    return found


def writes_whole(line, var):
    if line.kind == "declare":
        return any(name == var for _, name, _, _ in line.data[1])
    if line.kind == "statement" and line.exprs[0].kind == "assign" and line.exprs[0].op == "=":
        inner = line.exprs[0].kids[0].bare()
        return inner.kind == "id" and inner.op == var
    return False


class Analysis:
    def __init__(self, program):
        self.program = program
        self.functions = program.functions
        self.pointers = {}          # function -> [(argument index, name)]
        for name, function in self.functions.items():
            found = [(index, each) for index, (kind, depth, each) in enumerate(function.params)
                     if depth == 1 and kind in UNSIGNED and each.startswith("p_")]
            if found:
                self.pointers[name] = found
        self.by_address = self.reached_by_address()
        self.take_in()
        self.sites = collections.defaultdict(list)      # (function, pointer) -> [(caller, line, node, how)]
        self.walk_sites()
        self.read = self.reads()

    def reached_by_address(self):
        found = set()
        for function in self.functions.values():
            for line in function.lines:
                for expr in line.exprs:
                    stack = [(expr, False)]
                    while stack:
                        node, called = stack.pop()
                        if node.kind == "id" and node.op in self.pointers and not called:
                            found.add(node.op)
                        if node.kind == "call":
                            stack.append((node.kids[0], True))
                            stack.extend((kid, False) for kid in node.kids[1:])
                        else:
                            stack.extend((kid, False) for kid in node.kids)
        return found

    def forwards(self):
        """{(function, pointer): {(callee, pointer)}} the pointers a function hands on whole."""
        found = collections.defaultdict(set)
        for caller, function in self.functions.items():
            if not function.pointers:
                continue
            for line in function.lines:
                for node in calls_of(line):
                    callee = node.kids[0].op
                    for at, pointer in self.pointers.get(callee, ()):
                        if at < len(node.kids) - 1:
                            argument = node.kids[1 + at].bare()
                            if argument.kind == "id" and argument.op in function.pointers:
                                found[caller, argument.op].add((callee, pointer))
        return found

    def walk_sites(self):
        for caller, function in self.functions.items():
            try:
                following, _ = by_part.successors(function.lines)
            except ParseError:
                following = None
            for index, line in enumerate(function.lines):
                for node in calls_of(line):
                    callee = node.kids[0].op
                    if callee not in self.pointers:
                        continue
                    arguments = node.kids[1:]
                    for at, pointer in self.pointers[callee]:
                        if at >= len(arguments):
                            self.sites[callee, pointer].append((caller, index, node, "read"))
                            continue
                        argument = arguments[at].bare()
                        if argument.kind == "unary" and argument.op == "&" and argument.kids[0].bare().kind == "id":
                            var = argument.kids[0].bare().op
                            if var not in function.types or function.types[var][1] != 0:
                                how = "read"
                            elif following is None:
                                how = "read"
                            else:
                                how = self.after(function, following, index, var)
                        elif argument.kind == "id" and argument.op in function.pointers:
                            how = ("forward", argument.op)
                        else:
                            how = "read"
                        self.sites[callee, pointer].append((caller, index, node, how))

    def after(self, function, following, index, var):
        """"read", "dead", or ("copied", {own pointers whose copy-back reads the variable})."""
        line = function.lines[index]
        same = [use for use in uses(line, var) if use[0] == "read"]
        if same:
            return "read"
        seen, copied = set(), set()
        stack = list(following.get(index, []))
        while stack:
            at = stack.pop()
            if at == -1 or at in seen:
                continue
            seen.add(at)
            there = function.lines[at]
            for use in uses(there, var):
                if use[0] == "read":
                    found = COPY.match(there.raw)
                    if found and found.group(1) in function.pointers and len(uses(there, var)) == 1:
                        copied.add(found.group(1))
                    else:
                        return "read"
                else:
                    callee, position = use[1], use[2]
                    pointer = None
                    for each_at, each in self.pointers.get(callee, []):
                        if each_at == position:
                            pointer = each
                    if pointer is None or (callee, pointer) in self.taken:
                        return "read"
            if writes_whole(there, var):
                continue
            stack.extend(following.get(at, []))
        return ("copied", copied) if copied else "dead"

    def take_in(self):
        """The pointers the body reads (a value comes in)."""
        self.taken = set()
        self.in_forward = self.forwards()
        for function_name, pointers in self.pointers.items():
            function = self.functions[function_name]
            for _, pointer in pointers:
                for line in function.lines:
                    text = line.raw
                    found = COPY.match(text)
                    if found and found.group(1) == pointer:
                        text = text[found.end():]
                    if re.search(r"\*" + pointer + r"\b", text):
                        self.taken.add((function_name, pointer))
                        break
        changed = True
        while changed:
            changed = False
            for each, forwarded in self.in_forward.items():
                if each not in self.taken and any(target in self.taken for target in forwarded):
                    self.taken.add(each)
                    changed = True

    def reads(self):
        read = set()
        changed = True
        while changed:
            changed = False
            for each, sites in self.sites.items():
                if each in read or each[0] in self.by_address:
                    continue
                for caller, _, _, how in sites:
                    if how == "read" or (isinstance(how, tuple) and how[0] == "forward" and (caller, how[1]) in read) \
                            or (isinstance(how, tuple) and how[0] == "copied"
                                and any((caller, own) in read for own in how[1])):
                        read.add(each)
                        changed = True
                        break
        for name in self.by_address:
            for _, pointer in self.pointers[name]:
                read.add((name, pointer))
        return read


def declarators_of(line):
    return [name for _, name, _, _ in line.data[1]]


def split_header(text):
    return [part.strip() for part in by_part.split_top(text)]


def plan(analysis):
    """{function: {pointer: "drop" | "value"}}: the pointers nothing reads, minus the ones the pass would leave
    half done (handed on to a pointer that stays)."""
    dead = {(name, pointer) for name, pointers in analysis.pointers.items() for _, pointer in pointers
            if (name, pointer) not in analysis.read}
    changed = True
    while changed:
        changed = False
        for each in sorted(dead):
            if any(target not in dead for target in analysis.in_forward.get(each, ())):
                dead.discard(each)
                changed = True
                continue
            function = analysis.functions[each[0]]
            for line in function.lines:
                found = COPY.match(line.raw)
                if found and found.group(1) == each[1] and any(True for _ in calls_of(line)) \
                        and each not in analysis.taken:
                    dead.discard(each)      # (a call whose value goes through the copy-back: it stays)
                    changed = True
                    break
    found = collections.defaultdict(dict)
    for name, pointer in dead:
        found[name][pointer] = "value" if (name, pointer) in analysis.taken else "drop"
    return found


def in_name(function, pointer, declared):
    """The name a pointer by value gets: the local that copied it in, else its own without p_."""
    base = pointer[2:]
    if base in declared:
        return base
    return base if base not in function.identifiers else base + "_in"


def apply(out):
    out = pathlib.Path(out)
    program = by_part.Program(out)
    analysis = Analysis(program)
    todo = plan(analysis)
    if not todo:
        return "0 results nothing reads"
    lines_of = {path: list(lines) for path, lines in program.files.items()}
    renamed = {}            # (function, pointer) -> the name of the parameter by value
    declared_in = {}
    for name, pointers in todo.items():
        function = program.functions[name]
        for pointer, mode in pointers.items():
            if mode == "value":
                local = pointer[2:]
                copies_in = any(line.kind == "declare" and any(each == local and value is not None
                                                                 and re.fullmatch(r"\*" + pointer, value.text().strip())
                                                                 for _, each, _, value in line.data[1])
                                for line in function.lines)
                renamed[name, pointer] = in_name(function, pointer, {local} if copies_in else set())
    # the bodies
    new_body = {}
    removed_lines = 0
    for name, pointers in todo.items():
        function = program.functions[name]
        body = [line.raw for line in function.lines]
        keep = [True] * len(body)
        for index, line in enumerate(function.lines):
            found = COPY.match(line.raw)
            if found and todo[name].get(found.group(1)) == "drop":
                keep[index] = False
                removed_lines += 1
        for pointer, mode in pointers.items():
            if mode == "value":
                local = renamed[name, pointer]
                for index, line in enumerate(function.lines):
                    if not keep[index]:
                        continue
                    if line.kind == "declare":
                        new = redeclare(line, pointer, local)
                        if new is not None:
                            body[index] = new
                            keep[index] = bool(new)
                            continue
                    body[index] = re.sub(r"\*" + pointer + r"\b", local, body[index])
        values = {renamed[name, pointer] for pointer, mode in pointers.items() if mode == "value"}
        if values:
            body, keep = dead_stores(body, keep, values)
        new_body[name] = (body, keep)
    # the calls
    candidates = {}
    for caller, function in program.functions.items():
        body, keep = new_body.get(caller, ([line.raw for line in function.lines], [True] * len(function.lines)))
        edited = False
        for index, line in enumerate(function.lines):
            if not keep[index]:
                continue
            if not any(True for node in calls_of(line) if node.kids[0].op in todo):
                continue
            text = body[index]
            for _ in range(8):
                now = by_part.parse_line(text)
                nodes = [node for node in calls_of(now) if node.kids[0].op in todo]
                leaves = [node for node in nodes if not any(other is not node and other in list(node.walk()) for other in nodes)]
                edits = Edits(text)
                for node in leaves:
                    callee = node.kids[0].op
                    arguments = node.kids[1:]
                    if len(arguments) != len(program.functions[callee].params):
                        continue                # (this call has its arguments out already)
                    kept = []
                    for at, argument in enumerate(arguments):
                        pointer = next((each for position, each in analysis.pointers[callee] if position == at), None)
                        mode = todo[callee].get(pointer) if pointer else None
                        if mode is None:
                            kept.append(argument.text())
                            continue
                        inner = argument.bare()
                        if mode == "drop" and inner.kind == "unary" and inner.op == "&" and inner.kids[0].bare().kind == "id":
                            candidates.setdefault(caller, set()).add(inner.kids[0].bare().op)
                        if mode == "value":
                            kept.append(by_value(function, argument, caller, todo, renamed))
                    if kept != [argument.text() for argument in arguments]:
                        edits.replace(arguments[0].start if arguments else node.end - 1,
                                      arguments[-1].end if arguments else node.end - 1, ", ".join(kept))
                new = edits.text()
                if new == text:
                    break
                text = new
            body[index] = text
            edited = True
        if edited or caller in new_body:
            new_body[caller] = (body, keep)
    # the unused locals of the callers
    for name, (body, keep) in new_body.items():
        function = program.functions[name]
        new_body[name] = (drop_unused(function, [line for line, kept in zip(body, keep) if kept],
                                      candidates.get(name, ())), None)
    # write back
    prototypes = {}
    changed = 0
    for path, lines in lines_of.items():
        new, last = [], 0
        for function in sorted((f for f in program.functions.values() if f.file == path), key=lambda f: f.start):
            if function.name not in new_body:
                continue
            new.extend(lines[last:function.start])
            params = header_params(function, todo.get(function.name, {}), renamed, lines[function.start])
            new.append(f"{function.prefix}{function.name}({params})")
            new.append("{")
            new.extend(new_body[function.name][0])
            prototypes[function.name] = params
            last = function.end
            changed += 1
        new.extend(lines[last:])
        text = "\n".join(new)
        if text != "\n".join(lines):
            path.write_text(text, encoding="utf-8", newline="\n")
    header = []
    for line in program.header:
        found = by_part.HEADER.match(line.rstrip(";")) if line.endswith(");") else None
        name = found.group(2) if found else None
        if name in prototypes:
            line = f"{found.group(1)}{name}({prototypes[name]});"
        header.append(line)
    (out / "program.h").write_text("\n".join(header), encoding="utf-8", newline="\n")
    total = sum(len(each) for each in todo.values())
    return (f"{total} result pointers of {len(todo)} functions that no caller reads ({sum(1 for each in todo.values() for m in each.values() if m == 'value')} "
            f"kept as parameters by value), {removed_lines} copy-backs out, {changed} functions written again")


def header_params(function, pointers, renamed, header):
    parts = [part.strip() for part in by_part.split_top(by_part.HEADER.match(header).group(3))]
    if not pointers:
        return ", ".join(parts)
    new = []
    for index, part in enumerate(parts):
        kind, depth, name = function.params[index]
        mode = pointers.get(name)
        if mode == "drop":
            continue
        if mode == "value":
            part = f"{kind} {renamed[function.name, name]}"
        new.append(part)
    return ", ".join(new) if new else "void"


def redeclare(line, pointer, local):
    """The declaration line without the declarator that copied the pointer in (None: nothing to change)."""
    kind, declarators = line.data
    kept = []
    for depth, name, dims, value in declarators:
        if name == local and value is not None and re.fullmatch(r"\*" + pointer, value.text().strip()):
            continue
        kept.append((depth, name, dims, value))
    if len(kept) == len(declarators):
        return None
    if not kept:
        return ""
    parts = []
    for depth, name, dims, value in kept:
        text = "*" * depth + name + dims
        if value is not None:
            text += " = " + re.sub(r"\*" + pointer + r"\b", local, value.text())
        parts.append(text)
    return f"{line.indent}{kind.strip()} " + ", ".join(parts) + ";"


def by_value(function, argument, caller, todo, renamed):
    inner = argument.bare()
    if inner.kind == "unary" and inner.op == "&" and inner.kids[0].bare().kind == "id":
        var = inner.kids[0].bare().op
        return "0u" if DUMMY.match(var) else var
    if inner.kind == "id" and inner.op in function.pointers:
        mode = todo.get(caller, {}).get(inner.op)
        if mode == "value":
            return renamed[caller, inner.op]
        if mode == "drop":
            return "0u"
        return "*" + inner.op
    return argument.text()


def dead_stores(body, keep, names):
    """The stores to the parameters by value that nothing reads afterwards, and the copies of one into itself."""
    changed = True
    while changed:
        changed = False
        lines = []
        for raw, kept in zip(body, keep):
            try:
                lines.append(by_part.parse_line(raw) if kept and raw.strip() else by_part.Line(raw, "other", ""))
            except (ParseError, IndexError):
                return body, keep
        try:
            following, _ = by_part.successors(lines)
        except ParseError:
            return body, keep
        for index, line in enumerate(lines):
            if not keep[index] or line.kind != "statement" or line.exprs[0].kind != "assign" or line.exprs[0].op != "=":
                continue
            target = line.exprs[0].kids[0].bare()
            if target.kind != "id" or target.op not in names or calls_in_text(line.exprs[0].kids[1].text()):
                continue
            value = line.exprs[0].kids[1].bare()
            if value.kind == "id" and value.op == target.op:
                keep[index], changed = False, True
                continue
            if not read_later(lines, following, index, target.op):
                keep[index], changed = False, True
        if changed:
            body = [raw if kept else "" for raw, kept in zip(body, keep)]
    return body, keep


def read_later(lines, following, index, var):
    seen = set()
    stack = list(following.get(index, []))
    while stack:
        at = stack.pop()
        if at == -1 or at in seen:
            continue
        seen.add(at)
        if lines[at].kind != "other" and any(use for use in uses(lines[at], var)):
            return True
        if writes_whole(lines[at], var):
            continue
        stack.extend(following.get(at, []))
    return False


def drop_unused(function, body, candidates=()):
    """The body's lines, without the declarators nothing names any more, and the variables the calls stopped
    reading that are only written."""
    body = write_only(body, candidates)
    text = "\n".join(body)
    out = []
    for raw in body:
        if raw.strip() == "" and raw != "":
            pass
        try:
            line = by_part.parse_line(raw) if raw.strip() else None
        except (ParseError, IndexError):
            line = None
        if line is not None and line.kind == "declare":
            kind, declarators = line.data
            kept = []
            for depth, name, dims, value in declarators:
                count = len(re.findall(r"(?<![\w.>])" + re.escape(name) + r"\b", text))
                inside = len(re.findall(r"(?<![\w.>])" + re.escape(name) + r"\b", raw))
                if count > inside or value is not None and calls_in_text(value.text()):
                    kept.append((depth, name, dims, value))
            if len(kept) != len(declarators):
                if not kept:
                    continue
                parts = []
                for depth, name, dims, value in kept:
                    each = "*" * depth + name + dims
                    if value is not None:
                        each += " = " + value.text()
                    parts.append(each)
                raw = f"{line.indent}{kind.strip()} " + ", ".join(parts) + ";"
        out.append(raw)
    return out


def write_only(body, candidates):
    """Out go the plain stores `name = value;` (no call in the value) of the candidates that are named nowhere else
    but in a declaration."""
    for name in sorted(candidates):
        pattern = re.compile(r"(?<![\w.>])" + re.escape(name) + r"\b")
        stores = []
        other = 0
        for index, raw in enumerate(body):
            count = len(pattern.findall(raw))
            if not count:
                continue
            found = re.match(r"^\s*" + re.escape(name) + r" = (.*);$", raw)
            if found and count == 1 and not calls_in_text(found.group(1)):
                stores.append(index)
            elif DECLARATION_LINE.match(raw) and not re.search(re.escape(name) + r"\s*=\s*[^,;]*[\w)]\(", raw):
                continue
            else:
                other += 1
        if not other and stores:
            keepers = set(range(len(body))) - set(stores)
            body = [raw for index, raw in enumerate(body) if index in keepers]
    return body


DECLARATION_LINE = re.compile(r"^\s*(?:static |const )*(?:struct |union |enum )?(?!return\b|else\b|case\b|goto\b|do\b|if\b|while\b|for\b|switch\b)(?:uint(?:8|16|32)_t|int(?:8|16|32)_t|bool|\w+)\s+\**\w+")


def calls_in_text(text):
    return re.search(r"\b[A-Za-z_]\w*\(", text) is not None


if __name__ == "__main__":
    sys.setrecursionlimit(10000)
    print(apply(sys.argv[1]))
