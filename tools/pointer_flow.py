#!/usr/bin/env python3
"""pointer_flow.py - what the functions of the written C take in and hand back, by liveness over the whole program.

    Name:        pointer_flow.py
    Description: the data flow of the written C's parameters and results: for every parameter (a result pointer
                 uint8_t *p_a0 or a value) whether the value that comes in is read (IN) and, for a pointer, whether
                 some caller reads what it holds after the call (OUT); for every function whether some caller reads
                 the value it returns (RET); and whether some way through a function writes a pointer (may-write, compute_may).
                 A dead store is no read: a variable written and not read afterwards
                 takes its right side's reads with it.
    Version:     0.2.0
    Created:     15-12-2026
    Modified:    16-12-2026
    Author:      Sebastian Toyos

The cells followed are the function's locals of integer type and `*p` of each result pointer. Each is live "plain" or
live "for the return value" (cell@): a value that only goes into what the function returns is read by a caller that
reads the return value, and by none that does not (b7_EndWait gives SetAniScriptObj the registers a script left and
reads no result). IN is kept apart the same way (IN_body, IN_ret); so the call site, which knows whether it reads the
return value, tells which of its arguments the callee takes.

A routine the C reaches by address, one the runtime calls, a function with a flow the line tree cannot follow (a goto)
and a variable whose address goes anywhere the pass does not read keep everything: IN, OUT and RET.

    py -I tools/pointer_flow.py OUT       prints the classes
"""

import collections
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import by_part  # noqa: E402
from by_part import UNSIGNED, ParseError  # noqa: E402

INT_TYPES = set(UNSIGNED) | {"int8_t", "int16_t", "int32_t", "int", "bool"}
PURE_CALLS = by_part.PURE | {"sizeof"}
EXTERNAL = {"ngp_game_entry", "ngp_game_object", "ngp_game_set_object", "Bios_ReadBatt", "WaitForZ80Tick", "WaitSomeFrames",
            "WriteZ80CmdWait", "WriteZ80SndCmd", "CheckGameReset", "Bios_ClockGear"}
# the writer's variables for what a call needs no value of ("unread8": declared with no value, only ever given as &unread8):
# what a callee reads of them is nobody's value, so what a call leaves in them is read by no one
UNREAD = re.compile(r"unread\d*(?:_\d+)?$")
MACRO = re.compile(r"[A-Z][A-Z0-9_]*")


def is_pure_callee(name, functions):
    """A macro or a pure helper: evaluating it changes nothing."""
    return name not in functions and (name in PURE_CALLS or MACRO.fullmatch(name) is not None)


def strip(node):
    """The node without parentheses and casts around it."""
    while True:
        node = node.bare()
        if node.kind == "cast":
            node = node.kids[0]
        else:
            return node


class Arg:
    __slots__ = ("kind", "param", "cell", "uses", "node")

    def __init__(self, kind, param, cell, uses, node):
        self.kind, self.param, self.cell, self.uses, self.node = kind, param, cell, uses, node


class Call:
    __slots__ = ("callee", "args", "ctx", "cell", "unconditional", "node")

    def __init__(self, callee, ctx, cell, unconditional, node):
        self.callee, self.args, self.ctx, self.cell, self.unconditional, self.node = callee, [], ctx, cell, unconditional, node


class Facts:
    """What one line does to the cells, apart from what the calls do (that depends on the callees' summaries)."""
    __slots__ = ("uses", "ret_uses", "kills", "weak", "calls", "escapes", "store", "pure")

    def __init__(self):
        self.uses = set()       # cells read
        self.ret_uses = set()   # cells read only to make the return value
        self.kills = set()      # cells written whole, for sure
        self.weak = set()       # cells written, maybe or read-modify-write
        self.calls = []         # [Call]
        self.escapes = set()    # cells whose address goes where the pass does not follow
        self.store = None       # (cell, {cells its value reads}) of a plain `v = e;` / `T v = e;` with a pure e
        self.pure = True        # nothing the line calls matters


def cell_of(function, node):
    """The cell a node names: a local of integer type, or `*p` of a result pointer; None for the rest."""
    node = node.bare()
    if node.kind == "id":
        found = function.types.get(node.op)
        if found is not None and found[1] == 0 and found[0] in INT_TYPES and not UNREAD.match(node.op):
            return node.op
        return None
    if node.kind == "unary" and node.op == "*" and node.kids[0].bare().kind == "id" and node.kids[0].bare().op in function.pointers:
        return "*" + node.kids[0].bare().op
    return None


