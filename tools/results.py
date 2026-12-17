#!/usr/bin/env python3
"""results.py - the values functions hand back, out of the result pointers (the typed C's batches 16 and 17).

    Name:        results.py
    Description: a pass over the written C: a result pointer (uint8_t *p_a0 ...) becomes what it stands for. A
                 pointer no caller reads after the call is no result and goes (the value that comes in stays a
                 parameter by value where the body reads it); one some caller reads is handed back: the function
                 returns it (alone, as the one result), or, with others, in a struct by value. The caller takes
                 from the result only what it reads
    Version:     0.4.0
    Created:     15-12-2026
    Modified:    16-12-2026
    Author:      Sebastian Toyos

tools/pointer_flow.py says, by liveness over the whole program, what each pointer takes in (IN: the value that comes
in is read), what some caller reads after the call (OUT), and whether a caller reads the function's return value
(RET). Per function that has result pointers and whose calls the pass can follow (all of them in a shape it
can hoist: a statement, `x = F(...)`, `return F(...)`, an `if` or `switch` head with no other call):

- each pointer is a by-value parameter `T x` where IN (or where a way out does not write it: the caller's value stays
  then), nothing where it is not; `*p_x` is the variable `x` in the body, `p_x` handed on is `&x`;
- the results are the return value where RET, and the pointers' variables where OUT: one result, the function
  returns it; two or more, a `struct <Function>_Result` (program.h), built at each way out;
- at each call the pointers' arguments are by value (`&v` is `v`, a variable nothing gives a value `0u`), the call
  itself is `r = F(...)` before the line, and the variables the caller reads after the call take their field
  (`v = r.x`; the ones no one reads are not taken).

A pointer no way through the callee writes (pointer_flow's may-write) is no result: the value comes back as it went, so
the caller keeps its own. A parameter by value whose value the callee never reads goes from the prototype and from
every call (where each call gives a plain value there), unless the C written by hand names the function: the high half
of a register the caller zeroed or carried along and the routine never looks at.

Routines the C reaches by address, the ones the runtime calls, functions with a flow the line tree cannot follow (a
goto), pointers whose address goes anywhere else, and the calls the pass cannot hoist (inside `else if`, `while`, `&&`,
`||`, `?:`, or beside another call), keep their pointers.

And last of all, after the names (finish), the form both compilers take, the PC's and a banked port's SDCC: no compound
literal, and the structs handed back through a pointer the caller gives (STRUCT_RESULTS, below).

    py -I tools/results.py OUT            rewrites OUT in place and prints what it did
    py -I tools/results.py OUT --form F   only the form of the structs handed back: F is out (the default) or value
"""

import collections
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import by_part  # noqa: E402
import pointer_flow  # noqa: E402
from by_part import UNSIGNED, ParseError  # noqa: E402
from pointer_flow import UNREAD  # noqa: E402

STRUCT_RETURNS = True       # False: only the functions with one result
MAX_FIELDS = 12             # the most a struct holds
COPY = re.compile(r"^\s*\*(p_\w+) = ")
DUMMY = re.compile(r"^(?:unread|ignored)")
HEADER = by_part.HEADER


class Pointer:
    """One result pointer of a converted function."""
    __slots__ = ("param", "index", "kind", "local", "into", "out", "copy_in")

    def __init__(self, param, index, kind):
        self.param, self.index, self.kind = param, index, kind
        self.local = None
        self.into = False       # the value that comes in is a parameter by value
        self.out = False        # the value goes out as a result
        self.copy_in = False    # the body copies it into a local of that name


class Plan:
    """What one function becomes."""
    def __init__(self, name, pointers, ret_type, ret_keep, unread=()):
        self.name, self.pointers = name, pointers
        self.unread = frozenset(unread)     # the places of the parameters by value the body never reads: they go
        self.by_index = {each.index: each for each in pointers}
        self.ret_type, self.ret_keep = ret_type, ret_keep
        self.outs = [each for each in pointers if each.out]
        self.fields = ([("ret", ret_type)] if ret_keep else []) + [(each.local, each.kind) for each in self.outs]
        self.struct = f"struct {name}_Result" if len(self.fields) > 1 else None
        if self.struct:
            self.new_type = self.struct
        elif self.fields:
            self.new_type = self.fields[0][1]
        else:
            self.new_type = "void"

    @property
    def returns_values(self):
        return bool(self.outs)


def snake(name):
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()


def pointer_arg(function, argument):
    """("var", name) for &v, ("fwd", name) for one of the caller's own pointers, None for the rest."""
    inner = argument.bare()
    if inner.kind == "unary" and inner.op == "&":
        target = inner.kids[0].bare()
        found = function.types.get(target.op) if target.kind == "id" else None
        if found is not None and found[1] == 0 and found[0] in pointer_flow.INT_TYPES:
            return ("var", target.op)
        return None
    if inner.kind == "id" and inner.op in function.pointers:
        return ("fwd", inner.op)
    return None


