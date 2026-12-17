#!/usr/bin/env python3
"""block_comments.py - the one-line comments inside the long functions, one before each step (round 8).

    Name:        block_comments.py
    Description: puts the comments of tools/block_comments.txt before the statements they are keyed to, as the last
                 pass over the written C (apply); makes the tasks the local worker drafts them from (dump), checks each
                 draft (check) and writes the table from the checked drafts (merge)
    Version:     0.1.1
    Created:     16-12-2026
    Modified:    16-12-2026
    Author:      Sebastian Toyos

license:BSD-3-Clause
A function that does several things in a row (read the input, skid, accelerate, clamp the speed) gets a comment before
each of them, saying what it does in the game. symbols.txt's comment lines carry what a function does, above it; this
table carries its steps, inside it. A line of the table is `FUNCTION KEY@N TEXT`: KEY is a hash of the statement the
comment goes before and the two statements after it, by the words of them no pass of the names or the casts changes
(the C's keywords, the CamelCase names of the functions, fields and globals, and the functions called); N is which of
the function's statements with that key it is, in order. A line whose function or statement is no longer there is left
out (block_comments_left_out.txt in the output) and the generation goes on without it, so a change of the passes before
costs a comment and never puts one in the wrong place. The pass runs last of all: no pass after it reads a comment
inside a function.

    py -I tools/block_comments.py apply OUT                  puts the table's comments in OUT's C (the generator calls it)
    py -I tools/block_comments.py dump OUT WORK FUNCTIONS    the worker's tasks for the functions listed (one per line)
    py -I tools/block_comments.py check ANSWER SPEC          a draft is fit (exit 0) or the reasons (exit 1)
    py -I tools/block_comments.py merge OUT WORK             the table from WORK/answers/*.json, checked again on OUT
"""

import hashlib
import json
import pathlib
import re
import sys

TABLE = pathlib.Path(__file__).resolve().parent / "block_comments.txt"
HEADER = re.compile(r"^(?:static )?\w[\w *]*?\b(\w+)\((.*)\)$")
KEYWORDS = {"if", "else", "while", "for", "do", "switch", "case", "default", "return", "break", "continue"}
DECLARATION = re.compile(r"^\t+(?:const )?(?:u?int(?:8|16|32)_t|bool|(?:const )?struct \w+|RomRef|RoutineRef)\b[^=(]*"
                         r"(?:=[^;]*)?;$")
WORD = re.compile(r"[A-Za-z_]\w*")
# the names a step's comment may not use: a register (whole, part, byte), a flag
REGISTER_WORD = re.compile(r"^(?:[xq]?(?:wa|bc|de|hl)[0-3]?|[xq]?i[xyz]|xsp|q?[wabcdehl][0-3])$", re.I)


def functions(lines):
	"""[(name, header line, closing line)] of a file's functions, as the generator writes them."""
	found, at = [], 0
	while at < len(lines):
		header = HEADER.match(lines[at])
		if header and at + 1 < len(lines) and lines[at + 1] == "{":
			end = lines.index("}", at + 1)
			found.append((header.group(1), at, end))
			at = end + 1
		else:
			at += 1
	return found


def statement(line):
	"""Whether a line of a body is a statement a comment can go before: not a brace, an else, a declaration, a blank
	line or a comment."""
	text = line.strip()
	return bool(text) and text not in ("{", "}", "else") and not text.startswith(("/*", "*", "//")) \
		and not DECLARATION.match(line)


def words(line):
	"""What of a statement the names and the casts passes do not change: its keywords, its CamelCase names (functions,
	fields, globals) and the functions it calls."""
	text = re.sub(r'"(?:[^"\\]|\\.)*"', '""', line)
	text = re.sub(r"\b0x[0-9A-Fa-f]+[uUlL]*\b", "0", text)      # (0xFu is a number, not a name xFu)
	kept = []
	for found in WORD.finditer(text):
		word = found.group(0)
		called = text[found.end():found.end() + 1] == "("
		if word in KEYWORDS or called or (re.search(r"[a-z]", word) and re.search(r"[A-Z]", word)):
			kept.append(word)
	return " ".join(kept)


