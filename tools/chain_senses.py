#!/usr/bin/env python3
"""chain_senses.py - which names the uses of one chain say are one thing, and which are several (round 10).

    Name:        chain_senses.py
    Description: makes the tasks the local worker reads the chains whose uses say several names from (dump), checks
                 each answer (check), and writes tools/chain_senses.txt from the checked answers (merge)
    Version:     0.1.0
    Created:     17-12-2026
    Modified:    17-12-2026
    Author:      Sebastian Toyos

license:BSD-3-Clause
tools/chains.py names a chain where the names its uses say are one, or one is said three times as often as any other.
Where not, the uses may still say one thing in two words (`level_hdr` and `header`, the same pointer) or two things
(`pos_y` and `speed_y`): that is no rule's to tell. Each set of names some chain's uses say (four at most: more is no
one thing) is a task: the names, each with the lines that say it, and the question whether they are one thing. The
answer is one of the names (the one that says it best) or null, and nothing else: no new name. The table has a line for
each set asked, `NAME <- SENSE SENSE...` or `- <- SENSE SENSE...`, and chains.py reads it; a set no line has is
conflicting, as a `-`. A line whose NAME starts with `!` was read by hand (the worker's answer for that set was wrong):
a merge keeps it.

    py -I tools/chain_senses.py dump OUT WORK        the tasks (WORK/tasks.jsonl), from a generation without the names
    py -I tools/chain_senses.py check ANSWER SPEC    the answer is fit (exit 0) or the reasons (exit 1)
    py -I tools/chain_senses.py merge WORK           the table from WORK/answers/*.json, each checked again
"""

import collections
import hashlib
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import chains  # noqa: E402
import use_names  # noqa: E402

TABLE = chains.TABLE
LARGEST = 4                     # the most names a set asked has
EXAMPLES = 3                    # the lines shown for each name
RULES = """You read C decompiled from the Neo Geo Pocket game Sonic Pocket Adventure.

One value of the game goes unchanged from routine to routine (in a CPU register, handed on as a parameter and back in
a result). Where the routines use it, the uses say what the value is: the field it is stored to or read from, the
parameter of the routine that works with it. Below are the names those uses say, each with lines of the C that say it.

Question: are these names one thing of the game, said in different words, or different things?
- One thing: synonyms or abbreviations (`level_hdr`, `header` for the same pointer), one name more precise than the
  other for the same quantity, the same value kept in two fields that always hold it together. Answer the name of the
  list that says it best.
- Different things: a position and a speed, a sprite's key and a palette's slot, a pointer and a count, a timer and an
  angle; or the lines do not show that they are the same. Answer null.
A wrong name is worse than none: when in doubt, null.

Answer with one JSON object and nothing else: {"name": "<one of the names listed>"} or {"name": null}."""


def sets_of(out):
    """{frozenset of names: [(name, function, line)...]} of the chains still conflicting, of LARGEST names at most,
    with a candidate of use_names that only hands the value on or makes it."""
    names = use_names.Names(pathlib.Path(out))
    names.run(table=names.load_table(use_names.TABLE), left_out=[])
    census = names.census
    found = {}
    for function, webs in names.webs.items():
        for key in set(webs.nodes) | set(webs.entry.values()):
            place, verdict = census.chain_of(function, key)
            if place is None or verdict is None or verdict[0] != "conflicting" or census.own_sense(place) \
                    or census.union.find(place) in census.mixed:
                continue
            senses = frozenset(verdict[2])
            if len(senses) > LARGEST or senses in census.table:
                continue
            lines = found.setdefault(senses, collections.defaultdict(list))
            for _, said, where in census.roots_saying(census.union.find(place)):
                if where and said in senses and where not in lines[said] and len(lines[said]) < EXAMPLES:
                    lines[said].append(where)
    return found


def task_id(senses):
    return hashlib.sha1(" ".join(sorted(senses)).encode()).hexdigest()[:10]


