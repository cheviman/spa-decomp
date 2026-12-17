#!/usr/bin/env python3
"""local_names.py - the table of names for the values no rule of tools/use_names.py names (batch 17).

    Name:        local_names.py
    Description: makes the tasks the local worker names the remaining values from (dump), checks each answer (check),
                 and writes the table tools/local_names.txt from the checked answers (merge)
    Version:     0.3.1
    Created:     15-12-2026
    Modified:    17-12-2026
    Author:      Sebastian Toyos

The table has a line for each value named: `FUNCTION VARIABLE@K NAME FINGERPRINT`. K is which of the variable's values it
is (a register holds different things along a function: xwa0@1, xwa0@2, in the order of their first write, a
parameter's entry first), and the fingerprint is a hash of what the value's lines say that no pass of the names changes
(the functions, globals, macros and fields on them). tools/use_names.py applies the table after its rules: a line whose
function, variable or lines are no longer the ones it was named from is left out (local_names_left_out.txt in the
output), and the generation goes on with the register's name, so a change of the passes before it, or a variable they
join or split, costs names and never a wrong one.

Round 9: a fingerprint that starts with `!` is a line read by hand: use_names.py applies it before
its rules, and its name `-` keeps the value unnamed; dump asks nothing of those values, and merge keeps them. A value
only carried through (handed on, never read) gets no name from the worker either: the rules say so.

    py -I tools/local_names.py dump OUT WORK         the tasks (WORK/tasks.jsonl) the worker names the values by
    py -I tools/local_names.py check ANSWER SPEC     the answer's names are fit (exit 0) or the reasons (exit 1)
    py -I tools/local_names.py merge OUT WORK        the table from WORK/answers/*.json, checked again against OUT
    ... dump|merge OUT WORK --final NAMED_OUT         the prototypes and callers' lines from a named generation (round 7)
"""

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
    for line in (path / "program.h").read_text(encoding="utf-8").splitlines():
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