def keys(lines, start, end):
	"""{line index: 'KEY@N'} for each statement of the function between its header and its closing brace."""
	body = [at for at in range(start + 2, end) if statement(lines[at])]
	said = [at for at in body if words(lines[at])]
	found, seen = {}, {}
	for at in body:
		# the statement and the next two that have words: a copy of a value between two locals, which the names pass
		# may add or take away, does not move the keys of the statements before it
		after = [other for other in said if other > at][:2]
		text = " | ".join(words(lines[other]) for other in [at] + after)
		key = hashlib.sha1(text.encode()).hexdigest()[:6]
		seen[key] = seen.get(key, 0) + 1
		found[at] = f"{key}@{seen[key]}"
	return found


def load_table(path=TABLE):
	"""{function: {KEY@N: text}} from the table."""
	table = {}
	if not path.exists():
		return table
	for line in path.read_text(encoding="utf-8").splitlines():
		if not line or line.startswith("#"):
			continue
		function, key, text = line.split(" ", 2)
		table.setdefault(function, {})[key] = text
	return table


def apply(out, path=TABLE):
	"""Puts the table's comments in the C of OUT; what it cannot place goes to block_comments_left_out.txt."""
	out = pathlib.Path(out)
	table = load_table(path)
	placed, functions_with = 0, set()
	left = {(function, key): text for function, entries in table.items() for key, text in entries.items()}
	for source in sorted(out.glob("*.c")):
		lines = source.read_text(encoding="utf-8").split("\n")
		inserts = []
		for name, start, end in functions(lines):
			entries = table.get(name)
			if not entries:
				continue
			for at, key in keys(lines, start, end).items():
				if key in entries:
					indent = re.match(r"^\t*", lines[at]).group(0)
					inserts.append((at, f"{indent}/* {entries[key]} */"))
					left.pop((name, key), None)
					functions_with.add(name)
		if not inserts:
			continue
		for at, text in sorted(inserts, reverse=True):
			lines.insert(at, text)
		placed += len(inserts)
		source.write_text("\n".join(lines), encoding="utf-8", newline="\n")
	(out / "block_comments_left_out.txt").write_text(
		"".join(f"{function} {key} {text}\n" for (function, key), text in sorted(left.items())),
		encoding="utf-8", newline="\n")
	return f"{placed} comments in {len(functions_with)} functions ({sum(map(len, table.values()))} lines in the table, " \
	       f"{len(left)} left out)"


# the tasks: each function with its lines numbered, the worker answers {"LINE": "comment", ...}
RULES = """You add short comments inside a long C function decompiled from the Neo Geo Pocket game Sonic Pocket
Adventure. The function does several things one after another; before the first line of each step, a one-line comment
says what that step does IN THE GAME (for the player, the objects, the screen, the sound, the save data), not how the
C does it.

Rules:
- Answer with one JSON object {"LINE": "comment", ...}: LINE is the number of the line the comment goes before (the
  first line of the step: an if, a loop, a call or an assignment; never a brace, an else or a declaration), in the
  order of the function.
- One comment per step, not per line: about one for every 25 to 50 lines, at least 3 and at most 15. A step is a run
  of lines that do one thing of the game (move the object, check a hit, draw the digits, wait for a key); its comment
  says what all of it does, up to the next comment. A short branch inside a step, and lines that only keep a value
  for later or put it back, need none.
- Say what the step does with the names of what it calls, reads and sets: "Adds a lost ring to the object list."
  (it calls AddObjToGblList with LostRing), never something vague ("Sets up the state.", "Prepares the values.").
- Each comment is one English sentence of 20 to 90 characters, starting with a capital letter and ending with a full
  stop, in the voice of the function's own comment above it: "Skids when the d-pad pushes against the motion.",
  "Caps the ground speed at the top speed.", "Draws the cursor over the chosen letter."
- Say only what the lines of the step show: the fields, globals and functions they use, what they compare and set.
  A name of the code you mention (in backticks, `GndSpeed`) must be written in the function as it is. Never a CPU
  register (xwa, qwa0, a0, ix...), an address or a number that is not in the code; no "the code", "this block",
  "here we".
- The pad's bits (JoypadPress, JoypadPressRep, JoypadHold): 1 up, 2 down, 4 left, 8 right, 10h button A, 20h button B,
  40h Option. The Pocket has no Start or Select. A screen's Y grows downward: PosY plus a radius is below the object.
- If you cannot tell what a step does in the game, leave it without a comment: a wrong comment is worse than none.
"""


