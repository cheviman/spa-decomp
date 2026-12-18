#!/usr/bin/env python3
"""chains.py - the values a routine hands to the next one in a register, followed from routine to routine (round 10).

    Name:        chains.py
    Description: the chains of the C as tools/use_names.py sees it: a value that goes unchanged from a variable to a
                 parameter, to a result's member, to a caller's variable, and so on, is one chain. Each place it is
                 in either does something with it (reads it from a field, stores it in one, compares it, computes
                 with it: a use) or only hands it on. The chain's name is the one its uses give, and only where they
                 all give the same one; the places that only hand it on take it from there, never from a neighbour
    Version:     0.4.0
    Created:     17-12-2026
    Modified:    17-12-2026
    Author:      Sebastian Toyos

license:BSD-3-Clause
A function's places are the webs of its integer variables (use_names.Webs: the writes that reach the same reads; a
parameter's at the entry), each argument of each call it makes, each member of a result it takes from a call (by the
call: the web of the structure's variable says which call wrote it) and each member of its own result (a call's value,
the function's own value, is the member ""). In a function, two places are one value where it goes from one to the
other as it is (a cast that keeps every bit is as it is; one that cuts a part off is a use):
  - a copy, `a = b;`, `T a = b;`, a member taken out, `v = r.member;`, a call's value taken, `v = F(...);`;
  - an argument (the caller's value and the argument's place);
  - a value handed back, `return (struct F_Result){..., v, ...};`, `return v;`, `return G(...);` (each member);
  - a call to a function that hands a parameter back as it came, in a member: the argument and that member of this
    call (the function's summary, solved over the whole program: the C's routines hand back what they leave intact).
Every other occurrence is a use, and says what the value is where it says it (use_names.Names.vote_use's way): the
field or global it is stored to, the structure whose macro reads it, the table it indexes; a write from a field or a
global (`v = self->Angle;`) says it too, as the value read there. A use that says nothing (a comparison, a sum) is a use
all the same. A web of a variable named by the game, not after a register or the bookkeeping, says its name where it
uses the value; one only handing it on says nothing (round 8's fault was that: a name taken from a neighbour that only
handed the value on).

A function's value is a chain with the values it goes to: down, the parameter of each call it is an argument of and
the member of each callee's result it was taken from (what the callee does with it, and below); up, the arguments of
the calls of this function at a parameter it is, and the members the callers take of a result it is in. The names a
value's chain says are its own, those down from it, and those of everything up from it (with what that goes down to);
never those of another caller of a function it goes down into: two callers of PlaySound hand it two different values,
and each one's BC is its own. A chain is named where the names it says are one, or one is said at least three times
as often as any other (use_names' rule for its votes; the digits use_names adds for a second value, and the writer's
_in, set aside), or tools/chain_senses.txt says they are one thing (the local worker's answers, each checked, and lines
read by hand); where not, it is not (conflicting); where none, nothing is decided here (unsaid).

Where a name comes from no value's own use, it does not count (round 10, read by hand on samples of 100):
  - a chain that values made in two routines come into (`return asJ*(...)` of DoAnimScript: the palette's place of
    asJD_ChgPalette and the BC the other commands hand back as it came) is conflicting where one of them says nothing,
    and a chain that takes the results of two routines (a rank from GetRankGoalTime one way, a sprite's entry from
    AddSpriteObject the other) names itself by its own uses only: neither hands a name up or down;
  - a name from above, for a value two calls or more hand down, needs two of the callers' chains that say it, and
    the callers to say one name (no votes: Coll_AtkPlr's DE is a sprite's key to one caller, a position to another);
  - a name of the table counts where the variable holds only that value (not `tile = tile * 0x10 + 0xA000`);
  - a web that holds two values says nothing and cuts its chains: `v = F(v, ...)` where F does not hand v back as it
    came, one that holds what its function was handed and what a callee hands back without being given it, or given
    it and handing back what its own uses call something else; so does a routine's value that is a parameter it wrote
    into (GetCurrentLevel's `wa0 = (wa0 & 0xFF00u) | CurLevel;`);
  - a line of tools/chain_senses.txt read by hand (`!`) decides before the counts (ChkPushHbTop's `edge`, a box's top
    four times, against the angle it hands back).
What use_names does with a conflicting chain's places is its own (BLOCK_CONFLICTING, decide_chains).

    chains.Census(names) -> the chains of a use_names.Names; census.solve(extra) decides; census.report(path)
"""

import collections
import pathlib
import re

