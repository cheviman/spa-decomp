#!/usr/bin/env python3
"""use_names.py - the locals and parameters still named after the CPU get the name of what they hold (batches 16 and 17).

    Name:        use_names.py
    Description: a pass over the written C: a variable named after a register (xwa0, xbc0, xix...) or a flag (carry,
                 zero...) is renamed where the C itself says what it holds, one value at a time: the parameter of a
                 callee it is handed to, the variable, field or global it is loaded from or stored to, what the
                 function it is returned from or into calls the value, the table it indexes; a register that holds
                 several values along a function is split by value, and what no rule names takes the name of
                 tools/local_names.txt (the local worker's proposals, each one checked by tools/local_names.py)
    Version:     0.5.1
    Created:     15-12-2026
    Modified:    17-12-2026
    Author:      Sebastian Toyos

Not a name written by hand: a name here is one the C already has, or one of the table's, which is checked before it is
kept. A value is called what the routine it is passed to calls its parameter (`SetAnimScript(speed, script, obj_anim)`
takes the caller's `xix` as `script`), what the caller calls the variable it hands the parameter (`obj_anim`), the field
it is read from or stored to (`self->PosX`: `pos_x`), the global it is stored to, what the function it is returned from
calls its result (`return angle;`), or after the structure whose macro reads it (`ANIWAIT(xix)->Frames`: `ani_wait`).
Where the evidence of one value names two things, it stays as it is. The pass repeats, so that a name goes on to the
variables handed it.

The evidence is weighed in tiers (round 9), and the first tier that has any decides: the value's own uses (the fields,
globals, macros and callee parameters it is read or stored by); then the root of a bookkeeping name (`spr_attr_lo` is
`spr_attr`, never a callee's name for it); then a callee parameter this pass named, or a result or field; and last the
callers, and only where at least two of them agree and the name did not come back from this very function (an echo: a
parameter named from one caller passes the name to the others, which vote it back). A name taken from the callers is
not handed on to the functions this one calls. Lines of the table read by hand carry a `!` before the fingerprint:
they are applied before the rules, and a `-` among them keeps the value unnamed (a register only carried through,
which the game has no name for). A variable that only carries a register's value through (pass_through.py) is
not named, by a rule or by the table (a line read by hand aside): the names are given, the values the named C would
only carry through are found (pass_through.py on the functions as this pass writes them), and the names are given
again without them; their webs keep the register's name (round 9, option C).

The chains (round 10, tools/chains.py): with the names given, the values that go unchanged from routine to routine are
followed, and a chain whose uses agree names the places that only hand the value on or make it (before any rule, after
the lines read by hand; a value its own uses or the table name where it uses it, or the stem of its own name, keeps
that). A place of a chain whose uses say different things keeps the name the rules give it by votes only where that
name is its own (its use, its stem, a line read by hand) or agrees with what a quarter of the chain's uses say; else
its register's name. The census is written beside the C (chains.txt), with the conflicting chains counted apart.

A value is a web of the variable: the writes (and the entry, for a parameter) that reach each read, joined where one
read can take several (the writer's own dataflow: by_part.successors and events). Two values of one register that never
meet are two webs, and each one has its own name. Where every web of a variable is named the register's name is gone; a
web with no name keeps it (the meter counts the names after a register by name, so a value split off never adds one).

    py -I tools/use_names.py OUT            rewrites OUT in place and prints what it did
    py -I tools/use_names.py OUT --dry      only counts
"""

import collections
import hashlib
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import by_part  # noqa: E402
from by_part import ParseError  # noqa: E402

TABLE = pathlib.Path(__file__).resolve().parent / "local_names.txt"
# the variables that say nothing: a register (and its parts), a flag, a temporary
# (round 8) and the registers' parts by_part writes apart: the high halves (qwa0, qix), the low ones of the index
# registers (ix), the bytes (a0, w0, qa0), what the stack keeps of one (saved_xwa0) and the parts handed to a callee
# (passed_wa0)
REGISTER_NAME = re.compile(r"^(?:(?:saved|passed)_)?(?:[xq]?(?:wa|bc|de|hl)[0-3]|[xq]?i[xyz]|q?[wabcdehl][0-3]|t\d+)"
                           r"(?:_\d+)?$")
FLAG_NAME = re.compile(r"^(?:zero|negative|overflow|carry|half_carry|subtract)(?:_\d+)?$")
# (round 8) and a name that tells the machine's bookkeeping, not what the value is: what the code saved or backed up, a
# temporary, a value's half or byte (by_part's angle_lo, angle_hi, map_size_b0; the meter's bookkeeping_names): a
# value so named is a candidate too, named by the rules or the table where the C says what it is, and keeping its
# name where nothing does
BOOKKEEPING_NAME = re.compile(r"^(?!\w*_result$)(?:\w+_)?(?:saved|save|backup|bak|tmp|temp|hi|lo|high|low|b[0-3])(?:_\w+)?$")
# (round 10) a half of a joined value: `out_colour_hi` of `out_colour`
HALF_NAME = re.compile(r"(\w+?)_(?:hi|lo|high|low|b[0-3])(?:_\d+)?")
# and a place of the stack: a value the function keeps there for a while (the core's stack_4) or one a function pushes
# for the one it goes on into (decompile_program.py's STACK_PASSES, pushed1)
STACK_NAME = re.compile(r"^(?:stack(?:_[0-9A-F]+)?|pushed\d+)(?:_\d+)?$")
# (names that say nothing: registers, their parts, the writer's own temporaries and dummies)
EMPTY_NAME = re.compile(r"^(?:p_)?(?:saved_)?(?:x?(?:wa|bc|de|hl)[0-3]|x(?:ix|iy|iz)|[a-z]\d|q?(?:wa|bc|de|hl)\d?|[abcdehlw]\d?|"
                        r"i[xyz]|q?i[xyz]|unread\d*|ignored\w*|split\d+|stack|stack_[0-9A-F]+|pushed\d+|t\d+|carry|zero|negative|overflow|half_carry|subtract|left_i[xy]|"
                        r"result|value|temp|tmp|field_[0-9A-Fa-f]+|var_\w+|unk_\w+|rom_\w+|(?:byte|word|dword|off)_[0-9A-Fa-f]+|"
                        r"jump_target|returned)(?:_in)?(?:_\d+)?$")
# (round 9: a register's name with the writer's _in, xwa3_in, says nothing either: it went on to 10 parameters as a name)
# (round 10) the chains of tools/chains.py name the places that only hand a value on
CHAINS = True
# (round 10) a place that only hands on, or makes, a value whose chain reaches uses that say different things: True
# keeps its register's name (A); False (the round's choice, B) leaves it the name the rules of use_names give it by the
# votes of its neighbours, where that name agrees with what the uses say (decide_chains). The census counts those
# places apart either way (chains.txt).
BLOCK_CONFLICTING = False


# (round 8) the vote of a caller whose variable has a bookkeeping name: against the others, never a name itself
UNSAID = "\0unsaid"


def empty(name):
    """A name that does not go on to other values: one that says nothing, or tells the machine's bookkeeping (round 8);
    a field's name is taken as the field says it all the same (nice)."""
    return EMPTY_NAME.match(name) or BOOKKEEPING_NAME.match(name)