def scan(program, function, line, pointers_of):
    """The Facts of one parsed line."""
    facts = Facts()
    functions = program.functions
    contexts = {}       # id of a call node -> (ctx, cell)

    def top_context():
        if line.kind == "declare":
            for _, name, dims, value in line.data[1]:
                if value is not None:
                    inner = strip(value)
                    if inner.kind == "call":
                        contexts[id(inner)] = ("cell", name)
        elif line.kind == "statement":
            top = line.exprs[0].bare()
            inner = strip(top)
            if inner.kind == "call":
                contexts[id(inner)] = ("stmt", None)
            elif top.kind == "assign" and top.op == "=":
                cell = cell_of(function, top.kids[0])
                value = strip(top.kids[1])
                if value.kind == "call":
                    contexts[id(value)] = ("cell", cell) if cell is not None else ("always", None)
        elif line.kind == "return":
            inner = strip(line.exprs[0])
            if inner.kind == "call":
                contexts[id(inner)] = ("return", None)

    def visit(node, conditional, sink=None):
        """Reads of a subtree go to 'sink' (facts.uses unless a call's argument asks for its own)."""
        sink = facts.uses if sink is None else sink
        node = node.bare()
        kind = node.kind
        if kind == "id":
            if node.op in function.pointers:
                facts.escapes.add("*" + node.op)    # (the pointer itself, named outside a call argument)
            elif cell_of(function, node) is not None:
                sink.add(node.op)
            return
        if kind == "unary":
            if node.op == "*":
                cell = cell_of(function, node)
                if cell is not None:
                    sink.add(cell)
                    return
            elif node.op == "&":
                cell = cell_of(function, node.kids[0].bare())
                if cell is not None:
                    facts.escapes.add(cell)
                    return
            elif node.op in ("++", "--"):
                cell = cell_of(function, node.kids[0])
                if cell is not None:
                    facts.uses.add(cell)
                    facts.weak.add(cell)
                    return
        elif kind == "postfix":
            cell = cell_of(function, node.kids[0])
            if cell is not None:
                facts.uses.add(cell)
                facts.weak.add(cell)
                return
        elif kind == "assign":
            cell = cell_of(function, node.kids[0].bare())
            if cell is None:
                for kid in node.kids:
                    visit(kid, conditional, sink)
                return
            visit(node.kids[1], conditional, sink)
            if node.op == "=":
                (facts.weak if conditional else facts.kills).add(cell)
            else:
                facts.uses.add(cell)
                facts.weak.add(cell)
            return
        elif kind == "call":
            callee = node.kids[0].bare()
            arguments = node.kids[1:]
            if callee.kind != "id":
                facts.pure = False
                for kid in node.kids:
                    visit(kid, conditional, sink)
                return
            name = callee.op
            if name in functions or not is_pure_callee(name, functions):
                facts.pure = False
            ctx, cell = contexts.get(id(node), ("always", None))
            call = Call(name, ctx, cell, not conditional, node)
            known = pointers_of.get(name, {})
            target = functions.get(name)
            for index, argument in enumerate(arguments):
                inner = argument.bare()
                handed = None
                if inner.kind == "unary" and inner.op == "&" and cell_of(function, inner.kids[0]) is not None:
                    handed = cell_of(function, inner.kids[0])
                elif inner.kind == "id" and inner.op in function.pointers:
                    handed = "*" + inner.op
                if target is None or index >= len(target.params):
                    if handed is not None:
                        facts.escapes.add(handed)
                    else:
                        visit(argument, conditional, sink)
                    continue
                param = target.params[index]
                if handed is not None:
                    if index in known:
                        call.args.append(Arg("ptr", param[2], handed, None, argument))
                    else:
                        facts.escapes.add(handed)
                elif param[1] == 0 and param[0] in INT_TYPES:
                    found = set()
                    before = facts.pure
                    facts.pure = True
                    visit(argument, conditional, found)
                    clean = facts.pure
                    facts.pure = before and clean
                    if clean and not has_escape(argument):
                        call.args.append(Arg("val", param[2], None, found, argument))
                    else:
                        sink.update(found)
                else:
                    visit(argument, conditional, sink)
            facts.calls.append(call)
            return
        elif kind == "ternary":
            visit(node.kids[0], conditional, sink)
            visit(node.kids[1], True, sink)
            visit(node.kids[2], True, sink)
            return
        elif kind == "binary" and node.op in ("&&", "||"):
            visit(node.kids[0], conditional, sink)
            visit(node.kids[1], True, sink)
            return
        for kid in node.kids:
            visit(kid, conditional, sink)

    def has_escape(node):
        for each in node.walk():
            if each.kind == "unary" and each.op == "&":
                return True
        return False

    top_context()
    if line.kind == "declare":
        for _, name, dims, value in line.data[1]:
            if value is None:
                continue
            found = set()
            before = len(facts.calls)
            visit(value, False, found)
            if name in function.types and function.types[name][1] == 0 and not dims and function.types[name][0] in INT_TYPES:
                facts.kills.add(name)
                if len(line.data[1]) == 1 and facts.pure and len(facts.calls) == before:
                    facts.store = (name, found)
                    continue
            facts.uses.update(found)
    elif line.kind == "return":
        found = set()
        inner = strip(line.exprs[0])
        visit(line.exprs[0], False, found)
        if inner.kind != "call" and facts.pure:
            facts.ret_uses.update(found)
        else:
            facts.uses.update(found)
    elif line.kind in ("statement", "head", "for"):
        for expr in line.exprs:
            if line.kind == "statement":
                top = expr.bare()
                cell = cell_of(function, top.kids[0]) if top.kind == "assign" and top.op == "=" else None
                if cell is not None and not cell.startswith("*"):
                    found = set()
                    before = len(facts.calls)
                    pure_before = facts.pure
                    facts.pure = True
                    visit(top.kids[1], False, found)
                    if facts.pure and len(facts.calls) == before:
                        facts.store = (cell, found)
                        facts.kills.add(cell)
                    else:
                        facts.uses.update(found)
                        facts.kills.add(cell)
                    facts.pure = pure_before and facts.pure
                    continue
            visit(expr, False)
    else:
        for expr in line.exprs:
            visit(expr, False)
    return facts