import by_part
from use_names import BOOKKEEPING_NAME, EMPTY_NAME, REGISTER_NAME, Webs, empty, nice, strip, walk_parents

WIDTH = {"uint8_t": 8, "int8_t": 8, "bool": 8, "uint16_t": 16, "int16_t": 16, "uint32_t": 32, "int32_t": 32,
         "int": 32, "ObjRef": 16, "RomRef": 32, "RoutineRef": 32}


def normal(name):
    """A name as a chain's: without p_, a second value's digits, the writer's _in."""
    name = re.sub(r"^p_", "", name)
    name = re.sub(r"(?:_\d+)+$", "", name)
    name = re.sub(r"_(?:in|out|arg)$", "", name)
    return name


def agrees(name, senses, share=0.25):
    """Whether a name says what at least `share` of a chain's uses say (senses: {name: times}): the same name, or one
    that ends in the other (coll_point_y, point_y)."""
    name = normal(name)
    total = sum(senses.values())
    said = sum(times for sense, times in senses.items()
               if sense == name or sense.endswith("_" + name) or name.endswith("_" + sense))
    return total > 0 and said >= share * total


# the names that say what a value is used as, not what it is: a source or a destination, an address, a pointer, the
# writer's own (tools/local_names.py's FILLERS, which the worker may not answer with, and these)
GENERIC = re.compile(r"^(?:src|source|dest|destination|dst|address|addr|ptr|pointer|object|obj|entry|arg\d*|param\d*|"
                     r"passed\d*|split\d*|word|byte|dword|value|data|number|num|index|count|offset|size|length|id|key|"
                     r"mode|flag|flags|result|ret|state|next|prev|other|base|target|out|in|copy|kept|left|right|"
                     r"first|second|third|old|new|cur|current|temp|tmp|work|ram_byte|ram_word)$")


def register_like(name):
    return bool(REGISTER_NAME.match(name) or BOOKKEEPING_NAME.match(name) or EMPTY_NAME.match(name)
                or GENERIC.match(name))


TABLE = pathlib.Path(__file__).resolve().parent / "chain_senses.txt"


def load_table(path):
    """tools/chain_senses.txt: `NAME <- SENSE SENSE...`: a chain whose uses say exactly those names (as count()
    gives them) is named NAME; `-` keeps it conflicting (they are different things). A `!` before NAME marks a line
    read by hand, which tools/chain_senses.py's merge keeps."""
    found = {}
    if pathlib.Path(path).exists():
        for number, text in enumerate(pathlib.Path(path).read_text(encoding="utf-8").splitlines(), 1):
            text = text.partition("#")[0].strip()
            if not text:
                continue
            name, arrow, senses = text.partition(" <- ")
            if not arrow or not senses.split():
                raise SystemExit(f"{pathlib.Path(path).name}:{number}: expected 'NAME <- SENSE SENSE...'")
            found[frozenset(senses.split())] = name.removeprefix("!")
    return found


def load_hand(path):
    """The sets of tools/chain_senses.txt's lines read by hand (`!`): they say what the chain is before the counts
    do (ChkPushHbTop's `edge`, the box's top it holds for a while, said four times, against the angle it hands back
    to every caller)."""
    found = set()
    if pathlib.Path(path).exists():
        for text in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
            text = text.partition("#")[0].strip()
            name, arrow, senses = text.partition(" <- ")
            if arrow and name.startswith("!"):
                found.add(frozenset(senses.split()))
    return found


class Place:
    __slots__ = ("key", "uses", "senses", "defs", "candidate", "variable", "where")

    def __init__(self, key):
        self.key = key
        self.uses = 0                   # occurrences that do something with the value
        self.senses = collections.Counter()     # what those (and a write from a field) say it is
        self.defs = 0                   # writes of a value made here (not a copy)
        self.candidate = False          # a web of a variable use_names names
        self.variable = None
        self.where = {}                 # what a use says (or "": the first use) -> (function, the line's text)