# (round 9) the words of a bookkeeping name that say which copy of a value it is (its stem is the value's name) and the
# ones that say it is the upper part of one (no name: option C)
COPY_WORDS = {"saved", "save", "backup", "bak", "tmp", "temp", "lo", "low", "b0"}
UPPER_WORDS = {"hi", "high", "b1", "b2", "b3"}


def stem(name):
    """What a bookkeeping name says the value is, without the bookkeeping: spr_attr_lo -> spr_attr, saved_camera_x ->
    camera_x; None for an upper part (angle_hi), or where nothing is left that says something."""
    words = re.sub(r"_\d+$", "", name).split("_")
    if any(word in UPPER_WORDS for word in words):
        return None
    left = "_".join(word for word in words if word not in COPY_WORDS)
    return left if len(left) >= 3 and nice(left) and not empty(left) and not REGISTER_NAME.match(left) else None


KEYWORDS = {"auto", "break", "case", "char", "const", "continue", "default", "do", "double", "else", "enum", "extern",
            "float", "for", "goto", "if", "inline", "int", "long", "register", "return", "short", "signed", "sizeof",
            "static", "struct", "switch", "typedef", "union", "unsigned", "void", "volatile", "while", "bool", "self",
            "true", "false", "NULL"}
# a function's name that tells what its result is: GetRemObjSlots -> rem_obj_slots
# a field of a result structure that says only that it is one, or only which register came in
UNSAID_FIELD = re.compile(r"^(?:ret|(?:x?(?:wa|bc|de|hl)\d?|x(?:ix|iy|iz))(?:_in)?)$")
RESULT_VERBS = re.compile(r"^(?:Get|Calc|Find|Count|Read)([A-Z0-9]\w+)$")


def strip(node):
    node = node.bare()
    while node.kind == "cast":
        node = node.kids[0].bare()
    return node


def snake(name):
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    name = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", "_", name)
    return name.lower()


def nice(name):
    """A name as a variable's: lower case, starts with a letter, says something."""
    name = snake(name).strip("_")
    return name if re.fullmatch(r"[a-z][a-z0-9_]*", name) and not EMPTY_NAME.match(name) else None


def walk_parents(root):
    """(node, its parent) for the nodes of an expression."""
    stack = [(root, None)]
    while stack:
        node, parent = stack.pop()
        yield node, parent
        stack.extend((kid, node) for kid in node.kids)


class Webs:
    """The values of the candidates of one function: its webs, and the web of each occurrence."""

    def __init__(self, function, names):
        self.function = function
        self.names = set(names)
        self.web_of = {}            # id(node) -> (variable, root)
        self.nodes = {}             # (variable, root) -> [node]
        self.roots = {}             # variable -> {root}
        self.entry = {}             # parameter -> its (variable, root)
        self.first = {}             # (variable, root) -> the line of its first write (-1: the entry)
        self.defs = {}              # (variable, root) -> the lines that write it
        self.declared = {}          # (variable, line of its declaration) -> the (variable, root) its declarator is a write of
        self.followed = self.build()

    def build(self):
        function, names = self.function, self.names
        parameters = {name for _, _, name in function.params}
        try:
            following, first = by_part.successors(function.lines)
        except (ParseError, IndexError, KeyError):
            return self.whole()
        done = {}
        for index, line in enumerate(function.lines):
            if line.kind == "declare":
                reads = by_part.events(line, names)[0]
                done[index] = (reads, [], [(name, None) for _, name, _, _ in line.data[1] if name in names])
            else:
                done[index] = by_part.events(line, names)
        webs = by_part.Union()
        entry = {name: frozenset([(name, -1)]) for name in names & parameters}
        for name in entry:
            webs.find((name, -1))
        before = {first: dict(entry)}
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
        # (a variable with an occurrence the flow does not reach, a read no write reaches, or its address given to
        # anything but a call, is left whole: it is not split and not renamed)
        bad = set()
        found = []                      # (variable, node, a member of its web)
        for index, line in enumerate(function.lines):
            reads, handed, writes = done[index]
            if not (reads or handed or writes):
                continue
            if index not in before:
                bad.update(name for name, _ in reads + handed + writes)
                continue
            state = before[index]
            for name, node in reads + handed:
                if state.get(name):
                    found.append((name, node, next(iter(state[name]))))
                else:
                    bad.add(name)
            for name, node in writes:
                if node is not None:
                    found.append((name, node, (name, index)))
            for expr in line.exprs:
                for node, parent in walk_parents(expr):
                    if node.kind == "unary" and node.op == "&" and node.kids[0].bare().kind == "id" \
                            and node.kids[0].bare().op in names \
                            and not (parent is not None and parent.kind == "call" and node in parent.kids[1:]):
                        bad.add(node.kids[0].bare().op)
        for name, node, member in found:
            if name not in bad:
                key = (name, webs.find(member))
                self.web_of[id(node)] = key
                self.nodes.setdefault(key, []).append(node)
        for name in names - bad:
            self.roots[name] = {key[1] for key in self.nodes if key[0] == name}
        for index, line in enumerate(function.lines):
            if line.kind == "declare":
                for _, name, _, _ in line.data[1]:
                    if name in names and name not in bad:
                        self.declared[name, index] = (name, webs.find((name, index)))
        for name in entry:
            if name not in bad:
                self.entry[name] = (name, webs.find((name, -1)))
                self.roots[name].add(self.entry[name][1])
        writes_at = {}
        for item in webs.parent:
            key = (item[0], webs.find(item))
            writes_at[key] = min(writes_at.get(key, item[1]), item[1])
        self.first = writes_at
        self.defs = collections.defaultdict(list)
        for item in webs.parent:
            if item[1] >= 0:
                self.defs[item[0], webs.find(item)].append(item[1])
        return True

    def whole(self):
        """No flow could be followed (a goto, a form not understood): every variable is one web."""
        parameters = {name for _, _, name in self.function.params}
        for name in self.names:
            self.roots[name] = {(name, 0)}
            if name in parameters:
                self.entry[name] = (name, (name, 0))
            self.first[name, (name, 0)] = 0
        for line in self.function.lines:
            for expr in line.exprs:
                for node in expr.walk():
                    if node.kind == "id" and node.op in self.names:
                        key = (node.op, (node.op, 0))
                        self.web_of[id(node)] = key
                        self.nodes.setdefault(key, []).append(node)
        self.defs = collections.defaultdict(list)
        return False