def hoistable(program, function, line, facts, call):
    if not call.unconditional:
        return False
    if call.ctx in ("stmt", "cell"):
        return line.kind == "statement"
    if call.ctx == "return":
        return line.kind == "return"
    others = [each for each in facts.calls if each is not call
              and (each.callee in program.functions or not pointer_flow.is_pure_callee(each.callee, program.functions))]
    if others:
        return False
    if line.kind in ("statement", "return"):
        return True
    return line.kind == "head" and line.raw.lstrip().startswith(("if (", "switch ("))


def make_plans(program, flow, only=None):
    functions = program.functions
    candidates = {}
    for name, pointers in flow.pointers.items():
        if name in flow.by_address or name in flow.unfollowed or (only is not None and name not in only):
            continue
        if any(cell.startswith("*") for cell in flow.escaped_cells[name]):
            continue
        candidates[name] = pointers
    sites = collections.defaultdict(list)
    for caller, function in functions.items():
        for index, facts in enumerate(flow.facts[caller]):
            for call in facts.calls:
                if call.callee in functions:
                    sites[call.callee].append((caller, index, call))
    results = {}
    for name, pointers in candidates.items():
        function = functions[name]
        found = []
        for index, pointer in pointers.items():
            kind, depth, _ = function.params[index]
            each = Pointer(pointer, index, kind)
            found.append(each)
        results[name] = found
    # (what each pointer is: in, out; one that no way writes hands the caller's value back as it came, so it is no
    # result: the caller keeps its own)
    for name, found in results.items():
        for each in found:
            key = (name, each.param)
            outward = key in flow.out_live and key in flow.may
            inward = key in flow.in_body or key in flow.in_ret or (outward and key not in flow.must)
            each.into, each.out = inward, outward
    unread = unread_values(program, flow, sites)
    for name in unread:
        results.setdefault(name, [])
    # (the sites that decide whether a function can be converted)
    dropped = set()
    for name, found in results.items():
        has_results = any(each.out for each in found)
        for caller, index, call in sites[name]:
            function = functions[caller]
            line = function.lines[index]
            arguments = call.node.kids[1:]
            if len(arguments) != len(functions[name].params):
                dropped.add(name)
                break
            if any(pointer_arg(function, arguments[each.index]) is None for each in found):
                dropped.add(name)
                break
            if any(other is not call.node and other.kind == "call" and other.kids[0].bare().kind == "id"
                   and other.kids[0].bare().op in candidates for other in call.node.walk()):
                dropped.add(name)
                break
            if has_results and not hoistable(program, function, line, flow.facts[caller][index], call):
                dropped.add(name)
                break
            if has_results and line.kind == "declare":
                dropped.add(name)
                break
    # (an input that every caller gives a dummy is no input: the body gets a local of 0)
    changed = True
    while changed:
        changed = False
        for name, found in results.items():
            if name in dropped:
                continue
            for each in found:
                if not each.into:
                    continue
                real = False
                for caller, index, call in sites[name]:
                    form = pointer_arg(functions[caller], call.node.kids[1 + each.index])
                    if form[0] == "var":
                        real = not UNREAD.match(form[1])
                    else:
                        mine = next((other for other in results.get(caller, ()) if other.param == form[1]), None)
                        real = mine is None or caller in dropped or mine.into
                    if real:
                        break
                if not real:
                    each.into = False
                    changed = True
    plans = {}
    for name, found in results.items():
        if name in dropped:
            continue
        ret_type = program.returns.get(name, "void")
        ret_keep = ret_type != "void"
        if ret_keep and name not in flow.ret_live and all(call.ctx == "stmt" for _, _, call in sites[name]) \
                and any(each.out for each in found):
            ret_keep = False
        outs = [each for each in found if each.out]
        fields = len(outs) + (1 if ret_keep else 0)
        if (fields > 1 and not STRUCT_RETURNS) or fields > MAX_FIELDS:
            continue
        if not outs and not any(True for _ in found) and not unread.get(name):
            continue
        used = set(functions[name].identifiers)
        for each in found:
            base = each.param[2:]
            each.copy_in = any(line.kind == "declare" and any(
                declarator == base and value is not None and re.fullmatch(r"\*" + each.param, value.text().strip())
                for _, declarator, _, value in line.data[1]) for line in functions[name].lines)
            if each.copy_in or base not in used:
                each.local = base
            else:
                each.local = base + "_in"
            used.add(each.local)
        plans[name] = Plan(name, found, ret_type, ret_keep, unread.get(name, ()))
    # (what hands back the same fields hands back the same struct: the first of them, in the order of the files, names it)
    shapes = {}
    for name in sorted(plans, key=lambda each: (str(functions[each].file), functions[each].start)):
        plan = plans[name]
        if plan.struct:
            plan.struct = shapes.setdefault(tuple(plan.fields), plan.struct)
            plan.new_type = plan.struct
    return plans, sites


def unread_values(program, flow, sites):
    """{function: the places of its parameters by value whose value the body never reads (IN neither for the body
    nor for the return value), where every call gives a plain value there}: the high halves of a register a routine
    never looks at, which the caller zeroed or carried along"""
    functions = program.functions
    outside = named_outside()
    found = {}
    for name, function in functions.items():
        if name in flow.by_address or name in flow.unfollowed or name in outside or name in pointer_flow.EXTERNAL:
            continue
        places = []
        for index, (kind, depth, param) in enumerate(function.params):
            if depth or kind not in pointer_flow.INT_TYPES or (name, param) in flow.in_body or (name, param) in flow.in_ret:
                continue
            if all(len(call.node.kids) - 1 == len(function.params)
                   and any(arg.kind == "val" and arg.param == param for arg in call.args)
                   for _, _, call in sites[name]):
                places.append(index)
        if places:
            found[name] = places
    return found


