#!/usr/bin/env python3
"""local_names.py - the table of names for the values no rule of tools/use_names.py names (batch 17).

    Name:        local_names.py
    Description: makes the tasks the local worker names the remaining values from (dump), checks each answer (check),
                 and writes the table tools/local_names.txt from the checked answers (merge)
    Version:     0.4.2
    Created:     15-12-2026
    Modified:    18-12-2026
    Author:      Sebastian Toyos

The table has a line for each value named: `FUNCTION VARIABLE@K NAME FINGERPRINT`. K is which of the variable's values it
is (a register holds different things along a function: xwa0@1, xwa0@2, in the order of their first write, a
parameter's entry first), and the fingerprint is a hash of what the value's lines say that no pass of the names changes
(the functions, globals, macros and fields on them). tools/use_names.py applies the table after its rules: a line whose
function, variable or lines are no longer the ones it was named from is left out (local_names_left_out.txt in the
output), and the generation goes on with the register's name, so a change of the passes before it, or a variable they
join or split, costs names and never a wrong one.

Round 9: a fingerprint that starts with `!` is a line read by hand: use_names.py applies it before
its rules, and its name `-` keeps the value unnamed; dump asks nothing of those values, and merge keeps them. Round 10:
`-` with `=` before the fingerprint is a value whose name from the rules' tiers c or w (a callee's parameter, the
callers' arguments) the check refuses: merge writes those, and use_names.py 0.4.2 keeps the value unnamed as for `!`. A value
only carried through (handed on, never read) gets no name from the worker either: the rules say so.

    py -I tools/local_names.py dump OUT WORK         the tasks (WORK/tasks.jsonl) the worker names the values by
    py -I tools/local_names.py check ANSWER SPEC     the answer's names are fit (exit 0) or the reasons (exit 1)
    py -I tools/local_names.py merge OUT WORK        the table from WORK/answers/*.json, checked again against OUT
    py -I tools/local_names.py review OUT REPORT     the table's lines from the worker the check refuses now, to REPORT
    ... dump OUT WORK --only REPORT                   the tasks only for the functions of review's report
    ... dump|merge|review ... --final NAMED_OUT       the prototypes, callers' lines and callees' parameter names from a
                                                     named generation (round 7); the check needs it (round 10)

Round 10: the check of a name reads what the code does with that very value (evidence(), judged(); the rules are
described above judged()), no longer whether a word of the name is anywhere near the function. OUT is a generation
without the names (tools/gen_nonames.py), NAMED_OUT the one with them (build/decompiled). dump writes each value's
evidence into the task's spec, so the worker's check refuses a name the code does not say; merge judges again both the
answers and the table's own lines from the worker (not `!`), and leaves out what it refuses. tools/test_local_names.py
measures it against tools/names_labelled.tsv, the names rounds 8 to 10 found wrong or right.
"""

import collections
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import by_part  # noqa: E402
import use_names  # noqa: E402

TABLE = pathlib.Path(__file__).resolve().parent / "local_names.txt"
# names that say nothing about what a value is
FILLERS = {"value", "values", "val", "data", "temp", "tmp", "var", "variable", "result", "results", "ret", "retval",
           "reg", "register", "flag", "flags_value", "number", "num", "item", "thing", "stuff", "input", "output",
           "param", "parameter", "arg", "local", "foo", "bar", "baz", "unknown", "unused", "other", "misc", "state_value",
           "carry", "zero", "negative", "overflow", "half_carry", "subtract", "cpu", "word", "byte", "dword", "pointer",
           "address", "addr", "index", "count", "counter", "size", "length", "offset", "id", "key", "mode",
           "self", "self_ptr", "this", "ptr", "obj", "obj_ptr", "object", "object_ptr", "entity", "obj_ref", "object_ref"}
# (a few of those are fine when they say more: `index` alone is not a name; `tile_index` is)
RULES = """You name variables of C decompiled from the Neo Geo Pocket game Sonic Pocket Adventure.

In the function below some values are still named after a CPU register or flag (xwa0, xbc0, xix, xiy, carry, zero,
p_xwa0...). A register holds different things at different times, so in the text each such value is written
`variable@N`: xwa0@1 and xwa0@2 are two separate values of the register. For each one in the list at the end say what
the value IS in this function, with the name a game programmer would have written for it.

Rules:
- snake_case, 3 to 24 characters, from what the code does with the value: the field or global it is read from or stored
  to, the parameter of a called function that receives it (the prototypes are given), what the function's name and
  its comment say it does, what it is compared with.
- Never name a value after a register, a flag or the CPU (no xwa, bc, de, hl, ix, iy, carry, zero, no a0/w0/b0), and not
  with a word that says nothing (value, data, temp, result, flag, number, item, index, count, size, offset, id, key,
  mode alone). `tile_index`, `frame_count`, `hit_result` are fine: they say what it is.
- If the code does not show what the value is, answer null. A wrong name is worse than none.
- Two values of the function never share a name, and a name already used in the function is not used again.
- For a pointer parameter (p_xwa0@1) give the name of the value it points to, without the p_ (the tool adds it).
- A flag or a carry that holds the true/false a called function returned is named for what it tells: `is_visible`,
  `slot_found`, `hit`; one only passed on as the function's own result (`return carry;`) is named for what the function's
  name asks (`is_off_screen` for a function that checks if it is off the screen).

The values left for this list are the hard ones (round 7): most are only handed on, or come in as flags. For them:
- (round 9) A value only handed on, that this function never reads (only passed to a parameter of a function it
  calls, put into a field of what it returns, or given back to its caller unchanged), has no name of the game: answer
  null for it. The register is the machine's, not the game's, and a name taken from a callee or a caller was wrong
  as often as right (round 8: a sprite attribute became `ani_timer`). A value this function reads (compares,
  computes with, stores in a field or a global, uses as a pointer) is named as always.
- A flag a caller hands in from a comparison it made (zero, negative, overflow, carry, as parameters) is named for
  what it tells of that comparison, with a word of the function: `cond_equal` (zero), `cond_minus` (negative),
  `cond_overflow` (overflow), `cond_below` (carry); a flag a called function returns, for what it answers.
- A counter a loop counts up to a limit is named for what it waits for: `wait_loops`, `retry_count`.
- Answer null only where neither the code, the prototypes nor the callers' lines say anything about the value.

Round 8 adds two kinds of value to the list:
- A register's parts: qwa0, qbc0, qde0, qhl0, qix, qiy are the upper 16 bits of a 32-bit register (xwa0 ...), wa0, bc0,
  ix, iy its lower 16 bits, and a0, w0, c0, b0, e0, d0, l0, h0 (and qa0 ...) its bytes. Name the part for what it holds
  in the game, never for which part it is. A part only handed on has no name: answer null.
- A name that tells the machine's bookkeeping instead of the game: a value's half or byte (angle_lo, pos_y_hi,
  map_size_b0), what the code saved or backed up around a call (saved_pos_x, accel_high_backup_left), a temporary.
  Give it the name of what it is in the game: `angle_lo` that holds the angle is `angle` (or `obj_angle` when `angle`
  is taken); `saved_pos_x`, kept across a call and put back, is `start_pos_x` or `prev_pos_x`; of a 16.16 value
  (position, speed) whose two halves are joined again, the upper half is the whole pixels (`pos_y`) and the lower the
  fraction (`pos_y_frac`); the size argument cut in bytes is `map_width`, `map_height`.
- Never answer a name with hi, lo, high, low, upper, lower, half, whole, saved, save, backup, tmp, temp or b0..b3 as
  one of its words, and never a register's name: if only such a name fits, answer null. A part the C reads only as
  a half of a 32-bit value has no name of its own: answer null for it.

Examples (xix@1 is the first value of xix):
  `xix = (uint16_t)self->PosX; xiy = (uint16_t)(self->PosY + ...); xix = ConvertToScrPos(xix, ..., &xiy);`
      -> {"xix@1": "pos_x", "xiy@1": "pos_y"}
  `xwa0 = GetDeathMode(0u); if (xwa0 != 0u)` -> {"xwa0@1": "death_mode"}
  `xde0 = self->SprKey; ... AddSpriteObject(map, xde0, ...)` -> {"xde0@1": "spr_key"}
  `xbc0 = AdvanceRNG(); if ((uint8_t)xbc0 > 0xC0u)` -> {"xbc0@1": "random_roll"}

Round 10: each word of a name that says what the value is (not x, y, first, count, ptr...) has to come from what the
code does with that very value: a field or global it is read from or stored in, the parameter of a called function it
is handed to, the function whose result it is, what the callers hand in for a parameter. The function's comment may
add one word to a name whose other words come from those. A value that is the result of more than one function, or the
upper half of an address (ROUTINE(..) >> 16), has no name: answer null. If the uses of the value say x, do not call it
y.

Answer with one JSON object {"variable@N": "name or null", ...} that has every value of the list, and nothing else.
"""