class Census:
    def __init__(self, names, table=None):
        self.names = names
        self.table = load_table(table or TABLE)
        self.hand = load_hand(table or TABLE)
        self.program = names.program
        self.union = by_part.Union()
        self.places = {}
        self.webs = {}                  # function -> Webs of its integer and result-structure variables
        self.calls = collections.defaultdict(list)      # callee -> [(caller, id(call node))]
        self.callee_of_ids = {}         # caller -> {id(call node): callee}
        self.callee_of = {}             # (caller, id(call node)) -> callee
        self.rewrites = []              # (a web, its call's callee, the arguments that read it): `v = F(v, ...);`
        self.build()
        self.summaries()
        self.solve()

    def __repr__(self):
        return f"<Census {len(self.places)} places>"

    # ---- places ----

    def place(self, key):
        found = self.places.get(key)
        if found is None:
            found = self.places[key] = Place(key)
            self.union.find(key)
        return found

    def join(self, a, b):
        self.place(a)
        self.place(b)
        self.union.join(a, b)

    def result_fields(self, name):
        """The members of the structure a function hands back: its own (F_Result), or the one it shares (the asJ*
        commands hand back DoAnimScript_Result); a member listed in it is handed back, not used."""
        kind = self.program.returns.get(name, "")
        return self.names.structs.get(kind) or self.names.structs.get("struct " + name + "_Result", [])

    def returns_value(self, name):
        return not self.program.returns.get(name, "void").startswith(("void", "struct"))

    def width(self, function, name):
        kind, depth = function.types.get(name, ("", 1))
        return WIDTH.get(kind) if depth == 0 else None

    def transparent(self, function, node):
        """The occurrence node is as it is, through parentheses and casts that keep its bits; None else."""
        node = node.bare()
        cast_width = None
        while node.kind == "cast":
            to = WIDTH.get(node.op.replace("const ", "").strip())
            if to is None:
                return None
            cast_width = to if cast_width is None else min(cast_width, to)
            node = node.kids[0].bare()
        if node.kind != "id":
            return node if cast_width is None else None
        own = self.width(function, node.op)
        if cast_width is not None and (own is None or cast_width < own):
            return None
        return node

    def build(self):
        program = self.program
        for function in program.functions.values():
            names = [name for name, (kind, depth) in function.types.items()
                     if depth == 0 and name not in function.pointers and (kind in WIDTH or kind in self.names.structs)]
            if names:
                self.webs[function.name] = Webs(function, names)
        for name, webs in self.webs.items():
            own = self.names.webs.get(name)
            function = program.functions[name]
            for key, nodes in webs.nodes.items():
                if function.types[key[0]][0] in self.names.structs:
                    continue
                place = self.place(("w", name, key))
                place.variable = key[0]
                place.candidate = own is not None and id(nodes[0]) in own.web_of
            for parameter, key in webs.entry.items():
                if function.types[parameter][0] in self.names.structs:
                    continue
                place = self.place(("w", name, key))
                place.variable = parameter
                place.candidate = own is not None and parameter in own.entry
        for function in program.functions.values():
            self.edges(function)

    def web(self, function, node):
        webs = self.webs.get(function.name)
        if webs is None or node.kind != "id" or function.types.get(node.op, ("",))[0] in self.names.structs:
            return None
        key = webs.web_of.get(id(node))
        return ("w", function.name, key) if key is not None else None

    def taken(self, function, node):
        """The places ('res', function, id(call), member) a member of a result structure `r.member` is of: the calls
        that wrote the web of r there; or None."""
        if not (node.kind == "member" and node.op.startswith(".") and node.kids[0].bare().kind == "id"):
            return None
        holder = node.kids[0].bare()
        if function.types.get(holder.op, ("",))[0] not in self.names.structs:
            return None
        calls = self.writers(function, holder)
        if not calls:
            return None
        return [("res", function.name, call, node.op[1:]) for call in calls]

    def writers(self, function, holder):
        """The calls whose result the occurrence of a structure's variable holds."""
        webs = self.webs.get(function.name)
        key = webs.web_of.get(id(holder)) if webs is not None else None
        if key is None:
            return None
        found = []
        for index in webs.defs.get(key, ()):
            line = function.lines[index]
            if line.kind == "statement" and line.exprs[0].kind == "assign":
                right = strip(line.exprs[0].kids[1])
                if right.kind == "call" and id(right) in self.callee_of_ids.get(function.name, {}):
                    found.append(id(right))
                    continue
            return None
        return found or None

    def edges(self, function):
        name = function.name
        program = self.program
        mine = self.callee_of_ids.setdefault(name, {})
        # the calls of the program's functions, first: their arguments are places
        for line in function.lines:
            for expr in line.exprs:
                for node in expr.walk():
                    if node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in program.functions:
                        mine[id(node)] = node.kids[0].op
                        self.calls[node.kids[0].op].append((name, id(node)))
                        self.callee_of[(name, id(node))] = node.kids[0].op
        handled = set()
        fields = self.result_fields(name)
        own_value = ("o", name, "") if self.returns_value(name) else None
        webs = self.webs.get(name)

        def source(value):
            """The places a whole value comes from: a web, a taken member, a call's value; None for one made here."""
            inner = self.transparent(function, value)
            if inner is None:
                return None
            if inner.kind == "id":
                found = self.web(function, inner)
                return [found] if found else None
            taken = self.taken(function, inner)
            if taken:
                return taken
            if inner.kind == "call" and id(inner) in mine and self.returns_value(mine[id(inner)]):
                return [("res", name, id(inner), "")]
            return None

        for index, line in enumerate(function.lines):
            targets = []
            if line.kind == "declare" and webs is not None:
                for _, variable, _, value in line.data[1]:
                    key = webs.declared.get((variable, index))
                    if key is not None and value is not None and ("w", name, key) in self.places:
                        targets.append((("w", name, key), value))
            elif line.kind == "statement" and line.exprs[0].kind == "assign":
                top = line.exprs[0]
                left = top.kids[0].bare()
                target = self.web(function, left) if left.kind == "id" else None
                if target is not None:
                    handled.add(id(left))
                    if top.op == "=":
                        targets.append((target, top.kids[1]))
                    else:
                        self.place(target).defs += 1
                        self.place(target).uses += 1
            for target, value in targets:
                came = source(value)
                if came:
                    # (`v = F(v, ...);` is one web of use_names', which goes on through a write that reads the
                    # variable: where F does not hand that argument back, the web holds two values, solve says)
                    inner = self.transparent(function, value)
                    if inner is not None and inner.kind == "call" and id(inner) in mine:
                        reading = [at for at, argument in enumerate(inner.kids[1:])
                                   if any(self.web(function, node) == target for node in argument.walk())]
                        if reading:
                            self.rewrites.append((target, mine[id(inner)], reading))
                    for each in came:
                        self.join(target, each)
                    handled.add(id(self.transparent(function, value)))
                else:
                    place = self.place(target)
                    place.defs += 1
                    said = self.label(function, strip(value))
                    if said:
                        place.senses[said] += 1
                        place.where.setdefault(said, (name, line.raw.strip()))
            # what the function hands back
            listed = self.names.listed(line)
            if listed:
                for field, value in zip(fields, listed):
                    came = source(value)
                    if came:
                        for each in came:
                            self.join(each, ("o", name, field))
                        handled.add(id(self.transparent(function, value)))
            elif line.kind == "return":
                value = strip(line.exprs[0])
                if value.kind == "call" and id(value) in mine and not self.returns_value(mine[id(value)]):
                    # (a tail call that hands its structure back as this function's: each member, where it is the
                    # same structure)
                    if self.program.returns.get(mine[id(value)]) == self.program.returns.get(name):
                        for field in fields:
                            self.join(("res", name, id(value), field), ("o", name, field))
                elif value.kind == "id" and function.types.get(value.op, ("",))[0] in self.names.structs:
                    calls = self.writers(function, value)
                    if calls and function.types[value.op][0] == self.program.returns.get(name):
                        for call in calls:
                            for field in fields:
                                self.join(("res", name, call, field), ("o", name, field))
                        handled.add(id(value))
                elif own_value is not None:
                    came = source(line.exprs[0])
                    if came:
                        for each in came:
                            self.join(each, own_value)
                        handled.add(id(self.transparent(function, line.exprs[0])))
            # the arguments
            for expr in line.exprs:
                for node in expr.walk():
                    if node.kind == "call" and id(node) in mine:
                        callee = program.functions[mine[id(node)]]
                        for at, argument in enumerate(node.kids[1:]):
                            if at >= len(callee.params):
                                break
                            spot = ("a", name, id(node), at)
                            self.place(spot)
                            came = source(argument)
                            if came:
                                for each in came:
                                    self.join(spot, each)
                                handled.add(id(self.transparent(function, argument)))
            # the uses
            for expr in line.exprs:
                parents = {}
                for node, parent in walk_parents(expr):
                    parents[id(node)] = parent
                for node, parent in walk_parents(expr):
                    if id(node) in handled:
                        continue
                    keys = None
                    if node.kind == "id":
                        found = self.web(function, node)
                        keys = [found] if found else None
                    elif node.kind == "member":
                        keys = self.taken(function, node)
                        if keys:
                            handled.add(id(node.kids[0].bare()))
                    elif node.kind == "call" and id(node) in mine and self.returns_value(mine[id(node)]):
                        if parent is None and line.kind == "statement":
                            continue        # (a call whose value nobody takes)
                        keys = [("res", name, id(node), "")]
                    if not keys:
                        continue
                    said = self.use_label(function, node, parents)
                    for key in keys:
                        place = self.place(key)
                        place.uses += 1
                        place.where.setdefault("", (name, line.raw.strip()))
                        if said:
                            place.senses[said] += 1
                            place.where.setdefault(said, (name, line.raw.strip()))

    def label(self, function, node):
        """What a value read from there says it is: a field's name, a global's (not a result's member)."""
        if node.kind == "member" and not self.taken(function, node):
            if node.op.startswith(".") and node.kids[0].bare().kind == "id" \
                    and function.types.get(node.kids[0].bare().op, ("",))[0] in self.names.structs:
                return None
            return self.names.label(function, node)
        if node.kind == "id" and node.op in self.names.globals:
            return nice(node.op)
        return None

    def use_label(self, function, node, parents):
        """What an occurrence's use says the value is (use_names.Names.vote_use's way, but an argument: a step)."""
        up = node
        while parents[id(up)] is not None and parents[id(up)].kind in ("paren", "cast"):
            up = parents[id(up)]
        parent = parents[id(up)]
        if parent is None:
            return None
        if parent.kind == "call" and up in parent.kids[1:] and parent.kids[0].kind == "id":
            macro = self.names.macro_names.get(parent.kids[0].op)
            if macro is not None and len(parent.kids) == 2:
                return macro
            return None
        if parent.kind == "assign" and parent.op == "=" and parent.kids[1] is up:
            target = strip(parent.kids[0])
            if target.kind == "member" or target.kind == "id" and target.op in self.names.globals:
                said = self.label(function, target)
                return said if said and not empty(said) else None
        if parent.kind == "index" and parent.kids[1] is up:
            base = strip(parent.kids[0])
            if base.kind in ("member", "id"):
                said = self.names.label(function, base)
                if said and not empty(said):
                    return said + "_index"
        return None

    # ---- the callees' summaries ----

    def summaries(self):
        """Which parameter each function hands back as it came, in which member (or as its value), solved over the
        program: joining an argument with the member of its call where the callee hands it back can make the caller
        hand its own parameter back."""
        program = self.program
        self.passes = collections.defaultdict(set)      # callee -> {(parameter's place, member)}
        changed = True
        while changed:
            changed = False
            for name, function in program.functions.items():
                webs = self.webs.get(name)
                entries = {}
                if webs is not None:
                    for index, (_, _, parameter) in enumerate(function.params):
                        key = webs.entry.get(parameter)
                        # (a parameter whose web the function writes a value of its own into, `wa0 = (wa0 & 0xFF00u)
                        # | CurLevel;` (use_names' web goes on through a write that reads the variable), is not handed
                        # back as it came: GetCurrentLevel's result is the level, not the routine its caller had in WA)
                        if key is not None and ("w", name, key) in self.places \
                                and not self.places[("w", name, key)].defs:
                            entries[index] = self.union.find(("w", name, key))
                outs = {}
                for field in self.result_fields(name) + [""]:
                    if ("o", name, field) in self.places:
                        outs.setdefault(self.union.find(("o", name, field)), []).append(field)
                found = {(index, field) for index, root in entries.items() for field in outs.get(root, ())}
                if found - self.passes[name]:
                    self.passes[name] |= found
                    changed = True
                    for caller, call in self.calls[name]:
                        for index, field in found:
                            self.join(("a", caller, call, index), ("res", caller, call, field))

    # ---- chains ----

    def solve(self, extra=None):
        """The verdict of each value's chain; extra: {place: a name use_names gave it where it uses the value}."""
        extra = extra or {}
        program = self.program
        self.members = collections.defaultdict(list)
        for key in self.places:
            self.members[self.union.find(key)].append(key)
        self.members = dict(self.members)        # (no root made by a lookup)
        own = {}
        self.where = {}                 # (root, a name its uses say) -> (function, a line that says it)
        for root, keys in self.members.items():
            senses = collections.Counter()
            for key in keys:
                place = self.places[key]
                for said, times in place.senses.items():
                    senses[normal(said)] += times
                    self.where.setdefault((root, normal(said)), place.where.get(said))
                if key in extra and not place.senses:
                    senses[normal(extra[key])] += max(place.uses, 1)
                    self.where.setdefault((root, normal(extra[key])), place.where.get(""))
                # (a variable named by the game, not after a register, says its name where it uses the value)
                if key[0] == "w" and place.uses and not place.candidate and place.variable \
                        and not register_like(place.variable) and nice(place.variable):
                    senses[normal(place.variable)] += place.uses
                    self.where.setdefault((root, normal(place.variable)), place.where.get(""))
            own[root] = {said: times for said, times in senses.items() if said and not register_like(said)}
        self.own = own
        # (a chain that values made in two routines or more come into, through `return G(...)` of a routine that hands
        # back what one of several routines made, is not one value; where one of those it makes says nothing (the BC an
        # animation command hands back is the palette's place for asJD_ChgPalette, and what came in for the others),
        # it says nothing to the chains up or down, and stays conflicting)
        # (and one that takes what two different routines hand back, a variable that holds a rank from GetRankGoalTime
        # one way and a sprite's entry from AddSpriteObject the other, names itself by its own uses only, and hands no
        # name up or down: the chains through it are cut)
        self.mixed, self.cut = set(), set()
        for root, keys in self.members.items():
            makers = [key for key in keys if key[0] == "w" and self.places[key].defs]
            if len({key[1] for key in makers}) >= 2 \
                    and any(not self.places[key].senses and key not in extra for key in makers):
                self.mixed.add(root)
            callees = collections.defaultdict(list)     # a routine whose result the chain takes -> whether it says
            for key in keys:
                if key[0] == "res":
                    callee = self.callee_of[(key[1], key[2])]
                    out = ("o", callee, key[3])
                    callees[callee].append(out in self.places and bool(own.get(self.union.find(out))))
            if len(callees) >= 2 and not all(all(said) for said in callees.values()):
                self.cut.add(root)
            # (and so does a routine's value that is a parameter it wrote into, GetCurrentLevel's `wa0 = (wa0 &
            # 0xFF00u) | CurLevel;`: through it, what one caller hands in would name what another takes back)
            if any(key[0] == "o" for key in keys) and any(
                    key[0] == "w" and self.places[key].defs and key[1] in self.webs
                    and self.webs[key[1]].entry.get(key[2][0]) == key[2] for key in keys):
                self.cut.add(root)
        # (a web that takes a routine's value computed from the web's own, `xwa0 = GetCurrentLevel(xwa0, ...)` after
        # `xwa0` held the routine AddObjToGblList handed back, holds two values: it says nothing to the chains, and its
        # own name is not decided here)
        for target, callee, reading in self.rewrites:
            if not any((at, "") in self.passes.get(callee, ()) for at in reading):
                self.mixed.add(self.union.find(target))
        # (and so does one that holds what its function was handed and what a routine it calls hands back without
        # being given it: r0C_Best_TimeRw's DE, the trial mode on entry and the last character's code PrintText hands
        # back in its loop; a routine given the value, a cursor it moves on, hands back the same thing)
        for root, keys in self.members.items():
            if not any(key[0] == "w" and key[1] in self.webs and self.webs[key[1]].entry.get(key[2][0]) == key[2]
                       for key in keys):
                continue
            for key in keys:
                if key[0] == "res":
                    callee = self.callee_of[(key[1], key[2])]
                    given = {other[3] for other in keys if other[0] == "a" and other[1:3] == key[1:3]}
                    if not given:
                        self.mixed.add(root)
                        break
        # (and one whose value a routine is given and hands back as something else, by what that routine's own uses
        # say of each: Top5_KeepRanks' DE, the trial mode CompareRankTime takes and the byte of a time it hands back;
        # a cursor a routine moves on is a cursor both ways)
        for root, keys in self.members.items():
            if root in self.mixed:
                continue
            for key in keys:
                if key[0] != "res":
                    continue
                callee = self.callee_of[(key[1], key[2])]
                out = ("o", callee, key[3])
                said_out = set(own.get(self.union.find(out), ())) if out in self.places else set()
                webs = self.webs.get(callee)
                if not said_out or webs is None:
                    continue
                for other in keys:
                    if other[0] != "a" or other[1:3] != key[1:3] or (other[3], key[3]) in self.passes.get(callee, ()):
                        continue
                    entry = webs.entry.get(program.functions[callee].params[other[3]][2])
                    said_in = set(own.get(self.union.find(("w", callee, entry)), ())) \
                        if entry is not None and ("w", callee, entry) in self.places else set()
                    if said_in and not said_in & said_out:
                        self.mixed.add(root)
                        break
                if root in self.mixed:
                    break
        self.cut |= self.mixed
        # down: the callee's parameter an argument is at, the callee's member a taken member is; up: the reverse
        down, up = collections.defaultdict(set), collections.defaultdict(set)
        for key in self.places:
            if key[0] == "a":
                callee = program.functions[self.callee_of[(key[1], key[2])]]
                webs = self.webs.get(callee.name)
                parameter = callee.params[key[3]][2]
                entry = webs.entry.get(parameter) if webs is not None else None
                if entry is not None and ("w", callee.name, entry) in self.places:
                    low, high = self.union.find(("w", callee.name, entry)), self.union.find(key)
                    if low in self.cut or high in self.cut:
                        continue
                    down[high].add(low)
                    up[low].add(high)
            elif key[0] == "res":
                callee = self.callee_of[(key[1], key[2])]
                if ("o", callee, key[3]) in self.places:
                    low, high = self.union.find(("o", callee, key[3])), self.union.find(key)
                    if low in self.cut or high in self.cut:
                        continue
                    down[high].add(low)
                    up[low].add(high)
        self.down, self.up = down, up
        # (what the value's own uses and the routines below it say decides; only where they say nothing, what the
        # routines above it say: the nearest uses name a value, as the routine that gets it calls it)
        # (the closures carry the roots whose own uses say something, so that each use counts once however many ways
        # lead to it; the names are then counted as use_names counts its votes)
        start = {root: frozenset([root]) for root, senses in own.items() if senses and root not in self.mixed}
        below = self.closure(start, down, {})
        above = self.closure(below, up, None)
        self.below = {root: self.count(found) for root, found in below.items()}
        # (a name from above, for a value two calls or more hand down, needs two of them that say it, as use_names
        # takes a name from the callers: one caller's word is not what the others hand down; CopyTileMapBlk2's
        # destination was a sound's number, after the one caller whose BC had been PlaySound's)
        self.reached, self.from_above = {}, set()
        for root in self.members:
            if self.below.get(root):
                self.reached[root] = below.get(root)
            else:
                self.from_above.add(root)
                found = above.get(root, frozenset())
                self.reached[root] = found if len(found) >= 2 or len(self.up.get(root, ())) < 2 else frozenset()
        self.said = {root: self.count(self.reached[root]) for root in self.members}
        used = self.closure({root: any(self.places[key].uses for key in keys)
                             for root, keys in self.members.items()}, down, {}, boolean=True)
        self.used = self.closure(used, up, None, boolean=True)
        self.verdict = {}
        for root in self.members:
            senses = self.said[root]
            if root in self.mixed:
                self.verdict[root] = ("conflicting", None, collections.Counter(own[root]))
                continue
            if not senses:
                kind = "unsaid" if self.used.get(root) else "unused"
                self.verdict[root] = (kind, None, senses)
                continue
            # (use_names.Names.choose: the name said most, where it is said at least three times as often as the next)
            # (a name from above only where the callers' uses say one: each caller's word is about the value it
            # has, and Coll_AtkPlr's DE is a sprite's key to one caller and a position to Obj36_Flat)
            best = senses.most_common(2)
            if frozenset(senses) in self.hand:
                # (a line read by hand says it, before the counts)
                name = self.table[frozenset(senses)]
                self.verdict[root] = ("named", name, senses) if name != "-" else ("conflicting", None, senses)
            elif len(best) == 1 or best[0][1] >= 3 * best[1][1] and root not in self.from_above:
                self.verdict[root] = ("named", best[0][0], senses)
            elif self.table.get(frozenset(senses), "-") != "-":
                # (the names its uses say are one thing, by tools/chain_senses.txt: the name that says it)
                self.verdict[root] = ("named", self.table[frozenset(senses)], senses)
            else:
                self.verdict[root] = ("conflicting", None, senses)

    def roots_saying(self, root):
        """The roots whose own uses a root's verdict counted: (root, a name, where it is said) for each."""
        found = []
        for other in self.reached.get(root, ()):
            for said in self.own[other]:
                found.append((other, said, self.where.get((other, said))))
        return found

    def count(self, roots):
        """The names the roots' own uses say, a name that ends in another (coll_point_y, point_y) counted as that one:
        the shorter says what both are."""
        # (in the names' order, never the roots': a set of roots is in the order of the process's hashes, and the
        # generator gives the same C on every run; a name that ends in two others counts as the longer of them)
        found = collections.Counter()
        for root in roots:
            found.update(self.own[root])
        found = collections.Counter({name: found[name] for name in sorted(found)})
        for longer in sorted(found, key=lambda name: (-len(name), name)):
            if not found[longer]:
                continue
            shorter = [name for name in found if name != longer and longer.endswith("_" + name)]
            if shorter:
                found[min(shorter, key=lambda name: (-len(name), name))] += found[longer]
                found[longer] = 0
        return +found

    def closure(self, start, edges, base, boolean=False):
        """Each root's value with the values of the roots its edges reach (a fixpoint, by a work list: the call graph
        has loops)."""
        empty_value = False if boolean else frozenset()
        value = {root: (bool(found) if boolean else frozenset(found)) for root, found in start.items()}
        back = collections.defaultdict(set)
        for root, others in edges.items():
            for other in others:
                back[other].add(root)
        pending = collections.deque(self.members)
        waiting = set(pending)
        while pending:
            root = pending.popleft()
            waiting.discard(root)
            mine = value.get(root, empty_value)
            merged = mine
            for other in edges.get(root, ()):
                theirs = value.get(other, empty_value)
                merged = (merged or theirs) if boolean else merged | theirs
            if merged != mine:
                value[root] = merged
                for before in back.get(root, ()):
                    if before not in waiting:
                        waiting.add(before)
                        pending.append(before)
        return value

    def own_sense(self, key):
        """Whether a place says by itself what the value is."""
        place = self.places.get(key)
        return place is not None and bool(place.senses)

    def chain_of(self, function, key):
        """(the place, (kind, name, senses)) of a candidate web of use_names: function, (variable, root)."""
        webs = self.names.webs[function]
        nodes = webs.nodes.get(key)
        mine = self.webs.get(function)
        if mine is None:
            return None, None
        if nodes:
            found = mine.web_of.get(id(nodes[0]))
        else:
            found = mine.entry.get(key[0]) if webs.entry.get(key[0]) == key else None
        if found is None or ("w", function, found) not in self.places:
            return None, None
        place = ("w", function, found)
        return place, self.verdict.get(self.union.find(place))

    def report(self, path):
        """The census: each chain with a candidate in it, its verdict and its places, into path."""
        # (each chain's lines are made first and the chains put in the order of their text: a place's key holds the
        # address of its call's node, which is another on every run)
        blocks = []
        counts = collections.Counter()
        for root, keys in self.members.items():
            if not any(self.places[key].candidate for key in keys):
                continue
            kind, name, senses = self.verdict[root]
            counts[kind] += 1
            counts[kind + " places"] += sum(1 for key in keys if self.places[key].candidate)
            said = ", ".join(f"{s} {n}" for s, n in sorted(senses.items(), key=lambda item: (-item[1], item[0])))
            mine = ", ".join(f"{s} {n}" for s, n in sorted(self.own.get(root, {}).items()))
            head = f"{kind}{' ' + name if name else ''} (its own: {mine or '-'}; with the routines up and down: " \
                   f"{said or '-'})"
            body = []
            for key in keys:
                place = self.places[key]
                if key[0] == "w":
                    # (the line of the web's first write, not its root's, which the order of a set picks)
                    webs = self.webs.get(key[1])
                    first = webs.first.get(key[2], key[2][1][1]) if webs is not None else key[2][1][1]
                    text = f"{key[1]}:{key[2][0]}@{first}"
                elif key[0] == "o":
                    text = f"{key[1]} hands back .{key[2]}" if key[2] else f"{key[1]} returns it"
                elif key[0] == "a":
                    text = f"{key[1]}: argument {key[3] + 1} of {self.callee_of[(key[1], key[2])]}"
                else:
                    callee = self.callee_of[(key[1], key[2])]
                    text = f"{key[1]}: {callee}'s .{key[3]}" if key[3] else f"{key[1]}: {callee}'s value"
                role = "uses" if place.uses else "makes" if place.defs else "hands on"
                mark = "*" if place.candidate else " "
                sense = ",".join(sorted(place.senses))
                if key[0] in ("w", "o") or place.uses or place.senses:
                    body.append(f"  {mark} {text:56} {role}{' [' + sense + ']' if sense else ''}")
            blocks.append((("named", "conflicting", "unsaid", "unused").index(kind), -len(keys), head, sorted(body)))
        lines = []
        for number, (_, _, head, body) in enumerate(sorted(blocks), 1):
            lines.append(f"chain {number}: {head}")
            lines.extend(body)
        number = len(blocks)
        head = [f"# chains with a value of a register's name: {number}; "
                + "; ".join(f"{kind} {counts[kind]} ({counts[kind + ' places']} places)"
                            for kind in ("named", "conflicting", "unsaid", "unused"))]
        path.write_text("\n".join(head + lines) + "\n", encoding="utf-8", newline="\n")
        return counts
