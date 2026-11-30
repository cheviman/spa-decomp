# The structure test (29-11-2026)

The 54 scenarios run 73.64% of the program's instructions. What they never run has no frame to compare, so each
function's C is checked against its own graph: `tools/check_structure.py` runs a function's control flow graph and
the C's tree, the one the writer prints, on the same made-up decisions, and both must do the same. It is
arcade-decomp's `check_structure.py` (its `Runner`, its conditions) with what this program needs.

## What it checks

- **Where it takes the functions and the trees**: it does not repeat `write_c`. It hooks arcade-decomp's
  `emit.Emitter` (made when the data flow's passes are done, with the functions) and `structure.structured` (which the
  writer calls for each tree it prints), and runs `decompile_program.main()` or, with `--sound`,
  `decompile_sound.main()` as `decompile_sound_program.py` sets it up. So a run of it also writes the C, in its OUT,
  and takes as long as writing it, plus the test. Any option it does not know goes to `decompile_program.py`.
- **The graph is the one from before the writer's passes.** The core's test compares the tree with the graph the
  structurer has already changed. Here `thread_jumps`, `join_conditions` and, in the sound program, the copies of
  loops and small blocks and the ways out joined in one (`split_loop_entries`, `split_shared_blocks`,
  `thread_known_tests`, `join_exits`) are in what is checked. Every way the writer tries for a function is checked,
  the one the C keeps among them.
- **The statements, one by one, not the blocks' labels**: a statement dropped, repeated or moved is found. The
  effects of this CPU are statements, and so are checked: frame waits, HALT, SWI, EI and the checks of the interrupts
  after it, the RETIs of the system calls, an object's end, the jumps and calls no scenario took, LDC. What ends the
  function is checked too (RET, RETI, a jump on into another function). A shared tail that is a function is checked
  as that function called and then the end, as the writer may write it (`join_exits`); one that was copied into its
  callers is their statements. A switch runs with the set of the addresses it knows, so a case lost is found even in
  a run that takes another.
- **The conditions**: one comes out the same, in both and in one run, while nothing it reads was written since it was
  tested: a register, a flag, a temporary, a stack slot, the memory (any store). A call or an effect may change
  everything but the temporaries and the slots. Half of the runs left to chance are free: a condition may come out
  different after any statement, which reaches the code a test made before rules out. They are not done where the
  writer took such a second test out (`thread_known_tests`).
- **Coverage**: the runs are led to what no run reached yet, by the shortest way there, the tree's and the graph's in
  turn; then `--runs` (20) are left to chance. The tree's ways (`Flow`, since 0.2.0) go on past an if, a loop and a
  switch, have each copy of a piece of code apart, and take the tests of control variables where the variables'
  values go. One led run in five leaves a quarter of its tree's decisions to chance, one a quarter of its graph's and
  one all of them, as the shortest way may need a variable it does not set. The shortest way may also be one no run can take: it asks
  the same thing twice and wants two answers. Since 0.3.0, when the answer given before keeps a run from the way it is
  led by, the way out that gave that answer is 16 longer from then on, and the next runs go round it. Each way a led
  run took is 1 longer too when the run reached nothing new. The report has how many places of the trees (a piece of code, an end, each way of a condition,
  each value of a switch) and ways of the graphs were reached, and `OUT/structure.txt` lists those that were not:
  they were not checked. The ways of a test that only reads control variables are not counted, as one of them may
  never happen.

It exits with an error when a function differs, is left with a goto, or was given to the writer and not checked, and
when the C is not written to its end (a function that does not lift or that cannot be written stops it there).

## That it can fail

`--faults` puts, in each function whose tree is right, one fault of each kind, where the runs reached: a condition
turned around, a statement dropped, two cases of a switch exchanged (two that do not do the same), and an end changed
for another. Each must be found; one that is not is listed and is an error.

**A fault that changes nothing is none.** A condition whose two ways run the same to the end is the same turned around.
Since 0.3.0 the test works that out, and puts the fault in another condition of the function. It follows both ways
through the tree together (`Flow.same`), and they are the same only if every statement, condition, switch and end is,
one by one, up to the end of the function or to where they come together. If it cannot tell, they are not the same, and
the fault stays there and must be found. It does the same for two cases of a switch. None of it changes what is
compared, nor takes a function out: the report counts those conditions and `OUT/structure.txt` lists them.

