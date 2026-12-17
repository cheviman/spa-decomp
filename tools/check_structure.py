"""
Name:        check_structure.py
Description: checks that the C's if, loops, switch and control variables do what the program's jumps do, in every
             function of the TLCS-900/H's program or of the Z80's, the code no scenario runs included
Version:     0.3.0
Created:     29-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
Writes the program's C into a folder (tools/decompile_program.py, or with --sound tools/decompile_sound_program.py)
and, for every function as it is written, runs its control flow graph and the C's tree (the one the writer prints)
on the same made-up decisions, with arcade-decomp's test (tools/core/check_structure.py) and, over it:

- the graph is the one the function had when the writer's passes started: what they do to it after that
  (thread_jumps, join_conditions, and the sound program's copies of loops, small blocks and ways out) is checked too;
- both must run the same statements, one by one, not the same blocks: the frame waits, HALT, SWI, EI, the checks of
  the interrupts, the RETIs' ends, the objects' ends and the calls are statements. A jump on into another function
  (a shared tail) is that function called and then the end, and a switch runs with the addresses it knows;
- a condition comes out the same while nothing it reads was written since it was tested (a register, a flag, a
  temporary, a stack slot; the memory, with any store; all of them but the last two with a call or an effect): a
  test moved past a statement that changes what it reads comes out different. Half of the runs are free: there
  it may come out different after any statement, which reaches what a test made before rules out (not where the
  writer took such a second test out: thread_known_tests);
- the decisions are led to what no run has reached yet, by the shortest way there in the tree (with what comes
  after an if, a loop or a switch, and each copy of a piece of code apart) or in the graph, and then left to chance.
  The shortest way may be one that no run can take (it asks the same twice, and wants two answers): when an answer
  given before keeps a run from the way it is led by, the way out that gave it is longer from then on (and, by less,
  each way a led run took and reached nothing new by), so that the next runs go round it.
  What no run reached was not checked: the report has its count and OUT/structure.txt lists it, with what failed.

Every function the writer is given must be checked: one that is not is a failure, as one that differs or that is
left with a goto. With --faults, each function whose tree is right is then run with one fault of each kind put in
it on purpose (a condition turned around, a statement dropped, two cases of a switch exchanged, an end changed for
another), in a place a run reached: a fault that is not found is a failure. A condition whose two ways run the same
to the end (the same statements, conditions and ends, one by one, followed through the tree: Flow.same) is the same
turned around, so the fault goes in another one; so do two cases of a switch that run the same. That is worked out,
not supposed, and the report has their count and OUT/structure.txt lists them.
--self-test needs no program: the same on graphs made up at random, many with jumps no compiler makes (a difference
there is a fault of the structurer's: docs/notes-structure.md has the ones it found), and on functions made for the
test itself: early returns one after another with copies of a small piece of code among them, where every place must
be reached; places whose shortest way is one no run can take, where every way of the graphs must be; and conditions
whose two ways run the same or nearly, where the first must be told from the second.

Usage: py tools/check_structure.py OUT [--runs N] [--faults] [--sound] [decompile_program.py's own arguments]
       py tools/check_structure.py --self-test [COUNT] [--runs N]
"""
import heapq
import importlib.util
import random
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

LIMIT = 1500         # statements a run goes through
SILENT = 1000        # blocks or rounds a run may go through with no statement: it never ends
TRIES = 12           # times a condition with several parts is made up again to come out as wanted
LED = 400            # led runs a function gets at most
STALLED = 40         # led runs in a row that reach nothing new: the rest is left
FAR = 1 << 30        # further than any place: there is no way there
BLAMED = 16          # how much longer a way gets when the answer it gave keeps a run from the way it is led by
# who leads each run in turn, and how often it leaves a decision to chance (the way led by may need a control variable
# that it does not set)
LEADS = (("tree", 0.0), ("graph", 0.0), ("tree", 0.25), ("graph", 0.25), (None, 0.0))
FAULTS = ("condition", "statement", "cases", "end")


def load_core():
	"""arcade-decomp's check_structure.py, under another name: this file has its name. Its game_profile is the one
	the program's decompiler has put in place by then."""
	path = ROOT / "tools" / "core" / "check_structure.py"
	spec = importlib.util.spec_from_file_location("core_check_structure", path)
	module = importlib.util.module_from_spec(spec)
	found = list(sys.path)
	spec.loader.exec_module(module)
	sys.path[:] = found      # (it puts its folder first: the game's tools of the same names stay before it)
	return module


def distances(ways, todo, costs):
	"""How far the nearest of 'todo' (nodes, and ways out of them as (node, way)) is from each node that leads to one.
	'ways' has {way: the node it goes to} for each node; a way is 1 long, and what 'costs' has for it more."""
	sources = {}
	for here, out in ways.items():
		for way, target in out.items():
			sources.setdefault(target, []).append((here, 1 + costs.get((here, way), 0)))
	found, pending = {}, []
	for place in todo:
		# (a block's label may be a pair too: a node is what 'ways' has)
		here, far = (place, 0) if place in ways else (place[0], costs.get(place, 0))
		if far < found.get(here, FAR):
			found[here] = far
			heapq.heappush(pending, (far, len(pending), here))
	order = len(pending)
	while pending:
		far, _, target = heapq.heappop(pending)
		if far > found[target]:
			continue
		for here, length in sources.get(target, ()):
			if far + length < found.get(here, FAR):
				found[here] = far + length
				order += 1
				heapq.heappush(pending, (far + length, order, here))
	return found