def dump(out, work):
    work = pathlib.Path(work)
    for sub in ("spec", "answers"):
        (work / sub).mkdir(parents=True, exist_ok=True)
    found = sets_of(out)
    lines = []
    for senses, examples in sorted(found.items(), key=lambda item: sorted(item[0])):
        ident = task_id(senses)
        text = []
        for said in sorted(senses):
            text.append(f"`{said}`:")
            for function, line in examples.get(said, ()):
                text.append(f"    {function}: {line}")
        prompt = "The names:\n" + "\n".join(text) + "\n"
        spec = {"senses": sorted(senses)}
        (work / "spec" / f"{ident}.json").write_text(json.dumps(spec), encoding="utf-8")
        lines.append(json.dumps({"id": ident, "prompt": prompt, "out": str(work / "answers" / f"{ident}.json"),
                                 "max_tokens": 300,
                                 "check": f'py -I "{pathlib.Path(__file__).resolve()}" check "{{out}}" '
                                          f'"{work / "spec" / (ident + ".json")}"'}))
    (work / "rules.txt").write_text(RULES, encoding="utf-8", newline="\n")
    (work / "tasks.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return f"{len(lines)} sets asked"


def answer_of(path):
    text = pathlib.Path(path).read_text(encoding="utf-8").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    return json.loads(text)


def problems(answer, spec):
    if not isinstance(answer, dict) or set(answer) != {"name"}:
        return ['the answer is not {"name": ...} and nothing else']
    name = answer["name"]
    if name is not None and name not in spec["senses"]:
        return [f"{name!r} is not one of the names listed ({', '.join(spec['senses'])}): answer one of them, or null"]
    return []


def check(answer_path, spec_path):
    spec = json.loads(pathlib.Path(spec_path).read_text(encoding="utf-8"))
    try:
        answer = answer_of(answer_path)
    except (ValueError, OSError) as error:
        print(f"the answer is not JSON: {error}")
        return 1
    found = problems(answer, spec)
    for line in found:
        print(line)
    return 1 if found else 0


def merge(work):
    work = pathlib.Path(work)
    table = {}
    if TABLE.exists():
        for text in TABLE.read_text(encoding="utf-8").splitlines():
            if text.strip() and not text.startswith("#"):
                name, _, senses = text.partition(" <- ")
                table[" ".join(sorted(senses.split()))] = name
    refused = 0
    for path in sorted((work / "spec").glob("*.json")):
        spec = json.loads(path.read_text(encoding="utf-8"))
        answer_path = work / "answers" / path.name
        try:
            answer = answer_of(answer_path)
        except (ValueError, OSError):
            refused += 1
            continue
        if problems(answer, spec):
            refused += 1
            continue
        if table.get(" ".join(spec["senses"]), "").startswith("!"):
            continue                    # (a line read by hand stays)
        table[" ".join(spec["senses"])] = answer["name"] or "-"
    head = ("# the sets of names the uses of one chain say (tools/chains.py), and the name that says them all, or - where\n"
            "# they are different things: NAME <- SENSE SENSE... (made with tools/chain_senses.py from the local\n"
            "# worker's answers, each one checked)\n")
    body = "".join(f"{name} <- {senses}\n" for senses, name in sorted(table.items()))
    TABLE.write_text(head + body, encoding="utf-8", newline="\n")
    named = sum(1 for name in table.values() if name.removeprefix("!") != "-")
    return f"{len(table)} sets in {TABLE.name}: {named} one thing, {len(table) - named} different things; {refused} answers refused"


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "dump" and len(sys.argv) == 4:
        sys.setrecursionlimit(10000)
        print(dump(sys.argv[2], sys.argv[3]))
    elif command == "check" and len(sys.argv) == 4:
        sys.exit(check(sys.argv[2], sys.argv[3]))
    elif command == "merge" and len(sys.argv) == 3:
        print(merge(sys.argv[2]))
    else:
        print(__doc__.split("\n\n")[-1])
        sys.exit(2)


if __name__ == "__main__":
    main()