def named_outside():
    """the names the C written by hand uses: what it calls keeps its parameters"""
    root = pathlib.Path(__file__).resolve().parent.parent
    words = set()
    for folder in ("runtime", "game", "tests", "tools/console/ngp/runtime", "tools/console/ngp/game",
                   "tools/console/ngp/reference"):
        for path in (root / folder).rglob("*"):
            if path.suffix in (".c", ".h", ".cpp"):
                words |= set(re.findall(r"[A-Za-z_]\w*", path.read_text(encoding="utf-8", errors="replace")))
    return words


def unbraced_bodies(lines):
    """The indexes of the lines that are the one statement of an if, else, loop or case with no braces."""
    found = set()
    try:
        tree = by_part.statements(lines)
    except ParseError:
        return None

    def walk(node):
        kind = node[0]
        if kind == "block":
            for each in node[1]:
                walk(each)
        elif kind == "if":
            for child in node[2:]:
                if child is not None:
                    if child[0] == "line":
                        found.add(child[1])
                    walk(child)
        elif kind in ("loop", "switch", "do"):
            child = node[2]
            if child[0] == "line":
                found.add(child[1])
            walk(child)
    walk(tree)
    return found


def impure_text(text, functions):
    for name in re.findall(r"\b([A-Za-z_]\w*)\(", text):
        if name in ("if", "while", "for", "switch", "return", "sizeof"):
            continue
        if not pointer_flow.is_pure_callee(name, functions):
            return True
    return False


def unique(name, taken):
    found, count = name, 1
    while found in taken:
        count += 1
        found = f"{name}_{count}"
    taken.add(found)
    return found


