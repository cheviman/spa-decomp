#!/usr/bin/env python3
"""results.py - the values functions hand back, out of the result pointers (the typed C's batches 16 and 17).

    Name:        results.py
    Description: a pass over the written C: a result pointer (uint8_t *p_a0 ...) becomes what it stands for. A
                 pointer no caller reads after the call is no result and goes (the value that comes in stays a
                 parameter by value where the body reads it); one some caller reads is handed back: the function
                 returns it (alone, as the one result), or, with others, in a struct by value. The caller takes
                 from the result only what it reads
    Version:     0.2.0
    Created:     15-12-2026
    Modified:    15-12-2026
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

Routines the C reaches by address, the ones the runtime calls, functions with a flow the line tree cannot follow (a
goto), pointers whose address goes anywhere else, and the calls the pass cannot hoist (inside `else if`, `while`, `&&`,
`||`, `?:`, or beside another call), keep their pointers.

    py -I tools/results.py OUT            rewrites OUT in place and prints what it did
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
    def __init__(self, name, pointers, ret_type, ret_keep):
        self.name, self.pointers = name, pointers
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
                if call.callee in candidates:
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
    # (what each pointer is: in, out)
    for name, found in results.items():
        for each in found:
            key = (name, each.param)
            outward = key in flow.out_live
            inward = key in flow.in_body or key in flow.in_ret or (outward and key not in flow.must)
            each.into, each.out = inward, outward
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
        if not outs and not any(True for _ in found):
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
        plans[name] = Plan(name, found, ret_type, ret_keep)
    # (what hands back the same fields hands back the same struct: the first of them, in the order of the files, names it)
    shapes = {}
    for name in sorted(plans, key=lambda each: (str(functions[each].file), functions[each].start)):
        plan = plans[name]
        if plan.struct:
            plan.struct = shapes.setdefault(tuple(plan.fields), plan.struct)
            plan.new_type = plan.struct
    return plans, sites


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
        if plan is not None:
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
    return (f"{pointers} result pointers of {len(plans)} functions: {outs} handed back ({direct} as the one result, "
            f"{structs_count} in a struct), {pointers - outs} nobody reads; {changed} functions written again")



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


if __name__ == "__main__":
    sys.setrecursionlimit(10000)
    print(apply(sys.argv[1], set(sys.argv[2].split(",")) if len(sys.argv) > 2 else None))