def make_checker(runs, faults):
	"""The checker's classes are made once arcade-decomp's are there to build on (load_core)."""
	core = load_core()
	from decompiler import gotos
	from decompiler import structure as tree_nodes
	from v60 import ir

	class Expressions:
		"""A number for each expression (the same one for equal expressions) and what it reads; and what each list
		of statements says in a trace and writes."""

		def __init__(self):
			self.numbers = {}
			self.known = {}      # id of an expression -> (the expression, its number, what it reads)
			self.lists = {}      # id of a list of statements -> (the list, what it says and writes)

		def said(self, statements):
			"""For each statement: what it says in the trace, and what it writes (None: anything a call may)."""
			found = self.lists.get(id(statements))
			if found is None:
				lines = []
				for statement in statements:
					event = statement
					if isinstance(statement, ir.SetReg):
						written = ("register", statement.index)
					elif isinstance(statement, ir.SetFlag):
						written = ("flag", statement.name)
					elif isinstance(statement, ir.SetTemp):
						written = ("temporary", statement.temp.name)
					elif isinstance(statement, ir.SetStack):
						written = ("slot", statement.offset)
					elif isinstance(statement, ir.Store):
						written = ("memory",)
					else:
						written = None
						if isinstance(statement, ir.Call) and statement.address is None and statement.slot is None:
							event = ("call", statement.target, None)
					lines.append((event, written))
				found = self.lists[id(statements)] = (statements, lines)
			return found[1]

		def look(self, expression):
			found = self.known.get(id(expression))
			if found is None:
				number = self.numbers.setdefault(expression, len(self.numbers))
				reads = set()
				for node in ir.walk(expression):
					if isinstance(node, ir.Reg):
						reads.add(("register", node.index))
					elif isinstance(node, ir.Flag):
						reads.add(("flag", node.name))
					elif isinstance(node, ir.Temp):
						reads.add(("temporary", node.name))
					elif isinstance(node, ir.Stack):
						reads.add(("slot", node.offset))
					elif isinstance(node, ir.Load):
						reads.add(("memory",))
				# (the expression is kept, so that its id stays its own)
				found = self.known[id(expression)] = (expression, number, tuple(sorted(reads, key=repr)))
			return found

	class Decisions:
		"""How the conditions of one run come out: the first of the two that asks makes it up, the other one is
		told the same."""

		def __init__(self, seed, free):
			self.random = random.Random(seed)
			self.free = free
			self.known = {}
			self.made = []         # the answers the condition being decided made up, and all those it asked for
			self.asked = []
			self.gave = {}         # an answer -> the way that gave it, of the one that leads

		def condition(self, key):
			self.asked.append(key)
			found = self.known.get(key)
			if found is None:
				found = self.known[key] = bool(self.random.getrandbits(1))
				self.made.append(key)
			return found

		def case(self, key, values, wanted):
			self.asked = [key]
			found = self.known.get(key)
			if found is None:
				self.made = [key]
				found = self.known[key] = self.random.choice([value for value in values if value in wanted] or values)
			return found

	class Runner(core.Runner):
		"""The core's, with the statements themselves in the trace, what each one writes, and 'done', what the run
		reached of its tree. 'todo', when given, is what no run has reached yet: the run goes to the nearest of it
		by 'flow' (the tree's Flow) and 'costs' (distances), but for 'chance' of its decisions."""

		def __init__(self, decisions, expressions, flow=None, todo=None, costs=None, chance=0.0):
			super().__init__(None)
			self.decisions = decisions
			self.expressions = expressions
			self.flow = flow
			self.todo = todo
			self.chance = chance
			self.costs = {} if costs is None else costs
			self.distances = distances(flow.ways, todo, self.costs) if todo and flow else {}
			self.done = set()
			self.written = {}          # what a statement wrote -> where in the trace
			self.everything = -1       # where the last call or effect is
			self.quiet = 0             # blocks or rounds since the last statement

		# ---- what the run does ----

		def say(self, event):
			self.trace.append(event)
			self.quiet = 0
			if len(self.trace) >= LIMIT:
				raise core.Stop("the run's statements")

		def nothing(self):
			self.quiet += 1
			if self.quiet > SILENT:
				raise core.Stop("goes round with no statement")

		def statements(self, statements):
			if not statements:
				return
			self.quiet = 0
			for event, written in self.expressions.said(statements):
				if written is None:
					self.everything = len(self.trace)
				else:
					self.written[written] = len(self.trace)
				self.trace.append(event)
				if len(self.trace) >= LIMIT:
					raise core.Stop("the run's statements")

		def ending(self, end):
			for event in ending_events(end):
				self.say(event)

		# ---- what comes out of a condition ----

		def key(self, key):
			kind, *values = key
			found = [kind, len(self.trace) if self.decisions.free else None]
			for value in values:
				_, number, reads = self.expressions.look(value)
				found.append(number)
				for read in reads:
					at = self.written.get(read, -1)
					found.append(max(at, self.everything) if read[0] in ("register", "flag", "memory") else at)
			return tuple(found)

		def outcome(self, key):
			return self.decisions.condition(self.key(key))

		def decide(self, condition, wanted, place):
			"""The outcome of 'condition', of the node or block 'place' (None: it has no ways of its own), made up to be
			'wanted' (None: either) where nothing has said it yet."""
			decisions = self.decisions
			for number in range(TRIES, -1, -1):
				decisions.made, decisions.asked = [], []
				value = self.test(condition)
				if wanted is None or value == wanted or not number:
					break
				if not decisions.made:
					self.blame()
					break
				for key in decisions.made:
					del decisions.known[key]
			self.gave(place, value)
			return value

		def gave(self, place, way):
			"""The way out of 'place' that gave what has just been made up."""
			if place is not None:
				self.decisions.gave.update({key: (place, way) for key in self.decisions.made})

		def blame(self):
			"""What was answered before keeps the run from where it is led: the ways that gave it are longer."""
			for way in {self.decisions.gave.get(key) for key in self.decisions.asked} - {None}:
				self.costs[way] = self.costs.get(way, 0) + BLAMED

		def case_value(self, value, values, wanted=(), place=None):
			if isinstance(value, ir.Op) and value.name == "select":
				control, case, rest = value.args
				return case.value if self.test(control) else self.case_value(rest, values, wanted, place)
			ordered = sorted(set(values))
			self.say(("switch", tuple(ordered)))
			self.decisions.made = []
			found = self.decisions.case(self.key(("switch", value)), ordered, wanted)
			if wanted and found not in wanted:
				self.blame()
			self.gave(place, found)
			return found

		# ---- the tree ----

		def far(self, target, controls):
			"""How far what no run has reached is from the node 'target', with the control variables as 'controls'
			say: the tests of them alone on the way go where they go."""
			kept, self.controls = self.controls, dict(controls)
			for _ in range(SILENT):
				node = self.flow.nodes.get(target)
				if isinstance(node, (tree_nodes.If, tree_nodes.Loop)) and node.condition is not None \
						and not reads_state(node.condition):
					target = self.flow.ways[target][self.test(node.condition)]
				elif isinstance(node, tree_nodes.Mark) and not reads_state(node.value):
					self.controls[node.name] = self.test(node.value)
					target = self.flow.ways[target][None]
				else:
					break
			self.controls = kept
			return self.distances.get(target, FAR)

		def left_to_chance(self):
			return self.chance and self.decisions.random.random() < self.chance

		def toward(self, node, ways):
			"""Those of 'ways' out of 'node' that lead soonest to what no run has reached (none: any of them)."""
			if not self.todo or self.left_to_chance():
				return []
			new = [way for way in ways if (id(node), way) in self.todo and (id(node), way) not in self.done]
			if new:
				return new
			goes = self.flow.ways[id(node)]
			found = {way: self.far(goes[way], self.controls) + self.costs.get((id(node), way), 0) for way in ways}
			nearest = min(found.values(), default=FAR)
			return [way for way in ways if found[way] == nearest] if nearest < FAR else []

		def side(self, node, condition):
			"""The outcome of an if's or a loop's condition."""
			wanted = self.toward(node, (True, False))
			value = self.decide(condition, wanted[0] if len(wanted) == 1 else None, id(node))
			self.done.add((id(node), value))
			return value

		def mark(self, node):
			"""A control variable set to a condition: to what leads its tests there."""
			wanted = None
			if self.todo and reads_state(node.value) and not self.left_to_chance():
				after = self.flow.ways[id(node)][None]
				found = {value: self.far(after, {**self.controls, node.name: value}) for value in (True, False)}
				if found[True] != found[False]:
					wanted = found[True] < found[False]
			self.controls[node.name] = self.decide(node.value, wanted, None)

		def node(self, node):
			if isinstance(node, tree_nodes.Code):
				self.done.add(id(node))
				self.statements(node.statements)
			elif isinstance(node, tree_nodes.End):
				self.done.add(id(node))
				self.ending(node.end)
				raise core.Leave()
			elif isinstance(node, tree_nodes.If):
				self.nodes(node.then if self.side(node, node.condition) else node.otherwise)
			elif isinstance(node, tree_nodes.Mark):
				self.mark(node)
			else:
				super().node(node)

		def loop(self, loop, start):
			while True:
				self.nothing()
				if loop.kind == "while" and not self.side(loop, loop.condition):
					return
				try:
					self.nodes(loop.body)
				except core.BreakOut:
					return
				except core.GoRound:
					pass
				if loop.kind == "do" and not self.side(loop, loop.condition):
					return

		def switch(self, switch, start):
			values = [value for found, _ in switch.cases for value in found]
			value = self.case_value(switch.value, values, self.toward(switch, values), id(switch))
			chosen = next((index for index, (found, _) in enumerate(switch.cases) if value in found), None)
			if chosen is None:
				self.say(("no case", value))
				raise core.Leave()
			self.done.add((id(switch), value))
			try:
				for _, body in switch.cases[chosen:]:
					self.nodes(body)
			except core.BreakOut:
				pass

	def reads_state(expression):
		"""Whether it reads the program's state, and not control variables alone."""
		return any(isinstance(part, (ir.Reg, ir.Flag, ir.Temp, ir.Stack, ir.Load, ir.EntryPoint))
		           for part in ir.walk(expression))

	def ending_events(end):
		"""What an end says in a trace. (The writer may write a jump into another function as a call and one way back:
		structure.join_exits.)"""
		if isinstance(end, ir.TailCall):
			return [("call", end.target, end.entry), ("end", ir.Return())]
		return [("end", end)]

	def events_of(node, expressions):
		"""What a piece of code or an end says in a trace; None for another node."""
		if isinstance(node, tree_nodes.Code):
			return [event for event, _ in expressions.said(node.statements)]
		return ending_events(node.end) if isinstance(node, tree_nodes.End) else None

	class Flow:
		"""Where each node of a tree goes: 'ways' has, for the id of each, {which way: the id of the node it goes
		to}, None where it runs off the end. A break and a continue are no nodes: what goes to one goes where it
		does. A loop's node is its test (the "forever" one's, its start)."""

		def __init__(self, tree):
			self.ways, self.nodes = {}, {}
			self.start = self.connect(tree, None, None, None)

		def connect(self, nodes, after, leave, again):
			"""The id of the first node of 'nodes', which go on to 'after'; a break goes to 'leave' and a continue to
			'again'."""
			for node in reversed(nodes):
				after = self.connect_node(node, after, leave, again)
			return after

		def connect_node(self, node, after, leave, again):
			here = id(node)
			if isinstance(node, tree_nodes.Break):
				return leave
			if isinstance(node, tree_nodes.Continue):
				return again
			if isinstance(node, tree_nodes.Label):
				return after
			self.nodes[here] = node
			if isinstance(node, tree_nodes.End):
				self.ways[here] = {}
			elif isinstance(node, tree_nodes.If):
				self.ways[here] = {True: self.connect(node.then, after, leave, again),
				                   False: self.connect(node.otherwise, after, leave, again)}
			elif isinstance(node, tree_nodes.Loop):
				body = self.connect(node.body, here, after, here)
				self.ways[here] = {None: body} if node.kind == "forever" else {True: body, False: after}
				if node.kind == "do":
					return body
			elif isinstance(node, tree_nodes.Switch):
				found, following = {}, after
				for values, body in reversed(node.cases):      # (a case runs on into the next one)
					following = self.connect(body, following, after, again)
					found.update({value: following for value in values})
				self.ways[here] = found
			else:
				self.ways[here] = {None: after}
			return here

		def settled(self, place, expressions):
			"""The next thing that runs from 'place' (a node's id, and how many of its events are done): past what
			says nothing."""
			here, done = place
			passed = set()
			while here is not None and here not in passed:
				node = self.nodes[here]
				if isinstance(node, tree_nodes.Code) and done >= len(node.statements) \
						or isinstance(node, tree_nodes.Loop) and node.kind == "forever":
					passed.add(here)
					here, done = self.ways[here][None], 0
				else:
					break
			return here, done

		def same(self, first, second, expressions):
			"""True when what runs from the nodes 'first' and 'second' is the same to the end, whatever the conditions
			come out as: the same statements (as a trace has them), settings of control variables, conditions,
			switches and ends, in the same order, by the same ways. False when that is not found to be so."""
			pending, seen = [((first, 0), (second, 0))], set()
			while pending:
				a, b = (self.settled(place, expressions) for place in pending.pop())
				if a == b or (a, b) in seen:
					continue
				seen.add((a, b))
				if a[0] is None or b[0] is None:
					return False
				one, other = self.nodes[a[0]], self.nodes[b[0]]
				events = [events_of(node, expressions) for node in (one, other)]
				if None not in events:
					here, there = events[0][a[1]:a[1] + 1], events[1][b[1]:b[1] + 1]
					if here != there:
						return False
					if here:
						pending.append(((a[0], a[1] + 1), (b[0], b[1] + 1)))
					continue      # (neither has one left: both are ends, which said the same)
				if events[0] is not None or events[1] is not None:
					return False
				if isinstance(one, tree_nodes.Mark) or isinstance(other, tree_nodes.Mark):
					if one != other:
						return False
				elif isinstance(one, tree_nodes.Switch) or isinstance(other, tree_nodes.Switch):
					if type(one) is not type(other) or one.value != other.value:
						return False
				elif one.condition != other.condition:
					return False
				if self.ways[a[0]].keys() != self.ways[b[0]].keys():
					return False
				pending += [((target, 0), (self.ways[b[0]][way], 0)) for way, target in self.ways[a[0]].items()]
			return True

	class Graph:
		"""A function's blocks as they were before the writer's passes: its statements are the function's own,
		its blocks' ends copies (the passes change the ends and the lists, not the statements)."""

		def __init__(self, function):
			self.name, self.entry = function.name, function.entry
			self.blocks = {}
			self.edges = set()
			pending = [function.entry]
			while pending:
				label = pending.pop()
				if label in self.blocks:
					continue
				block = function.blocks[label]
				end = block.end
				if isinstance(end, ir.Goto):
					end = ir.Goto(end.target)
				elif isinstance(end, ir.Branch):
					end = ir.Branch(end.condition, end.target, end.otherwise)
				elif isinstance(end, ir.Switch):
					end = ir.Switch(end.address, dict(end.cases))
				self.blocks[label] = (list(block.statements), end)
				for way, target in self.ways(end):
					self.edges.add((label, way))
					pending.append(target)

		@staticmethod
		def ways(end):
			"""(which way, where it goes) for each way a block's end may go."""
			if isinstance(end, ir.Goto):
				return [("goto", end.target)]
			if isinstance(end, ir.Branch):
				return [(True, end.target), (False, end.otherwise)]
			if isinstance(end, ir.Switch):
				return list(end.cases.items())
			return []

	class GraphRunner(Runner):
		def graph(self, graph, todo=None):
			"""Runs the graph; with 'todo' (ways no run has taken), it goes to the nearest one when it can, but for
			'chance' of its decisions."""
			found = distances({here: dict(graph.ways(end)) for here, (_, end) in graph.blocks.items()}, todo,
			                  self.costs) if todo else {}
			label = graph.entry
			try:
				while True:
					self.nothing()
					statements, end = graph.blocks[label]
					self.statements(statements)
					wanted = ()
					if todo and not self.left_to_chance():
						ways = graph.ways(end)
						wanted = [way for way, _ in ways if (label, way) in todo and (label, way) not in self.done]
						if not wanted and ways:
							far = {way: found.get(target, FAR) + self.costs.get((label, way), 0) for way, target in ways}
							wanted = [way for way in far if far[way] == min(far.values())]
					if isinstance(end, ir.Goto):
						way = "goto"
					elif isinstance(end, ir.Branch):
						way = self.decide(end.condition, wanted[0] if len(wanted) == 1 else None, label)
					elif isinstance(end, ir.Switch):
						way = self.case_value(end.address, list(end.cases), wanted, label)
						if way not in end.cases:      # (the tree's, which says other cases: the traces differ)
							self.say(("no case", way))
							break
					else:
						self.ending(end)
						break
					self.done.add((label, way))
					label = dict(graph.ways(end))[way]
			except core.Stop as stop:
				self.trace.append(("stopped", str(stop)))
			return self.trace

	def copied(nodes):
		"""The tree's nodes, each one its own (the copies of a piece of code share theirs); the statements and
		the conditions are the same ones."""
		found = []
		for node in nodes:
			if isinstance(node, tree_nodes.Code):
				node = tree_nodes.Code(node.label, list(node.statements))
			elif isinstance(node, tree_nodes.If):
				node = tree_nodes.If(node.condition, copied(node.then), copied(node.otherwise))
			elif isinstance(node, tree_nodes.Loop):
				node = tree_nodes.Loop(copied(node.body), node.kind, node.condition)
			elif isinstance(node, tree_nodes.Switch):
				node = tree_nodes.Switch(node.value, [(list(values), copied(body)) for values, body in node.cases])
			elif isinstance(node, tree_nodes.End):
				node = tree_nodes.End(node.end)
			elif isinstance(node, tree_nodes.Mark):
				node = tree_nodes.Mark(node.name, node.value)
			found.append(node)
		return found

	def places_of(tree):
		"""What a run can reach in a tree, and its node: each piece of code, each end, each way of a condition and
		each value of a switch. (But the ways of a condition that only reads control variables: its variable may be
		set on every way there. What is inside it counts.)"""
		found = {}
		for node in gotos.walk(tree):
			if isinstance(node, tree_nodes.End) or isinstance(node, tree_nodes.Code) and node.statements:
				found[id(node)] = node
			elif isinstance(node, (tree_nodes.If, tree_nodes.Loop)):
				if node.condition is not None and reads_state(node.condition):
					found[(id(node), True)] = found[(id(node), False)] = node
			elif isinstance(node, tree_nodes.Switch):
				found.update({(id(node), value): node for values, _ in node.cases for value in values})
		return found

	def difference(first, second):
		"""Where two traces go apart, or None."""
		if first == second:
			return None
		at = next((index for index, (a, b) in enumerate(zip(first, second)) if a != b),
		          min(len(first), len(second)))
		return f"at step {at}: the graph {shown(first, at)}, the tree {shown(second, at)}"

	def shown(trace, at):
		return " / ".join(str(event)[:160] for event in trace[at:at + 2]) or "nothing"

	def describe(place, node):
		if isinstance(node, tree_nodes.Code):
			return f"the code at {label_text(node.label)}"
		if isinstance(node, tree_nodes.End):
			return f"an end ({type(node.end).__name__})"
		if isinstance(node, tree_nodes.Switch):
			return f"case {place[1]:06X} of a switch"
		return f"{'if' if isinstance(node, tree_nodes.If) else node.kind} ({str(node.condition)[:160]}) {place[1]}"

	def label_text(label):
		if isinstance(label, tuple):
			return "(" + " ".join(label_text(part) for part in label) + ")"
		return f"{label:06X}" if isinstance(label, int) else str(label)

	class Check:
		"""One function's graph and one tree of it, run together."""

		def __init__(self, graph, tree, name, free):
			self.graph, self.name, self.free = graph, name, free
			self.tree = copied(tree)
			self.expressions = Expressions()
			self.flow = Flow(self.tree)
			self.places = places_of(self.tree)
			self.all = set(self.places)
			self.left, self.ways = set(self.all), set(graph.edges)
			self.ran = 0
			# how much longer each way is (distances), for the runs led by the tree and by the graph: one more each time
			# one took it and reached nothing new, and BLAMED when it kept one from its way (Runner.blame)
			self.costs = {"tree": {}, "graph": {}}
			self.gained = False
			self.problem = None

		def run(self, number, lead, chance, free):
			"""One run of the two, 'lead' ("tree", "graph" or None) the one that goes to what is left, but for
			'chance' of the tree's decisions. The other one is told what came out."""
			decisions = Decisions(f"{self.name} {number}", free)
			graph = GraphRunner(decisions, self.expressions, costs=self.costs["graph"],
			                    chance=chance if lead == "graph" else 0.0)
			tree = Runner(decisions, self.expressions, self.flow, self.left if lead == "tree" else None,
			              self.costs["tree"], chance)
			if lead == "tree":
				second = tree.run(self.tree)
				first = graph.graph(self.graph)
			else:
				first = graph.graph(self.graph, self.ways if lead == "graph" else None)
				second = tree.run(self.tree)
			self.ran += 1
			return difference(first, second), graph, tree

		def step(self, lead, chance, free):
			"""A run that counts: False when it finds a difference."""
			found, graph, tree = self.run(self.ran, lead, chance, free and self.free)
			if found is not None:
				self.problem = f"{self.name}: run {self.ran} differs {found}"
				return False
			before = len(self.left) + len(self.ways)
			self.left -= tree.done
			self.ways -= graph.done
			self.gained = len(self.left) + len(self.ways) < before
			if lead is not None and not self.gained:
				costs = self.costs[lead]
				for way in tree.done if lead == "tree" else graph.done:
					if isinstance(way, tuple):
						costs[way] = costs.get(way, 0) + 1
			return True

		def alike(self, node, first, second):
			"""Whether two ways out of 'node' run the same to the end (Flow.same)."""
			ways = self.flow.ways[id(node)]
			return self.flow.same(ways[first], ways[second], self.expressions)

		def same_both_ways(self):
			"""The conditions of the program's state whose two ways run the same: turned around, they change nothing."""
			return [node for node in gotos.walk(self.tree)
			        if isinstance(node, (tree_nodes.If, tree_nodes.Loop)) and (id(node), True) in self.places
			        and self.alike(node, True, False)]

		def check(self, runs):
			"""Led runs until nothing is left or nothing new is reached, then 'runs' left to chance."""
			for free in (False, True):
				stalled = 0
				while (self.left or self.ways) and stalled < STALLED and self.ran < LED:
					if not self.step(*LEADS[self.ran % len(LEADS)], free):
						return False
					stalled = 0 if self.gained else stalled + 1
			return all(self.step(None, 0.0, number % 2 == 1) for number in range(runs))

		def fault(self, kind, randomness):
			"""Puts a fault of 'kind' in a copy of the tree, in a place a run reached: the copy's check, or None
			when the function has no such place."""
			twin = Check(self.graph, self.tree, self.name, self.free)
			# (the copy's nodes are in the tree's order: the places reached are the same ones)
			order = dict(zip(order_of(self.tree), order_of(twin.tree)))
			reached = [(order[place[0]], place[1]) if isinstance(place, tuple) else (order[place], None)
			           for place in self.places if place not in self.left]
			nodes = {id(node): node for node in gotos.walk(twin.tree)}
			both = Counter(node for node, way in reached if way in (True, False) and isinstance(way, bool))
			if kind == "condition":
				# (one whose two ways run the same is the same turned around)
				places = [nodes[found] for found, count in both.items() if count == 2
				          and not twin.alike(nodes[found], True, False)]
				if not places:
					return None
				node = randomness.choice(places)
				node.condition = tree_nodes.negate(node.condition)
			elif kind == "statement":
				places = [nodes[found] for found, way in reached if isinstance(nodes[found], tree_nodes.Code)]
				if not places:
					return None
				node = randomness.choice(places)
				del node.statements[randomness.randrange(len(node.statements))]
			elif kind == "cases":
				# (two cases that run the same are the same exchanged)
				places = [(node, first, second) for node in nodes.values() if isinstance(node, tree_nodes.Switch)
				          and any(found == id(node) for found, _ in reached)
				          for first in range(len(node.cases)) for second in range(first)
				          if not twin.alike(node, node.cases[first][0][0], node.cases[second][0][0])]
				if not places:
					return None
				node, first, second = randomness.choice(places)
				(a, body_a), (b, body_b) = node.cases[first], node.cases[second]
				node.cases[first], node.cases[second] = (b, body_a), (a, body_b)
			else:
				places = [nodes[found] for found, way in reached if isinstance(nodes[found], tree_nodes.End)]
				if not places:
					return None
				node = randomness.choice(places)
				node.end = ir.TailCall(0 if getattr(node.end, "target", None) != 0 else 1)
			return Check(self.graph, twin.tree, self.name, self.free)

	def order_of(nodes):
		return [id(node) for node in gotos.walk(nodes)]

	class Checker:
		"""Takes the graphs as the writer's emitter is made, and each tree as the writer takes it."""

		def __init__(self):
			self.graphs = {}
			self.checked = Counter()       # entry -> how many trees of it (the sound program's has several ways)
			self.problems = []
			self.unreached = []
			self.places = self.reached = self.ways = self.taken = self.ran = 0
			self.effects = Counter()
			self.faults = {kind: [0, 0] for kind in FAULTS}
			self.missed = []
			self.alike = []          # the conditions whose two ways run the same
			self.seconds = 0.0

		def take(self, functions):
			for entry, function in functions.items():
				self.graphs[entry] = Graph(function)
				for statements, end in self.graphs[entry].blocks.values():
					for statement in statements:
						if isinstance(statement, ir.Effect):
							self.effects[statement.name] += 1
						elif isinstance(statement, ir.Call):
							self.effects["a call through a register" if statement.target is None else "a call"] += 1
					self.effects[f"a block that ends in a {type(end).__name__}"] += 1

		def tree(self, function, tree, labels):
			start = time.time()
			name = f"{function.name} ({function.entry:06X})"
			self.checked[function.entry] += 1
			if self.checked[function.entry] > 1:
				name += f" way {self.checked[function.entry]}"
			graph = self.graphs.get(function.entry)
			left = sum(1 for node in gotos.walk(tree) if isinstance(node, tree_nodes.Goto))
			if graph is None:
				self.problems.append(f"{name}: written, and the emitter was not given it")
			elif left or labels:
				self.problems.append(f"{name}: {left} gotos left")
			else:
				check = Check(graph, tree, name, not any(isinstance(label, tuple) and label[0] == "known"
				                                         for label in function.blocks))
				if not check.check(runs):
					self.problems.append(check.problem)
				else:
					self.count(check)
					if faults:
						self.put_faults(check)
				self.ran += check.ran
			self.seconds += time.time() - start

		def turn_first(self, function, tree):
			"""(the self-test's) Whether the two ways of the tree's first if are taken as the same, and whether the test
			finds a difference when that if, and nothing else, is turned around."""
			graph = self.graphs[function.entry]
			check = Check(graph, tree, function.name, True)
			first = next(node for node in gotos.walk(check.tree) if isinstance(node, tree_nodes.If))
			alike = check.alike(first, True, False)
			first.condition = tree_nodes.negate(first.condition)
			return alike, not Check(graph, check.tree, function.name, True).check(runs)

		def count(self, check):
			self.places += len(check.all)
			self.reached += len(check.all) - len(check.left)
			self.ways += len(check.graph.edges)
			self.taken += len(check.graph.edges) - len(check.ways)
			for place in sorted(check.left, key=str):
				self.unreached.append(f"{check.name}: the tree's {describe(place, check.places[place])}")
			for label, way in sorted(check.ways, key=str):
				which = f"{way:06X}" if isinstance(way, int) and not isinstance(way, bool) else way
				self.unreached.append(f"{check.name}: the graph's way {which} from {label_text(label)}")

		def put_faults(self, check):
			self.alike += [f"{check.name}: {'if' if isinstance(node, tree_nodes.If) else node.kind} "
			               f"({str(node.condition)[:160]})" for node in check.same_both_ways()]
			for kind in FAULTS:
				randomness = random.Random(f"{check.name} {kind}")
				twin = check.fault(kind, randomness)
				if twin is None:
					continue
				self.faults[kind][0] += 1
				if not twin.check(runs):
					self.faults[kind][1] += 1
				else:
					self.missed.append(f"{check.name}: a fault not found ({kind})")

		def report(self, out, what):
			skipped = [graph for entry, graph in self.graphs.items() if not self.checked[entry]]
			self.problems += [f"{graph.name} ({graph.entry:06X}): not checked, the writer took no tree of it"
			                  for graph in skipped]
			print(f"structure:  {len(self.graphs)} functions of {what}, {len(self.graphs) - len(skipped)} checked ("
			      f"{sum(self.checked.values())} trees, {self.ran} runs, {self.seconds:.0f} s), "
			      f"{len(skipped)} skipped, {len(self.problems)} problems")
			print(f"            reached {self.reached} of {self.places} places of the trees and {self.taken} of "
			      f"{self.ways} ways of the graphs; {len(self.unreached)} were not")
			print("            in the graphs: " + ", ".join(f"{name} {count}" for name, count in sorted(self.effects.items())))
			if faults:
				print("faults:     " + ", ".join(f"{kind}: {found} of {put} found"
				                                  for kind, (put, found) in self.faults.items()))
				print(f"            no fault in {len(self.alike)} conditions whose two ways run the same")
				if not any(put for put, _ in self.faults.values()):
					self.problems.append("no fault could be put in any function")
			for problem in (self.problems + self.missed)[:40]:
				print(f"  {problem}")
			if out is not None:
				lines = ["# problems"] + self.problems + ["# faults not found"] + self.missed \
					+ ["# conditions whose two ways run the same (turned around, they change nothing: no fault there)"] \
					+ self.alike + ["# what no run reached"] + self.unreached
				(out / "structure.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
				print(f"            {out / 'structure.txt'}")
			if not self.graphs:
				print("structure:  the writer was given no function")
				return 1
			return 1 if self.problems or self.missed else 0

	return Checker()


def hook(checker):
	"""Puts 'checker' where the writer gets its functions (arcade-decomp's emit.Emitter, which the TLCS-900/H's and
	the Z80's are made from, when the data flow's passes are done) and its trees (structure.structured)."""
	from decompiler import emit, structure
	make, structured = emit.Emitter.__init__, structure.structured

	def made(self, functions, *rest, **named):
		checker.take(functions)
		make(self, functions, *rest, **named)

	def taken(function, control_name, *rest):
		tree, labels = structured(function, control_name, *rest)
		checker.tree(function, tree, labels)
		return tree, labels
	emit.Emitter.__init__ = made
	structure.structured = taken


def self_test(count, runs):
	"""The check on graphs made up at random, with nothing of the program's: no function may differ, and every
	fault put in them must be found."""
	import types
	profile = types.ModuleType("game_profile")
	profile.ROOT = ROOT
	sys.modules["game_profile"] = profile
	sys.path.insert(0, str(ROOT / "tools" / "core"))
	checker = make_checker(runs, True)
	from decompiler import structure
	from decompiler.function import Block, Function
	from decompiler.gotos import GotoError
	from v60 import ir
	refused = 0
	for number in range(count):
		chance = random.Random(f"graph {number}")
		size = chance.randint(1, 14)
		function = Function(0x200000 + number, f"made_{number}")
		labels = [function.entry] + [0x100 * index + 0x1000 for index in range(1, size)]

		def statement(place):
			value = ir.const(place, 32)
			return chance.choice((
				lambda: ir.SetReg(chance.randrange(4), value),
				lambda: ir.Store(ir.const(0x4000 + place, 32), ir.Reg(chance.randrange(4)), 8),
				lambda: ir.Effect(chance.choice(("frame_wait", "halt", "interrupt_check")), (value,)),
				lambda: ir.Call(target=0x300000 + place, return_address=0)))()

		def condition():
			first, second = ir.Reg(chance.randrange(4)), ir.Reg(chance.randrange(4))
			name = chance.choice(("eq", "ne", "lt", "le", "ult", "ule"))
			return ir.op(name, (first, second), 1)
		for index, label in enumerate(labels):
			block = Block(label, [statement(16 * index + inner) for inner in range(chance.choice((0, 1, 1, 2, 5)))])
			kind = chance.random()
			if index == size - 1 or kind < 0.08:
				block.end = chance.choice((ir.Return(), ir.TailCall(0x310000), ir.InterruptReturn(ir.const(0, 32))))
			elif kind < 0.3:
				block.end = ir.Goto(chance.choice(labels))
			elif kind < 0.4:
				block.end = ir.Switch(ir.Reg(0), {0x200100 + 4 * case: chance.choice(labels)
				                                  for case in range(chance.randint(2, 5))})
			else:
				# (both ways to one place is no branch: turning it around changes nothing)
				near = labels[max(0, index - 3):index + 4]
				onward = chance.choice([other for other in near if other != labels[index + 1]])
				block.end = ir.Branch(condition(), onward, labels[index + 1])
			function.blocks[label] = block
		checker.take({function.entry: function})
		try:
			tree, left = structure.structured(function, lambda label: f"to_{label:06X}")
		except GotoError:
			# (a graph the structurer says it cannot write, as it would stop the program's C: nothing to check)
			refused += 1
			del checker.graphs[function.entry]
			continue
		checker.tree(function, tree, left)
	print(f"self-test:  {count} graphs, {refused} the structurer refuses")
	status = checker.report(None, "the self-test")
	early = make_checker(runs, True)
	for depth in (8, 14, 20):
		for variant in range(6):
			function = early_returns(depth, variant)
			early.take({function.entry: function})
			early.tree(function, *structure.structured(function, lambda label: f"to_{label:06X}"))
	turned = make_checker(runs, True)
	for depth in (4, 8, 12):
		for tests in (1, 2, 3):
			function = detour(depth, tests)
			turned.take({function.entry: function})
			turned.tree(function, *structure.structured(function, lambda label: f"to_{label:06X}"))
	# (here nothing is impossible, so what was not reached is the leading's fault)
	early.problems += early.unreached
	status = early.report(None, "early returns and copies") or status
	# (nor in these graphs; but a copy of a test in the tree, where its answer is known, has an impossible way)
	turned.problems += [line for line in turned.unreached if ": the graph's" in line]
	status = turned.report(None, "detours (every way of the graphs)") or status
	# the two ways of a condition, the same and then with one thing changed in one of them
	for changed in TWO_WAYS:
		pair = make_checker(runs, True)
		function = two_ways(changed)
		pair.take({function.entry: function})
		tree, labels = structure.structured(function, lambda label: f"to_{label:06X}")
		alike, found = pair.turn_first(function, tree)
		pair.tree(function, tree, labels)
		# (turned around, the same ones must change nothing, and the others must be found)
		right = (alike, found) == ((True, False) if changed is None else (False, True)) \
			and len(pair.alike) == int(changed is None) and not pair.problems and not pair.missed
		print(f"two ways:   {'the same' if changed is None else 'unlike in ' + changed}: taken as "
		      f"{'the same' if alike else 'unlike'}; turned around, {'a' if found else 'no'} difference is found"
		      f"{'' if right else ' (WRONG)'}")
		status = status or (0 if right else 1)
	return status


def early_returns(depth, variant):
	"""A function of 'depth' tests, each after a call, that end it early: every third one by a small piece of code they
	share (a test, and its two ways to the same end), which the tree has a copy of for each."""
	from decompiler.function import Block, Function
	from v60 import ir
	entry = 0x280000 + 0x100 * depth + variant
	function = Function(entry, f"early_{depth}_{variant}")
	shared, kept, end = 0x5000, 0x5010, 0x5020

	def put(label, statements, way_out):
		function.blocks[label] = Block(label, statements, way_out)

	def step(number):
		return 0x1000 + number if number else entry
	for number in range(depth):
		own = 0x6000 + number
		leaves = shared if (number + variant) % 3 == 0 else own
		put(step(number), [ir.Call(target=0x300000 + number, return_address=0), ir.SetReg(1, ir.const(number, 32))],
		    ir.Branch(ir.op("eq", (ir.Reg(0), ir.const(number, 32)), 1), leaves, step(number + 1)))
		if leaves == own:
			put(own, [ir.SetReg(2, ir.const(number, 32))], ir.Return())
	put(step(depth), [ir.SetReg(2, ir.const(depth, 32))], ir.Goto(shared))
	put(shared, [ir.Call(target=0x310000, return_address=0)],
	    ir.Branch(ir.op("ne", (ir.Reg(0), ir.const(0, 32)), 1), kept, end))
	put(kept, [ir.SetReg(3, ir.const(1, 32)), ir.Effect("halt")], ir.Goto(end))
	put(end, [ir.Store(ir.const(0x4000, 32), ir.Reg(3), 8)], ir.TailCall(0x320000))
	return function


def detour(depth, tests):
	"""A function whose shortest way to 'depth' tests in a row is one no run can take: it has 'tests' tests that lead
	straight to the same tests again, with nothing between, and want the other answer. The way there is longer, by
	calls after which the tests are asked again. Every way of its graph can be taken."""
	from decompiler.function import Block, Function
	from v60 import ir
	entry = 0x290000 + 0x100 * depth + tests
	function = Function(entry, f"detour_{depth}_{tests}")

	def put(label, statements, way_out):
		function.blocks[label] = Block(label, statements, way_out)

	def call(number):
		return ir.Call(target=0x300000 + number, return_address=0)

	def asked(number):
		return ir.op("eq", (ir.Reg(0), ir.const(number, 32)), 1)
	first, again, deep, out = 0x1000, 0x2000, 0x3000, 0x4000
	# each of the first tests goes to its own again (yes), or on (no); after the last, by the calls
	for number in range(tests):
		put(entry if not number else first + number, [call(0)] if not number else [],
		    ir.Branch(asked(number), again + number, first + number + 1))
	for number in range(6):
		put(first + tests + number, [call(1 + number)], ir.Goto(first + tests + number + 1))
	put(first + tests + 6, [call(7)], ir.Switch(ir.Reg(1), {0x200000 + 4 * number: again + number for number in range(tests)}
	                                  | {0x300000: out}))
	for number in range(tests):
		put(again + number, [], ir.Branch(asked(number), out + 1 + number, deep))
		put(out + 1 + number, [ir.SetReg(2, ir.const(number, 32))], ir.Return())
	for number in range(depth):
		put(deep + number, [call(20 + number)], ir.Branch(asked(100 + number), deep + number + 1, out))
	put(deep + depth, [ir.SetReg(2, ir.const(99, 32))], ir.TailCall(0x320000))
	put(out, [ir.SetReg(2, ir.const(98, 32))], ir.Return())
	return function


TWO_WAYS = (None, "a statement", "the end", "a condition", "the order", "the last statement")


def two_ways(changed):
	"""A function that only asks one condition, whose two ways are the same code at two places, with calls that come back
	to different addresses, a loop and a condition of their own; or with what 'changed' says changed in one."""
	from decompiler.function import Block, Function
	from v60 import ir
	entry = 0x2A0000
	function = Function(entry, "two_ways")
	function.blocks[entry] = Block(entry, [ir.Call(target=0x300000, return_address=0)],
	                               ir.Branch(ir.op("ult", (ir.Reg(0), ir.const(16, 32)), 1), 0x1000, 0x2000))
	for start in (0x1000, 0x2000):
		other = changed if start == 0x2000 else None
		head = [ir.SetReg(1, ir.const(8 if other == "a statement" else 7, 32)),
		        ir.Call(target=0x310000, return_address=start)]
		last = [ir.Store(ir.const(0x4000, 32), ir.Reg(2), 8),
		        ir.Effect("halt" if other == "the last statement" else "frame_wait")]
		function.blocks[start] = Block(start, head[::-1] if other == "the order" else head, ir.Goto(start + 1))
		function.blocks[start + 1] = Block(start + 1, [ir.Call(target=0x310004, return_address=start + 1)], ir.Branch(
			ir.op("eq", (ir.Reg(0), ir.const(6 if other == "a condition" else 5, 32)), 1), start + 1, start + 2))
		function.blocks[start + 2] = Block(start + 2, last, ir.TailCall(0x320004 if other == "the end" else 0x320000))
	return function


def main():
	arguments = sys.argv[1:]
	runs = 20
	if "--runs" in arguments:
		at = arguments.index("--runs")
		runs = int(arguments[at + 1])
		del arguments[at:at + 2]
	if "--self-test" in arguments:
		arguments.remove("--self-test")
		return self_test(int(arguments[0]) if arguments else 300, runs)
	faults, sound = "--faults" in arguments, "--sound" in arguments
	arguments = [argument for argument in arguments if argument not in ("--faults", "--sound")]
	if not arguments or arguments[0].startswith("-"):
		raise SystemExit(__doc__)
	out = Path(arguments.pop(0))
	out.mkdir(parents=True, exist_ok=True)
	if sound:
		import decompile_sound_program as program
		sys.argv = ["decompile_sound.py", "--out", str(out), "--timing", str(out / "timing.txt")] + arguments
		write, what = program.decompile_sound.main, "the Z80's program"
	else:
		import decompile_program as program
		sys.argv = ["decompile_program.py", "--out", str(out)] + arguments
		write, what = program.main, "the TLCS-900/H's program"
	checker = make_checker(runs, faults)
	hook(checker)
	status = write()
	if status:
		print("structure:  the program's C was not written to its end")
	return checker.report(out, what) or status or 0


if __name__ == "__main__":
	sys.exit(main())