def taboo_of(names):
    return sorted(names.taboo)


def render(names, function, marks):
    """The function as the worker is shown it: the values with a name written, the ones left as variable@N."""
    body, entry_new = use_names.rewrite(names, function, names.by_function.get(function.name, {}), marks)
    lines = names.program.files[function.file]
    head = lines[function.start]
    found = by_part.HEADER.match(head)
    params = found.group(3)
    for variable, new in entry_new.items():
        params = use_names.rename_word(params, variable, new)
    comment = []
    at = function.start - 1
    if at >= 0 and lines[at].rstrip().endswith("*/"):
        while at >= 0:
            comment.insert(0, lines[at])
            if lines[at].lstrip().startswith("/*"):
                break
            at -= 1
    return "\n".join(comment + [f"{found.group(1)}{function.name}({params})", "{"] + body + ["}"]), entry_new


# (round 7) a generation with the names, whose prototypes and callers' lines the tasks and the merge's vocabulary take
# instead of the output's own, where the callees' parameters are still registers too: `--final NAMED_OUT`
FINAL = {}


def load_final(path):
    """FINAL from a named generation: its prototypes by function, and the lines that call each function."""
    path = pathlib.Path(path)
    protos, calls = {}, {}
    # (round 10's merge: the prototypes as the names pass left them, names_protos.txt, whose parameters are in the places
    # of the generation without the names; program.h's, after carried.py and pairs.py, are not: a split parameter
    # moved every one after it a place, and the merge read each callee's next parameter's name)
    protos_file = path / "names_protos.txt" if (path / "names_protos.txt").exists() else path / "program.h"
    for line in protos_file.read_text(encoding="utf-8").splitlines():
        match = by_part.HEADER.match(line.rstrip(";")) if line.endswith(");") else None
        if match:
            protos[match.group(2)] = line
    call_re = re.compile(r"\b([A-Za-z_]\w*)\(")
    for c_file in sorted(path.glob("*.c")):
        current = None
        for line in c_file.read_text(encoding="ascii").splitlines():
            head = re.match(r"^\w[\w *]*?\b(\w+)\(.*\)$", line)
            if head and not line.startswith(("\t", " ")):
                current = head.group(1)
                continue
            if current and line.startswith("\t"):
                for name in set(call_re.findall(line)):
                    if name in protos and name != current:
                        calls.setdefault(name, []).append(f"{current}: {line.strip()}")
    FINAL.update(protos=protos, calls=calls)


def prototypes_of(names, function):
    called = set()
    for line in function.lines:
        for expr in line.exprs:
            for node in expr.walk():
                if node.kind == "call" and node.kids[0].kind == "id" and node.kids[0].op in names.program.functions \
                        and node.kids[0].op != function.name:
                    called.add(node.kids[0].op)
    if FINAL:
        return [FINAL["protos"][name] for name in sorted(called) if name in FINAL["protos"]][:30]
    found = []
    for line in names.program.header:
        match = by_part.HEADER.match(line.rstrip(";")) if line.endswith(");") else None
        if match and match.group(2) in called:
            found.append(line)
    return found[:30]


def callers_of(names, function, limit=4):
    if FINAL:
        return [line for line in FINAL["calls"].get(function.name, ())
                if not line.startswith(function.name + ":")][:limit]
    found = []
    for caller, node in names.callers.get(function.name, ()):
        if caller != function.name:
            found.append(f"{caller}: {node.src.strip()}")
        if len(found) >= limit:
            break
    return found