class Rewriter:
    def __init__(self, program, flow, plans):
        self.program, self.flow, self.plans = program, flow, plans
        self.functions = program.functions

    # -- one function

    def function(self, name):
        """(the new body lines, the header's parameters text, the return type, the variables handed as &v)"""
        program, flow, plans = self.program, self.flow, self.plans
        function = self.functions[name]
        plan = plans.get(name)
        facts_of = flow.facts[name]
        unbraced = unbraced_bodies(function.lines) or set()
        taken = set(function.identifiers)
        if plan is not None:
            taken |= {each.local for each in plan.pointers}
        handed = set()
        results = {}                    # callee -> the variable that holds its result here
        needs_value = False
        tails = set()               # the lines that return what a call returns
        emitted = []
        for index, line in enumerate(function.lines):
            pre, post = [], []
            text = line.raw
            drop_line = False
            calls = [call for call in facts_of[index].calls if call.callee in plans]
            if calls:
                edits = by_part_edits(text)
                for call in calls:
                    callee = plans[call.callee]
                    cfunction = self.functions[call.callee]
                    arguments = call.node.kids[1:]
                    kept, outs = [], []
                    for position, argument in enumerate(arguments):
                        pointer = callee.by_index.get(position)
                        if position in callee.unread:
                            continue
                        if pointer is None:
                            kept.append(argument.text())
                            continue
                        form = pointer_arg(function, argument)
                        lvalue = form[1] if form[0] == "var" else "*" + form[1]
                        if form[0] == "var":
                            handed.add(form[1])
                        if pointer.into:
                            kept.append("0u" if form[0] == "var" and UNREAD.match(form[1]) else lvalue)
                        if pointer.out and self.needed(name, index, form):
                            outs.append((pointer, lvalue))
                    arguments_text = ", ".join(kept)
                    start = arguments[0].start if arguments else call.node.end - 1
                    end = arguments[-1].end if arguments else call.node.end - 1
                    if not callee.returns_values:
                        edits.replace(start, end, arguments_text)
                        continue
                    callee_text = f"{call.callee}({arguments_text})"
                    if call.ctx == "return" and plan is not None and callee.struct is not None \
                            and callee.struct == plan.struct and self.passes_on(function, plan, callee, call):
                        edits.replace(call.node.start, call.node.end, callee_text)
                        tails.add(index)
                        continue
                    if callee.struct:
                        variable = results.get(call.callee)
                        if variable is None:
                            variable = results[call.callee] = unique(snake(call.callee) + "_result", taken)
                        pre.append(f"{line.indent}{variable} = {callee_text};")
                        for pointer, lvalue in outs:
                            pre.append(f"{line.indent}{lvalue} = {variable}.{pointer.local};")
                        if call.ctx == "stmt":
                            drop_line = True
                        else:
                            edits.replace(call.node.start, call.node.end, f"{variable}.ret")
                    else:
                        # (one result, the function returns it)
                        if call.ctx != "stmt":
                            edits.replace(call.node.start, call.node.end, callee_text)
                        elif outs:
                            pre.append(f"{line.indent}{outs[0][1]} = {callee_text};")
                            drop_line = True
                        else:
                            pre.append(f"{line.indent}{callee_text};")
                            drop_line = True
                text = edits.text()
            lines_here = pre + ([] if drop_line else [text])
            emitted.append((index, lines_here))
        # (the function's own pointers)
        if plan is not None and plan.pointers:
            emitted, needs_value = self.own_pointers(function, plan, emitted, tails)
        # (the lines, with the braces a statement that grew needs)
        body = []
        for index, lines_here in emitted:
            if not lines_here:
                continue
            if index in unbraced and len(lines_here) > 1:
                indent = function.lines[index].indent[:-1]
                body.append(f"{indent}{{")
                body.extend(lines_here)
                body.append(f"{indent}}}")
            else:
                body.extend(lines_here)
        # (the declarations of what the calls hand back)
        declarations = []
        for callee, variable in results.items():
            declarations.append(f"\t{plans[callee].struct} {variable};")
        if needs_value:
            declarations.append(f"\t{plan.ret_type} ret_value = 0;")
        if plan is not None:
            # (a parameter that goes and that the body still uses as its own variable: a local of it)
            for index in sorted(plan.unread):
                kind, _, param = function.params[index]
                if param in function.identifiers:
                    declarations.append(f"\t{kind} {param} = 0;")
        if declarations:
            body = insert_declarations(body, declarations)
        return body, handed

    def needed(self, name, index, form):
        if form[0] == "fwd":
            return True
        variable = form[1]
        if UNREAD.match(variable):
            return False
        flow = self.flow
        if name in flow.unfollowed or variable in flow.escaped_cells[name]:
            return True
        live_in, live_out = flow.live[name]
        return variable in live_out[index] or variable in flow.facts[name][index].uses or variable + "@" in live_out[index]

    # -- the function's own result pointers

    def passes_on(self, function, plan, callee, call):
        """True where every result the callee hands back is the caller's own, in the same place."""
        arguments = call.node.kids[1:]
        mine = {each.param: each for each in plan.outs}
        for pointer in callee.outs:
            form = pointer_arg(function, arguments[pointer.index])
            if form[0] != "fwd" or form[1] not in mine or mine[form[1]].local != pointer.local:
                return False
        return len(callee.outs) == len(plan.outs)

    def own_pointers(self, function, plan, emitted, tails):
        functions = self.functions
        needs_value = False
        declarations = []
        for each in plan.pointers:
            if not each.into and not each.copy_in:
                declarations.append(f"\t{each.kind} {each.local} = 0;")
        out = []
        for index, lines_here in emitted:
            new = []
            for text in lines_here:
                text = self.in_line(function, plan, text)
                if text is None:
                    continue
                found = re.match(r"^(\s*)return(?: (.*))?;\s*$", text)
                if found and index not in tails:
                    produced, value = self.return_lines(plan, found.group(1), found.group(2), functions)
                    needs_value = needs_value or value
                    new.extend(produced)
                else:
                    new.append(text)
            out.append((index, new))
        # (a way out at the end of the function)
        last = None
        for index in range(len(out) - 1, -1, -1):
            for text in reversed(out[index][1]):
                if text.strip() and not text.strip().startswith(("/*", "//")):
                    last = text
                    break
            if last is not None:
                break
        if plan.fields and (last is None or not last.lstrip().startswith("return")):
            produced, value = self.return_lines(plan, "\t", None, functions)
            needs_value = needs_value or value
            out.append((len(out), produced))
        if declarations:
            out.insert(0, (-1, declarations))
        return out, needs_value

    def in_line(self, function, plan, text):
        for each in plan.pointers:
            if each.copy_in:
                if each.into:
                    pattern = re.compile(r",?\s*\b" + re.escape(each.local) + r" = \*" + each.param + r"\b,?")
                    found = pattern.search(text)
                    if found and re.match(r"^\s*(?:static |const )*\w+ ", text):
                        text = redeclare_text(text, each)
                        if text is None:
                            return None
                else:
                    text = re.sub(r"\b" + re.escape(each.local) + r" = \*" + each.param + r"\b", each.local + " = 0", text)
            text = re.sub(r"\*" + each.param + r"\b", each.local, text)
            text = re.sub(r"(?<![\w&])" + each.param + r"\b", "&" + each.local, text)
        found = re.match(r"^\s*(\w+) = (\w+);\s*$", text)
        if found and found.group(1) == found.group(2):
            return None
        return text

    def return_lines(self, plan, indent, value, functions):
        """The lines a way out becomes, and whether they need the return value in a variable."""
        names = [each.local for each in plan.outs]
        pre = []
        needs_value = False
        if plan.struct:
            first = []
            if plan.ret_keep:
                if value is None:
                    value = "0"
                elif impure_text(value, functions):
                    pre.append(f"{indent}ret_value = {value};")
                    value = "ret_value"
                    needs_value = True
                first = [value]
            pre.append(f"{indent}return ({plan.struct}){{{', '.join(first + names)}}};")
        elif plan.fields:
            if plan.ret_keep:
                if value is None:
                    value = "0"
                pre.append(f"{indent}return {value};")
            else:
                if value is not None and impure_text(value, functions):
                    pre.append(f"{indent}{value};")
                pre.append(f"{indent}return {names[0]};")
        else:
            pre.append(f"{indent}return{' ' + value if value else ''};")
        return pre, needs_value