`--self-test [COUNT]` needs no program: the same on graphs made up at random, with their faults. The graphs jump
anywhere, as no compiler does, so it is the structurer's test as well. Since 0.2.0 it then does 18 functions made of
early returns, with copies of a small piece of code among them. There nothing is impossible, so a place that is not
reached is a failure: it tests the leading. 0.1.0's does not reach 91 of their 1722 places (`--runs 10`); 0.2.0's
reaches them all. Since 0.3.0 it also does:

- 9 functions whose shortest ways ask the same thing twice and want two answers. Every one of the 297 ways of their
  graphs must be run. 0.2.0 leaves 107 of them, and 0.3.0 none. 59 of the 743 places of their trees are left. They are
  copies behind the same test twice, as in Obj04_Main below. They were not looked at one by one: the same 59 are left
  with a blame of 4, 8, 16, 32 and 64. They do not count as a failure.
- a condition whose two ways run the same, and five where they differ in one thing: a statement, the last statement,
  the order of two, a condition, the end. The first must be taken as the same, and turned around must give no
  difference. The other five must be told from it, and turned around must each be found. With `Flow.same` changed to
  say always yes, or always no, the self-test fails.

## What the self-test found: two faults in arcade-decomp's `gotos.py`

Both write a C that does something else than the graph, where `gotos.py` takes a goto out with a new loop
(`new_loop`):

1. `rewrite_exits`: a `continue` in a **switch** that goes into the new do-while becomes `next_round = true; break;`.
   In the switch that break leaves only the switch, and what follows it in the new loop runs. It needs
   `if (next_round) break;` after the switch, and after each switch around that one.
2. `into`: a goto into the new loop skips what is before it with `if (!to_X) { ... }`, and `new_loop`'s
   `next_round = false` is in there. When an outer loop comes round, the variable still holds what the last round
   left. The smallest case has three blocks.