class Names:
    def __init__(self, out):
        self.out = pathlib.Path(out)
        self.program = by_part.Program(self.out)
        self.taboo = set(KEYWORDS)
        depth, comment = 0, False
        for line in self.program.header:
            code = line.split("//")[0]
            # (what a comment says is no name of this scope)
            while True:
                if comment:
                    end = code.find("*/")
                    if end < 0:
                        code = ""
                        break
                    code, comment = code[end + 2:], False
                start = code.find("/*")
                if start < 0:
                    break
                end = code.find("*/", start + 2)
                if end < 0:
                    code, comment = code[:start], True
                    break
                code = code[:start] + " " + code[end + 2:]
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
        self.globals = set(self.program.global_types)
        self.callers = collections.defaultdict(list)       # callee -> [(caller, call node)]
        self.stored = {}                                   # id(call node) -> the node its result is stored into
        for caller, function in self.program.functions.items():
            for line in function.lines:
                for expr in line.exprs:
                    for node in expr.walk():
                        if node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in self.program.functions:
                            self.callers[node.kids[0].op].append((caller, node))
                if line.kind == "statement" and line.exprs[0].kind == "assign" and line.exprs[0].op == "=":
                    right = strip(line.exprs[0].kids[1])
                    if right.kind == "call":
                        self.stored[id(right)] = line.exprs[0].kids[0]
        self.argument_slots = {}
        # the structures results.py hands back several values in: each one's fields, in order; and where each caller
        # takes a field out of one
        self.structs, fields = {}, None
        for index, line in enumerate(self.program.header):
            found = re.match(r"struct (\w+_Result)$", line)
            if found:
                fields = self.structs.setdefault("struct " + found.group(1), [])
            elif fields is not None and (member := re.match(r"\s+[\w ]+?\**\s*(\w+);", line)):
                fields.append(member.group(1))
            elif line.startswith("}"):
                fields = None
        self.field_reads = collections.defaultdict(list)   # (caller, structure variable, field) -> [the targets]
        for caller, function in self.program.functions.items():
            for line in function.lines:
                if line.kind == "statement" and line.exprs[0].kind == "assign" and line.exprs[0].op == "=":
                    right = strip(line.exprs[0].kids[1])
                    if right.kind == "member" and right.op.startswith(".") and right.kids[0].bare().kind == "id":
                        self.field_reads[caller, right.kids[0].bare().op, right.op[1:]].append(line.exprs[0].kids[0])
        self.webs = {}                  # function -> Webs
        for function in self.program.functions.values():
            candidates = self.candidates(function)
            if candidates:
                self.webs[function.name] = Webs(function, candidates)
        self.given = {}                 # (function, variable, root) -> its new name
        self.how = {}                   # (function, variable, root) -> (the tier of its name, its sources) (round 9)
        self.by_function = collections.defaultdict(dict)    # function -> {(variable, root): name}
        self.inlined = {}               # (function, variable, root) -> (its line, its node, its expression's text)
        self.blocked = set()            # (function, variable, root): read by hand, no name of the game (round 9)
        self.inlined_in = collections.defaultdict(dict)     # function -> {(variable, root): the same}
        for name in self.webs:
            self.plan_inline(self.program.functions[name])
            self.plan_condition(self.program.functions[name])

    def candidates(self, function):
        """The variables of a function named after a register, a flag or a place of the stack: by-value parameters and
    locals."""
        found = []
        pointer_names = {name[2:] for name in function.pointers}
        for name, (kind, depth) in function.types.items():
            if depth or kind == "mixed" or not (REGISTER_NAME.match(name) or FLAG_NAME.match(name) or STACK_NAME.match(name)
                                                   or BOOKKEEPING_NAME.match(name)) \
                    or name in pointer_names:
                continue
            found.append(name)
        for kind, depth, name in function.params:
            if depth == 1 and name.startswith("p_") and REGISTER_NAME.match(name[2:]) and kind in by_part.UNSIGNED:
                found.append(name)
        return sorted(found)

    @staticmethod
    def pointer(variable):
        return variable.startswith("p_")

    PURE = re.compile(r"^(?:\d+u?|0[xX][0-9A-Fa-f]+u?|(?:ROM_REF|ROUTINE)\(\w+\)|\w+_ADDRESS)$")
    WIDE = {"uint32_t", "RomRef", "RoutineRef", "ObjRef"}

    def plan_inline(self, function):
        """A value written once from a constant (a number, ROM_REF(x), ROUTINE(x)) and read only as a whole argument of
        calls is written where it is read: `xbc0 = 0u; AddObjPalette(xwa0, xbc0, ...)` is `AddObjPalette(xwa0, 0u, ...)`."""
        webs = self.webs[function.name]
        for key, nodes in sorted(webs.nodes.items(), key=lambda item: (webs.first.get(item[0], 0), item[0][0])):
            variable, root = key
            defs = webs.defs.get(key, [])
            if len(defs) != 1 or webs.entry.get(variable) == key or len(nodes) < 2:
                continue
            line = function.lines[defs[0]]
            if line.kind != "statement" or line.exprs[0].kind != "assign" or line.exprs[0].op != "=":
                continue
            assign = line.exprs[0]
            target, value = assign.kids[0].bare(), assign.kids[1]
            if target.kind != "id" or target.op != variable or id(target) not in webs.web_of \
                    or webs.web_of[id(target)] != key:
                continue
            text = value.text().strip()
            if not self.PURE.match(text):
                continue
            kind = function.types[variable][0]
            if text[0].isdigit():
                bits = by_part.UNSIGNED.get(kind, 0)
                if not bits or by_part.number(text) >> bits:
                    continue
            elif kind not in self.WIDE:
                continue
            if defs[0] > 0:
                before = function.lines[defs[0] - 1].raw.strip()
                if before and before[-1] not in ";{}:":
                    continue
            reads = [node for node in nodes if node is not target]
            if len(reads) + 1 != len(nodes):
                continue
            if not all(self.fits_argument(function, node, text) for node in reads):
                continue
            spans = {id(node): (node.start, node.end, text) for node in reads}
            self.inlined[function.name, *key] = (defs[0], target, spans)
            self.inlined_in[function.name][key] = (defs[0], target, spans)

    def plan_condition(self, function):
        """A call's result put in a variable and tested at once, the variable read nowhere else, is the call in the
        condition: `carry = AddObjToGblList(...); if (carry == 0u)` is `if (!AddObjToGblList(...))`."""
        webs = self.webs[function.name]
        for key, nodes in sorted(webs.nodes.items(), key=lambda item: (webs.first.get(item[0], 0), item[0][0])):
            variable, root = key
            defs = webs.defs.get(key, [])
            if len(defs) != 1 or len(nodes) != 2 or webs.entry.get(variable) == key \
                    or (function.name, *key) in self.inlined:
                continue
            at = defs[0]
            if at + 1 >= len(function.lines):
                continue
            line, following = function.lines[at], function.lines[at + 1]
            if line.kind != "statement" or line.exprs[0].kind != "assign" or line.exprs[0].op != "=" \
                    or not (following.kind == "head" and following.raw.strip().startswith("if (")
                            or following.kind == "return"):
                continue
            assign = line.exprs[0]
            target, value = assign.kids[0].bare(), strip(assign.kids[1])
            if target.kind != "id" or id(target) not in webs.web_of or webs.web_of[id(target)] != key:
                continue
            kind = function.types[variable][0]
            compare = value.kind == "binary" and value.op in self.INVERSE and not any(
                each.kind in ("call", "assign", "postfix") or each.kind == "unary" and each.op in ("++", "--")
                for each in value.walk())
            if compare:
                if value is not assign.kids[1].bare():
                    continue            # (a cast around it: the value is the cast's)
            elif value.kind == "call" and value.kids[0].kind == "id" and value.kids[0].op in self.program.functions:
                returned = self.program.returns.get(value.kids[0].op, "")
                if returned != "bool" and not (by_part.UNSIGNED.get(returned) and by_part.UNSIGNED.get(kind)
                                               and by_part.UNSIGNED[returned] <= by_part.UNSIGNED[kind]):
                    continue
            else:
                continue
            condition = following.exprs[0].bare()
            read = [node for node in nodes if node is not target][0]
            negate = None
            if condition is read:
                negate = False
            elif condition.kind == "unary" and condition.op == "!" and condition.kids[0].bare() is read:
                negate = True
            elif condition.kind == "binary" and condition.op in ("==", "!=") and condition.kids[0].bare() is read \
                    and condition.kids[1].bare().kind == "num" and by_part.const_value(condition.kids[1].bare()) == 0:
                negate = condition.op == "=="
            if negate is None or following.kind == "return" and compare:
                continue
            if compare:
                text = f"\0{at}{'!' if negate else ''}\0"
            else:
                text = ("!" if negate else "") + f"\0{at}\0"
            spans = {id(read): (condition.start, condition.end, text)}
            self.inlined[function.name, *key] = (at, target, spans)
            self.inlined_in[function.name][key] = (at, target, spans)

    INVERSE = {"<": ">=", ">": "<=", "<=": ">", ">=": "<", "==": "!=", "!=": "=="}

    def fits_argument(self, function, node, text):
        """Whether the node is a whole argument of a call, of a parameter the text goes into as it is (a number that
        fits it, a reference or a routine into a parameter as wide as it)."""
        found = self.argument_slots.get(function.name)
        if found is None:
            found = {}
            for line in function.lines:
                for expr in line.exprs:
                    for each in expr.walk():
                        if each.kind == "call" and each.kids[0].kind == "id":
                            for index, kid in enumerate(each.kids[1:]):
                                if kid.bare().kind == "id":
                                    found[id(kid.bare())] = (each.kids[0].op, index)
            self.argument_slots[function.name] = found
        slot = found.get(id(node))
        target = self.program.functions.get(slot[0]) if slot else None
        if target is None or slot[1] >= len(target.params):
            return False
        kind, depth, _ = target.params[slot[1]]
        if depth:
            return False
        if text[0].isdigit():
            bits = by_part.UNSIGNED.get(kind, 0)
            return bool(bits) and not by_part.number(text) >> bits or kind in self.WIDE
        return kind in self.WIDE

    # ---- the table: names for the values no rule names (tools/local_names.txt) ----

    def web_list(self, function):
        """[(variable, k, key)]: the webs of a function's candidates in order, k from 1 by each one's first write (the
        entry first): what a line of the table names a value by."""
        webs = self.webs.get(function.name)
        if webs is None:
            return []
        found = []
        for variable in sorted(webs.roots):
            keys = [(variable, root) for root in webs.roots[variable]
                    if webs.nodes.get((variable, root)) or webs.entry.get(variable) == (variable, root)]
            for k, key in enumerate(sorted(keys, key=lambda key: (webs.first.get(key, 0), str(key[1]))), 1):
                found.append((variable, k, key))
        return found

    def fingerprint(self, function, key):
        """A short hash of what the lines of a value say that the program names: the functions, globals, macros and
        fields (capitalised) on them, which no pass of the names changes."""
        webs = self.webs[function.name]
        ids = {id(node) for node in webs.nodes.get(key, ())}
        words = set()
        for line in function.lines:
            if any(id(node) in ids for expr in line.exprs for node in expr.walk()):
                words.update(word for word in re.findall(r"[A-Za-z_]\w*", line.raw)
                             if word[0].isupper() or word in self.program.functions or word in self.globals)
        return hashlib.sha1("|".join(sorted(words)).encode()).hexdigest()[:6]

    def load_table(self, path):
        found = []
        if path.exists():
            for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                words = text.partition("#")[0].split()
                if not words:
                    continue
                if len(words) != 4 or "@" not in words[1] or not words[1].split("@")[1].isdigit():
                    raise SystemExit(f"{path.name}:{number}: expected 'FUNCTION VARIABLE@K NAME FINGERPRINT'")
                found.append((number, words[0], words[1].split("@")[0], int(words[1].split("@")[1]), words[2], words[3]))
        return found

    def seed_table(self, table, left_out):
        """Gives the names of the table to the values still without one; what does not fit is left out, with why."""
        used = 0
        for number, name, variable, k, new, fingerprint in table:
            function = self.program.functions.get(name)
            found = [entry for entry in self.web_list(function) if entry[0] == variable and entry[1] == k] if function else []
            if not found:
                left_out.append(f"{name} {variable}@{k} {new}: no such value now (the function or the variable changed)")
                continue
            key = found[0][2]
            if self.fingerprint(function, key) != fingerprint.lstrip("!="):
                left_out.append(f"{name} {variable}@{k} {new}: the lines of the value are not the ones it was named from")
                continue
            if key in self.by_function[name] or (name, *key) in self.inlined or (name, *key) in self.blocked:
                continue                # (a rule names it now)
            if new == "-":
                # (round 9: a line read by hand that says the value has no name of the game, a register only carried
                # or the upper half of one: no rule names it either)
                # (round 10: `=` before the fingerprint, a line local_names.py's merge writes where the check refuses
                # the name a rule gives the value from its callees or callers, tiers c and w: no rule names it either)
                if fingerprint.startswith(("!", "=")):
                    self.blocked.add((name, *key))
                    used += 1
                continue
            full = ("p_" if self.pointer(variable) else "") + new
            full = self.unique(function, full, set(self.by_function[name].values()))
            if full is None or not re.fullmatch(r"[a-z][a-z0-9_]*", full):
                left_out.append(f"{name} {variable}@{k} {new}: not a name this function can have")
                continue
            self.give(name, key, full, ("t!" if fingerprint.startswith("!") else "t", frozenset()))
            used += 1
        return used

    def give(self, function, key, new, how=("t", frozenset())):
        self.given[function, *key] = new
        self.by_function[function][key] = new
        self.how[function, *key] = how

    def named_how(self, function, key):
        """Where the name a value of this pass has came from: (tier, sources); the table's are as good as a use's."""
        return self.how.get((function, *key), ("t", frozenset()))

    def echo(self, function, node, source):
        """Whether the node is a value this pass named only from the given source: a caller's variable named after the
        very parameter it is handed to (or a result, or a field of one), which then votes for that parameter (round 9:
        AddSpriteObject's attribute, named ani_timer by one caller, gave the name to the others and they voted it back)."""
        node = strip(node)
        webs = self.webs.get(function.name)
        if node.kind != "id" or webs is None or id(node) not in webs.web_of:
            return False
        key = webs.web_of[id(node)]
        if key not in self.by_function[function.name]:
            return False
        tier, sources = self.named_how(function.name, key)
        return tier in ("c", "w") and bool(sources) and sources <= {source}

    # ---- what a node is called ----

    def label(self, function, node):
        """What an expression is called: a field's name, a global's, a variable's (given already, or its own)."""
        node = strip(node)
        if node.kind == "member":
            field = node.op[1:] if node.op[0] == "." else node.op[2:]
            if UNSAID_FIELD.match(field):
                return None
            # (round 9: a result's member named with the bookkeeping, end_y_lo, split32_lo, says its stem or nothing;
            # the game's fields, GlobalTimerLo, are names as they are)
            return stem(field) if field[0].islower() and BOOKKEEPING_NAME.match(field) else nice(field)
        if node.kind == "id":
            if node.op.endswith("_ADDRESS") and len(node.op) > 10:
                return nice(node.op[:-len("_ADDRESS")])
            webs = self.webs.get(function.name)
            if webs is not None and id(node) in webs.web_of:
                return self.by_function[function.name].get(webs.web_of[id(node)])
            if node.op in function.types:
                return None if empty(node.op) or node.op in webs_names(self, function) else node.op
            if node.op in self.globals:
                return nice(node.op)
        return None

    def given_name(self, callee, webs, item):
        """The name a value of a callee goes by where it is handed back, or None; a name this pass gave it from what
        the callers do with the result is no name for the callers (round 9: it is their own, coming back)."""
        if item.kind == "id" and webs is not None and id(item) in webs.web_of:
            key = webs.web_of[id(item)]
            name = self.by_function[callee].get(key)
            return None if name is None or self.named_how(callee, key)[0] == "w" else name
        if item.kind in ("id", "member"):
            return self.label(self.program.functions[callee], item)
        return None

    def result_name(self, callee):
        """What a function's result is called: the one name of what its returns hold, or its own name's noun."""
        target = self.program.functions.get(callee)
        if target is None:
            return None
        names = set()
        webs = self.webs.get(callee)
        for line in target.lines:
            if line.kind != "return":
                continue
            inner = strip(line.exprs[0])
            names.add(self.given_name(callee, webs, inner) if inner.kind in ("id", "member") else None)
        names.discard(None)
        if len(names) == 1:
            return names.pop()
        found = RESULT_VERBS.match(callee)
        return nice(found.group(1)) if found and not names else None

    # ---- votes ----

    @staticmethod
    def listed(line):
        """The values a `return (struct F_Result){...};` hands back, or None."""
        if line.kind != "return" or not line.exprs:
            return None
        inner = line.exprs[0]
        while inner.kind in ("paren", "cast") and inner.kids:
            inner = inner.kids[-1]
        return inner.kids if inner.kind == "list" else None

    def field_name(self, struct, field):
        """What the function that hands the structure back calls the value in that field, where every way out says
        the same."""
        callee = struct[len("struct "):-len("_Result")]
        target, fields = self.program.functions.get(callee), self.structs.get(struct)
        if target is None or not fields or field not in fields:
            return None
        at, names, webs = fields.index(field), set(), self.webs.get(callee)
        for line in target.lines:
            values = self.listed(line)
            if values is None or at >= len(values):
                continue
            names.add(self.given_name(callee, webs, strip(values[at])))
        names.discard(None)
        name = names.pop() if len(names) == 1 else None
        return name if name and not empty(name) else None

    # (round 9) the evidence by how much it says. A use (a field, a global, a table, a macro, the parameter of a callee
    # whose name is its own) is "g"; the name a bookkeeping name had, without the bookkeeping, is "s"; the name of a
    # callee's parameter, or of what a callee hands back, that this pass gave it from its own uses or callees, is "c";
    # what the callers call the value is "w". The first tier with any says, so a name never travels back to where it
    # came from: before, a parameter named after one caller handed the name to the other callers, and they voted it back
    # (AddSpriteObject's attribute: ani_timer; Boss0_HammerWt's palette: speed_y, from 21 callers of Coll_AtkPlrHurt)
    # The parameter of a callee whose name is its own is "a", apart from the value's own uses (round 9, the merge
    # with the table): the line of the table read for the value comes before it, as before the rules that guess.
    TIERS = ("g", "a", "s", "c", "w")

    def votes(self, function):
        """{(variable, root): ({tier: Counter of the names its evidence gives}, {name: its sources})}; the names given
        already are in by_function."""
        webs = self.webs[function.name]
        found = {key: ({tier: collections.Counter() for tier in self.TIERS}, collections.defaultdict(set))
                 for key in webs.nodes}
        if not found:
            return found

        def vote(node, name, tier="g", source=("use",), times=1):
            key = webs.web_of.get(id(node))
            if key is not None and name:
                found[key][0][tier][name] += times
                found[key][1][name].add(source)

        for line in function.lines:
            for expr in line.exprs:
                parents = {}
                for node, parent in walk_parents(expr):
                    parents[id(node)] = parent
                for node, parent in walk_parents(expr):
                    if node.kind == "id" and id(node) in webs.web_of:
                        self.vote_use(function, node, parents, vote)
                    elif node.kind == "assign" and node.op == "=":
                        left, right = strip(node.kids[0]), strip(node.kids[1])
                        if left.kind == "unary" and left.op == "*" and left.kids[0].bare().kind == "id" \
                                and id(left.kids[0].bare()) in webs.web_of:
                            left = left.kids[0].bare()
                        if left.kind == "id" and id(left) in webs.web_of:
                            struct = None
                            if right.kind == "member" and right.op.startswith(".") and right.kids[0].bare().kind == "id":
                                struct = function.types.get(right.kids[0].bare().op, ("",))[0]
                            if struct in self.structs and UNSAID_FIELD.match(right.op[1:]):
                                callee = struct[len("struct "):-len("_Result")]
                                name = self.field_name(struct, right.op[1:])
                                source = ("field", callee, right.op[1:])
                                if name is None and right.op == ".ret":
                                    name, source = self.result_name(callee), ("result", callee)
                                vote(left, name, "c", source)
                            elif right.kind == "id" and STACK_NAME.match(left.op) and self.label(function, right):
                                # (a place of the stack that takes a named variable keeps it for later: saved_x; one
                                # a function pushes for the next is pushed_x. As strong as three votes)
                                label = self.label(function, right)
                                prefix = "pushed_" if left.op.startswith("pushed") else "saved_"
                                vote(left, label if label.startswith(prefix) else prefix + label, times=3)
                            elif right.kind == "member" or right.kind == "id" and right.op in self.globals:
                                vote(left, self.label(function, right))
                            elif right.kind == "call" and right.kids[0].kind == "id":
                                vote(left, self.result_name(right.kids[0].op), "c", ("result", right.kids[0].op))
        # (round 9) a bookkeeping name says what the value is, less the bookkeeping: spr_attr_lo is a sprite's attribute
        for key in found:
            if BOOKKEEPING_NAME.match(key[0]):
                said = stem(key[0])
                if said:
                    found[key][0]["s"][said] += 1
                    found[key][1][said].add(("stem",))
        # a parameter takes the names its callers' variables have
        for index, (_, depth, name) in enumerate(function.params):
            key = webs.entry.get(name)
            if key is None or depth or key not in found:
                continue
            for caller, call in self.callers.get(function.name, ()):
                arguments = call.kids[1:]
                if index < len(arguments):
                    caller_function = self.program.functions[caller]
                    label = self.label(caller_function, arguments[index])
                    if label and not EMPTY_NAME.match(label) \
                            and not self.echo(caller_function, arguments[index], ("arg", function.name, index)):
                        # (a caller's name that tells the bookkeeping, angle_lo, is no name to give, but it is a
                        # caller that does not agree: it counts against the others, as it did when it was a name)
                        name_given = UNSAID if empty(label) else label
                        found[key][0]["w"][name_given] += 1
                        found[key][1][name_given].add(("caller", caller))
        # `return x;` is what the callers store the result of this function into
        for line in function.lines:
            if line.kind == "return":
                inner = strip(line.exprs[0])
                if inner.kind == "id" and id(inner) in webs.web_of:
                    for caller, call in self.callers.get(function.name, ()):
                        target = self.stored.get(id(call))
                        caller_function = self.program.functions[caller]
                        label = self.label(caller_function, target) if target is not None else None
                        if label and not self.echo(caller_function, target, ("result", function.name)):
                            found[webs.web_of[id(inner)]][0]["w"][label] += 1
                            found[webs.web_of[id(inner)]][1][label].add(("caller", caller))
        # a value handed back in a structure takes the names of what the callers put its field in
        struct = "struct " + function.name + "_Result"
        for line in function.lines:
            values = self.listed(line)
            if values is None:
                continue
            for field, value in zip(self.structs.get(struct, ()), values):
                inner = strip(value)
                if inner.kind != "id" or id(inner) not in webs.web_of:
                    continue
                if nice(field) and not UNSAID_FIELD.match(field):
                    vote(inner, nice(field))
                    continue
                for caller, call in self.callers.get(function.name, ()):
                    result = self.stored.get(id(call))
                    if result is None or result.kind != "id":
                        continue
                    caller_function = self.program.functions[caller]
                    for target in self.field_reads.get((caller, result.op, field), ()):
                        label = self.label(caller_function, target)
                        if label and not self.echo(caller_function, target, ("field", function.name, field)):
                            found[webs.web_of[id(inner)]][0]["w"][label] += 1
                            found[webs.web_of[id(inner)]][1][label].add(("caller", caller))
        count = len(self.callers.get(function.name, ()))
        for tiers, _ in found.values():
            # (the callers say what the value is only where more than one agree, or there is no other)
            if count > 1:
                for name in [name for name, times in tiers["w"].items() if times < 2]:
                    del tiers["w"][name]
        return found

    def vote_use(self, function, node, parents, vote):
        """What the way an occurrence of a candidate is used says about it."""
        up = node
        deref = False
        while parents[id(up)] is not None and (parents[id(up)].kind in ("paren", "cast") or (
                self.pointer(node.op) and not deref and parents[id(up)].kind == "unary" and parents[id(up)].op == "*")):
            up = parents[id(up)]
            deref = deref or up.kind == "unary"
        parent = parents[id(up)]
        if parent is None:
            return
        if self.pointer(node.op) and not deref and not (parent.kind == "unary" and parent.op == "&"):
            # (the pointer itself is handed on: the callee's pointer parameter names it)
            if parent.kind == "call" and up in parent.kids[1:] and parent.kids[0].kind == "id":
                self.vote_argument(parent, parent.kids.index(up) - 1, True, node, vote)
            return
        if parent.kind == "unary" and parent.op == "&":
            call = parents[id(parent)]
            if call is not None and call.kind == "call" and call.kids[0].kind == "id" and parent in call.kids[1:]:
                self.vote_argument(call, call.kids.index(parent) - 1, True, node, vote)
        elif parent.kind == "call" and up in parent.kids[1:] and parent.kids[0].kind == "id":
            macro = self.macro_names.get(parent.kids[0].op)
            if macro is not None and len(parent.kids) == 2:
                vote(node, macro)
            else:
                self.vote_argument(parent, parent.kids.index(up) - 1, False, node, vote)
        elif parent.kind == "assign" and parent.op == "=" and parent.kids[1] is up:
            target = strip(parent.kids[0])
            if target.kind == "member" or target.kind == "id" and target.op in self.globals:
                vote(node, self.label(function, target))
        elif parent.kind == "index" and parent.kids[1] is up:
            base = strip(parent.kids[0])
            if base.kind in ("member", "id"):
                label = self.label(function, base)
                if label:
                    vote(node, label + "_index")

    def vote_argument(self, call, at, pointer, node, vote):
        callee = call.kids[0].op
        target = self.program.functions.get(callee)
        if target is None or at >= len(target.params) or at < 0:
            return
        kind, depth, parameter = target.params[at]
        if pointer and not depth or not pointer and depth and not self.pointer(node.op):
            return
        webs = self.webs.get(callee)
        given, tier = parameter, "a"
        if webs is not None and parameter in webs.entry:
            key = webs.entry[parameter]
            tier = "c"
            if key in self.by_function[callee]:
                if self.named_how(callee, key)[0] == "w":
                    return              # (round 9: the callee's parameter is named after its callers: this one's own name)
                given = self.by_function[callee][key]
        if given.startswith("p_"):
            given = given[2:]
        if not EMPTY_NAME.match(given):
            # (a bookkeeping name: against, not a name)
            vote(node, UNSAID if empty(given) else given, tier, ("arg", callee, at))

    # ---- choosing ----

    @staticmethod
    def choose(counter):
        if not counter:
            return None
        best = counter.most_common()
        if len(best) > 1 and best[0][1] < 3 * best[1][1]:
            return None
        return best[0][0] if best[0][0] != UNSAID else None

    def decide(self, tiers, allowed=None):
        """The name the first tier with evidence gives, and the tier; where the uses disagree, the name the value had
        says (round 9). Only the tiers allowed count, and a value with evidence of the others waits."""
        for tier in self.TIERS:
            if tiers[tier]:
                if allowed is not None and tier not in allowed:
                    return None, None
                new = self.choose(tiers[tier])
                if new is None and tier == "g" and tiers["s"]:
                    continue
                return new, tier
        return None, None

    def run(self, rounds=6, table=None, left_out=None, carried=None):
        """Names the values (rounds of the rules, the table's lines); then (round 9, option C) the values the C would
        only carry through are found on the named C and kept unnamed, and the names are given again without them;
        then (round 10) the chains: what the uses of each chain say names the places that only hand the value on, and
        a chain whose uses say several things keeps them unnamed (tools/chains.py), and the names are given again."""
        carried = set(carried or ())
        self.chain_names, self.chain_blocked, self.census = {}, set(), None
        for _ in range(5):
            if left_out is not None:
                left_out.clear()
            self.name_all(rounds, table, left_out, carried)
            found = self.carried_keys() - carried
            if not found and (self.census is not None or not CHAINS):
                break
            if found:
                carried |= found
            else:
                self.decide_chains()
            # (the names start again; what was planned from the code alone, the inlining, stays)
            self.given, self.how, self.blocked = {}, {}, set()
            self.by_function = collections.defaultdict(dict)
        self.carried = carried
        return self.given

    def decide_chains(self):
        """(round 10) The chains of the C (tools/chains.py), with what the names given so far say where a value is used
        (a use's own name, the table's for a value it reads): the name each chain's uses agree on for the places that
        say nothing by themselves, and no name for the places that only hand on a value whose uses do not agree, or
        whose uses say nothing."""
        import chains
        census = self.census = chains.Census(self)
        extra, own_named = {}, set()
        for (function, variable, root), name in self.given.items():
            tier, sources = self.how.get((function, variable, root), ("", frozenset()))
            if tier in ("t", "t!") or tier == "g" and ("use",) in sources:
                place, _ = census.chain_of(function, (variable, root))
                # (a name says what a value is where the variable holds only that value: one that makes values of its
                # own, `tile = tile * 0x10 + 0xA000`, is named after the last of them)
                if place is not None and census.places[place].uses:
                    own_named.add(place)
                    if not census.places[place].defs:
                        extra[place] = name
        census.solve(extra)
        self.chain_extra = extra
        for function, webs in self.webs.items():
            keys = set(webs.nodes) | set(webs.entry.values())
            variables = {key[0] for key in keys}
            halves = collections.Counter(half.group(1) for half in map(HALF_NAME.fullmatch, variables) if half)
            for key in keys:
                if self.pointer(key[0]):
                    continue
                place, verdict = census.chain_of(function, key)
                # (a value its own uses name, or the name use_names gave it where it uses it, keeps that name; and so
                # does one named after its own name's stem (palette_hi, palette) or by a line read by hand)
                if place is None or verdict is None or census.own_sense(place) or place in own_named \
                        or self.how.get((function, *key), ("",))[0] in ("s", "t!"):
                    continue
                kind, name, _ = verdict
                spot = census.places[place]
                # (a half of a value the function joins, `out_colour_hi` of `out_colour` (beside `out_colour_lo`, or the
                # value itself), is that value's half: a chain's name other than the value's would part it from its
                # other half, as pal_line_addr did BlendColour's; a half of a value of no name, ignored_2_hi, is not)
                half = HALF_NAME.fullmatch(key[0])
                if half is not None and not empty(half.group(1)) \
                        and (half.group(1) in variables or halves[half.group(1)] >= 2) and name != half.group(1):
                    continue
                if kind == "named":
                    self.chain_names[(function, *key)] = name
                elif kind == "conflicting" and not spot.uses:
                    # (B: such a place keeps the name the rules give it by the votes of its neighbours only where that
                    # name is its own (its own use, its stem, a line read by hand) or agrees with what at least a
                    # quarter of the chain's uses say; else its register's name: of 100 voted names read by hand, 30
                    # were wrong, 28 of them said nothing the uses said (object_angle for the BC that DoSpriteAnimat
                    # hands on, which its uses call spr_entry, pos_y, pos_x) and 2 one name of thirteen)
                    full = (function, *key)
                    tier = self.how.get(full, ("", frozenset()))[0]
                    if BLOCK_CONFLICTING or full in self.given and tier not in ("g", "s", "t!") \
                            and not chains.agrees(self.given[full], verdict[2]):
                        self.chain_blocked.add(full)

    def name_all(self, rounds, table, left_out, carried):
        if table:
            # (round 9) a line read from the code by hand (its fingerprint starts with !) goes first: it says better
            # than a rule what the value is; then a bookkeeping name's line, which says which copy the value is
            # (resume_act, left_floor_sensor_angle), which its stem cannot
            self.seed_table([line for line in table if line[5].startswith(("!", "="))], [])
        self.blocked |= {key for key in carried if key[2:] and (key[1], key[2]) not in self.by_function[key[0]]}
        # (round 10) the chains' names, then the places of a chain whose uses do not agree, before any rule
        # (in the order of the values' first writes: a web's root is the first of its writes the union met, which the
        # order of a set decides, and the digits a second value of a name takes must not move from run to run)
        def place_order(item):
            (function, variable, root), _ = item
            webs = self.webs.get(function)
            first = webs.first.get((variable, root), root[1]) if webs is not None else root[1]
            lines = sorted(webs.defs.get((variable, root), ())) if webs is not None else []
            return function, variable, first, lines
        for full, new in sorted(self.chain_names.items(), key=place_order):
            name, key = full[0], full[1:]
            if key in self.by_function[name] or full in self.inlined or full in self.blocked:
                continue
            new = self.unique(self.program.functions[name], new, set(self.by_function[name].values()))
            if new is not None and re.fullmatch(r"[a-z][a-z0-9_]*", new):
                self.give(name, key, new, ("h", frozenset({("chain",)})))
        self.blocked |= {key for key in self.chain_blocked if (key[1], key[2]) not in self.by_function[key[0]]}
        if table:
            self.seed_table([line for line in table if BOOKKEEPING_NAME.match(line[2])], [])
            # the values' own uses name first; then the table, whose lines were read for the values those leave; then
            # what the callees' parameters, the bookkeeping names' stems, the callees and the callers say
            self.rounds(rounds, ("g",))
            self.seed_table(table, left_out if left_out is not None else [])
        self.rounds(rounds)

    def carried_keys(self):
        """(round 9) The named values that only carry a register's value through, found by pass_through.py on the C
        as this pass writes it: every read of one is an argument at a parameter that carries, a copy to such a
        local, or the value handed back unchanged. They have no name of the game: a name there was taken from a
        callee or a caller that carries the value too (`obj_spr_key` for what PlaySound hands back in DE), and was
        wrong as often as right. A value named by a line read by hand is not among them."""
        import pass_through
        import noise_report as noise
        functions, inverse = {}, {}
        for name in self.webs:
            function = self.program.functions[name]
            renamed = self.by_function.get(name, {})
            if not renamed:
                continue
            body, entry_new = rewrite(self, function, renamed)
            params = by_part.HEADER.match(self.program.files[function.file][function.start]).group(3)
            for variable, new in entry_new.items():
                params = rename_word(params, variable, new)
            body = [line for line in body if line.strip() and not noise.BLOCK_COMMENT_RE.match(line)]
            count = 0
            while count < len(body) and pass_through.DECLARATION_RE.match(body[count]):
                count += 1
            header = body[:count]
            body = pass_through.initialisers(header) + body[count:]
            functions[name] = pass_through.Function(name, params, header, body, noise.declared_names(params, header),
                                                    function.file)
            inverse[name] = {new: key for key, new in renamed.items()}
        # (the functions with no value named are read from the C as it is: their parameters carry or not the same)
        for name, function in pass_through.load(self.out).items():
            functions.setdefault(name, function)
        found = set()
        for kind, name, variable in pass_through.solve(functions):
            key = inverse.get(name, {}).get(variable)
            if kind in ("p", "l") and key and not self.how.get((name, *key), ("",))[0] == "t!":
                found.add((name, *key))
        return found

    def rounds(self, rounds, allowed=None):
        for _ in range(rounds):
            grew = 0
            for name in self.webs:
                function = self.program.functions[name]
                webs = self.webs[name]
                votes = self.votes(function)
                used = set(self.by_function[name].values())
                for key in sorted(votes, key=lambda key: (webs.first.get(key, 0), key[0])):
                    if key in self.by_function[name] or (name, *key) in self.inlined or (name, *key) in self.blocked:
                        continue
                    tiers, sources = votes[key]
                    new, tier = self.decide(tiers, allowed)
                    if new is None or not re.fullmatch(r"[A-Za-z_]\w*", new):
                        continue
                    said = frozenset(sources.get(new, ()))
                    new = self.unique(function, ("p_" if self.pointer(key[0]) else "") + new, used)
                    if new is None:
                        continue
                    self.give(name, key, new, (tier, said))
                    used.add(new)
                    grew += 1
            if not grew:
                break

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