def by_part_edits(text):
    return Edits(text)


def redeclare_text(text, pointer):
    """The declaration line without the declarator that copied the pointer in (None: nothing is left)."""
    line = by_part.parse_line(text)
    if line.kind != "declare":
        return text
    kind, declarators = line.data
    kept = []
    for depth, name, dims, value in declarators:
        if name == pointer.local and value is not None and re.fullmatch(r"\*" + pointer.param, value.text().strip()):
            continue
        kept.append((depth, name, dims, value))
    if not kept:
        return None
    parts = []
    for depth, name, dims, value in kept:
        each = "*" * depth + name + dims
        if value is not None:
            each += " = " + re.sub(r"\*" + pointer.param + r"\b", pointer.local, value.text())
        parts.append(each)
    return f"{line.indent}{kind.strip()} " + ", ".join(parts) + ";"


def insert_declarations(body, declarations):
    """The declarations after the last of the function's own (the lines before the first statement)."""
    at = 0
    for index, text in enumerate(body):
        stripped = text.strip()
        if not stripped or stripped.startswith(("/*", "//")):
            if stripped:
                at = index + 1
            continue
        if re.match(r"^\s*(?:static |const )*(?:struct \w+|\w+) +\**\w+(?: *\[[^\]]*\])?(?: *=.*)?[,;]", text) \
                and not re.match(r"^\s*(?:return|goto|else|case|break|continue)\b", text) \
                and not re.match(r"^\s*\w+ = ", text):
            at = index + 1
        else:
            break
    new = list(body)
    if at == 0:
        new[0:0] = declarations + [""]
    else:
        new[at:at] = declarations
    return new


def new_params(function, header, plan):
    text = HEADER.match(header).group(3)
    parts = [part.strip() for part in by_part.split_top(text)]
    if text.strip() in ("", "void"):
        return "void"
    new = []
    for index, part in enumerate(parts):
        pointer = plan.by_index.get(index)
        if index in plan.unread:
            continue
        if pointer is None:
            new.append(part)
        elif pointer.into:
            new.append(f"{pointer.kind} {pointer.local}")
    return ", ".join(new) if new else "void"


def struct_text(plan):
    lines = [f"{plan.struct}", "{"]
    for name, kind in plan.fields:
        lines.append(f"\t{kind} {name};")
    lines.append("};")
    return "\n".join(lines)


def apply(out, only=None):
    out = pathlib.Path(out)
    program = by_part.Program(out)
    flow = pointer_flow.Flow(program)
    plans, sites = make_plans(program, flow, only)
    if not plans:
        return "0 functions with result pointers converted"
    rewriter = Rewriter(program, flow, plans)
    bodies = {}
    handed_of = {}
    for name, function in program.functions.items():
        touched = name in plans or any(call.callee in plans for facts in flow.facts[name] for call in facts.calls)
        if not touched:
            continue
        body, handed = rewriter.function(name)
        bodies[name] = body
        handed_of[name] = handed
    # the cleaning: the stores nothing reads, the variables nothing names
    for name, body in list(bodies.items()):
        function = program.functions[name]
        plan = plans.get(name)
        if plan is not None:
            names = {each.local for each in plan.pointers}
            body, _ = dead_stores(body, [True] * len(body), names)
        bodies[name] = drop_unused(function, body, handed_of[name])
    # write back
    prototypes = {}
    changed = 0
    for path, lines in program.files.items():
        new, last = [], 0
        for function in sorted((f for f in program.functions.values() if f.file == path), key=lambda f: f.start):
            if function.name not in bodies:
                continue
            new.extend(lines[last:function.start])
            plan = plans.get(function.name)
            header = lines[function.start]
            found = HEADER.match(header)
            if plan is not None:
                params = new_params(function, header, plan)
                prefix = ("static " if found.group(1).lstrip().startswith("static ") else "") + plan.new_type + " "
            else:
                params = found.group(3)
                prefix = found.group(1)
            new.append(f"{prefix}{function.name}({params})")
            new.append("{")
            new.extend(bodies[function.name])
            prototypes[function.name] = (prefix, params)
            last = function.end
            changed += 1
        new.extend(lines[last:])
        text = "\n".join(new)
        if text != "\n".join(lines):
            path.write_text(text, encoding="utf-8", newline="\n")
    header, placed = [], False
    shapes = {}
    for plan in plans.values():
        if plan.struct and plan.struct not in shapes:
            shapes[plan.struct] = struct_text(plan)
    structs = "\n\n".join(shapes.values())
    for line in program.header:
        found = HEADER.match(line.rstrip(";")) if line.endswith(");") else None
        name = found.group(2) if found else None
        if name in prototypes:
            prefix, params = prototypes[name]
            if not prefix.startswith("static "):
                line = f"{prefix}{name}({params});"
        header.append(line)
        if not placed and line.startswith("#include"):
            if structs:
                header.append("")
                header.append("/* what the functions that hand back several values return (tools/results.py) */")
                header.extend(structs.split("\n"))
            placed = True
    (out / "program.h").write_text("\n".join(header), encoding="utf-8", newline="\n")
    pointers = sum(len(plan.pointers) for plan in plans.values())
    outs = sum(len(plan.outs) for plan in plans.values())
    structs_count = len(shapes)
    direct = sum(1 for plan in plans.values() if plan.fields and not plan.struct and plan.outs)
    halves = re.compile(r"(?:p_)?q(?:wa|bc|de|hl)\d+(?:_\d+)?(?:_in)?$")
    unread = [program.functions[plan.name].params[index][2] for plan in plans.values() for index in plan.unread]
    kept = [(plan.name, each.param) for plan in plans.values() for each in plan.pointers
            if (plan.name, each.param) in flow.out_live and (plan.name, each.param) not in flow.may]
    gone = [each.param for plan in plans.values() for each in plan.pointers if not each.into and not each.out]
    return (f"{pointers} result pointers of {len(plans)} functions: {outs} handed back ({direct} as the one result, "
            f"{structs_count} in a struct), {pointers - outs} nobody reads or the callee hands back as it came "
            f"({len(kept)}, {sum(bool(halves.match(p)) for _, p in kept)} of them high halves), {len(gone)} of them "
            f"gone from the prototype ({sum(bool(halves.match(p)) for p in gone)} high halves); {len(unread)} parameters "
            f"by value the callee never reads gone ({sum(bool(halves.match(p)) for p in unread)} high halves); "
            f"{changed} functions written again")