What was run, and on what (none of it the program's functions):

| `gotos.py` | graphs | `--runs` | that differ |
|---|---|---|---|
| as it is (11a1f34) | 350 of the self-test | 8 | 7 |
| as it is | 120 of the self-test | 5 | 1 |
| the first fix, its function replaced at run time | 350 of the self-test | 8 and 10 | 2 |
| the first fix, replaced at run time | 766 of 3 to 6 blocks (a scratch script) | 12 | at least 1 |
| both fixes, replaced at run time | 350 of the self-test | 10 | 0 |
| both fixes, replaced at run time | 651 of 3 to 6 blocks (the first ones of the 766, the one that differed among them) | 12 | 0 |
| **the patch's file**, loaded in place of the core's | 250 of the self-test | 10 | 0 |
| as it is, by the coordinator (0.1.0) | 350 of the self-test | 10 | 7, the same ones |
| the patch's file in the core, by the coordinator (0.1.0) | 350 of the self-test | 10 | 0 |
| as it is (0.2.0) | 350 of the self-test | 10 | 7, the same ones |
| the patch's file, loaded in place of the core's (0.2.0) | 350 of the self-test | 10 | 0 |
| as it is (0.3.0) | 350 of the self-test | 10 | 7, the same ones (exit 1) |
| the patch's file, loaded in place of the core's (0.3.0) | 350 of the self-test | 10 | 0 (exit 0) |

The rows with no version were run by this session while it wrote 0.1.0. The first one and the 8 of the third are from
before the last changes to how the faults are chosen (which do not touch the comparison). In the rows that load the
patch's file (the same file in all), it was compared with the core's after `git apply` of the patch, and is the same. That a tree with neither case is
the same with the patch was read in the code, not run.

**Neither fault is in this game's C**: without the patch, every function of both programs passes (below). So the
patch is not in this project: it is arcade-decomp's, for when the other games are checked with it.

## What it does not check

- **The IR against the original**: that is `lift_check` (each instruction), and the scenarios.
- **What the printer does with the tree**: the text of the statements and the conditions, a switch's values turned
  into an index or an offset (`switch_index`, `offset_switch`), a run of the same lines written as a loop
  (`rerolled`), the results copied back or passed on (`copy_out`, `forward_results`), an assignment of a variable to
  itself left out. The scenarios check those in what they run.
- **A value that decides something twice**: the decisions are made up, so a condition on a value and another one that
  the value makes impossible may come out together, in both. That only adds paths the program never takes.
- **Runs past 1500 statements**, or past 1000 blocks with none: both are cut at the same statement, and what they ran
  is compared.

## Results

The coordinator's runs, all on arcade-decomp 11a1f34 **without** `core-gotos.patch`, with `--faults`. **0.3.0 has not been
run on either program yet, nor has 0.2.0 on the Z80's.** The first ones are of the C from before the flags' work, with
0.1.0. The move from 279e055 to 11a1f34 gives the same C of the program, byte for byte, and the same
C of the sound program.

| | TLCS-900/H | Z80 |
|---|---|---|
| functions, checked, skipped | 3099, 3099, 0 | 69, 69, 0 |
| trees (each way the writer tries) | 3099 | 229 |
| runs | 72042 | 5341 |
| **problems** | **0** (exit 0) | **0** (exit 0) |
| places of the trees reached | 36191 of 36208 | 3452 of 3452 |
| ways of the graphs reached | 22845 of 22845 | 2024 of 2024 |
| faults found | condition 1800 of 1800, statement 3004 of 3004, cases 45 of 45, end 3095 of 3095 | condition 140 of 140, statement 229 of 229, cases 5 of 5, end 229 of 229 |
| time | 10 s of the test (2 min 10 s with the writing, from the kept analysis) | 1 s of the test |

In the program, 7944 faults were put and all were found: 1800 + 3004 + 45 + 3095. The test's C was the same as the C
the coordinator had, byte for byte. The self-test's runs are in the table above; with 0.1.0 its faults were 943 of 943
without the patch, and 967 of 967 with it.

Then the program's C with the flags' work (flags-1 to 3), with nothing skipped in either run:

| | 0.1.0 | 0.2.0 |
|---|---|---|
| functions, checked, skipped | 3099, 3099, 0 | 3099, 3099, 0 |
| runs | 72465 | 70796 |
| **problems** | **0** | **0** |
| places of the trees reached | 34168 of 34206 | 34204 of 34206 |
| ways of the graphs reached | 22837 of 22845 | 22843 of 22845 |
| faults found | condition 1800 of 1800, statement 3003 of 3003, cases 45 of 45, end 3095 of 3095 | condition **1799 of 1800**, statement 3003 of 3003, cases 45 of 45, end 3095 of 3095 |
| exit | 0 | **1**: the fault not found |

0.2.0 and 0.3.0 change what leads the runs, and 0.3.0 where a fault goes. What is compared is 0.1.0's: the trace, the
conditions and the graphs. With another order of runs, the count of runs, the places the faults go in and how many
there are can change. For the same C, the functions, the places and the ways cannot.

### The fault 0.2.0 did not find: one that changes nothing

It was in `Bios_PrepScreen` (FF1EE3), in `if (CartHdr_System >= 0x10u)` turned around. The C that each way runs is the
same to the end of the function, statement by statement, so that fault **cannot change what the function does**. It is
not that the test missed it. It was also true with 0.1.0, whose runs put that function's fault elsewhere.

0.3.0 does not allow it by name, nor as a fault that may be missed. It works out that the two ways are the same
(above), says so in the report and puts the fault in another condition. `Bios_PrepScreen` has another, `t1 != 0u`. The
coordinator's run must show this: that function in the list, and every fault found. **It has not been seen yet.**

### The 2 places and 2 ways 0.2.0 left

Read in the C and in the listing. Three are impossible, and the test missed one:

| Function | Left | Can a run get there? |
|---|---|---|
| Obj04_Main | 2 places | **no**: they are in the last copy, where `+41 != 0 && +43 == 0` is tested right after `+41 != 0` came out false. It is the same byte, and there is no statement between the two |
| Obj1D_Main | 1 way, from 3D3250 | **no**: it is the False way of the `JR PL` at 3D3250, which is reached only when the `JR MI` at 3D324E was not taken, with the same flags. Both its ways go to 3D3252 as well, so it decides nothing |
| r0C_Best_Main | 1 way, from 3D88D9 | **yes, and the test missed it**: it is the True way, to 3D88E1. It takes +39 other than 1, GetLastTrialAct at 0Ch or more, +3D other than 0Ch, then +39 other than 1 again, +3D at 0Bh, and GetLastTrialAct at 0Ch or more again. If that function returns the same both times, the second one must be so |

**Why the third one was missed**: 0.2.0 led by the shortest way, where +39 is 1, and that later needs +39 not to be 1.
No run can take it, so each of those runs was lost, and the next one was led by the same way. 0.3.0 makes the
way that answered "+39 is 1" longer, and goes round it. Made-up functions of that shape are in the self-test (above).
So **what is expected of 0.3.0 on this C is 3 left**, the two of Obj04_Main and the one of Obj1D_Main, which nothing
can reach. That is not from a run.

### The 17 places no run reached with 0.1.0, before the flags' work

They are in six functions of the program. All 22845 ways of the graphs were run, so each of those pieces of code was
run and compared somewhere. What was not is **one copy of it in the tree** (the structurer writes a small end again
where it is jumped to), or one way of that copy's test.

**What was read**: the six functions' C (`structure.txt` does not say which copy each place is in, so all of them were
looked at). On the way to them, no test settles a later one. Where two read the same value with nothing between that
changes it (DoDuelLink's xbc0, not 1 and then 2; the answer, not A0, not B0 and not C0), they ask different things of it
that can all be so. The test makes up each of them apart, so nothing in it keeps the places out of reach.

| Function | Places | Where, in the C | Ruled out by a test before it? |
|---|---|---|---|
| DoDuelLink | 4 | one of the three copies of the end that compares the other console's answer with A0, B0 and C0: none of the three, and the code and the return after it. The last copy is behind seven tests that end the function early | no: the answer is read after a call, and can be none of the three |
| Plr_ChkBalance | 2 | one of the copies of the choice between two scripts, (3987F1 or 39884C) after GetPlayerChr: not 0. The four copies are behind one to five tests | no: each is of what the call has just returned |
| boss0_main | 2 | one of the two copies of the end that writes 0Ch or 0Bh in +3B: the 0Ch one. The second is behind more tests | no: in both copies, +3B can be 0Eh there |
| Obj1D_NextClimb | 1 | the test of the remainder of +44 by 6 plus +41 against 4, where +40 is 1 and +41 is 0: equal | no, and not by the values either: +44 at 4 (it goes from 1 to 6) is even, as the test before it needs, and 4 by 6 leaves 4 |
| Puzzle_Buttons | 6 | one of the two copies of what JoypadPress's bit 5 does (in the loop over the puzzle's parts, behind more tests, and at the function's end): the bit set, its code, and Puzzle_SwapView | no: JoypadPress's bits 4, 5 and 6 are tested apart |
| Bios_TestFlash | 2 | in one or both of the copies of the loop of 80h writes, after the last one: the erase returns FF; or it does not, and CartType is 2 | no: the first is after a call, and nothing tests CartType before |

So **none of them is impossible for the tests before it in its function**. Whether the game's own values can ever get
there is something else, which this test does not say: it knows nothing of what the calls return, nor what memory
holds (but for Obj1D_NextClimb, above).

**Why they were not reached**: 0.1.0 led a run only to what is *inside* a way of an if. In `if (x) { ...; return; }`,
what comes after is inside neither, so past several early returns a run got to a copy only by chance, one half for
each. The graph's leading could not help, as all the copies are one block there. Early returns made up with that
shape (above) have the same gap. 0.2.0 leads past them: on the C with the flags' work, it leaves none of these.

With 0.2.0 and with 0.3.0, what is left in the self-test's 350 graphs is 17 places and ways too (the number is a coincidence), in three
graphs. They are impossible, and were looked at one by one in the graphs: the second test of the same condition with
no statement between the two (made_26, made_207 and made_246), and what only that second test leads to (made_207).

### 68 or 69 functions in the Z80's program

**69 is right, and 68 was right before the jumps were recorded** (the plan's twenty-third round says 68 for its first
pass). Loading the program both ways (`decompile_sound_program.py`'s `load_program`, with and without
`recorded_jumps`) gives 69 and 68, and the only difference is 0507 (`LD (00C5),A; RET`). Without the recorded jumps it
is the end of 0504. One of the recorded targets of the jump at 05E5 is 050B, which nothing else reaches: it is in
05E0, and ends with `JR 0507`. Two functions then go on into 0507, so it is one of its own (`sound_0507`).