class Flow:
    def __init__(self, program):
        self.program = program
        functions = self.functions = program.functions
        self.pointers = {}      # function -> {argument index: name}
        for name, function in functions.items():
            found = {index: each for index, (kind, depth, each) in enumerate(function.params)
                     if depth == 1 and kind in UNSIGNED and each.startswith("p_")}
            if found:
                self.pointers[name] = found
        self.in_body, self.in_ret = set(), set()    # (function, parameter): the value that comes in is read
        self.out_live, self.must = set(), set()     # (function, pointer)
        self.ret_live = set()
        self.ret_edges = set()                       # (callee, function): the callee's return is read if the function's is
        self.out_edges = set()                       # (callee, pointer, function): the same, for what a pointer holds
        self.why = {}
        self.by_address = self.reached_by_address()
        self.facts, self.following, self.first, self.preds = {}, {}, {}, {}
        self.unfollowed = set()
        self.build()
        self.fixed_point()

    # -- the pieces

    def reached_by_address(self):
        found = set()
        called = set()
        for function in self.functions.values():
            for line in function.lines:
                for expr in line.exprs:
                    stack = [(expr, False)]
                    while stack:
                        node, is_callee = stack.pop()
                        if node.kind == "id" and node.op in self.functions and not is_callee:
                            found.add(node.op)
                        if node.kind == "call":
                            stack.append((node.kids[0], True))
                            stack.extend((kid, False) for kid in node.kids[1:])
                        else:
                            stack.extend((kid, False) for kid in node.kids)
        return found | (EXTERNAL & set(self.functions))

    def keep_all(self, name):
        function = self.functions[name]
        for _, _, each in function.params:
            self.in_body.add((name, each))
        for pointer in self.pointers.get(name, {}).values():
            self.out_live.add((name, pointer))
        self.ret_live.add(name)

    def build(self):
        for name, function in self.functions.items():
            try:
                following, first = by_part.successors(function.lines)
            except ParseError:
                self.unfollowed.add(name)
                following, first = None, None
            self.following[name], self.first[name] = following, first
            self.facts[name] = [scan(self.program, function, line, self.pointers) for line in function.lines]
            if following is not None:
                preds = collections.defaultdict(list)
                for at, nexts in following.items():
                    for each in nexts:
                        preds[each].append(at)
                self.preds[name] = preds
        for name in self.unfollowed | self.by_address:
            self.keep_all(name)

    def fixed_point(self):
        self.escaped_cells = {}
        for name in self.functions:
            found = set()
            for facts in self.facts[name]:
                found |= facts.escapes
            self.escaped_cells[name] = found
            for cell in found:
                if cell.startswith("*"):
                    self.in_body.add((name, cell[1:]))
                    self.out_live.add((name, cell[1:]))
        for name in self.unfollowed:
            for facts in self.facts[name]:
                for call in facts.calls:
                    self.ret_live.add(call.callee)
                    for arg in call.args:
                        self.in_body.add((call.callee, arg.param))
                        if arg.kind == "ptr":
                            self.out_live.add((call.callee, arg.param))
        self.compute_must()
        self.compute_may()
        self.live = {}
        changed = True
        self.rounds = 0
        while changed:
            changed = False
            self.rounds += 1
            for name in self.functions:
                if name in self.unfollowed:
                    continue
                if self.liveness(name):
                    changed = True
            for callee, function in sorted(self.ret_edges):
                if function in self.ret_live and callee not in self.ret_live:
                    self.ret_live.add(callee)
                    changed = True
            for callee, pointer, function in sorted(self.out_edges):
                if function in self.ret_live and (callee, pointer) not in self.out_live:
                    self.out_live.add((callee, pointer))
                    changed = True

    # -- may-write: some way through the function writes the pointer (or a callee it hands the pointer to does)

    def compute_may(self):
        """self.may: (function, pointer) where the value the caller lent can change. A pointer no way writes hands
        the caller's value back as it came: the caller keeps its own"""
        may = set()
        for name, pointers in self.pointers.items():
            cells = {"*" + pointer: pointer for pointer in pointers.values()}
            if name in self.unfollowed or name in self.by_address:
                may |= {(name, pointer) for pointer in pointers.values()}
                continue
            for facts in self.facts[name]:
                for cell in facts.kills | facts.weak | facts.escapes:
                    if cell in cells:
                        may.add((name, cells[cell]))
        changed = True
        while changed:
            changed = False
            for name, pointers in self.pointers.items():
                cells = {"*" + pointer: pointer for pointer in pointers.values()}
                for facts in self.facts[name]:
                    for call in facts.calls:
                        for arg in call.args:
                            if arg.kind != "ptr" or arg.cell not in cells or (name, cells[arg.cell]) in may:
                                continue
                            if call.callee not in self.pointers or call.callee in self.unfollowed \
                                    or call.callee in self.by_address or (call.callee, arg.param) in may:
                                may.add((name, cells[arg.cell]))
                                changed = True
        self.may = may

    # -- must-write: every way out of the function writes the pointer

    def compute_must(self):
        self.must = set()
        changed = True
        while changed:
            changed = False
            for name in self.pointers:
                if name in self.unfollowed or name in self.by_address:
                    continue
                found = self.must_of(name)
                for pointer in self.pointers[name].values():
                    if pointer in found and (name, pointer) not in self.must:
                        self.must.add((name, pointer))
                        changed = True

    def must_of(self, name):
        function = self.functions[name]
        cells = {"*" + pointer for pointer in self.pointers[name].values()}
        following = self.following[name]
        preds = self.preds[name]
        facts = self.facts[name]
        entry = self.first[name]
        if entry in (-1, None):
            return set()

        def gen(index):
            found = set(facts[index].kills & cells)
            for call in facts[index].calls:
                if call.unconditional:
                    for arg in call.args:
                        if arg.kind == "ptr" and arg.cell in cells and (call.callee, arg.param) in self.must:
                            found.add(arg.cell)
            return found

        reachable = set()
        stack = [entry]
        while stack:
            at = stack.pop()
            if at in reachable or at == -1:
                continue
            reachable.add(at)
            stack.extend(following.get(at, []))
        written = {index: set(cells) for index in reachable}     # after the line, optimistic
        changed = True
        while changed:
            changed = False
            for index in sorted(reachable):
                if index == entry:
                    before = set()
                else:
                    before = None
                    for each in preds.get(index, []):
                        if each in reachable:
                            before = set(written[each]) if before is None else before & written[each]
                    before = before if before is not None else set()
                now = before | gen(index)
                if now != written[index]:
                    written[index] = now
                    changed = True
        exits = None
        for index in reachable:
            if -1 in following.get(index, []):
                exits = set(written[index]) if exits is None else exits & written[index]
        if exits is None:
            return {cell[1:] for cell in cells}    # (no way out: it never comes back)
        return {cell[1:] for cell in exits}

    # -- liveness of one function

    def reads_return(self, call, out):
        """How the line reads the call's value: "plain", "marker" (if the function's own return is read) or None."""
        if call.ctx == "stmt":
            return None
        if call.ctx == "always":
            return "plain"
        if call.ctx == "return":
            return "marker"
        if call.cell in out:
            return "plain"
        if call.cell + "@" in out:
            return "marker"
        return None

    def call_uses(self, call, out):
        """The cells the call reads, given what the callee takes in."""
        found = set()
        mode = None
        known = False
        for arg in call.args:
            key = (call.callee, arg.param)
            if key in self.in_body:
                tag = ""
            elif key in self.in_ret:
                if not known:
                    mode, known = self.reads_return(call, out), True
                if mode is None:
                    continue
                tag = "" if mode == "plain" else "@"
            else:
                continue
            for cell in ([arg.cell] if arg.kind == "ptr" else arg.uses):
                found.add(cell + tag)
        return found

    def transfer(self, name, facts, out, escaped):
        if facts.store is not None and not facts.calls:
            cell, reads = facts.store
            if cell not in escaped:
                tags = [tag for tag in ("", "@") if cell + tag in out]
                live = set(out)
                live.discard(cell)
                live.discard(cell + "@")
                for tag in tags:
                    live.update(each + tag for each in reads)
                live |= escaped
                return live
        live = set(out) - facts.kills - {each + "@" for each in facts.kills}
        for call in facts.calls:
            if call.unconditional:
                for arg in call.args:
                    if arg.kind == "ptr" and (call.callee, arg.param) in self.must and arg.cell not in escaped:
                        live.discard(arg.cell)
                        live.discard(arg.cell + "@")
        live |= facts.uses
        live.update(each + "@" for each in facts.ret_uses)
        for call in facts.calls:
            live |= self.call_uses(call, out)
        live |= escaped
        return live

    def liveness(self, name):
        """Backward liveness; adds to IN, OUT and RET what it finds. True if something was added."""
        function = self.functions[name]
        following = self.following[name]
        facts = self.facts[name]
        escaped = self.escaped_cells[name]
        # (a pointer no way writes hands back what came in by itself: the caller keeps its own, nothing here reads it)
        exit_live = {"*" + pointer for pointer in self.pointers.get(name, {}).values()
                     if (name, pointer) in self.out_live and (name, pointer) in self.may}
        exit_live |= escaped
        count = len(function.lines)
        live_out = [set() for _ in range(count)]
        live_in = [set() for _ in range(count)]
        order = list(range(count - 1, -1, -1))
        worklist = collections.deque(order)
        queued = set(order)
        while worklist:
            index = worklist.popleft()
            queued.discard(index)
            nexts = following.get(index)
            if nexts is None:
                continue
            out = set()
            for each in nexts:
                out |= exit_live if each == -1 else live_in[each]
            live_out[index] = out
            new = self.transfer(name, facts[index], out, escaped)
            if new != live_in[index]:
                live_in[index] = new
                for each in self.preds[name].get(index, []):
                    if each not in queued:
                        queued.add(each)
                        worklist.append(each)
        self.live[name] = (live_in, live_out)
        grew = False
        entry = self.first[name]
        entry_live = live_in[entry] if entry not in (-1, None) else exit_live
        for kind, depth, each in function.params:
            if depth == 1 and each in function.pointers:
                cell = "*" + each
            elif depth == 0 and kind in INT_TYPES:
                cell = each
            else:
                continue
            if cell in entry_live and (name, each) not in self.in_body:
                self.in_body.add((name, each))
                grew = True
            elif cell + "@" in entry_live and (name, each) not in self.in_ret:
                self.in_ret.add((name, each))
                grew = True
        for index, line_facts in enumerate(facts):
            if following.get(index) is None:
                continue
            out = live_out[index]
            for call in line_facts.calls:
                mode = self.reads_return(call, out)
                if mode == "plain" and call.callee not in self.ret_live:
                    self.ret_live.add(call.callee)
                    grew = True
                elif mode == "marker" and (call.callee, name) not in self.ret_edges:
                    self.ret_edges.add((call.callee, name))
                    grew = True
                for arg in call.args:
                    if arg.kind != "ptr" or (call.callee, arg.param) in self.out_live:
                        continue
                    if arg.cell in out or arg.cell in line_facts.uses:
                        self.out_live.add((call.callee, arg.param))
                        self.why[call.callee, arg.param] = (name, index, arg.cell)
                        grew = True
                    elif arg.cell + "@" in out and (call.callee, arg.param, name) not in self.out_edges:
                        self.out_edges.add((call.callee, arg.param, name))
                        grew = True
        return grew


def report(out):
    program = by_part.Program(pathlib.Path(out))
    flow = Flow(program)
    classes = collections.Counter()
    for name, pointers in flow.pointers.items():
        for pointer in pointers.values():
            key = ((name, pointer) in flow.in_body or (name, pointer) in flow.in_ret, (name, pointer) in flow.out_live)
            classes[key] += 1
    print(f"{sum(classes.values())} pointers of {len(flow.pointers)} functions, {flow.rounds} rounds")
    for (inside, outside), count in sorted(classes.items()):
        print(f"  in={int(inside)} out={int(outside)}: {count}")
    print(f"{len(flow.ret_live)} of {len(flow.functions)} functions have their return read")
    return flow


if __name__ == "__main__":
    sys.setrecursionlimit(10000)
    report(sys.argv[1])