# ---- helpers (from the first version of this pass) ----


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


# ---- the form of the structs handed back, last of all (finish) ----
#
# What apply() writes is C99 for a compiler that has it all: a way out `return (struct K){a, b};` (a compound
# literal) and a tail `return G(x);` that passes G's struct on. SDCC (spa-gg, the Game Gear's port) has no compound
# literals, stops on the tail (an ICE in z80/gen.c), and its __banked functions read the hidden pointer of a struct
# they return 3 bytes off (the result lands nowhere). finish() writes the C as both compilers take it, over the C the
# names left (so that no pass after it sees another form, and tools/local_names.txt's lines still match):
#   "out"   (the default) the function hands its struct back through a pointer the caller gives:
#           `void F(struct K *result_out, ...)`, each way out `result_out->a = a; ... return;`, the caller
#           `F(&r, ...)` where it had `r = F(...)`, and a tail `G(result_out, x); return;`
#   "value" the function still returns its struct, built field by field in a local `struct K result;`
STRUCT_RESULTS = "out"
STRUCT_DEFINITION = re.compile(r"^struct (\w+)\s*$")
STRUCT_MEMBER = re.compile(r"^\t((?:const )?(?:struct |union |enum )?\w+) (\w+);")
STRUCT_HEADER = re.compile(r"^((?:static )?)struct (\w+) (\w+)\((.*)\)$")
LITERAL_RETURN = re.compile(r"^(\s*)return \(struct (\w+)\)\s*\{(.*)\};(\s*(?:/\*.*\*/)?)$")


def struct_members(header):
    """{struct name: [member names]}: program.h's structures written a member a line ('struct K', '{', ..., '};')."""
    found, name, members = {}, None, None
    for line in header:
        if members is None:
            match = STRUCT_DEFINITION.match(line)
            if match:
                name, members = match.group(1), []
            continue
        if line.startswith("{"):
            continue
        if line.startswith("}"):
            found[name] = members
            name = members = None
            continue
        match = STRUCT_MEMBER.match(line)
        if match is None:                       # (a member this does not read: not a struct handed back)
            name = members = None
            continue
        members.append(match.group(2))
    return found


def call_form(text, names):
    """(form, indent, target, callee, arguments) for a line that calls a function of 'names': 'assign' (`v = F(...);`)
    or 'tail' (`return F(...);`); None where it names none; SystemExit for a call in any other place."""
    if not names.isdisjoint(re.findall(r"\b(\w+)\(", text)):
        for form, pattern in (("assign", r"^(\s*)([\w.\[\]>-]+) = (\w+)\((.*)\);(\s*(?:/\*.*\*/)?)$"),
                              ("tail", r"^(\s*)return ()(\w+)\((.*)\);(\s*(?:/\*.*\*/)?)$")):
            match = re.match(pattern, text)
            if match and match.group(3) in names:
                inner = match.group(4)
                depth = 0
                for char in inner:
                    depth += {"(": 1, ")": -1}.get(char, 0)
                    if depth < 0:
                        break
                else:
                    if depth == 0:
                        return form, match.group(1), match.group(2), match.group(3), inner
        raise SystemExit(f"results.finish: a call of a function that hands back a struct in a form it does not "
                         f"know: {text.strip()!r}")
    return None


def comment_lines(body):
    """The indexes of the lines of 'body' that are all comment (a /* ... */ over several lines included)."""
    found, inside = set(), False
    for index, text in enumerate(body):
        stripped = text.strip()
        if inside:
            found.add(index)
            inside = "*/" not in stripped
        elif stripped.startswith("//"):
            found.add(index)
        elif stripped.startswith("/*"):
            found.add(index)
            inside = "*/" not in stripped
    return found