def webs_names(names, function):
    webs = names.webs.get(function.name)
    return webs.names if webs is not None else ()


# ---- writing ----

def rename_word(text, old, new):
    return re.sub(r"(?<![\w.>])" + re.escape(old) + r"\b", new, text)


def rewrite(names, function, renamed, marks=None):
    """The function's body lines (and which parameters were renamed) with the webs of 'renamed' under their names and
    the inlined ones gone; the register's name stays for the webs left, declared where it was."""
    webs = names.webs[function.name]
    inlined = names.inlined_in.get(function.name, {})
    new_of, dropped = {}, set()
    for key, new in {**(marks or {}), **renamed}.items():
        for node in webs.nodes.get(key, ()):
            new_of[id(node)] = new
    spans, rendered = {}, {}
    for key, (def_line, def_node, found) in inlined.items():
        dropped.add(def_line)
        for node_id, (start, end, text) in found.items():
            (rendered if "\0" in text else spans)[node_id] = (start, end, text, def_line)
    per_line = collections.defaultdict(list)
    where = {}
    for index, line in enumerate(function.lines):
        for expr in line.exprs:
            for node in expr.walk():
                if id(node) in new_of:
                    per_line[index].append((node.start, node.end, new_of[id(node)]))
                elif id(node) in spans:
                    per_line[index].append(spans[id(node)][:3])
                elif id(node) in rendered:
                    where[id(node)] = index
    for node_id, (start, end, text, def_line) in rendered.items():
        value = function.lines[def_line].exprs[0].kids[1]
        while value.kind in ("paren", "cast"):
            value = value.kids[0]
        raw = function.lines[def_line].raw
        shown = raw[value.start:value.end]
        edits = list(per_line.get(def_line, ()))
        invert = text.endswith("!\0")
        if invert:
            gap = (value.kids[0].end, value.kids[1].start)
            edits.append((gap[0], gap[1], raw[gap[0]:gap[1]].replace(value.op, Names.INVERSE[value.op], 1)))
        for s, e, t in sorted(edits, reverse=True):
            if value.start <= s and e <= value.end:
                shown = shown[:s - value.start] + t + shown[e - value.start:]
        found = text.replace(f"\0{def_line}!\0", shown).replace(f"\0{def_line}\0", shown)
        per_line[where[node_id]].append((start, end, found))
    parameters = {name for _, _, name in function.params}
    declared_in_body = {name for line in function.lines if line.kind == "declare" for _, name, _, _ in line.data[1]}
    entry_new = {}                      # parameter -> the name its entry web has
    to_declare = {}                     # variable -> [new names to declare as locals]
    keeps_old = {}                      # variable -> whether a web is left under its name
    for variable, roots in sorted(webs.roots.items()):
        news = []
        left = False
        for root in sorted(roots, key=lambda root: webs.first.get((variable, root), 0)):
            key = (variable, root)
            if key in renamed:
                if variable in parameters and webs.entry.get(variable) == key:
                    entry_new[variable] = renamed[key]
                else:
                    news.append(renamed[key])
            elif key in inlined:
                continue
            elif webs.nodes.get(key) or webs.entry.get(variable) == key:
                left = True
        keeps_old[variable] = left
        if news or not left:
            to_declare[variable] = news
    body, inserted = [], []
    for index, line in enumerate(function.lines):
        if index in dropped:
            continue
        raw = line.raw
        for start, end, new in sorted(per_line.get(index, ()), reverse=True):
            raw = raw[:start] + new + raw[end:]
        if line.kind == "declare":
            started = {name for _, name, _, value in line.data[1] if value is not None}
            first = {variable: renamed[key] for variable in to_declare
                     if variable in started and (key := webs.declared.get((variable, index))) in renamed}
            raw = declare(line, raw, to_declare, keeps_old, first)
            if raw is None:
                continue
        body.append(raw)
    # (what a parameter's other values are: locals of their own, declared at the top)
    for variable in sorted(set(to_declare) | set(entry_new)):
        if variable in declared_in_body:
            continue
        news = list(to_declare.get(variable, ()))
        if variable in entry_new and keeps_old[variable]:
            news.insert(0, variable)
        if news:
            inserted.append(f"\t{function.types[variable][0]} " + ", ".join(f"{new} = 0" for new in news) + ";")
    return inserted + body, entry_new