def dump(out, work):
    out, work = pathlib.Path(out), pathlib.Path(work)
    for sub in ("spec", "answers", "tasks"):
        (work / sub).mkdir(parents=True, exist_ok=True)
    names = use_names.Names(out)
    # (round 8) with the table's names: a value it names is shown by its name and not asked again, so the worker never
    # renames one (round 7 had to restore 333 such renames at the merge)
    names.run(table=names.load_table(TABLE), left_out=[])
    (work / "taboo.json").write_text(json.dumps(taboo_of(names)), encoding="utf-8")
    (work / "rules.txt").write_text(RULES, encoding="utf-8", newline="\n")
    lines, sizes = [], []
    for function in names.program.functions.values():
        webs = names.webs.get(function.name)
        if webs is None:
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
                "base": sorted({variable for variable, _, _ in unnamed})}
        (work / "spec" / f"{function.name}.json").write_text(json.dumps(spec), encoding="utf-8")
        sizes.append((len(prompt), function.name))
        task = {"id": function.name, "prompt": prompt, "out": str(work / "answers" / f"{function.name}.json"),
                "max_tokens": 1200,
                "check": f'py -I "{pathlib.Path(__file__).resolve()}" check "{{out}}" "{work / "spec" / (function.name + ".json")}"',
                "check_retries": 2}
        lines.append(json.dumps(task))
    (work / "tasks.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    sizes.sort()
    return f"{len(lines)} tasks, {sum(1 for _ in sizes)} functions; prompt sizes (chars): median {sizes[len(sizes) // 2][0]}, largest {sizes[-3:]}"


def answer_of(path):
    text = pathlib.Path(path).read_text(encoding="utf-8").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    return json.loads(text)


# a half of a value under another word than hi/lo (round 8: 93 of the worker's names were sound_id_upper, x_whole)
HALF_WORD = re.compile(r"(?:^|_)(?:upper|lower|whole|half(?!_carry))(?:_|$)")


def problems(answer, spec, taboo):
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
                or re.search(r"(?:^|_)(?:[xq]?(?:wa|bc|de|hl)\d|[xq]i[xyz]|q[abcdehlw]\d)(?:_|$)", name):
            # (0.3.1: a register anywhere in the name, as round 9's merge found: taken_qbc0, cond_taken_palette_bc0)
            found.append(f"{mark}: '{name}' is named after a register or a flag")
        elif use_names.BOOKKEEPING_NAME.match(name):
            found.append(f"{mark}: '{name}' tells the machine's bookkeeping (hi, lo, high, low, saved, backup, b0..b3): "
                         f"say what the value is in the game")
        elif HALF_WORD.search(name):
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


def words_of(text):
    """The lower-case words of identifiers and comments: split at _ and at case changes."""
    found = set()
    for word in re.findall(r"[A-Za-z][A-Za-z0-9]*", text.replace("_", " ")):
        for part in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", word):
            if len(part) >= 3 and not part.isdigit():
                found.add(part.lower())
    return found


def vocabulary(names, function):
    """What the function and its surroundings say: its own text and comment, the prototypes of what it calls, the
    lines of its callers, and the fields of the structures it touches."""
    text = [line.raw for line in function.lines]
    lines = names.program.files[function.file]
    at = function.start - 1
    while at >= 0 and lines[at].rstrip().endswith("*/") or at >= 0 and lines[at].startswith(("/*", "   ")):
        text.append(lines[at])
        at -= 1
    text.append(function.name)
    text.extend(prototypes_of(names, function))
    text.extend(callers_of(names, function, 8))
    return words_of("\n".join(text))


def grounded(name, vocab):
    """Whether a word of the name is one the function's surroundings use (or the start of one, or its stem)."""
    for part in name.split("_"):
        if len(part) < 3 or part.isdigit():
            continue
        if any(word == part or word.startswith(part) or part.startswith(word) and len(word) >= 4 for word in vocab):
            return True
    return False


def check(answer_path, spec_path):
    spec = json.loads(pathlib.Path(spec_path).read_text(encoding="utf-8"))
    taboo = set(json.loads((pathlib.Path(spec_path).parent.parent / "taboo.json").read_text(encoding="utf-8")))
    try:
        answer = answer_of(answer_path)
    except (ValueError, OSError) as error:
        print(f"the answer is not JSON: {error}")
        return 1
    found = problems(answer, spec, taboo)
    for line in found:
        print(line)
    return 1 if found else 0


def merge(out, work):
    out, work = pathlib.Path(out), pathlib.Path(work)
    names = use_names.Names(out)
    names.run()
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
        vocab = vocabulary(names, function)
        for mark, name in sorted(answer.items()):
            if name is None or mark not in keyed or mark not in spec["marks"] or mark in bad:
                continue
            if not grounded(name, vocab):
                refused.append(f"{path.stem}: {mark}: '{name}' has no word the function or its calls and callers use")
                continue
            key = keyed[mark]
            if key in names.by_function[function.name] or (function.name, *key) in names.inlined:
                continue
            table.append((function.name, mark, name, names.fingerprint(function, key)))
    kept = {}
    # the table's own lines stay while they still name a value of this output
    for line in TABLE.read_text(encoding="utf-8").splitlines() if TABLE.exists() else ():
        if not line or line.startswith("#"):
            continue
        function, mark, name, fingerprint = line.split()
        target = names.program.functions.get(function)
        if target is None:
            continue
        keyed = {f"{variable}@{k}": key for variable, k, key in names.web_list(target)}
        if mark in keyed and names.fingerprint(target, keyed[mark]) == fingerprint.lstrip("!"):
            kept[function, mark] = (name, fingerprint)
    # an answer names only a value the table has no line for: a name already given stays (round 7's second merge, whose
    # tasks showed the worker values named before, put new names on 333 of them)
    for function, mark, name, fingerprint in table:
        kept.setdefault((function, mark), (name, fingerprint))
    # (a name this function's other values were already given is refused by the check; here only the whole is looked at)
    for (function, mark), (name, fingerprint) in sorted(kept.items()):
        new_lines.append(f"{function} {mark} {name} {fingerprint}")
    TABLE.write_text("# names for the values no rule of tools/use_names.py names: FUNCTION VARIABLE@K NAME FINGERPRINT\n"
                     "# (made with tools/local_names.py from the local worker's answers, each one checked; see its header)\n"
                     + "\n".join(new_lines) + "\n", encoding="utf-8", newline="\n")
    if refused:
        (work / "refused.txt").write_text("\n".join(refused) + "\n", encoding="utf-8")
    return f"{len(new_lines)} names written to {TABLE.name}; {len(refused)} answers refused"


if __name__ == "__main__":
    sys.setrecursionlimit(10000)
    if "--final" in sys.argv:
        at = sys.argv.index("--final")
        load_final(sys.argv[at + 1])
        del sys.argv[at:at + 2]
    command = sys.argv[1]
    if command == "dump":
        print(dump(sys.argv[2], sys.argv[3]))
    elif command == "check":
        sys.exit(check(sys.argv[2], sys.argv[3]))
    elif command == "merge":
        print(merge(sys.argv[2], sys.argv[3]))
    else:
        raise SystemExit(__doc__)