def dump(out, work, listed):
	out, work = pathlib.Path(out), pathlib.Path(work)
	for sub in ("spec", "answers", "tasks"):
		(work / sub).mkdir(parents=True, exist_ok=True)
	wanted = [line.split()[0] for line in pathlib.Path(listed).read_text(encoding="utf-8").splitlines() if line.strip()]
	where = {}
	for source in sorted(out.glob("*.c")):
		lines = source.read_text(encoding="utf-8").split("\n")
		for name, start, end in functions(lines):
			where[name] = (source, lines, start, end)
	tasks = []
	for name in wanted:
		source, lines, start, end = where[name]
		first = start
		while first > 0 and (lines[first - 1].rstrip().endswith("*/") or lines[first - 1].startswith("   ")):
			first -= 1
			if lines[first].lstrip().startswith("/*"):
				break
		anchors = [at + 1 for at in keys(lines, start, end)]
		spec = {"function": name, "file": source.name, "first": first + 1, "start": start + 1, "end": end + 1,
		        "anchors": anchors, "text": "\n".join(lines[start:end + 1])}
		(work / "spec" / f"{name}.json").write_text(json.dumps(spec), encoding="utf-8")
		size = end - start + 1
		tasks.append({"id": name, "files": [f"{source.as_posix()}:{first + 1}-{end + 1}"], "number": True,
		              "prompt": f"The function `{name}` ({size} lines, lines {start + 1} to {end + 1} of "
		                        f"{source.name}). Comment its steps.",
		              "out": str((work / "answers" / f"{name}.json").as_posix()), "max_tokens": 3000,
		              "check": f'py -I "{pathlib.Path(__file__).resolve().as_posix()}" check "{{out}}" '
		                       f'"{(work / "spec" / (name + ".json")).as_posix()}"'})
	(work / "rules.txt").write_text(RULES, encoding="utf-8", newline="\n")
	(work / "tasks.jsonl").write_text("".join(json.dumps(task) + "\n" for task in tasks), encoding="utf-8",
	                                  newline="\n")
	return f"{len(tasks)} tasks"


def answer_of(path):
	text = pathlib.Path(path).read_text(encoding="utf-8").strip()
	text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
	return json.loads(text)