def declare(line, raw, to_declare, keeps_old, first=None):
    """A declaration line with the names of the webs of its variables: the first takes the register's place where
    none is left under it, the others follow the declarators; one with nothing left goes. None: no declarator left."""
    for _, variable, _, _ in line.data[1]:
        if variable not in to_declare:
            continue
        news = to_declare[variable]
        tokens = by_part.tokenize(raw)
        at = next(index for index, token in enumerate(tokens) if token[0] == "id" and token[1] == variable)
        if first and variable in first:
            # (the value the declarator starts with belongs to the web that is renamed: it goes with the new name)
            raw = raw[:tokens[at][2]] + first[variable] + raw[tokens[at][3]:]
            end = by_part.tokenize(raw)[-1][2]               # (the final ';')
            more = [new for new in news if new != first[variable]] + ([variable] if keeps_old[variable] else [])
            raw = raw[:end] + "".join(f", {new} = 0" for new in more) + raw[end:]
            continue
        if not keeps_old[variable] and not news:
            end, depth = at, 0
            while True:
                end += 1
                text = tokens[end][1]
                depth += text in "([{"
                depth -= text in ")]}"
                if depth == 0 and text in (",", ";"):
                    break
            if text == ",":
                raw = raw[:tokens[at][2]] + raw[tokens[end + 1][2]:]
            elif tokens[at - 1][1] == ",":
                raw = raw[:tokens[at - 1][2]] + raw[tokens[end][2]:]
            else:
                return None
            continue
        if not keeps_old[variable]:
            raw = raw[:tokens[at][2]] + news[0] + raw[tokens[at][3]:]
            news = news[1:]
            tokens = by_part.tokenize(raw)
        if news:
            end = tokens[-1][2]                      # (the final ';')
            raw = raw[:end] + "".join(f", {new} = 0" for new in news) + raw[end:]
    return raw