REGISTER_MEMBER = re.compile(r"^(?:p_|saved_)*(?:[xq]?(?:wa|bc|de|hl)[0-3]|x(?:ix|iy|iz|sp)|zero|negative|overflow|carry"
                             r"|half_carry|subtract)(?:_\d+|_in)?$")
C_WORDS = {"auto", "break", "case", "char", "const", "continue", "default", "do", "double", "else", "enum", "extern",
           "float", "for", "goto", "if", "int", "long", "register", "return", "short", "signed", "sizeof", "static",
           "struct", "switch", "typedef", "union", "unsigned", "void", "volatile", "while", "bool", "ret"}


def member_names(program, members, returning):
    """{struct: {member: new name}}: a member of a struct handed back that is named after a register (the result
    pointer's register, as apply() found it before the names pass) takes the name the values its ways out hand back in
    it have (each function's way out, `return (struct K){...};`, after the names pass), where they all have one: the
    value's name less a _2 and the like, never a register's, a flag's or another member's. The rest keep theirs."""
    seen = collections.defaultdict(lambda: collections.defaultdict(set))
    for name, kind in returning.items():
        function = program.functions.get(name)
        if function is None or kind not in members:
            continue
        for line in function.lines:
            found = LITERAL_RETURN.match(line.raw)
            if not found or found.group(2) != kind:
                continue
            values = [value.strip() for value in by_part.split_top(found.group(3))]
            if len(values) != len(members[kind]):
                continue
            for member, value in zip(members[kind], values):
                if REGISTER_MEMBER.match(member):
                    # (a local's or a parameter's name, never a global's: one may be a macro of program.h)
                    if re.fullmatch(r"[A-Za-z_]\w*", value) and value not in ("true", "false"):
                        seen[kind][member].add(value if value in function.types and not DUMMY.match(value) else "?")
    renamed = {}
    for kind, values_of in seen.items():
        taken = set(members[kind])
        changes = {}
        for member in members[kind]:
            if member not in values_of:
                continue
            bases = {re.sub(r"_\d+$", "", value) for value in values_of[member]}
            if len(bases) != 1 or "?" in bases:
                continue
            base = bases.pop()
            if REGISTER_MEMBER.match(base) or base in C_WORDS or base in taken or by_part.UNSIGNED.get(base):
                continue
            changes[member] = base
            taken.add(base)
        if changes:
            renamed[kind] = changes
    # (then tools/member_names.txt's names, for the members still a register's: STRUCT MEMBER NAME, the local worker's
    # proposals, each checked; a line whose struct or member is not there, or whose name the struct has, is left out)
    for kind, member, name in member_table():
        if kind not in members or member not in members[kind] or member in renamed.get(kind, {}) \
                or not REGISTER_MEMBER.match(member):
            continue
        taken = (set(members[kind]) | set(renamed.get(kind, {}).values())) - {member}
        if name in taken or name in C_WORDS or REGISTER_MEMBER.match(name):
            continue
        renamed.setdefault(kind, {})[member] = name
    return renamed


MEMBER_TABLE = pathlib.Path(__file__).resolve().parent / "member_names.txt"