def problems(answer, spec):
	found = []
	if not isinstance(answer, dict) or not answer:
		return ["the answer is not one JSON object of LINE: comment"]
	anchors = set(spec["anchors"])
	lines = spec["text"].split("\n")
	code_words = set(WORD.findall(spec["text"]))
	size = spec["end"] - spec["start"] + 1
	most = max(3, min(15, size // 20 + 1))
	if not 3 <= len(answer) <= most:
		found.append(f"{len(answer)} comments: give 3 to {most} for a function of {size} lines (one per step)")
	last = 0
	marks = sorted(int(line) for line in answer if re.fullmatch(r"\d+", str(line)))
	for line, text in answer.items():
		if not re.fullmatch(r"\d+", str(line)):
			found.append(f"'{line}': not a line number")
			continue
		number = int(line)
		if number not in anchors:
			where = lines[number - spec["start"]].strip() if spec["start"] <= number <= spec["end"] else "outside"
			found.append(f"line {number} ({where!r}): not a statement of the body (a brace, an else, a declaration "
			             f"or outside the function); put the comment before the step's first statement")
		if number <= last:
			found.append(f"line {number}: the lines go in the order of the function")
		last = max(last, number)
		if not isinstance(text, str):
			found.append(f"line {number}: the comment is not a string")
			continue
		if not 20 <= len(text) <= 90:
			found.append(f"line {number}: {len(text)} characters; 20 to 90")
		if not re.match(r"^[A-Z]", text) or not text.endswith("."):
			found.append(f"line {number}: one sentence, starting with a capital letter and ending with a full stop")
		if "*/" in text or "/*" in text or "\n" in text:
			found.append(f"line {number}: no comment marks or line breaks inside")
		for word in re.findall(r"[A-Za-z_]\w*", text):
			if REGISTER_WORD.match(word):
				found.append(f"line {number}: '{word}' is a register's name")
		# (a name of the code the comment uses is one its step writes: the lines from it to the next comment)
		following = [mark for mark in marks if mark > number]
		step = "\n".join(lines[max(0, number - spec["start"]):(following[0] if following else spec["end"] + 1) - spec["start"]])
		step_words = set(WORD.findall(step))
		for word in re.findall(r"`([^`]+)`", text):
			if word not in code_words:
				found.append(f"line {number}: `{word}` is not a name written in the function")
			elif word not in step_words:
				found.append(f"line {number}: `{word}` is not in the lines of this step (up to the next comment)")
		for word in re.findall(r"\b[A-Za-z]+_[A-Za-z_0-9]+\b|\b[a-z]+[A-Z]\w*\b|\b[A-Z][a-z]+[A-Z]\w*\b", text):
			if word not in code_words:
				found.append(f"line {number}: '{word}' looks like a name of the code but is not in the function")
			elif word not in step_words:
				found.append(f"line {number}: '{word}' is not in the lines of this step (up to the next comment)")
		if re.search(r"\b0x[0-9A-Fa-f]+|\b[0-9A-F]{4,6}h\b", text):
			found.append(f"line {number}: no addresses or hexadecimal numbers")
		if re.search(r"\b(?:the code|this block|this code|here we|we )\b", text, re.I):
			found.append(f"line {number}: say what the step does in the game, not about the code")
	return found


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


def merge(out, work, refused=()):
	"""The table from the checked answers: each comment keyed by its statement in OUT; the answers' lines named in
	WORK/refused.txt (FUNCTION LINE) are left out (the ones read and found wrong)."""
	out, work = pathlib.Path(out), pathlib.Path(work)
	refused = set()
	if (work / "refused.txt").exists():
		for line in (work / "refused.txt").read_text(encoding="utf-8").splitlines():
			if line.strip() and not line.startswith("#"):
				name, number = line.split()[:2]
				refused.add((name, int(number)))
	edits = {}
	if (work / "edits.json").exists():
		edits = json.loads((work / "edits.json").read_text(encoding="utf-8"))
	where = {}
	for source in sorted(out.glob("*.c")):
		lines = source.read_text(encoding="utf-8").split("\n")
		for name, start, end in functions(lines):
			where[name] = (lines, start, end)
	table = load_table()
	added, failed = 0, []
	# (only the answers whose comments were read against the code: WORK/reviewed.txt, one function a line)
	reviewed = None
	if (work / "reviewed.txt").exists():
		reviewed = {line.split()[0] for line in (work / "reviewed.txt").read_text(encoding="utf-8").splitlines()
		            if line.strip() and not line.startswith("#")}
	answers = [path for path in sorted((work / "answers").glob("*.json")) if "." not in path.stem
	           and (reviewed is None or path.stem in reviewed)]
	for path in answers:
		name = path.stem
		spec = json.loads((work / "spec" / f"{name}.json").read_text(encoding="utf-8"))
		answer = answer_of(path)
		for line, text in edits.get(name, {}).items():
			if text is None:
				answer.pop(line, None)
			else:
				answer[line] = text
		found = problems(answer, spec)
		if found:
			failed.append(f"{name}: {found[0]}")
			continue
		lines, start, end = where[name]
		if "\n".join(lines[start:end + 1]) != spec["text"]:
			failed.append(f"{name}: the function is not the one the task showed")
			continue
		key_of = keys(lines, start, end)
		entries = table.setdefault(name, {})
		entries.clear()
		anchors = sorted(int(line) - 1 for line in answer)
		for line, text in answer.items():
			if (name, int(line)) in refused:
				continue
			at = int(line) - 1
			# a statement with no words of its own (`count = 0u;`) is one the names pass may take away: the comment goes
			# on the first statement of its step that has some
			later = [other for other in anchors if other > at]
			step_end = later[0] if later else end
			said = [other for other in sorted(key_of) if at <= other < step_end and words(lines[other])]
			entries[key_of[said[0] if said else at]] = text
			added += 1
	header = ("# comments inside the long functions, one before each step: FUNCTION KEY@N TEXT (tools/block_comments.py;\n"
	          "# drafted by the local worker from the code, each one read against the code before it was kept)\n")
	body = "".join(f"{function} {key} {text}\n" for function in sorted(table)
	               for key, text in sorted(table[function].items(), key=lambda item: item[0]))
	TABLE.write_text(header + body, encoding="utf-8", newline="\n")
	return f"{added} comments of {len(answers)} answers; {len(failed)} refused" + \
		"".join(f"\n  {line}" for line in failed)


def main(argv):
	if len(argv) >= 2 and argv[0] == "apply":
		print(apply(argv[1]))
		return 0
	if len(argv) >= 4 and argv[0] == "dump":
		print(dump(argv[1], argv[2], argv[3]))
		return 0
	if len(argv) >= 3 and argv[0] == "check":
		return check(argv[1], argv[2])
	if len(argv) >= 3 and argv[0] == "merge":
		print(merge(argv[1], argv[2]))
		return 0
	print(__doc__)
	return 1


if __name__ == "__main__":
	sys.exit(main(sys.argv[1:]))