def write(names):
    program = names.program
    changed = count = 0
    prototypes = {}
    for path, lines in program.files.items():
        new_lines, last = [], 0
        for function in sorted((f for f in program.functions.values() if f.file == path), key=lambda f: f.start):
            renamed = names.by_function.get(function.name, {})
            if not renamed and function.name not in names.inlined_in:
                continue
            body, entry_new = rewrite(names, function, renamed)
            found = by_part.HEADER.match(lines[function.start])
            params = found.group(3)
            for variable, new in entry_new.items():
                params = rename_word(params, variable, new)
            new_lines.extend(lines[last:function.start])
            new_lines.append(f"{found.group(1)}{function.name}({params})")
            new_lines.append("{")
            new_lines.extend(body)
            last = function.end
            prototypes[function.name] = entry_new
            changed += 1
            count += len(renamed) + len(names.inlined_in.get(function.name, ()))
        new_lines.extend(lines[last:])
        text = "\n".join(new_lines)
        if text != "\n".join(lines):
            path.write_text(text, encoding="utf-8", newline="\n")
    header = []
    for line in program.header:
        found = by_part.HEADER.match(line.rstrip(";")) if line.endswith(");") else None
        name = found.group(2) if found else None
        if name in prototypes and prototypes[name]:
            params = found.group(3)
            for variable, new in prototypes[name].items():
                params = rename_word(params, variable, new)
            line = f"{found.group(1)}{name}({params});"
        header.append(line)
    (names.out / "program.h").write_text("\n".join(header), encoding="utf-8", newline="\n")
    return (f"{count - len(names.inlined)} values of {changed} functions named after what they hold instead of a "
            f"register ({names.table_lines} lines in the table, {names.left_out} left out), {len(names.inlined)} written "
            f"where they are used")


def apply(out, dry=False, table_path=TABLE):
    names = Names(out)
    left_out = []
    table = names.load_table(table_path)
    names.run(table=table, left_out=left_out)
    names.table_lines, names.left_out = len(table), len(left_out)
    if names.census is not None:
        # (round 10: the census of the chains, beside the C)
        names.chain_counts = names.census.report(names.out / "chains.txt")
    if left_out:
        (names.out / "local_names_left_out.txt").write_text("\n".join(left_out) + "\n", encoding="utf-8", newline="\n")
    if dry:
        by_name = collections.Counter(names.given.values())
        return f"{len(names.given)} values would be named; the commonest: {by_name.most_common(8)}"
    return write(names)


if __name__ == "__main__":
    sys.setrecursionlimit(10000)
    print(apply(sys.argv[1], dry="--dry" in sys.argv))