def member_table():
    """tools/member_names.txt's lines: (struct, member, name)."""
    if not MEMBER_TABLE.exists():
        return []
    return [tuple(line.split()[:3]) for line in MEMBER_TABLE.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#") and len(line.split()) >= 3]


def finish(out, form=None):
    """Writes OUT's struct results in STRUCT_RESULTS's form (or 'form'), in place: no compound literal is left, and
    with "out" no function returns a struct. Returns what it did."""
    form = form or STRUCT_RESULTS
    if form not in ("out", "value"):
        raise SystemExit(f"results.finish: the form is 'out' or 'value', not {form!r}")
    out = pathlib.Path(out)
    program = by_part.Program(out)
    members = struct_members(program.header)
    returning = {}                              # function -> its struct
    for path, lines in program.files.items():
        for index in range(len(lines) - 1):
            match = STRUCT_HEADER.match(lines[index]) if lines[index + 1] == "{" else None
            if match:
                returning[match.group(3)] = match.group(2)
    names = set(returning)
    renamed = member_names(program, members, returning)
    for kind, changes in renamed.items():
        members[kind] = [changes.get(member, member) for member in members[kind]]
    literals = calls = tails = 0
    for path, lines in program.files.items():
        functions = sorted((f for f in program.functions.values() if f.file == path), key=lambda f: f.start)
        new, last = [], 0
        for function in functions:
            new.extend(lines[last:function.start])
            body = lines[function.start + 2:function.end]
            mine = returning.get(function.name)
            taken = set(function.identifiers)
            pointer = unique("result_out", taken) if mine and form == "out" else None
            local = unique("result", taken) if mine and form == "value" else None
            comments = comment_lines(body)
            unbraced = unbraced_bodies(function.lines) or set() if mine or any(
                index not in comments and call_form(text, names) for index, text in enumerate(body)) else set()
            code = [index for index, text in enumerate(body) if text.strip() and index not in comments]
            final = code[-1] if code else None
            held = {}                           # the function's variables of a struct whose members are renamed
            for index, text in enumerate(body):
                found = re.match(r"^\s*struct (\w+) ([\w, ]+);", text) if index not in comments else None
                if found and found.group(1) in renamed:
                    for variable in found.group(2).split(","):
                        held[variable.strip()] = renamed[found.group(1)]
            written = []
            for index, text in enumerate(body):
                produced = None
                if index in comments:
                    written.append(text)
                    continue
                for variable, changes in held.items():
                    text = re.sub(r"\b" + re.escape(variable) + r"\.(\w+)\b",
                                  lambda found: f"{variable}.{changes.get(found.group(1), found.group(1))}", text)
                literal = LITERAL_RETURN.match(text)
                found = call_form(text, names)
                if literal:
                    indent, kind, values, note = literal.groups()
                    if kind != mine or kind not in members:
                        raise SystemExit(f"results.finish: {function.name}: a struct {kind} where it returns {mine}")
                    values = [value.strip() for value in by_part.split_top(values)]
                    if len(values) != len(members[kind]):
                        raise SystemExit(f"results.finish: {function.name}: {len(values)} values for {kind}'s "
                                         f"{len(members[kind])} members")
                    holder = f"{pointer}->" if pointer else f"{local}."
                    produced = [f"{indent}{holder}{member} = {value};" for member, value in zip(members[kind], values)]
                    produced[-1] += note
                    if pointer is None:
                        produced.append(f"{indent}return {local};")
                    elif not (index == final and indent == "\t"):
                        produced.append(f"{indent}return;")
                    literals += 1
                elif found and form == "out":
                    kind_, indent, target, callee, arguments = found
                    handed = pointer if kind_ == "tail" else f"&{target}"
                    if kind_ == "tail" and returning[callee] != mine:
                        raise SystemExit(f"results.finish: {function.name} returns {mine} and passes on {callee}'s "
                                         f"{returning[callee]}")
                    produced = [f"{indent}{callee}({handed}{', ' + arguments if arguments.strip() else ''});"]
                    if kind_ == "tail":
                        tails += 1
                        if not (index == final and indent == "\t"):
                            produced.append(f"{indent}return;")
                    else:
                        calls += 1
                elif mine and form == "out" and re.match(r"^\s*return\b", text):
                    match = re.match(r"^(\s*)return (.+);(\s*(?:/\*.*\*/)?)$", text)
                    if match is None:
                        raise SystemExit(f"results.finish: {function.name}: a way out with no struct: {text.strip()!r}")
                    produced = [f"{match.group(1)}*{pointer} = {match.group(2)};{match.group(3)}"]
                    if not (index == final and match.group(1) == "\t"):
                        produced.append(f"{match.group(1)}return;")
                if produced is None:
                    written.append(text)
                elif len(produced) > 1 and index in unbraced:
                    indent = re.match(r"^\s*", text).group(0)[:-1]
                    written += [f"{indent}{{", *produced, f"{indent}}}"]
                else:
                    written += produced
            if local and any(f"{local}." in text for text in written):
                if written and not written[0].strip():      # (a body with no declarations: no second blank line)
                    written.insert(0, f"\tstruct {mine} {local};")
                else:
                    written = insert_declarations(written, [f"\tstruct {mine} {local};"])
            header = lines[function.start]
            if pointer:
                match = STRUCT_HEADER.match(header)
                params = match.group(4).strip()
                header = (f"{match.group(1)}void {function.name}(struct {mine} *{pointer}"
                          f"{'' if params in ('', 'void') else ', ' + params})")
            new += [header, "{", *written]
            last = function.end
        new.extend(lines[last:])
        if new != lines:
            path.write_text("\n".join(new), encoding="utf-8", newline="\n")
    header, inside = [], None
    for line in program.header:
        match = STRUCT_HEADER.match(line[:-1]) if line.endswith(");") else None
        if match and match.group(3) in names and form == "out":
            params = match.group(4).strip()
            line = (f"{match.group(1)}void {match.group(3)}(struct {match.group(2)} *result_out"
                    f"{'' if params in ('', 'void') else ', ' + params});")
        definition = STRUCT_DEFINITION.match(line)
        if definition:
            inside = renamed.get(definition.group(1))
        elif line.startswith("}"):
            inside = None
        elif inside and (member := STRUCT_MEMBER.match(line)) and member.group(2) in inside:
            line = f"\t{member.group(1)} {inside[member.group(2)]};" + line[member.end():]
        header.append(line)
    (out / "program.h").write_text("\n".join(header), encoding="utf-8", newline="\n")
    named = f"{sum(len(changes) for changes in renamed.values())} members named after a register named after what " \
            f"the ways out hand back"
    if form == "out":
        return (f"{len(names)} functions hand their struct back through a pointer (result_out): {calls} calls, "
                f"{tails} tails passed on, {literals} ways out member by member; {named}")
    return f"{len(names)} functions return a struct: {literals} ways out member by member in a local; {named}"


if __name__ == "__main__":
    sys.setrecursionlimit(10000)
    if len(sys.argv) > 2 and sys.argv[2] == "--form":
        print(finish(sys.argv[1], sys.argv[3] if len(sys.argv) > 3 else None))
    else:
        print(apply(sys.argv[1], set(sys.argv[2].split(",")) if len(sys.argv) > 2 else None))