def dump(out, work, only=None):
    out, work = pathlib.Path(out), pathlib.Path(work)
    for sub in ("spec", "answers", "tasks"):
        (work / sub).mkdir(parents=True, exist_ok=True)
    names = use_names.Names(out)
    # (round 8) with the table's names: a value it names is shown by its name and not asked again, so the worker never
    # renames one (round 7 had to restore 333 such renames at the merge)
    names.run(table=names.load_table(TABLE), left_out=[])
    # (round 10) what the code says of each value, for the check of the worker's names: --final is needed for it
    evidences = evidence_all(names)
    (work / "taboo.json").write_text(json.dumps(taboo_of(names)), encoding="utf-8")
    (work / "rules.txt").write_text(RULES, encoding="utf-8", newline="\n")
    lines, sizes = [], []
    for function in names.program.functions.values():
        webs = names.webs.get(function.name)
        if webs is None or only is not None and function.name not in only:
            continue
        unnamed = [(variable, k, key) for variable, k, key in names.web_list(function)
                   if key not in names.by_function[function.name] and (function.name, *key) not in names.inlined
                   and (function.name, *key) not in names.blocked]
        if not unnamed:
            continue
        marks = {key: f"{variable}_AT_{k}" for variable, k, key in unnamed}
        text, _ = render(names, function, marks)
        text = text.replace("_AT_", "@")
        types = {f"{variable}@{k}": (function.types[variable][0], "param" if webs.entry.get(variable) == key else "local")
                 for variable, k, key in unnamed}
        listing = "\n".join(f"- {mark}: {kind}, a {role}" for mark, (kind, role) in types.items())
        protos = "\n".join(prototypes_of(names, function))
        callers = []
        if any(role == "param" for _, role in types.values()):
            callers = callers_of(names, function)
        prompt = f"Function `{function.name}`:\n\n{text}\n\n"
        if protos:
            prompt += f"Prototypes of the functions it calls:\n{protos}\n\n"
        if callers:
            prompt += "Lines of its callers (what they hand its parameters):\n" + "\n".join(callers) + "\n\n"
        prompt += f"Name these values:\n{listing}\n"
        spec = {"function": function.name, "marks": types,
                "existing": sorted(function.identifiers | {v for v in names.by_function[function.name].values()}),
                "base": sorted({variable for variable, _, _ in unnamed}),
                "comment": evidences[function.name]["comment"],
                "values": {mark: evidences[function.name]["values"][mark] for mark in types
                           if mark in evidences[function.name]["values"]}}
        (work / "spec" / f"{function.name}.json").write_text(json.dumps(spec), encoding="utf-8")
        sizes.append((len(prompt), function.name))
        task = {"id": function.name, "prompt": prompt, "out": str(work / "answers" / f"{function.name}.json"),
                "max_tokens": 1200,
                "check": f'py -I "{pathlib.Path(__file__).resolve()}" check "{{out}}" "{work / "spec" / (function.name + ".json")}"',
                "retries": 2}
        lines.append(json.dumps(task))
    (work / "tasks.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    sizes.sort()
    if not sizes:
        return f"{len(lines)} tasks: no function to ask"
    return f"{len(lines)} tasks, {sum(1 for _ in sizes)} functions; prompt sizes (chars): median {sizes[len(sizes) // 2][0]}, largest {sizes[-3:]}"


# a function named for the value it computes or fetches
GETTER = re.compile(r"(?:^|_)(?:Get|Calc|Convert|Read|Find|Count|Check|Chk)[A-Z0-9]|Lookup|(?:^|_)Rng|RNG")


def param_names(prototype):
    """The parameters' names of a prototype line, in order."""
    found = by_part.HEADER.match(prototype.strip().rstrip(";"))
    if not found or found.group(3).strip() in ("", "void"):
        return []
    found = [re.findall(r"\w+", part)[-1] for part in found.group(3).split(",") if re.findall(r"\w+", part)]
    # (program.h declares a function that hands back a structure with the pointer it is written through first)
    return found[1:] if found[:1] == ["result_out"] else found


def comment_of(names, function):
    lines = names.program.files[function.file]
    comment, at = [], function.start - 1
    if at >= 0 and lines[at].rstrip().endswith("*/"):
        while at >= 0:
            comment.insert(0, lines[at].strip())
            if lines[at].lstrip().startswith("/*"):
                break
            at -= 1
    return " ".join(comment)


def climb(node, parents):
    """The node a value's occurrence is a part of, past its parentheses and casts: (that node, the child under it)."""
    up = node
    while parents.get(id(up)) is not None and parents[id(up)].kind in ("paren", "cast"):
        up = parents[id(up)]
    return parents.get(id(up)), up


def evidence(names, function):
    """(round 10) What each value of a function's candidates is said to be by the code, for the check of a name: its
    type and width, whether it is a parameter, whether it only carries a register through (option C), whether the C reads
    it only as the upper half of a 32-bit value, the lines it is on (the candidates written VARIABLE@K, so no name given
    by this pass or the table counts as evidence), the callees' parameters it is handed to (by their names in the named
    generation, --final), the fields and globals it comes from or goes to, the names its uses vote for (use_names'
    tiers), the lines of the callers for a parameter, and the function's own name and comment."""
    webs = names.webs[function.name]
    listed = names.web_list(function)
    marks = {key: f"{variable}_AT_{k}" for variable, k, key in listed if (function.name, *key) not in names.inlined}
    body, _ = use_names.rewrite(names, function, {}, marks)
    body = [line.replace("_AT_", "@") for line in body]
    votes = names.votes(function)
    uses = {key: {"args": set(), "fields": set(), "reads": 0, "joins": 0, "shifts": 0, "writes": 0, "halves": 0,
                  "handed": 0, "half_args": collections.Counter()}
            for _, _, key in listed}
    for line in function.lines:
        for expr in line.exprs:
            parents = {}
            for node, parent in use_names.walk_parents(expr):
                parents[id(node)] = parent
            for node in expr.walk():
                key = webs.web_of.get(id(node))
                if key is None or key not in uses:
                    continue
                use = uses[key]
                parent, up = climb(node, parents)
                if parent is not None and parent.kind == "unary" and parent.op in ("&", "*"):
                    parent, up = climb(parent, parents)
                if parent is not None and parent.kind == "assign" and parent.kids[0].bare() is up.bare() \
                        and parent.op == "=":
                    use["writes"] += 1
                    right = use_names.strip(parent.kids[1])
                    if right.kind == "member" or right.kind == "id" and right.op in names.globals:
                        label = names.label(function, right)
                        if label:
                            use["fields"].add(label)
                    continue
                use["reads"] += 1
                if parent is None:
                    use["handed"] += 1          # (given back as it is: `return v;`)
                    continue
                if parent.kind == "list":
                    use["halves"] += 1          # (handed back in a field of the result, as the register it is)
                    use["handed"] += 1
                if parent.kind == "call" and up in parent.kids[1:] and parent.kids[0].kind == "id":
                    use["handed"] += 1
                    callee, at = parent.kids[0].op, parent.kids.index(up) - 1
                    use["args"].add((callee, at))
                    target = names.program.functions.get(callee)
                    if target is not None and at < len(target.params) and upper_half(target.params[at][2]):
                        use["halves"] += 1      # (handed to the upper half of the callee's register)
                        use["half_args"][f"{callee}#{at}"] += 1
                elif parent.kind == "assign" and parent.op == "=" and parent.kids[1] is up:
                    target = use_names.strip(parent.kids[0])
                    if target.kind == "member" or target.kind == "id" and target.op in names.globals:
                        label = names.label(function, target)
                        if label:
                            use["fields"].add(label)
                elif parent.kind == "binary" and parent.op == "<<" and parent.kids[0] is up \
                        and parent.kids[1].bare().kind == "num" and by_part.const_value(parent.kids[1]) == 16:
                    use["joins"] += 1
                    use["halves"] += 1
                elif parent.kind == "binary" and parent.op == ">>" and parent.kids[0] is up \
                        and parent.kids[1].bare().kind == "num" and by_part.const_value(parent.kids[1]) == 16:
                    use["shifts"] += 1
                    use["halves"] += 1
    protos = FINAL.get("protos", {})
    head_params = [name for _, _, name in function.params]
    # the functions each value is the result of: `v = F(...)`, `v = f_result.field` (the structure F hands back), and
    # through the writer's split32 (`split32 = F(...); v = split32 >> 16;`)
    results = collections.defaultdict(set)
    last_split = None
    for line in body:
        text = line.strip()
        source = re.match(r"^([\w@]+) = (?:\([\w ]+\))?(?:([A-Za-z_]\w*)\(|([a-z_]\w*)\.\w+;|(split32)\b)", text)
        if not source:
            continue
        target, called, struct, split = source.groups()
        callee = called
        if struct:
            # (a structure handed back: what each of its fields is, the callee's own name does not say, but for a
            # function named for the value it computes or fetches (Get, Calc, Convert, Lookup, Read, Find, Count,
            # Check: ConvertToScrPos, DoSineLookup), not for what it does (PlaySound); use_names' votes give the name
            # the callee's value in that field has, below)
            kind = function.types.get(struct, ("",))[0]
            callee = kind[len("struct "):-len("_Result")] if kind.startswith("struct ") and kind.endswith("_Result") \
                else None
            if callee and not GETTER.search(callee):
                callee = None
        if split:
            callee = last_split
        if callee and callee not in names.program.functions and callee not in protos:
            callee = None
        if target == "split32":
            last_split = callee
        elif callee:
            results[target].add(callee)
    found = {}
    for variable, k, key in listed:
        mark = f"{variable}@{k}"
        use = uses[key]
        args = []
        for callee, at in sorted(use["args"]):
            final = param_names(protos[callee]) if callee in protos else []
            target = names.program.functions.get(callee)
            own = target.params[at][2] if target is not None and at < len(target.params) else None
            # where the callee's parameter got the name it has in the named generation: its own uses (g, a, s), a
            # line read by hand (t!), or only the worker's table (t) or other values' names (c, w)
            tier = None
            if own is not None and names.webs.get(callee) is not None and own in names.webs[callee].entry:
                tier = names.how.get((callee, *names.webs[callee].entry[own]), (None,))[0]
            args.append([callee, at, final[at] if at < len(final) else None, own, tier])
        role = "param" if webs.entry.get(variable) == key else "local"
        index = head_params.index(variable) if role == "param" and variable in head_params else None
        callers = []
        if role == "param" and variable in head_params:
            at = head_params.index(variable)
            for caller, call in names.callers.get(function.name, ())[:12]:
                if caller != function.name and at < len(call.kids) - 1:
                    callers.append([caller, call.kids[at + 1].text()])
        found[mark] = {
            "mark": mark, "index": index, "type": function.types.get(variable, ("?", 0))[0], "depth": function.types.get(variable, ("?", 0))[1],
            "role": role, "carried": (function.name, *key) in names.carried,
            "inlined": (function.name, *key) in names.inlined,
            "name": names.by_function[function.name].get(key),
            "how": names.how.get((function.name, *key), ("", ()))[0],
            "fingerprint": names.fingerprint(function, key),
            "lines": [line.strip() for line in body if re.search(r"(?<![\w@])" + re.escape(mark) + r"(?![\w])", line)][:40],
            "args": args, "fields": sorted(use["fields"]), "callers": callers, "results": sorted(results.get(mark, ())),
            "reads": use["reads"], "handed": use["handed"], "writes": use["writes"], "joins": use["joins"], "shifts": use["shifts"],
            "halves": use["halves"], "half_args": dict(use["half_args"]),
            "returned": function.name if GETTER.search(function.name) and any(
                re.match(r"^return " + re.escape(mark) + r";", line.strip()) for line in body) else None,
            "result_names": sorted([name, source[1]] for name, sources in votes.get(key, ({}, {}))[1].items()
                                   if name != use_names.UNSAID for source in sources if source[0] in ("result", "field")),
            "votes": {tier: sorted(name for name in counter if name != use_names.UNSAID)
                      for tier, counter in votes.get(key, ({}, {}))[0].items() if counter},
        }
    return {"function": function.name, "comment": comment_of(names, function), "values": found}


def trust(evidences, rounds=10):
    """(round 10) Marks the callees' parameters whose name in the named generation passes the check in their own
    function by their own evidence: a chain counts as evidence only through a name that does. Again until nothing
    changes, so a chain whose last callee's use says what the value is (DrawBodyBox's angle, handed on to the function
    that turns the box) is evidence all the way up, and one that says it nowhere is evidence nowhere. Each argument of
    each value gets a sixth element, True or False. evidences: {function: evidence(...)}."""
    trusted, named = None, None
    for _ in range(rounds):
        now_trusted, now_named = set(), set()
        for function, info in evidences.items():
            if not isinstance(info, dict) or "values" not in info:
                continue
            for mark, value in info["values"].items():
                name = value.get("name")
                if not name:
                    continue
                # (round 10's merge: a name the rules lent the value, from a chain, its callees or its callers, is no
                # evidence for another value even where it passes the check here: sprite_flags for asJ4_SprFlgPos's
                # DE passed on the chain's spr_key that as_AddSprFlgPos hands back; LENT_NOT_EVIDENCE)
                if "lent" in R10M and value.get("how") in RULE_TIERS:
                    continue
                good = value.get("how") in ("g", "a", "s", "t!") or not judged(name.removeprefix("p_"), value, info)
                if good:
                    now_named.add((function, name))
                    if value["role"] == "param" and value.get("index") is not None:
                        now_trusted.add((function, value["index"]))
        for function, info in evidences.items():
            if not isinstance(info, dict) or "values" not in info:
                continue
            for value in info["values"].values():
                value["args"] = [arg[:5] + [(arg[0], arg[1]) in now_trusted] for arg in value["args"]]
                value["result_names"] = [pair[:2] + [(pair[1], pair[0]) in now_named]
                                         for pair in value.get("result_names", ())]
        if (now_trusted, now_named) == (trusted, named):
            break
        trusted, named = now_trusted, now_named
    return len(trusted)


# ---- (round 10) the check of a name against what the code says of the value ----
#
# Round 9's merge measured nothing: the check looked at the name alone (snake_case, no register, no filler), and the
# merge took a name if any word of it was anywhere in the function, its callees' prototypes or its callers. Against
# the names rounds 8 and 9 found wrong (tools/names_labelled.tsv) it let 290 of 309 through: a sound's volume named
# `boss4_self` in Boss4_ChargeSnd passed for the "boss" of the function's own name. A name now has to be said by what
# the code does with that very value:
#   use:      a word of the name that says what the value is comes from one of its own uses: the field or global it
#             is read from or put in, the parameter of the callee it is handed to (by its name in the named generation:
#             the chain), the function it is the result of, what its callers hand in (for a parameter), the names
#             use_names' rules give it from those (tiers g, a, s, c);
#   invented: no word of it is from nowhere: each is in those uses, on the value's own lines or in the function's name;
#             the function's comment may give one word more (gold_mark_x where the uses say mark and x), never more:
#             with the comment free, 10 of the names known wrong passed (rank_for_palette, chr_speed...);
#   several:  a value that is the result of two functions, or the upper half of an address (ROUTINE(..) >> 16), has
#             no name; a name that says y where every use says x (or x for y) is wrong;
#   width:    a value of 8 bits is no pointer or address, a flag (carry, zero...) holds a yes or a no and is named so,
#             and the upper half of a register (qbc0, angle_hi) the C reads only as a half has no name;
#   register: no register in it (problems(), as before).
# The words are compared through the game's abbreviations (pos for position, spr for sprite...), plural or not.

# words that say where or which, not what: they never ground a name alone
MODIFIERS = {"x", "y", "z", "dx", "dy", "is", "has", "can", "was", "new", "old", "cur", "next", "prev", "first", "last",
             "second", "third", "fourth", "start", "end", "begin", "left", "right", "up", "down", "top", "bottom",
             "front", "back", "in", "out", "of", "to", "at", "by", "for", "and", "or", "not", "on", "off", "max", "min",
             "the", "a", "an", "this", "that", "its", "own", "other", "all", "each", "per", "lo", "hi", "base", "init",
             "initial", "final", "target", "src", "dest", "dst", "orig", "cond", "now", "then", "before", "after",
             "inner", "outer", "middle", "center", "mid", "half", "full", "raw", "abs", "signed", "unsigned", "neg",
             "pos2", "alt", "main", "sub", "extra", "real", "actual", "current", "previous", "into", "from", "with"}
# words that say what kind of thing, not which: a name of these and modifiers alone grounds by them
KINDS = {"count", "index", "num", "number", "total", "flag", "flags", "mask", "ptr", "pointer", "addr", "address",
         "value", "val", "id", "no", "offset", "size", "length", "len", "step", "data", "info", "arg", "param",
         "ret", "result", "frac", "delta", "diff", "amount", "entry", "kind", "type", "mode", "state", "slot", "code",
         "key", "ref", "byte", "word", "bits", "bit", "table", "list", "limit", "dist", "distance", "temp", "copy",
         "new", "item", "status", "check", "test", "loop", "loops"}
# the game's abbreviations: each word is compared by its short form
ABBREVIATIONS = {
    "position": "pos", "sprite": "spr", "object": "obj", "objects": "obj", "animation": "ani", "anim": "ani",
    "animate": "ani", "animated": "ani", "animating": "ani", "palette": "pal", "sound": "snd", "player": "plr",
    "character": "chr", "char": "chr", "collision": "coll", "collide": "coll", "screen": "scr", "scrn": "scr",
    "cursor": "cur", "counter": "count", "cnt": "count", "idx": "index", "tbl": "table", "pointer": "ptr",
    "address": "addr", "random": "rng", "rand": "rng", "speed": "spd", "direction": "dir", "button": "btn",
    "buttons": "btn", "background": "bg", "foreground": "fg", "timer": "tmr", "time": "tmr", "distance": "dist",
    "level": "lvl", "graphics": "gfx", "message": "msg", "buffer": "buf", "length": "len", "width": "w",
    "height": "h", "number": "num", "frame": "frm", "frames": "frm", "command": "cmd",
    "parameter": "param", "attribute": "attr", "attributes": "attr", "rectangle": "rect", "previous": "prev",
    "current": "cur", "source": "src", "destination": "dest", "dst": "dest", "maximum": "max", "minimum": "min",
    "horizontal": "horiz", "vertical": "vert", "acceleration": "accel", "velocity": "spd", "count": "count",
    "results": "result", "value": "val", "temporary": "temp", "tmp": "temp", "init": "init", "initial": "init",
    "boss": "boss", "hitbox": "hb", "hitboxes": "hb", "explosion": "explode", "explode": "explode", "jump": "jump", "jumps": "jump",
}
EVIDENCE_TIERS = ("g", "a", "s")
HANDED_RULE = False
# (round 10's merge) the names the rules give from the callees, the callers or a chain, judged by merge like the
# worker's; a refused one becomes a `=` block (the value keeps its register's name)
RULE_TIERS = ("c", "w", "h")
STRICT_RULES = True
STRICT_ROUNDS = 6
# (round 10's merge) the rules the merge's sample of 100 asked for, by its wrong names' patterns: names lent by the rules
# are no evidence (lent), the axes and the fraction said by the value (axis), a register handed to callees as things
# with no word in common has no one name (multi), a yes-or-no name for a value wider than a flag (pred), the words of
# order, side and age said by the value or its function (side: written and measured, and left off: it refused 16 of the
# names read and kept, first_shot, left_angle, prev_row, and one of the sample's 9 wrong)
R10M = {"lent", "axis", "multi", "pred"}
AXIS_WORDS = {"x", "y", "z", "dx", "dy", "frac"}
SIDE_WORDS = {"left", "right", "top", "bottom", "next", "prev", "previous", "new", "old", "alt", "first", "second",
              "third", "fourth", "last"}
PREDICATE_WORDS = {"is", "has", "can", "was", "did", "should"}
# how many words of a name its uses must say for the function's comment to give it one more
COMMENT_NEEDS = 1
# the tiers of a callee's parameter whose name in the named generation is evidence for what is handed to it
TRUSTED_TIERS = ("g", "a", "s", "t!", "w")
# a name the C shows for a pointer or an address: never a value of 8 bits
POINTER_WORDS = {"ptr", "addr", "pointer", "address", "obj", "object", "self", "base"}
# what a flag holding a yes or no is not named for
QUANTITY_WORDS = {"pos", "spd", "speed", "x", "y", "angle", "count", "tmr", "timer", "addr", "ptr", "index", "offset",
                  "size", "len", "dist", "num", "id", "val", "frm", "pal", "spr", "obj"}


# what a name ending in one of these says the value is: a number or a code, not a pointer
VALUE_WORDS = {"val", "value", "cmd", "cond", "flag", "flags", "count", "num", "number", "byte", "word", "id", "code",
               "type", "mode", "state", "index", "result"}


def canon(word):
    word = word.lower()
    word = ABBREVIATIONS.get(word, word)
    if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
        word = ABBREVIATIONS.get(word[:-1], word[:-1])
    return word


def name_words(name):
    """The words of a name, as compared: split at _ and at digits, each in its short form."""
    return [canon(word) for word in re.findall(r"[a-z]+", name)]


# an identifier that is a register, a flag, a part of one or a writer's temporary: no evidence of what a value is
NO_EVIDENCE = re.compile(r"^(?:p_)?(?:[xq]?(?:wa|bc|de|hl)\d|[xq]?i[xyz]|q?[wabcdehl]\d|[abcdehlw]\d|(?:wa|bc|de|hl)\d?|"
                         r"i[xyz]|carry|zero|negative|overflow|split\d+|ignored\w*|passed\d*|unread\d*|stack\w*|t\d+|"
                         r"\w+_result|result_out|ret|(?:u?int\d+|uint\d+)_t|ngp_\w+|ref_read\d+|ram_\w+|rom_\w+)(?:_\d+|@\d+)?$")


def identifier_words(text):
    """The short forms of the words of the identifiers in a text that can say what a value is: CamelCase and snake_case
    split, registers, temporaries and the C's own words left out."""
    found = set()
    # (not the numbers' letters, 0xFF00u, nor the C's types, struct DrawBodyBox_Result, (uint16_t))
    text = re.sub(r"\b(?:0x[0-9A-Fa-f]+|\d+)[uUlL]*\b|\bstruct\s+\w+|\bunion\s+\w+", " ", text)
    for identifier in re.findall(r"[A-Za-z_][A-Za-z0-9_]*(?:@\d+)?", text):
        if "@" in identifier or NO_EVIDENCE.match(identifier) or identifier in use_names.KEYWORDS:
            continue
        for word in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", identifier.replace("_", " ")):
            found.add(canon(word))
    found.discard("")
    return found


def said_by(word, vocabulary):
    """Whether a word of a name is one the evidence says: the same short form, or one starts the other (3 letters at
    least of the name's word, 4 of the evidence's)."""
    if word in vocabulary:
        return True
    return any(len(word) >= 3 and seen.startswith(word) or len(seen) >= 4 and word.startswith(seen) for seen in vocabulary)


def macros_of(text, value):
    """The macros in a text that read the RAM, the ROM or a table with the value: TABLE32(SlotReelStrips, i@1)."""
    found = []
    for start in re.finditer(r"\b[A-Z][A-Z0-9_]*\s*\(", text):
        depth, at = 0, start.end() - 1
        while at < len(text):
            depth += {"(": 1, ")": -1}.get(text[at], 0)
            if depth == 0:
                break
            at += 1
        if value and re.search(rf"(?<![\w@]){re.escape(value)}(?!\w)", text[start.start():at + 1]):
            found.append(text[start.start():at + 1])
    return found


def without_calls(text, value=None):
    """The text with every call taken out, its arguments too; a macro that reads the RAM, the ROM or a table
    (ROUTINE, TABLE32, ROM_AT8, PICCELL: in capitals) is no call, and of a write to the hardware or the memory
    (ngp_write8(VDPPlane2_PosY, v)) the place written stays; so does a macro inside a call's arguments that reads
    with the value (ref_read8(TABLE32(SlotReelStrips, i@1)) reads SlotReelStrips at i@1)."""
    text = re.sub(r"\b(?:ngp|spa|ref)_write\d+\s*\(\s*([A-Za-z_]\w*)\s*,", r"\1 = (", text)
    while True:
        found = re.search(r"\b(?![A-Z][A-Z0-9_]*\s*\()[A-Za-z_]\w*\s*\(", text)
        if not found:
            return text
        depth, at = 0, found.end() - 1
        while at < len(text):
            depth += {"(": 1, ")": -1}.get(text[at], 0)
            if depth == 0:
                break
            at += 1
        # (a macro inside the call's arguments stays: ref_read8(TABLE32(Obj4E_Strips, i)) reads Obj4E_Strips)
        kept = macros_of(text[found.end():at], value)
        text = text[:found.start()] + " " + " ".join(kept) + " " + text[at + 1:]


def stems(line):
    """The stems of the bookkeeping names on a line (saved_path_data_lo@1 is path_data): what by_part named the
    register's copy for."""
    found = []
    for variable in re.findall(r"([a-z]\w*)@\d+", line):
        if use_names.BOOKKEEPING_NAME.match(variable) and use_names.stem(variable):
            found.append(use_names.stem(variable))
    return " ".join(found)


def partners(line, value=None):
    """What a line puts a value together with, outside the calls on it (whose arguments say what the call does): the
    fields (by their own name, not the path to them: `self->Boss5.BaseY` is BaseY), globals and tables."""
    text = without_calls(line, value)
    text = re.sub(r"[A-Za-z_]\w*\s*(?:->|\.)(?=\s*[A-Za-z_])", " ", text)
    return text


def own_evidence(info):
    """The words the value's own uses say (see above)."""
    found = set()
    for field in info["fields"]:
        found |= identifier_words(field)
    for callee, _, final, own, tier, *rest in info["args"]:
        # (the callee's parameter by its own name, and by the name the generation gives it where its own uses or a
        # hand gave it: a name the worker's table or the other values lent it is no evidence, as round 9 found, the
        # names going round a chain of callers and callees)
        trusted = tier in TRUSTED_TIERS or bool(rest and rest[0])
        for parameter in (final if trusted else None, own):
            if parameter:
                found |= identifier_words(parameter)
    for tier in EVIDENCE_TIERS:
        for name in info["votes"].get(tier, ()):
            found |= identifier_words(name)
    for callee in info.get("results", ()):
        found |= identifier_words(callee)
    if info.get("returned"):
        # (a value the function hands back as its own result is what the function's name says it gets: GetLevelTileXY)
        found |= identifier_words(info["returned"])
    for name, callee, *rest in info.get("result_names", ()):
        # (the name the callee's value has where it hands it back: evidence where it passes the check there)
        if rest and rest[0]:
            found |= identifier_words(name)
    # the fields, globals, tables and macros on the value's own lines (what it is compared with, added to, indexes):
    # not the functions called there, which say what the call does, not what each argument is
    for line in info["lines"]:
        found |= identifier_words(partners(line, info["mark"])) | identifier_words(stems(without_calls(line)))
    # (what the callers hand in, where two of them say it)
    said = collections.Counter(word for _, argument in info["callers"] for word in identifier_words(argument))
    found |= {word for word, times in said.items() if times >= 2}
    return found


def upper_half(variable):
    return bool(re.match(r"^(?:q(?:wa|bc|de|hl)\d|qi[xyz]|q[abcdehlw]\d)(?:_\d+)?$", variable)
                or re.search(r"(?:^|_)(?:hi|high|b[123])(?:_\d+)?$", variable))


def named_part(parameter):
    """A callee's parameter named for what it is, with the half it takes (pos_x_hi: the whole pixels of pos_x)."""
    left = re.sub(r"(?:^|_)(?:hi|lo|high|low|b[0-3]|in)(?=_|$)", "", re.sub(r"_\d+$", "", parameter)).strip("_")
    return len(left) >= 3 and not use_names.EMPTY_NAME.match(left) and not use_names.REGISTER_NAME.match(left)


def halves(info):
    """How many reads of a value read it only as a half: joined into 32 bits, cut with >> 16, handed back in a field of
    the result, or handed to the upper half of a callee's register; a half handed to a parameter that by_part named
    for what it is (the callee reads it as that: the whole pixels of a position, pos_x_hi) is read as that."""
    count = info.get("halves", info["joins"] + info["shifts"])
    for callee, at, final, own, tier, *rest in info["args"]:
        if own and named_part(own):
            count -= info.get("half_args", {}).get(f"{callee}#{at}", 0)
    return count


def judged(name, info, function_info):
    """(round 10) What is wrong with a name for a value by what the code says of it (the rules above), [] if nothing."""
    found = []
    words = name_words(name)
    meaning = [word for word in words if word not in MODIFIERS and word not in KINDS and len(word) >= 2]
    own = own_evidence(info)
    around = own | identifier_words(" ".join(info["lines"])) | identifier_words(function_info["function"])
    comment = identifier_words(function_info.get("comment", ""))
    variable = info["mark"].split("@")[0]
    if info["reads"] == 0:
        found.append(f"'{name}': the function never reads this value (it is only written): it has no name of its own")
    elif info.get("carried"):
        found.append(f"'{name}': the value only carries a register through (pass_through.py): it has no name")
    elif HANDED_RULE and info.get("handed", 0) >= info["reads"]:
        found.append(f"'{name}': the function only hands the value on (to a callee, in its result): it has no name "
                     f"of its own (round 9's rule)")
    elif upper_half(variable) and any(re.search(rf"(?<![\w@]){re.escape(info['mark'])}\s*=\s*(?:\(\w+\)\s*)?"
                                                rf"(?:ROUTINE\(|&).*>>\s*16\s*;", line) for line in info["lines"]):
        found.append(f"'{name}': the value is the upper half of an address (ROUTINE(..) >> 16): no name of its own")
    elif upper_half(variable) and halves(info) >= info["reads"]:
        found.append(f"'{name}': the C reads this upper half only as a half of a 32-bit value: no name of its own")
    if any(word in use_names.COPY_WORDS | use_names.UPPER_WORDS | {"high"} for word in re.findall(r"[a-z]+", name)):
        found.append(f"'{name}': it tells the machine's bookkeeping (lo, hi, saved...): say what the value is")
    if re.sub(r"\d+", "", name).strip("_") in FILLERS:
        found.append(f"'{name}': says nothing about what the value is")
    if len(info.get("results", ())) > 1:
        found.append(f"'{name}': the value is the result of {', '.join(info['results'])}: the register holds several "
                     f"things here, and one name says only one of them")
    if meaning:
        if not any(said_by(word, own) for word in meaning):
            found.append(f"'{name}': no word of it ({', '.join(meaning)}) is said by a use of this value (a field it "
                         f"comes from or goes to, a callee's parameter it is handed to, the function it is the result of, "
                         f"what the callers hand in)")
    elif not any(said_by(word, own) for word in words if word in KINDS) if any(word in KINDS for word in words) \
            else not any(said_by(word, own) for word in words):
        found.append(f"'{name}': it says only where or what kind, and no use of this value says even that")
    invented = [word for word in meaning if not said_by(word, around)]
    if len(invented) == 1 and said_by(invented[0], comment) and "nocomment" not in R10M \
            and sum(said_by(word, own) for word in meaning) >= COMMENT_NEEDS:
        # (the function's comment may say one word more, of a name whose other words its uses say: gold_mark_x, in the
        # function that puts the gold mark; never the whole name, which the comment would say of any of its values)
        invented = []
    if invented and not found:
        found.append(f"'{name}': {', '.join(invented)} is in no use of the value, none of its lines and not in the "
                     f"function's name (the comment may give one word, to a name whose other words the uses say)")
    near = own | identifier_words(" ".join(info["lines"])) | identifier_words(function_info["function"])
    if "axis" in R10M:
        # (an axis the function's other values give the value's twin is said too: scr_pos_x beside scr_pos_y, the
        # two sensors of a collision; never the fraction)
        given = {value.get("name") for value in function_info.get("values", {}).values() if value.get("name")}
        def twin(word):
            if word not in ("x", "y"):
                return False
            other = "y" if word == "x" else "x"
            swapped = "_".join(other if part == word else part for part in name.split("_"))
            return any(re.fullmatch(re.escape(swapped) + r"(?:_\d+)?", seen) for seen in given)
        # (only of a speed, or a fraction: a position's or a box's axis the uses often leave unsaid, the other axis
        # being in another function; left_wall_push_x, hitbox_top_y were right)
        unsaid = [word for word in words if word in AXIS_WORDS and not said_by(word, near) and not twin(word)
                  and (word == "frac" or "spd" in words)]
        if unsaid:
            found.append(f"'{name}': {', '.join(unsaid)} is said by none of the value's uses, its lines or its "
                         f"function's name (round 10's merge: speed_x_frac for a turning speed)")
    if "side" in R10M:
        unsaid = [word for word in words if word in SIDE_WORDS and not said_by(word, near | comment)]
        if unsaid:
            found.append(f"'{name}': {', '.join(unsaid)} is said by none of the value's uses, its lines, its "
                         f"function's name or comment (round 10's merge: next_palette_index)")
    if "multi" in R10M and not info["fields"]:
        handed = set()
        for callee, at, final, own_name, tier, *rest in info["args"]:
            # (every name the callee's parameter has, trusted or not: each says what the callee takes there)
            for parameter in (final, own_name):
                if parameter and not NO_EVIDENCE.match(parameter):
                    group = frozenset(word for word in name_words(re.sub(r"_(?:in|out|lo|hi)$|_\d+$", "", parameter))
                                      if word not in ("in", "out", "lo", "hi"))
                    if group:
                        handed.add(group)
        # (three of them with no word in common between any two: two alone may be one thing by two names, an
        # animation's command and its script; offset_x, speed and max_fall are three)
        groups = sorted(handed, key=sorted)
        apart = [(a, b, c) for at, a in enumerate(groups) for bt, b in enumerate(groups[at + 1:], at + 1)
                 for c in groups[bt + 1:] if not a & b and not a & c and not b & c]
        if apart:
            a, b, c = apart[0]
            found.append(f"'{name}': the value is handed to callees as {'_'.join(sorted(a))}, as {'_'.join(sorted(b))} "
                         f"and as {'_'.join(sorted(c))}, with no word in common: the register holds several things here")
    if "pred" in R10M and words and words[0] in PREDICATE_WORDS and info["type"] not in ("uint8_t", "bool", "int8_t") \
            and variable not in ("carry", "zero") and not variable.startswith(("carry_", "zero_")):
        found.append(f"'{name}': a yes-or-no name for a value of {info['type']}: say what the value is "
                     f"(round 10's merge: is_game_mode_normal for the game mode)")
    for axis, other in (("x", "y"), ("y", "x")):
        if axis in words and other not in words and other in own and axis not in own:
            found.append(f"'{name}': the uses of the value say {other}, the name {axis}")
    said_pointer = {word for word in own if word in ("ptr", "obj", "self", "addr")}
    if said_pointer and info["type"] == "uint32_t" and words and words[-1] in VALUE_WORDS:
        found.append(f"'{name}': the uses say it is {'/'.join(sorted(said_pointer))} (a pointer of 32 bits), and the "
                     f"name says a plain value")
    if info["type"] == "uint8_t" and info["depth"] == 0 and any(word in POINTER_WORDS for word in words):
        found.append(f"'{name}': the value has 8 bits: it is no pointer, address or object")
    if variable in ("carry", "zero", "negative", "overflow") or variable.startswith(("carry_", "zero_")):
        if words and words[-1] in QUANTITY_WORDS:
            found.append(f"'{name}': a flag holds a yes or a no: name it for what it tells (is_.., hit, found)")
    return found


def answer_of(path):
    text = pathlib.Path(path).read_text(encoding="utf-8").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    return json.loads(text)


# a half of a value under another word than hi/lo (round 8: 93 of the worker's names were sound_id_upper, x_whole)
HALF_WORD = re.compile(r"(?:^|_)(?:upper|lower|whole|half(?!_carry))(?:_|$)")


def problems(answer, spec, taboo, own=None):
    """What is wrong with the answer's names by their form; own (mark: the words the value's uses say) lets a half
    word through where the value's own uses say it (the field HalfWidth: half_width)."""
    found = []
    if not isinstance(answer, dict):
        return ["the answer is not one JSON object"]
    marks = spec["marks"]
    for mark in marks:
        if mark not in answer:
            found.append(f"{mark}: not in the answer (null if the code does not show what it is)")
    given = {}
    for mark, name in answer.items():
        if mark not in marks:
            found.append(f"{mark}: is not a value of the list")
            continue
        if name is None:
            continue
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", name):
            found.append(f"{mark}: '{name}' is not snake_case (lower case, digits, single underscores)")
            continue
        if not 3 <= len(name) <= 24:
            found.append(f"{mark}: '{name}' is {len(name)} characters; 3 to 24")
        elif use_names.EMPTY_NAME.match(name) or use_names.REGISTER_NAME.match(name) or use_names.FLAG_NAME.match(name) \
                or re.match(r"^(?:x?(?:wa|bc|de|hl|ix|iy|iz)\d?|[abcdehlw]\d)(?:_|$)", name) \
                or re.search(r"(?:^|_)(?:[xq]?(?:wa|bc|de|hl)\d|[xq]i[xyz]|q?[abcdehlw]\d)(?:_|$)", name):
            # (0.3.1: a register anywhere in the name, as round 9's merge found: taken_qbc0, cond_taken_palette_bc0;
            # round 10's sample: a byte register too, duel_palette_c0)
            found.append(f"{mark}: '{name}' is named after a register or a flag")
        elif use_names.BOOKKEEPING_NAME.match(name):
            found.append(f"{mark}: '{name}' tells the machine's bookkeeping (hi, lo, high, low, saved, backup, b0..b3): "
                         f"say what the value is in the game")
        elif HALF_WORD.search(name) and not (own and HALF_WORD.search(name).group().strip("_") in own.get(mark, ())):
            found.append(f"{mark}: '{name}' says which half of a register it is (upper, lower, half, whole): say what "
                         f"the value is in the game; a value the C reads only as a half has no name of its own")
        elif re.search(r"(?:^|_)(?:unused|unknown|param|parameter|temp|tmp|dummy|placeholder|register|reg|misc|stuff|thing)(?:_|$)", name):
            found.append(f"{mark}: '{name}' says nothing about what the value is")
        elif name in FILLERS:
            found.append(f"{mark}: '{name}' says nothing about what the value is")
        elif name in use_names.KEYWORDS or name in taboo or name == "result_out":
            # (result_out: the pointer results.finish gives a function that hands back a struct)
            found.append(f"{mark}: '{name}' is a name of the program (a function, global, macro or C word)")
        elif name in spec["existing"]:
            found.append(f"{mark}: '{name}' is used in the function already")
        elif re.search(r"_\d+$", name):
            found.append(f"{mark}: '{name}' ends in a number: say what tells the values apart")
        elif name in given:
            found.append(f"{mark}: '{name}' is the name of {given[name]} too")
        else:
            given[name] = mark
    return found


def check(answer_path, spec_path):
    spec = json.loads(pathlib.Path(spec_path).read_text(encoding="utf-8"))
    taboo = set(json.loads((pathlib.Path(spec_path).parent.parent / "taboo.json").read_text(encoding="utf-8")))
    try:
        answer = answer_of(answer_path)
    except (ValueError, OSError) as error:
        print(f"the answer is not JSON: {error}")
        return 1
    found = problems(answer, spec, taboo, {mark: own_evidence(info) for mark, info in spec.get("values", {}).items()})
    if not found and isinstance(answer, dict):
        found = judged_answer(answer, spec)
    for line in found:
        print(line)
    return 1 if found else 0


def judged_answer(answer, spec):
    """(round 10) The answer's names judged by what the code says of their values (the spec's evidence)."""
    found = []
    for mark, name in answer.items():
        info = spec.get("values", {}).get(mark)
        if name is None or info is None:
            continue
        for line in judged(name.removeprefix("p_"), dict(info, mark=mark), spec):
            found.append(f"{mark}: {line}")
    return found


def evidence_all(names, threads=16):
    """evidence() of every function with values, in threads (the Names are only read), and trust() over them."""
    from concurrent.futures import ThreadPoolExecutor
    if not FINAL:
        raise SystemExit("the check of the names needs the named generation: --final NAMED_OUT (build/decompiled)")
    work = [function for function in names.program.functions.values() if names.webs.get(function.name) is not None]
    # (one first, alone: the caches Names fills on the first call are then there for the threads)
    if work:
        evidence(names, work[0])
    with ThreadPoolExecutor(threads) as pool:
        results = list(pool.map(lambda function: evidence(names, function), work))
    found = {function.name: result for function, result in zip(work, results)}
    trust(found)
    return found


def rule_named(names, function, key):
    """Whether a rule of use_names.py names the value (not a line of the table, which merge weighs itself)."""
    return key in names.by_function[function.name] \
        and not names.how.get((function.name, *key), ("",))[0].startswith("t")


def merge(out, work):
    out, work = pathlib.Path(out), pathlib.Path(work)
    names = use_names.Names(out)
    # (round 10: with the table, as dump runs, so the evidence is the one the worker's tasks were checked by)
    names.run(table=names.load_table(TABLE), left_out=[])
    evidences = evidence_all(names)
    taboo = set(names.taboo)
    new_lines, refused = [], []
    table = []
    for path in sorted((work / "answers").glob("*.json")):
        spec_path = work / "spec" / path.name
        if not spec_path.exists():
            continue
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        try:
            answer = answer_of(path)
        except ValueError:
            refused.append(f"{path.stem}: not JSON")
            continue
        bad = set()
        for line in problems(answer, spec, taboo):
            refused.append(f"{path.stem}: {line}")
            bad.add(line.split(":", 1)[0])
        function = names.program.functions.get(spec["function"])
        if function is None:
            continue
        keyed = {f"{variable}@{k}": key for variable, k, key in names.web_list(function)}
        info = evidences.get(function.name, {"values": {}})
        for mark, name in sorted(answer.items()):
            if name is None or mark not in keyed or mark not in spec["marks"] or mark in bad:
                continue
            if mark not in info["values"]:
                continue
            reasons = judged(name.removeprefix("p_"), info["values"][mark], info)
            if reasons:
                refused.append(f"{path.stem}: {mark}: {'; '.join(reasons)}")
                continue
            key = keyed[mark]
            if (function.name, *key) in names.inlined or rule_named(names, function, key):
                continue
            table.append((function.name, mark, name, names.fingerprint(function, key)))
    kept, dropped = {}, set()
    # the table's own lines stay while they still name a value of this output
    for line in TABLE.read_text(encoding="utf-8").splitlines() if TABLE.exists() else ():
        if not line or line.startswith("#"):
            continue
        function, mark, name, fingerprint = line.split()
        target = names.program.functions.get(function)
        if target is None:
            continue
        keyed = {f"{variable}@{k}": key for variable, k, key in names.web_list(target)}
        if mark in keyed and names.fingerprint(target, keyed[mark]) == fingerprint.lstrip("!="):
            # (round 10) a worker's line the check now refuses is left out: the value keeps the register's name until
            # a hand reads it (a `!` line); review lists them
            info = evidences.get(function, {"values": {}})["values"].get(mark)
            reasons = [] if fingerprint.startswith(("!", "=")) or name == "-" or info is None \
                else judged(name.removeprefix("p_"), info, evidences[function])
            if reasons:
                refused.append(f"{function}: {mark}: (the table's line) {'; '.join(reasons)}")
                dropped.add((function, mark))
                continue
            kept[function, mark] = (name, fingerprint)
    # an answer names only a value the table has no line for: a name already given stays (round 7's second merge, whose
    # tasks showed the worker values named before, put new names on 333 of them)
    for function, mark, name, fingerprint in table:
        kept.setdefault((function, mark), (name, fingerprint))
    # (round 10) where a worker's line is dropped, the rules name the value again, and a name they give it only from its
    # callees or its callers (use_names' tiers c and w) is judged as the worker's was: where the check refuses it, a
    # `-` line with `=` before the fingerprint keeps the value unnamed (use_names.py 0.4.2). Without it, dropping the
    # table's lines brought back names rounds 8 and 9 had taken off: PlaySound's `speed_y`, from its callers.
    # (round 10's merge: the check is the same for every name, Sebas's choice: with STRICT_RULES, every name a rule
    # gives from the callees, the callers or a chain (tiers c, w, h) is judged too, not only the dropped values', and
    # the blocks are found again until none is new: a block takes a name away from the values that took theirs from
    # it, and the rules give those another)
    blocks = 0
    for turn in range(STRICT_ROUNDS if STRICT_RULES else (1 if dropped else 0)):
        scratch = work / "table_without_dropped.txt"
        scratch.write_text("\n".join(f"{function} {mark} {name} {fingerprint}"
                                     for (function, mark), (name, fingerprint) in sorted(kept.items())) + "\n",
                           encoding="utf-8", newline="\n")
        again = use_names.Names(out)
        again.run(table=again.load_table(scratch), left_out=[])
        after = evidence_all(again)
        new_blocks = 0
        for function, info in sorted(after.items()):
            for mark, value in sorted(info["values"].items()):
                if (function, mark) in kept or not value.get("name") or value.get("how") not in RULE_TIERS:
                    continue
                if not STRICT_RULES and (function, mark) not in dropped:
                    continue
                reasons = judged(value["name"].removeprefix("p_"), value, info)
                if reasons:
                    kept[function, mark] = ("-", "=" + value["fingerprint"])
                    refused.append(f"{function}: {mark}: (the rules' {value['how']} name '{value['name']}') "
                                   f"{'; '.join(reasons)}")
                    new_blocks += 1
        blocks += new_blocks
        print(f"merge: turn {turn + 1}: {new_blocks} rules' names blocked", file=sys.stderr, flush=True)
        if not new_blocks:
            break
    # (a name this function's other values were already given is refused by the check; here only the whole is looked at)
    for (function, mark), (name, fingerprint) in sorted(kept.items()):
        new_lines.append(f"{function} {mark} {name} {fingerprint}")
    TABLE.write_text("# names for the values no rule of tools/use_names.py names: FUNCTION VARIABLE@K NAME FINGERPRINT\n"
                     "# (made with tools/local_names.py from the local worker's answers, each one checked; see its header)\n"
                     + "\n".join(new_lines) + "\n", encoding="utf-8", newline="\n")
    if refused:
        (work / "refused.txt").write_text("\n".join(refused) + "\n", encoding="utf-8")
    return f"{len(new_lines)} lines written to {TABLE.name} ({blocks} of them `=` blocks); {len(refused)} names refused"


def review(out, report):
    """(round 10) The table's lines from the worker (not `!`) that the check refuses now, with its reasons, to report:
    each is read by hand and either left out or written as a `!` line."""
    names = use_names.Names(out)
    names.run(table=names.load_table(TABLE), left_out=[])
    evidences = evidence_all(names)
    found, total, stale = [], 0, 0
    for line in TABLE.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        function, mark, name, fingerprint = line.split()
        if fingerprint.startswith(("!", "=")) or name == "-":
            continue
        total += 1
        info = evidences.get(function, {"values": {}})["values"].get(mark)
        if info is None or info["fingerprint"] != fingerprint:
            stale += 1
            found.append(f"{function}\t{mark}\t{name}\tstale: the value's lines are no longer the ones it was named from")
            continue
        reasons = judged(name.removeprefix("p_"), info, evidences[function])
        if reasons:
            found.append(f"{function}\t{mark}\t{name}\t{'; '.join(reasons)}")
    pathlib.Path(report).write_text("\n".join(found) + "\n", encoding="utf-8", newline="\n")
    return f"{total} lines of the worker in the table: {len(found) - stale} refused by the check, {stale} stale; in {report}"


if __name__ == "__main__":
    sys.setrecursionlimit(10000)
    if "--final" in sys.argv:
        at = sys.argv.index("--final")
        load_final(sys.argv[at + 1])
        del sys.argv[at:at + 2]
    only = None
    if "--only" in sys.argv:
        # (round 10) the tasks only for the functions named first on each line of FILE (review's report)
        at = sys.argv.index("--only")
        only = {line.split()[0] for line in pathlib.Path(sys.argv[at + 1]).read_text(encoding="utf-8").splitlines()
                if line.strip()}
        del sys.argv[at:at + 2]
    command = sys.argv[1]
    if command == "dump":
        print(dump(sys.argv[2], sys.argv[3], only))
    elif command == "check":
        sys.exit(check(sys.argv[2], sys.argv[3]))
    elif command == "merge":
        print(merge(sys.argv[2], sys.argv[3]))
    elif command == "review":
        print(review(sys.argv[2], sys.argv[3]))
    else:
        raise SystemExit(__doc__)
