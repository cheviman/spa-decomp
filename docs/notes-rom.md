# ROM independence: the census, the named tables, the index of the assets, and every byte's form (29-11-2026)

Notes for the main session to merge into `docs/plan.md` and the README (neither session edited them). Part A is the
second session's, the state of the data now; part B the first one's, as it was: what part A changed is marked there.

# Part A. Every byte of the data has a form or a reason (second session)

## The state

**Nothing here has been run with the C.** The tools' two `--check`s are what was run. The scenarios, with the new
pieces and the changes to the C listed below, are the main session's.

| check | result |
|---|---|
| `extract_assets.py --check`, the merged `symbols.txt` as it was | 0 failures, the counts of the round before |
| `data_assets.py --check`, the same (first time with it) | 0 failures; 5400 pieces, 1923189 bytes |
| `extract_assets.py --check` now | 0 failures; 700 tables more (15 of them the Z80 driver's), 0 runs with no form, 0 raw |
| `data_assets.py --check` now, and with `--from-dump` | 0 failures; 5291 and 5360 pieces (c4's `table.c`) |
| one value changed at a time in every row of the 700 tables, and each row left out | 17226 changes over the 74 layouts, all caught |

The 17226 changes went through the tables' own reading, in memory (the same functions `--check` calls). The whole
tools were run on these: a table's value, a text and an object's parameter changed, a tables file missing and a file
too many: each made `extract_assets.py --check` exit 1. `data_assets.py --check` was run on the table's value only,
and failed.

### The merged symbols (what changed, and why)

- **The pieces: 5400, not 5398.** The two new ones are cuts in the BIOS's bytes at two names of the naming round
  (`Bios_StpFollow`, `Bios_StpLblInit`). 11 pieces of code read as data changed their name with their label. The
  cartridge's cuts and all the bytes were the same.
- **A fresh extraction against the main checkout's `assets/`** (without `pieces`): 24 files.
  - 20 differ only in the names of the code they point at (the naming round's, for the `sub_` and `loc_` of before).
  - 4 are only in the main checkout: `scripts/` AniScr_3A57A4, AniScr_3CFDAE, HbAtk_3DAF5E, HbAtk_3E0BF5. They date
    from 28-11-2026 at 16:50, before the single hit boxes joined the runs that now hold those labels. Nothing reads
    them: an edit there would have been lost. `--check` fails on such a file now and names it, so **an `assets/` folder
    from before fails until they are deleted**. Extract into an empty folder, as files also moved to `tables/`.
- **The cartridge's cuts and the BIOS's rows.** `read_cartridge_symbols` takes only 200000-3FFFFF, and the last label
  goes to the cartridge's end. With and without the BIOS's rows, the 11524 labels and the 406 runs are equal, and the
  last one is 3FC000-400000.

## The 21077 bytes with no form

`tools/forms/records.py` (new) has 71 layouts in one table: a layout is rows, a row a keyword and its typed fields,
and the same table reads and writes them. `tools/forms/records.txt` (new) gives each table its address, length,
layout, file, what it is and what reads it (addresses only, no data). The forms are `assets/tables/FILE.txt`, 15
files by subject. Their lengths are in records.txt, so a new label cannot cut them. Pointers, sprites, palettes,
times, buttons, directions and letters are written as such, not as numbers.

Where the 21077 went:

| bytes | what |
|---|---|
| 20579 | in forms: tables some code points at. 29 of these are at a table's end and its reader never gets to them (mostly the byte that pads it to an even address): they have their form, and are in the pieces |
| 453 | 13 tables no code points at: they have their form and are not in the pieces (2 collision shapes `CollisionData` lacks, 2 paths, 3 font lists, a set of digits, a curve, four places of a cursor, and three runs of bytes) |
| 45 | in no form and not in the pieces: 37 bytes that pad code to an even address, 5 of a jump the program never gets to (20009B), and 3 between routines that nothing points at (23ED3E, 2917A7) |

With 69 bytes that were in a form before (the next section), nothing reads 15 tables (521 bytes) and 46 bytes in no
form: the 567 the pieces leave out. No scenario reads any of them, nor the 29.

What the tables are, by file:

| file | what |
|---|---|
| collision | 84 shapes of 64 distances to the ground, which the tests read a step at a time |
| math | the sine, the fade's steps, the powers of ten, and two tables Valley Bell had not identified: **the arc tangent** (within 1 of it in all 257) and **the arc cosine** (its whole part in all 257) |
| player, stages, bosses, objects | the angled frames, the pads of the demos, the palette cycles, the boss definitions, the camera shakes, the bumpers, the slots' reels and prizes... |
| special_stage | the tube's scripts (`DoSSTubeScript`'s five commands), the messages' letters, the palettes |
| menus, records, puzzle, screens, debug | the rooms' choices, the palette, font and tile lists, the ranks' times, the cursors, the name entry's pages, the pictures |
| system | the voice's timers, the flash's blocks, the header |
| past_the_tables, bios | the next two sections |

Each table's layout comes from the instructions that read it. What a reader does with the value afterwards was not
always followed: "a count of boss 5's", "a number of each bomb" say only what was seen. GetCountStep's callers
always count by 1: it leaves the step in a register they do not read.

### What was wrong or unnamed in the forms of before

These also went back byte for byte, so `--check` could not show them.

- 180 bytes were still in `bytes` lines. Now none is: 134 are `ObjectData`, 43 objects' own parameters, which their
  programs read from the definition's offset 0Ah on; 6 are the top five's three lists of places on the map (now
  tables); the rest are the bytes after a script's or a list's end, `unread`.
- `HbGen_3DF57B` had a wave of 30 heights read as 15 hit boxes, and `HbBdy_3DB8C2` 8 bytes of another kind as two.
  Both were after the hit box's end, and no code points at them: they are unused tables now.
- A search of the scenarios' reads for sections read by a place that reads few others found no more of these. It
  cannot see a section no scenario reads.

**names.txt**: 593 rows in the section of data rows, with no types (`-`): 588 of IDA's unnamed tables or Valley
Bell's guesses, 3 of the BIOS, and 2 of the unused tables above. `symbols.txt` was regenerated here only for the checks (the same map
and `assets.txt`). The three BIOS rows may give the C two or three tables more in its registry.

## The 344 bytes of code read as data

Read by 12 places. **The copied routines are three, not two.**

| bytes | read by | what it is | now |
|---|---|---|---|
| 115 | 3F1F54 | `WRITE_FLASH_RAM` copies FlashWriteData and FlashWriteByte to 6E00 (all 54 scenarios) | out |
| 98 | 3F2032 | `CLR_FLASH_RAM` copies FlashEraseBlk to 6E00 (all 54) | out |
| 89 | 3F1CD9 | `SerialCommInit` copies the link's interrupt (3F1CE0-3F1D38) to 6D26 and points the serial receive's vector there (rooms_duel) | out |
| 33 | 39F12E, 39F130, 39F1FF | test_stage1: its layout points at the collision shapes, so its objects' numbers go past `ObjectPtrList`'s 122, and eight pointers and a flag are taken from the code after it | numbers |
| 2 | 3A4E10, 3A4E13 | `Boss6_FistPos` with the pose -1: the two bytes before its table, as the fist's place (boss_lu, last_utopia, true_ending) | numbers |
| 6 | 23E5C0, 3A519E | a 3-byte address read as 4 bytes and cut back to 3: the animation script's jump (5 places), the last of boss 6's spin | zero |
| 1 | 23EF65, 23EF6A | `PrintText` looks at the letter after a text's end for a voicing mark | zero |

- **Numbers (35 bytes, 9 tables, `past_the_tables`)**: the original takes them as a place, pointers and a flag, and
  they change what the game does, so they must stay for a 1:1 C. They are in a file of their own with the reason.
  They are the only bytes of a code row the pieces may have: `--check` fails on any other. They are the original's
  code as numbers, not run as code, and dropping them is the main session's call. test_stage1's are only the eight
  that scenario took. Played another way it can read others, below ("The test stages"). Today the C reads a 0 there and
  goes on: it only counts it. The boss's two are needed in a normal game.
- **Zero**: the value is cut or only compared with the two marks, so a zero does the same. A byte of zero follows
  each stretch of data (201, and none after the 35 numbers), as any script or text at the end of one can be read that far. `--check` finds that no
  text's next byte was a mark. A read of a code byte by any other place fails `data_assets.py`.
- **The three copies (302 bytes) are not in the pieces, and the C copies nothing** (patch `assets-3-copies`, not
  generated or run). `decompile_program.py`'s CODE_COPIES are their three LDIRs. The lift makes each one
  `Effect("code_copied", to, length)`, with the place and the length the registers have, and then what the LDIR
  leaves: the two pointers moved on, BC 0, H, N and P/V 0. The three were lifted on their own: what changes is the
  same registers and flags as with the LDIR. The C calls `ngp_code_copied(to, length)`, and the code of the copies
  stays the functions that it calls (`REDIRECTS`).
  - **Who else uses the two places.** Looked for in all of the game's 49979 instructions and in 5789 of the BIOS's
    (from its system calls, its vectors and the C's entries, whether they ran or not): the addresses that
    instructions name, and the block copies. A pointer that the code works out some other way would not show.
    - 6D26-6D7E: only the copy.
    - 6E00-6E72: the copies, **and the BIOS's palette buffer, 6DD8-6E57, which has 88 of its 128 bytes there**.
      Bios_ClearPals, Bios_SetPalCol, Bios_SetPalette, Bios_LoadPalSet, Bios_LoadScrPal, Bios_SetBackCol and
      Bios_SetWinCol write it, Bios_CopyPals reads it. The boot, its screens and the power off call the writers. **None of
      the eight is in the 605 instructions kept after the hand-over**, which come out the same with no trace ("What is kept,
      with no trace"), and none of the 605 names the buffer. So until the power off, only the copies write there. The
      argument of before, from the C's calls, is not used.
    - The alarm's interrupt (vector 28h, FF2856) with the console on does not name these places either way
      that was read. It is not in the C, and stops the run ("What is kept, with no trace").
  - **How to compare** (the runtime's part). A fixed `--state-skip` of the two places would hide the 88 bytes of the
    palette buffer in the frames before the first copy. So instead of a skip:
    - the C's `ngp_code_copied` writes zeros at the place, with no time and nothing on the bus;
    - the reference, with an option, hashes as 0 each byte whose last write was by one of the three LDIRs (PC
      3F1CD9, 3F1F54, 3F2032). Any other write makes it a normal byte again.
    No byte is left out in any frame: before a copy and after another write they are compared as they are, and a copy
    that the C does not make, or makes at another time, shows. `spa` needs the same `ngp_code_copied`. If
    `--state-skip` is used in any case, what it hides must be written down.
  - **The link.** Its vector holds 6D26. `write_table` gives 6D26 to the code table as a second address of
    SerialComm_Int (COPIED_HANDLERS: one wrapper, none of its bytes; generating stops if 3F1CE0 is no function). It is
    not in `code_table()`, so the data flow does not take it for an object's routine. Its code only branches inside
    itself, by relative jumps, and names none of its own addresses, so it does the same from either place. **This
    is not enough for a link**: the runtime looks for the BIOS's vector (60h, FF22CD), which is not in the C, and
    it is that handler that goes on to 6D26, by a jump the C writes as a switch. That needs the same second address
    (item 6, the link's list).
  - **To check it with no second console**: (1) in a test of the runtime, the code table's 6D26 and 3F1CE0 give the
    same function, once there is an entry for 3F1CE0 (today only 6D26 is sure to be one; `write_table` would have
    to add it); (2) from a scenario's line, such as `FRAME link BYTE`, the reference and the C both take the byte at
    the serial buffer (050) and the serial receive's request, after `rooms_duel` has set the link up. The same hashes
    then show that the handler ran from 6D26 in the one and from SerialComm_Int in the other. It needs the option in
    `ngpref` and in the runtime's TMP95C061, and item 6's handler. **The reference's core has no
    serial receive** (`runtime-8-copies.md`: its buffer reads 0 and nothing sets the request), so the option has to add
    both, and that part would be ours, not MAME's. "The link: what is missing" has checks that do not need it.
- **With a C from before that patch**, `data_assets.py --from-dump` adds the three copies and the BIOS's bytes below, counted: 9851 bytes,
  as the dumps have them. Its `--check` needs the same option. It is a step on the way, not a form.
- **The Z80 driver was code in the assets too.** It is out of them now: the section below.

## The test stages (item 4)

**No input of the game gets there. A C that stops at what it does not have is the answer, as what they read cannot
all be bounded.** This was read in the C and worked out from the cartridge's own bytes (the scripts are not in the
repository). Nothing was run.

**How they start.** The levels 0Eh, 0Fh (Test Stage 1) and 10h (Test Stage 2) are only in the debug menu's level select.
- The one way into that menu is 23AFDB, after a test that the header's byte at 20001F is FFh. It is not, in this
  cartridge (a development console's is). The other five places that load the menu are its own screens. The
  scenario goes in by a poke at 499C.
- Five places start the game with a level number: the level select above, the demo (its two levels are under 0Dh), the
  title screen (0, or the continue menu's choice, 0Dh at most), the time trial (act 0Ch at most) and the duel (the
  same, or the act the other console sends, which is also its game's). The five `CurLevel++` come after a story act.
  Last Utopia goes on to 0Dh, and Chaotic Space ends by another way, with no `CurLevel++`.
- **"CurLevel: each write and its bound", below, has the list to check.**

### CurLevel: each write and its bound

From the listing's 49979 instructions. **Two instructions name CurLevel (67D2) to write it.** Nothing else names it, as a
byte or inside a wider access, or its address (39E185 writes the word at 67D0, the two bytes before it). The C's five `CurLevel++` are copies
of the second one. A write through an address that is worked out, or a block copy over it, would not be seen.

| write | value | comes from | bound, and how it is known |
|---|---|---|---|
| 39E1AE (Game_InitRout) | the game object's +0Ch | 23B06B, LoadDemoPlay | 2 bytes of Demo_LevelList, both under 0Dh: the dump's bytes. The index (+3Bh) goes between 0 and 1 (XOR 1 from 0), read |
| | | 23B432, ts_StartGame: 0, for a new game | a constant (23B223) |
| | | 23B432, after ShowContLvlSel | **0 to 0Dh**, by a model of the menu: below. What is saved comes into it |
| | | 23B4B9, dbm_LvlSelStart | 0 to 10h, **only in the debug menu** |
| | | 3D6A56, r08_Trial_StartAct: the room's +3Fh, its +0Dh when the act's details were shown | 0 to 0Ch: GetLastTrialAct, and r09's and r0A's steps. Read. No model |
| | | 3D6C7E, r17_Duel_StartAct: the room's +3Ah, from the act menu's cursor | 0 to 0Ch from its own cursor. **The other console's choice (Comm_SyncChoice) is taken with no check** |
| 39E5E2 | one more | 39E590, 39E5BE, 39E5C6 and 39E654 jump to it, and 39E5DC goes on to it | the level was 0 to 0Ch, so 0Dh at most: Game_AfterAct starts (39E534) only from Game_FadeOut (39E52C). Game_LoadLvl sends 0Dh to LoadLevelCS (39E28F), whose states were read: they go back to 39E260 (a retry) or to the end, with no increment |

- `sub_39E1AB` (Game_InitRout) is given to AddObjToGblList in exactly those five places. No other instruction names it.
- **The debug menu** (23B243, LoadDebugMenu) is named in 6 places. Five are its own screens. The other one is 23AFDB, after
  `CP (20001F), 0FFh` and `JR NZ` (23AFCD). This cartridge's byte is not FFh. From `assets-11-static`, the generation
  stops if it is. A scenario gets there by a poke.
- **For spa-static**: what has to hold is (1) the two writes are the only ones; (2) the five places; (3) the six, with
  23AFDB only reached through 23AFCD; (4) each bound of the table. The ones that only were read are the trial's, the duel's,
  and the two in the last row.

**What a save read back can put there.** A save is taken as good by **two marks (7719h), at its start and after the 0BDCh
bytes between them, and no sum** (CheckSRAMBlock, 2376E8). The 0ECh bytes of its settings are copied as they are. Two of
them matter: the next level (6A63) and ClearedLevel (6A62).
- **What the game writes**: 6A63 is FFh and ClearedLevel 0 in a new save. SaveActResult writes GetNextLevel (the level plus
  one, or 0Ch or 0Dh after Last Utopia) in the first, and in the second if it is higher (compared without a sign). It is
  called after an act and at the end of Chaotic Space, so the most they can be is **0Eh**. SetAllCleared (a debug option)
  writes 0Dh in ClearedLevel.
- **The menu** takes 6A63, or 0Dh if it is 0Eh or more, **with a sign** (3E49D0). It is not offered when 6A63 is 80h or
  more (ChkCanContinue, 3E3B12, also with a sign), and it goes back when ClearedLevel is 0. I modelled its 4 directions from the listing
  (3E4C58-3E4DF7; not run in the game) and followed all 65536 pairs: **with ClearedLevel under 80h, no 6A63 gets to a level
  over 0Dh**, and so nothing that the game writes does. **With ClearedLevel from 80h to FFh and 6A63 under 80h (16384
  pairs), it does, 0Eh to 10h among them.**
  The game never writes such a ClearedLevel. A save that was damaged or edited can have one.
- **The trial**: GetLastTrialAct compares ClearedLevel with a sign too (3D7000). Under 80h it gives 0Ch at most. **80h gives 7Fh, and 81h to
  FFh give 0.** 7Fh opens all of the trial's acts, but none over 0Dh in what I read: "What an edited save and the
  other console can start", below. The duel takes the lower of the two consoles' limits, without a sign (23F31F).
- **So a player's own save is safe, by the game's writes and the model.** What is open is an edited or damaged save, and a link with something
  that is not the game: "What an edited save and the other console can start", below.

### What an edited save and the other console can start (patch `assets-31-notes`)

Read in the listing and worked out from the dump's bytes (helper scripts, not in the repository). **Nothing was run.** The original checks
none of this.

**1. The continue menu: any level from 0Eh to FFh (242).** By the same model (3E4C58-3E4DF7), with 6A63 from 00h to 7Fh:
- 0Eh to 80h: any ClearedLevel from 80h to FFh;
- 81h and over: any ClearedLevel from that level to FFh.

The menu is drawn again for each choice on the way. The model only follows the choices. **Some of those drawings may stop the original, or change
its RAM, so it does not prove that the original gets to all of the 242.** Two of the levels do not start a game, by ts_Continue (23B48E):
- **63h (99) goes back to the title** (23B497): it is the number that the menu gives for B (3E4E44);
- **FFh waits**: the title is waiting for something that is not FFh (23B48E), and the menu that gives the answer (3E4E7C) is then
  removed. I found nothing else that gives the title an answer there, but I did not follow every write. With ClearedLevel FFh and 6A63 00h, it is left,
  then down, and A.

**The menu reads out of its tables before the level starts.** It draws the zone's picture with four tables of 8 addresses (3E4B8F-3E4BFC), in this
order: ZSel_TDAddrs, ZSel_PLAddrs, ZSel_TMAddrs1 and ZSel_TMAddrs2a. The index is the choice shifted right by one with its sign, plus 1, times 4, **in 8 bits
and then with a sign**. So the same choices read the same offset of all four, and it is inside of the 8 only for 7Eh-8Dh, FEh and FFh (18 choices).
For each of the 242, this is the first one, in that order, that is not a byte of the data's pieces, of each entry and then of the first two bytes
that it points at (the copy, the palettes and the maps were not followed, and they can read something else before):

| the first one | choices | which |
|---|---|---|
| none: the four entries and those bytes are in the data | 122 | 0E-0F, 12-13, 4E-8F, 92-93, CE-FF |
| ZSel_PLAddrs' entry is code | 72 | 1A-3D, 9A-BD |
| ZSel_TDAddrs' address has no memory | 20 | 3E-45, 4C-4D, BE-C5, CC-CD |
| ZSel_PLAddrs' address has no memory | 12 | 10-11, 14-17, 90-91, 94-97 |
| ZSel_TDAddrs' address is the K2GE's | 8 | 46-47, 4A-4B, C6-C7, CA-CB |
| ZSel_PLAddrs' address is the BIOS's | 4 | 18-19, 98-99 |
| ZSel_TDAddrs' address is the work RAM's | 4 | 48-49, C8-C9 |

**CopyTileBlk takes how many to copy from the first two bytes that its address points at** (23ED3F), so what it copies, and what it writes over
in the K2GE, depend on them. The zone's sprite (3E4EDE) reads off_3E4932 with the choice times 4, also in 8 bits and with a sign. **Neither was followed.**

**2. The trial: nothing over 0Dh in what I read.** 7Fh only opens acts. The act select's cursor goes to 0Ch at most
(3CD97C-3CDABC, its four keys read), and so do the next and previous act (3D6A68-3D6AFC, where 0Bh goes to 0 in one of the modes). The best
times' cursor goes back to 0 after 0Ch, or after 0Bh in its other mode (3D8845, 3D884B and 3D8890). If that other mode starts at 0Ch, the next step gives 0Dh, its limit
(3D89A3). Where each of its starts comes from was not followed. **0Dh is a level that the game has (Chaotic Space).**

**3. The duel: any number from 0 to FDh that the other console sends.** Comm_SyncChoice (23F369) takes what it receives as it is when 5052 is FFh
(23F378-23F37F). If not, it takes the lower of that byte and the one that it already had, without a sign (23F385-23F38B). FFh is "nothing
yet", and FEh is "back". Nothing compares it with the acts before it is started: 3CD363 and 3CD4E0 keep it, and r17_Duel_StartAct starts the level with it.
**So a console that does not check its choice starts any level from 0 to FDh. The game's own sends 0Ch at most, by its own cursor** (the table above;
the act select's, with the lower limit of the two). What the duel's act select draws with the number was not followed. **There is no second
console in any of our builds**, so no scenario checks this.

**What the original does with a level over 10h (239 levels).** LevelTable (39DE1A) has 17 entries of 14 bytes, for 0 to 10h. The address is
worked out with no check (the level times 14, in 16 bits), so the levels 11h to FFh read 39DF08-39EC19: the data after the table, and mostly the game's
own code. In the order that they are read, for the story:

| read | at | what it is used for |
|---|---|---|
| +0Ch, 2 bytes | 39E236 | the water's level |
| +8, 2 bytes | 39E23B | the place to start again from |
| +0, 4 bytes | 39E2AA | the level's header, which InitLevel (291833) reads: its sizes, then its addresses |

**221 of the 239 read the game's code in one of those three**: 217 at 39E236, 1 at 39E23B (3Fh) and 3 at 39E2AA (15h, C3h and FEh). **In the other 18, all three are
in the data** (as bytes, not as a level's):
- 11h and 12h: a header in the cartridge;
- 16h-19h, C4h, C6h, C7h, CAh and CCh-CFh: a header where there is no memory;
- C5h, C8h and C9h: a header in the BIOS;
- CBh: a header in the space of the second chip, which this cartridge does not have.

**What comes after the header cannot be bounded**: the sizes and the addresses come from what is there. PlayLevelBGM (39DF31) reads its
table of 17 entries with the level times 4, **in 8 bits and then with a sign**. So 40h-50h, 80h-90h and C0h-D0h read the same 17 entries as 0 to 10h. The others read
what is next to the table (39DEC3-39DFC6, which has data and code of the game), and jump to what they get.

**39E3DF takes the level's object from the entry's +4, and runs it** (AddObjToGblList). In none of the 18 does it point at code of the game:
it is in the cartridge's data in 11h, 12h and C5h, in the BIOS in C4h, C6h and C7h, in the second chip's space in CBh, and where there is no memory in the rest.
The original would run what is there. **The C would stop, as no function starts there**, if it gets that far. For the other
221, it was not worked out.

**What the C does.** It works out the same addresses, with the same 8 or 16 bits, for the level table and for the music (s2's
`program_06.c` and `program_07.c`; I did not read the menu's C). Another target in the music's jump stops it with the address (`ngp_invalid_jump`).
**A byte of the cartridge that the pieces do not have only stops it with runtime-16.** Before that, it goes on and reads 0. With it, and if the menu
does not stop it first, the 221 levels of above stop the story at those reads. **It is the same as with the test stages: this cannot be 1:1, as what the
original does cannot all be known. A stop with the address, and not a wrong level in silence, is the answer.** For the 18, and for what
the menu reads, the C and the original go on together only while what they read is in the pieces. **A C that does not stop there is not evidence that it
is the same.** Before runtime-16, no one can tell from the C alone that one of those levels was started.

**Test Stage 1 (0Fh).** LvlObjList gives ShapeSteps00 for its layout, so the collision shapes are read as a grid of 127 by
127 cells. The level's map is 1-1's (200 by 31 blocks), so the camera stays in 64 to 6176 and 64 to 776, and
LoadObjects looks at no more than columns 0 to 33 and rows 0 to 5. What those can read, whatever the player does:

| what | how much | in the pieces |
|---|---|---|
| cells | 408 bytes | all |
| lists (a first flag and a count) | 13, 26 bytes | 12 of them. The other one is at **39EE2B, in the code** |
| their objects | 4761 bytes | all but 510, the other list's: with its 2 bytes, 39EE2B-39F02A, which are code |
| numbers past ObjectPtrList's 122, with 0 | 36 numbers, an entry each | 31 entries. The other 5 (A1, AB, B0, B6, BE) are code, all or in part |

- **39EE2B is the list of every cell of row 0**, so it is read when the camera's Y is under 308. The camera's limits
  let it go there. Whether the player can get up there was not checked. The scenario did not.
- The run took 19 of the 36 entries. With the flag of each entry's record, LoadObjects spawns an object that is not
  near the camera (a record with bit 1 of its +8 set, always). All 36 can be spawned. What InitializeObj gets from each
  record:
  - **25** have their record where there is no memory, or in the second chip's space (8xxxxx), which this cartridge
    does not have: all zeros, so each one is an object with the generic program 0. The same each time: 00, 7F, 80,
    95, 99, 9A, A0, A8, AA, B0, BB, BE, C3, C4, CD, D5, DD, E3, E6, F8, FA, FB, FD, FE, FF.
  - **9 go to an address where no function of the C starts**: A1, B6, B9, C0, C5, CB, EE, F0, F9. The original runs what
    is there as code (the RAM, the BIOS, the cartridge's data or nothing), and what comes after is not known. It may
    stop the console, as Test Stage 2 does. The C stops: "an object's routine no function starts at". The run only
    read four of them (B9, C0, EE, F9) and did not spawn them.
  - **2 have their record in the registers or the work RAM** (94, AB), so what they do depends on the state. That cannot
    be bounded.
- The numbers 1 to 122 in the layout also have a place and parameters that are not theirs. What each object does with
  them (the index of a table, for example) was not followed, so it is not bounded.

**Test Stage 2 (10h).** Its layout is InitializeObj's own code, 193 by 224 cells. `docs/plan.md` has what the console
does: an object runs the data at 232AAE and the BIOS turns the console off (frame 859). No scenario runs it. In the
C, LoadLvlObjects's two bytes (39F1C4 and 39F1C5) are in no piece. **They read as 0 and 0, a grid with no cells**, so
today the C goes on with a level that has no objects, in silence, where the original stops.

**Level 0Eh** has no layout (0). The level select starts the special stage on its line, so its header is not read.

**What is in the pieces, and what is not.** They keep what the scenario reads: the eight pointers and the flag byte
(33 bytes), as numbers. The rest is **not** added. The list at 39EE2B would put 512 bytes of the game's code in, for a
place that needs the poke, and still would not make it 1:1, as 9 numbers run what is not code and 2 depend on the
state. The 5 entries give nothing without the list, or without what their objects do.

**`data_assets.py` 0.4.1 no longer puts the byte of zero after the numbers past a table's end** (8 fewer, 201). The
entries of A1 and AB (39F800, 39F828) would have read one as if it were the original's. Now no place of the cells, the
lists, the objects or the entries has another value in the pieces than in the cartridge. Of the records, only the
first byte of C5's and CB's is one of the 201 (39F7DA), and their second byte is in no piece, which a C that stops
does see. Checked: both checks, as above, and each place compared with the cartridge.

**What the runtime needs:**
1. **A read of the cartridge's or the BIOS's space that no piece has must stop the run, with the address** (and the
   last function). Today `ngp_read8` returns 0 and adds to `data_missing` (`stored_byte`, and the BIOS's read). In the 54
   runs of `build/r25`, 53 have 0.
2. **test_stage1 is the other one: 19445 reads, the first at 4E196E, and all the hashes are the same.** That is the
   flag of object BB at 8E196E, past the 2 MB cartridge. The reference reads 0 there ("0 past the cartridge"), and so
   does the C, so the value is right and only the count is wrong. With no dump, `cartridge_size` is 0 and
   `stored_place` asks the assets for it. It must give 0 from the cartridge's size (2 MB) on, and not count it, or point 1
   stops test_stage1. I found this address by the count's first one. There may be others in the 19445: after the
   fix, the count must be 0.
3. **The copies' index** (`TABLE32`), below: in test_stage1, InitializeObj reads five entries past its copy.

## The link: what is missing (item 6, the list)

**Points 1 to 6 of "What each one needs" are written: "The static targets", at the end of this section, says what was
done and what was not checked.** The rest is as it was before. This list comes from the BIOS's two tables (FFFE00, the calls; FFFF00, the vectors), read
from the dump, from all the game's calls in the listing, and from the C of c4. Nothing was generated or run. The link
itself (a second console's bytes) is not in the reference, so none of it can be compared with MAME there.

### The system calls

The game makes them by SWI 1 (0, 1, 2 and 6, and F0h on a development console) and by SYSTEM_CALL (3F1D40: 4 and 10h
to 19h). Each of those calls has its number as a constant just before it. The C has SYSTEM_CALL's targets only from
the scenarios' jumps (3F1D58): 9 of its 11.

| call | BIOS | used by | in the C | what the C does today |
|---|---|---|---|---|
| **14h**, a byte received | FF2CB4-FF2CF8, 21 instructions | Comm_GetData (Comm_MainGet, Comm_Receive) | **no** | nothing: B is what it was, and A too. Comm_MainGet waits for 5Ah with it, so it can wait for ever or take an old byte |
| **19h**, a block to send | FF2D6C-FF2D84, 12; it calls 13h's routine, which the C has | Comm_Init (the block's marks, the choices, the duel) | **no** | nothing: B stays, and Comm_Init goes round until it is 0: **the game hangs** |
| 4, 10h to 13h, 15h to 18h | | | yes | |
| 6, the flash write, and F0h | FF6FD8, none | WriteSRAMBlock, only with 20001F at FFh | 6 no | the C calls `ngp_swi(1)`: a path that this cartridge cannot take (see "The test stages") |
| 1Ah, a block received | FF2D85-FF2D97, 9; it calls 14h's routine | nothing | no | none of the game's calls has that number |
| 3, 5, 7 to 0Fh | | nothing | 3, 5 and 8 | not the game's |

**14h and 19h are the two missing calls.**

### The interrupts' vectors

`run_handler` (the runtime) stops the run when a vector has no function: "an interrupt's handler no function starts at".
So **none of these is silent today.** What is silent is what comes next: the handlers that go on to the vector that the
game has in RAM (6FB8 on), by PUSHW, PUSHW, RET. The C writes it as a switch with the targets the scenarios had.

What can be in a vector in RAM, from its writers: EntryPoint copies the game's `IntVectors` there (18: VBlankInt,
Z80Int, Timer0Int, and `nullsub_1` in the other 15). Then SerialCommInit and Bios_ComInit write two of them, and WAVE_OUT
one. Bios_SetVBlHnd writes them all in the BIOS, before the hand-over and at the power off, which are out of the C.

| vector | handler | the game's vector | its targets, from the writers | in the C |
|---|---|---|---|---|
| **60h serial receive** | FF22CD, **no function** | 6FE4 | `nullsub_1`; **FF2D03** (Bios_ComInit's, its default); **6D26 = 3F1CE0** (SerialCommInit's) | the handler: no. SerialComm_Int: yes (3F1CE0). 6D26: with `assets-3-copies`. FF2D03 (14 instructions, and its routine FF2C4D, 16): no |
| **64h serial send** | Bios_SerTxInt | 6FE8 | `nullsub_1`; FF2CF9 | FF2CF9 only. **Any other value runs Bios_ComTxInt** (below) |
| 2Ch vertical blank | Bios_VBlankInt | 6FCC | VBlankInt | yes |
| 30h the Z80's | Bios_Z80Int | 6FD0 | Z80Int | yes. The same fault as 64h's for any other |
| 40h timer 0 | Bios_Timer0Int | 6FD4 | Timer0Int (WAVE_OUT's DoDACStream on channel 0, which nothing asks for) | Timer0Int only. The same fault |
| 48h timer 2 | Bios_Timer2Int | 6FDC | `nullsub_1`; DoDACStream (WAVE_OUT, always on channel 2) | DoDACStream only. The same fault |
| 70h A/D, 20h NMI, 04h the calls | | | | yes |
| 28h the clock's alarm | FF2856, **no function** | 6FC8 | `nullsub_1` | no. Its level is 2 at the hand-over, but the game sets no alarm. It would stop the C |
| 24h the watchdog | FF2D98, **no function** | | the power off, FF1074 | no. MAME's core has no watchdog, and neither has the runtime |
| 38h INT7 | FF2DB6, **no function** | | | no. Nothing in the runtime asks for it. Its level is set only by Bios_ClockGear with two values that are not 0, and EntryPoint, the only call to it, gives 0 and 0 |
| 44h, 4Ch, 74h to 80h (timers 1 and 3, the micro DMA's ends) | pushes of 6FD8, 6FE0 and 6FF0 on, **no function** | | `nullsub_1` | no. The C never sets their level |
| 34h, 3Ch, 50h to 5Ch, 68h, 6Ch | a RETI | | | no. Nothing asks for them |
| 08h, 0Ch to 18h, 1Ch | an invalid instruction, and SWI 3 to 7 | 6FB8 to 6FC4 | `nullsub_1` | no. Nothing in the game's code |

Two windows have more than one target. **They are why `nullsub_1` has to be one:**
- After the reset (A, B and Option held), CheckGameReset sets up the serial port and goes to EntryPoint, which puts
  `nullsub_1` in 6FE4 and 6FE8. The serial interrupts keep their level, 6. One asked for before could come after the
  copy. This was read, not seen: nothing says that it can.
- Between Bios_ComInit and SerialCommInit's write of 6D26, 6FE4 is FF2D03. The reception is off there, as
  Bios_ComInit clears the receive bit (it is set again by call 12h). So only a request from before could come then.

`nullsub_1` (20024D, a RETI) is in c4's `entries.txt` but **not in its table** (`table.c`). As a target of those
switches, it has to be a case.

### **The biggest one: a switch on a target that nobody expected**

The C of c4 has **65 switches on a jump's target, and none has a `default`**. Only `--checks` writes it. It is not just
the link's. With a target that is not one of the cases, by what comes after the switch (63 of them: the other two are
`jump_target_2` and were not looked at):

| what happens | how many |
|---|---|
| **the wrong function runs**: the switch has one empty case, and its function is called after it, whatever the target is | **7**: Bios_SerTxInt, Bios_Z80Int, Bios_Timer0Int, Bios_Timer2Int, Bios_Boot, Bios_StpClkAll, Boss2_PalScript |
| the function ends, or goes to `unreachable()`, which stops | 27 |
| what is after the switch goes on | 13, SYSTEM_CALL and InitializeObj among them |
| an empty case in a loop or an outer switch | 16, the scripts'. Not looked at one by one |

Adding 14h, 19h and the receive handler does not fix this. A jump to a place that is not a case would still go on.

### What each one needs, with no trace

1. **The `default`, in every build** (`core_emit.CHECKED_JUMPS` always on, not only with `--checks`). It is one
   constant in `decompile_program.py`, and the cost is a branch that is never taken. **This is the first change to make**,
   and with it alone none of these is silent. It takes nothing from the traces.
2. **SYSTEM_CALL's targets from its callers**: the number is the constant of `LD RW3,n` before each `CALL SYSTEM_CALL`,
   looked for as the SWI 1 calls' is today (back, over instructions that leave W3 alone). A call with no constant stops
   the generation. The targets are the BIOS's table at those numbers: the 11 of them. They go in `computed` for 3F1D58.
   `--check` (or the generation itself) has to fail if a recorded target is not one of them.
3. **The vectors in RAM from their writers**, the same way. The handlers (PUSHW, PUSHW, RET) are already found by their
   shape, with the address of the vector. The targets: `IntVectors`' value there, the constants that the game's code
   and the BIOS's kept functions write to it (Bios_ComInit's two, SerialCommInit's 6D26 as 3F1CE0's second address,
   WAVE_OUT's). WAVE_OUT's place is a pointer of its own table by the channel, so it is a line to keep by hand, with the
   reason. A recorded target that is not one stops the generation.
4. **The BIOS's code to be walked from them, not from the traces**. `recompile.bios_instructions()` starts only from what
   ran. It has to start from the targets of 2 and 3 too, and from **60h's handler**, as an interrupt the game turns on.
   The new code is FF2CB4, FF2D6C, FF22CD, FF2D03 and FF2C4D: 66 instructions. `game_bios()` then keeps them by itself.
   Every one that is not a push, a pop, a jump, a call, a return or EI was lifted on its own with today's `lift.py`, the `DAA A` among
   them (its helper exists), and all of them gave statements. Whether the flow of each whole function comes out was not
   tried.
5. **The signatures change.** 19h reads XHL3 (the block) and 14h writes RA3 and RB3, so SYSTEM_CALL and the functions that
   call it get other parameters. c4's Comm_Init has the block's address (CommSendBuf) in a variable, but does not give it
   to SYSTEM_CALL, which has no such parameter. It has to get there. Compare Comm_Init, Comm_GetData and SYSTEM_CALL before and after by reading them.
6. **The names and comments** for the new functions (names.txt: spa-types' section, for the five), such as
   `Bios_ComGetData`, `Bios_ComMakeBlk`, `Bios_SerRxInt`, `Bios_ComRxInt` and `Bios_ComRxByte`.
7. **28h, 24h, 38h and the rest stay out of the C**, with a stop that says the vector. They are stops today. If the port
   adds the alarm or another source, it has to add its handler, or the run stops.

### How to check it

- **14h and the waits**: with a script's pokes in the receive buffer, which the game reads from RAM. 6CC0 + (6D03 and 3Fh)
  is the byte, and 6D01 is the count (call 18h gives it in A). Both sides do the same pokes, and the hashes compare what
  comes next. It needs no model of a cable. It needs a frame where the game waits in Comm_RecvWait, and 6CC0-6D06
  to be the same until then: spa-runtime can say whether a poke comes at the same time in both.
- **19h**: it only needs to run. It is reached after the handshake, which those pokes may give. Whether the handshake
  goes that far with pokes alone was not tried. The buffer of what is sent (6C80 on, the count at 6D00) is in the state's
  hash.
- **60h, FF2D03 and SerialComm_Int**: no scenario can ask for that interrupt in the reference's core. They can be run
  **on their own**: the same registers and RAM in MAME's core and in the C's function, started at their address, and what
  they leave compared. The reference has no such mode today. It would be the one that also checks FF2C4D and the
  other handlers that no scenario runs. Our own model of a byte that arrives (a `link` line) would be a second way, but
  **it would show that the program does the same in both, not that the console does it.**
- **The default**: a generation with a target taken out of SYSTEM_CALL's list (say 16h) must stop in the first scenario
  that makes the call, with its address, and the same for an interrupt's.
- **54 scenarios** after it: the same hashes as before. None of them runs the new code.

### The static targets (patch `assets-11-static`)

**Not generated, compiled or run.** `tools/static_targets.py` (new), `decompile_program.py` 0.3.0, `recompile.py` 0.3.0
(`function_banks`) and a parameter in `tlcs900/function.py`. (The `default` is the coordinator's, in the main checkout.)
Each step was run on its own, with the dumps and the recorded files, with no data flow.

**What it finds with no trace**
- **The system calls**: the number is the constant in W of bank 3 just before each call. There are 14 calls to
  SYSTEM_CALL (11 routines), and 3 of the game's 5 SWI 1. The other 2 (DEBUG_SWIS) stay `ngp_swi`: they need 20001F at
  FFh, and if it is, the generation stops.
- **The vectors in RAM**, from what writes them: the copy of `IntVectors` at 200081, Bios_ComInit's two, SerialCommInit's, and
  WAVE_OUT's through its table. That last one is `TABLE_WRITES`, kept by hand with its reason: only that A
  is the same from the AND to the pick of the record. The rest is checked: the store, its constant, the load of the
  table, the AND and its mask, and that the address is read from byte 9. The vectors come from the table itself. In the
  data that the listing has as tables, a vector's address with no TableWrite that reads it stops the generation, so
  that line cannot be taken out. The result:

  | vector | targets |
  |---|---|
  | 6FCC, 6FD0 (the vertical blank, the Z80) | VBlankInt; Z80Int |
  | 6FD4, 6FDC (timers 0 and 2) | Timer0Int and DoDACStream; `nullsub_1` and DoDACStream |
  | 6FE4 (the serial receive) | 6D26 (SerialComm_Int), `nullsub_1` and FF2D03 |
  | 6FE8 (the serial send) | `nullsub_1` and Bios_ComTxInt |

- **The BIOS's code**: 671 instructions: **the 605 of before and 66 new ones** (14h, 19h, the receive's entry, FF2D03 and
  FF2C4D). It is all that is reached from the calls and 9 interrupts (`HANDLED`), so `game_bios()` is gone. What each one
  adds, in this order: 58 from the game's SWI 1, 154 from SYSTEM_CALL, 14 from the SWI 1's handler, 194 from the
  power button's, 132 from the vertical blank's, 28 from the Z80's, 3 from timer 0's, 3 from timer 2's, 33 from
  the serial receive's, 10 from the send's and 42 from the A/D's. The traces have none of the 66 new ones.
  I went further than what was asked (start from the traces **as well**): **no instruction of the BIOS's is in the C from a trace.**

**The traces, as a check (`check_runs`)**. A recorded jump of SYSTEM_CALL or of a pushed return has to be one of the
targets found. The three screen handlers are allowed only in the vertical blank's, which were recorded before
the hand-over or after the power off. An instruction of the traces that is over one of the found ones has to be the
same. All of it passes.

**It stopped, as it should, on each of these**, on their own: a system call with no constant; a vector written from a
register that is not one; its address taken with no copy; another value, offset, mask or table in WAVE_OUT's line; its
record pointing at the middle of a vector; the line left out; a recorded target of SYSTEM_CALL, and one of a vector, that
are not in the list; and an instruction over another. Nothing sees a store through an address that is worked out in
another way, or a constant that comes from more than 12 instructions before. The first would be a hole. The second
stops. **From `assets-15`, so does anything that can get in between the constant and its use**: a jump, a call, an
address that the code takes as a number, or a target that was found.

**The register banks.** Before, a function that never ran had **bank 0 in silence**. The two system calls run in
bank 3, where they leave their result. Now it has the bank of what calls it, when all of it agrees, and the bank that its own LDF sets.

| how the bank is known (2902 functions) | functions |
|---|---|
| measured in a run (`--banks`) | 2481 |
| inferred from what calls them | 68 |
| what calls them does not agree | 0 |
| nothing known calls them, or only such functions do: 0 | 353 |

- **Only 33 instructions change: the 21 of 14h and the 12 of 19h, from bank 0 to bank 3.** All the others are the same.
- **The BIOS's own ones that no run measured**: 14h and 19h have bank 3, inferred. Bios_IdFlash, Bios_IdFlash2,
  Bios_IdFlash2B, Bios_GetFlashID, Bios_FlashReset, Bios_FlashIDCmd and Bios_SetTimer3 have bank 0, inferred. 60h,
  FF2D03 and FF2C4D run in an interrupt, in whatever bank it came in. They push what they use and pop it, which was
  read. They get 0. `check_banks` stops the generation for any other of the BIOS's. **It does not for the game's**: the
  353 have nothing that calls them, as their targets are missing ("assets-missing-targets.md"). Most are in bank 0,
  as the game's code that ran is, but that is not a proof for each one.
- The banks that were measured are still the trace's: an instruction that ran in one bank there can run in another.

**What in the generation still depends on a run**, after this:
1. ~~The targets of the other jumps and calls through a register~~: from `assets-16`, the game's come from its code and
   data (below). The BIOS's do from `assets-11`.
2. ~~The objects' table~~: from `assets-15` it comes from the code ("The objects' routines", below).
3. ~~The register banks~~: from `assets-22` they come from the code and the BIOS's dump.
4. **`frame_waits.c`**: the list is kept by hand.
5. Which **names and types** were chosen by what was seen. That does not change what the C does.

**The signatures.** They were not worked out, as that needs the data flow. **These have to change**: SYSTEM_CALL
(XHL3, and whatever else its new routines read or leave), Bios_ComGetDat, Bios_ComMakeBuf, and then each function that calls
them, up to Comm_Init, Comm_GetData and the ones that call those. `handed_back.py` checks what comes **back** from each
call. **It does not check that the block's address (XHL3) goes in**: in the new C, Comm_Init has to give CommSendBuf to
SYSTEM_CALL, and that one to Bios_ComMakeBuf. Read those three. The ones that call through a register, Timer0Int and
Timer2Int's handlers and the serial ones, have to be compared too, as DoDACStream is a target of one more.

### The objects' routines, the pause and timer 0 (patch `assets-15-objects`)

**Not generated, compiled or run.** `tools/static_targets.py` 0.2.0 and `tools/decompile_program.py` 0.4.0.
**The C had no row for 342 of the game's 1655 objects' routines**, as they came from the runs alone. The game stops
at one of those. Nor had the pause any target: the call that opens it, the jump of each frame after it, and 9 of timer
0's 11 callbacks, which its split screens use.

| what | how it is found | targets |
|---|---|---|
| the objects' routines | every instruction that writes 4 bytes through a register at what it points at (or one that moves), or at a fixed object; the value is followed back through every way in, the calls, PUSH and POP | 1655: 1554 that the code gives, 101 only from a table |
| 23BDAE, the pause opens | PMenuTbl_Show: the game mode, 0 to 4, or 5 (a special stage). Bounded by the code | 3 |
| 23BE29, each frame after it | PMenuTbl_Exec: 0, 1, 2, 4 and 5, as two comparisons leave out FFh and 3. Bounded by the code | 2 |
| 3A59D9, timer 0 | what is written in Timer0Callback, and its starting 0 (a stop, as before) | 11 |

**The objects' tables**: DeathRoutines (the way to die, 1 to 4: bounded by the code, as each call of DoDeath has a
constant), LevelTable (17, by CurLevel), ObjectPtrList (122, and the routine is in each one's definition) and
off_3E15AC (2). **The last three have no bound in the code**: all their entries are targets, and past their end it stops,
as it did. An entry with 0 is not a target. The length of each table has to be the listing's.

**What is kept by hand**, each line with its reason. A line that is missing, or that is not used, stops the generation:
- `OTHER_STORES` (56): the stores of 4 bytes that put no routine in an object. **asWriteLong's is there because of the
  scripts' data, not the code.** It writes at the byte of the object that the script says. The 570 asWrite commands
  of the listing are all at 0Ch or more. A change to a script could put it at the routine, **and nothing checks that
  yet**. asWriteByte's and asWriteWord's are the same, and are stores of 1 and 2 bytes.
- `OBJECT_BASES` (6): the store of the new object's routine, and DoSpring's five, whose register comes from before its table's jump.
- `XIZ_CHANGES` (10): the instructions that change XIZ between a PUSH and a POP of it. A store through XIZ that can run
  in between stops the generation. Any other change of XIZ that is not in the object loop's list does too.
- **Not seen**: an object's routine written through a register with another displacement, by a block copy, or
  in parts, through another register than XIZ. The runs' jumps are the check for what ran.

**The seven that the program never gives an object.** 23AFDB (51 scenarios), 3A1BF5, 3A24A8, 3A303E, 3A3984, 3A4735 and 3DCFD3
come from pokes of the scenarios. `assets-15` reads them from `tests/controls` (from `assets-17`, they are a list in the program): the 4 bytes at an object's start in one frame, or its lowest byte
alone (499C, from 23AFBB). A poke of another part, or of an address that is no instruction, stops the generation.

**Where they are, and for whom.** `program.object_routines` ({routine: [where it comes from]}) is **the objects' routines and
nothing else**. `program.poked_routines` ({routine: [scenarios]}) is the seven, which the object loop also calls with
the object in XIZ. `computed[OBJECT_CALL]` is both, and `table.c` is both and the interrupts' handlers. The callbacks and the
menus are only in their own jumps. `code_table` stops if the call, or the slots of the data flow, have anything that
is not in the two. No callback, menu, handler, vector target or system call is an object's routine today. types-1b reads
`computed[OBJECT_CALL]` and the empty slot 0, so it gets the 1662 with no change.
**The other kinds (a structure with all of them) are not written**: that is the third patch.

**What the object loop does with a routine it does not have.** It looks in `table.c`. If it is not there, the runtime
stops the program: "an object's routine no function starts at", with the address. A jump or a call by choices stops
in its `default`.

**StopDACStream has a mistake of the original.** Its store (3F1EFC) reads its address from byte 8 of the channel's
record, and WAVE_OUT's from byte 9. So it writes a routine that only returns at 6FD406, 6FD806, 6FDC06 or 6FE006,
where the console has nothing, and not in a vector. The vectors' targets do not change. The generation checks
those four addresses.

**Two lists that do not use each other.** `check_code_targets.py` (spa-flags') reads the C's text, and this reads the
instructions. **The 342 that f7k does not have are the same in both, one by one.** It also lists 3F1E2C as a routine: it is
the voice's handler, which WAVE_OUT stores in a vector. It is a case of that vector's jump, so **it must not be in
`table.c`**. Its lists of other numbers and of data, and its 24 switches that are not followed, are for the next patch.

**The register banks.** Each routine starts in bank 0, the bank of the object loop's call, and has to: 1365 of them were
measured, and 297 are inferred from their callers. **Each of the game's 5 LDFs has a PUSH SR on every way from its
function's start, and a POP SR on every way to a return.** So none of the game's functions returns in a different bank from the
one it started in, if what it calls also keeps the bank. The BIOS's functions are not part of that check. 158 functions still have nothing known that calls
them (353 before): the ones of the next patch are there, and those are not all.

| | before | with `assets-15` |
|---|---|---|
| functions | 2902 | 3113: 202 are routines that were the middle of another function, and 9 are code that two functions now share |
| functions that were there, and whose instructions change | | 142 |
| rows of `table.c`, with the handlers and not the link's copy | 1329 (f7k) | 1671 |
| banks that change | | 0 |

**More than those 142 will change in the C.** 342 more functions are the start of a routine, so the registers that the
routines leave to each other (`SCRATCH_CONTEXT`) and the signatures of who calls them can change. I have not run the data flow,
so I cannot say how many. **A fault would show as** a scenario of today with a different hash, a function that does not
lift, or a `handed_back.py` failure. In the new code, no run of today shows it.

**Checked, each on its own** (with no data flow): every recorded target is in the lists. Each of these stopped with its
address: each of the 6 tables one entry short; an entry that is no instruction; a table's read missing or not used; a game mode of 6;
the comparison with FFh gone; an index by 8 in place of 4; a recorded target that was not found; a line of each list
missing, or not used (for `XIZ_CHANGES`, only missing); StopDACStream at byte 9; a target between a constant and its call, or
at a store of a routine; half a routine poked, or one that is no instruction; a poked routine with no poke; a callback in the
data flow's slots, and a menu in the object loop's call; a routine in bank 3; and each PUSH SR or POP SR of the five LDFs taken out. The
sixth pair (3F18D0 and 3F18DA) has no LDF, so it is not part of that check. The 671 instructions of the BIOS and its vectors
are the same as before, with the new check of the constants.

**What gets to the new ones** (read, not run):
- **With the pad alone**: the pause of the story (it only opens and closes), **the pause with two entries of a time trial**, the
  pause of a special stage, looking up (and down, which was there), and running out of air or breathing a bubble under water.
- **Not on this cartridge**: free movement (Plr_FreeMovemnt and 3996E2) needs 20001F at FFh. A poke can get there.
- **With another console**: the link's rooms. Many of the duel's too, but not each one was followed.
- The others (the bosses' endings, the special stage, the puzzle, the ranking, the name entry, the sound test, the
  options and the continue screen) were not sorted one by one.

`assets-15-targets.txt` (with the patches) has where each of the 356 comes from, and whether it ran in a scenario without
the loop calling it (22 did). **So 334 have no run today.** The six scripts of `assets-15-scenarios` go to some of those, and **they have not been
run**: their frames come from scripts that were.

| script | what it should get to |
|---|---|
| `pause_story` | 23BDAE to 23BDC1, 23BE29 to 23BE2B, 3A59D9 to 23BF0E and 23BF2B; 23BDE7 when it closes; then 399A99 and 399ABC |
| `pause_trial` | 23BDAE to 23BDD0, 23BE29 to 23BE2D, 3A59D9 to 23BECC and 23BEE9; 23BE73 and 23BE81 with each entry (byte_67D3 is 5 for the first one, and 6) |
| `pause_special` | 23BDAE to 23BDB2, 23BE29 to 23BE2B, 3A59D9 to 23BF54 and 23BF6C |
| `drown` | 39D1A6 and 39D1BD (the music), then DeathRoutines' 39AA16 and 39AA34 |
| `air_bubble` | 39A8EB and 39A905, and 3DF72F and 3DF743 |
| `continue_select` | 3E4A07 and the 3E4C22 to 3E4E65 of its states |

If the reference does not get to one of those, its script has to change: it is not a fault of the C.

**What they got to (the coordinator's runs of the reference, and then of s2).** `pause_story` got to its 7 places, and `pause_trial` to its 6, and both are the same
in s2 in state, picture and sound. `air_bubble` and `continue_select` are not used: the first one goes to a platform (its number was read
from 1, and the script's counts from 0), and spa-runtime's `level_select` is in place of the second. `drown` is not needed, as `drown_4-1` gets to its four places.
**`pause_special` got to none of its 4.** It was also the same in s2, **but that says nothing of the special stage's pause.**

**What was wrong with it.** The A at 810 opens the **special stage select**, and not the stage. `special_stage.txt` goes on with another A at 950, which picks
the first stage. I had kept its lines only up to 910, so the script never left the select. Pause_Enable is not set there. And Option is
another thing in it: each press changes its +3Ah (3D4AE4). The runs show both: the picture only changes at the four presses (1100, 1200, 1300 and 1400), and 3C8FF3, which
lets the pause in, is not in its trace. **I had called 910 the tube without looking at what was there.**

**The new one** (`assets-29-scenarios/pause_special.txt`, **not run**) has the A at 950, and Option at 1800, 1900, 2000 and 2100. Those are inside of the stage,
where the pause is let in, for two reasons:
- **the first checkpoint is not before 2368**. In `special_stage` the picture starts to move at 988, so the stage's script cannot start before that.
  Its commands take 690 steps of 2 frames (1380 frames) to the checkpoint, by the dump. The pause only adds to that;
- **the script has started by 1740**. That run has too few rings at the checkpoint, so it ends the stage there, and stops the pause (3C90C5 and 3C90CC, which are in its trace; 3C9074,
  for enough rings, is not). Its first still stretch of 4 frames or more after the entry is at 3120. The checkpoint comes before that, and 3120 - 1380 is
  1740. 3C8FF3 lets the pause in before the script of the tube starts.
The second one takes that still stretch as coming after the checkpoint, which is from the pictures and not from a trace with times. It should
get to 3C8FF3, 23BDB2, 23BE2B, 23BF54, 23BF6C and 23BDE7.

### Every other jump and call through a register (patch `assets-16-jumps`)

**Not generated, compiled or run.** `static_targets.py` 0.3.0 and `decompile_program.py` 0.5.0. **The game has 37 jumps
and calls through a register, and each one is in exactly one list, with where its targets come from.** One that is in none
or in two stops the generation, and so does a line that is no such jump. **The recorded jumps are only a check from
here on, in the game as in the BIOS**: none of the C's cases or routines comes from them.

| how | jumps | targets |
|---|---|---|
| the object loop's call | 23774B | 1655, and the 7 that only the scenarios put there |
| SYSTEM_CALL's (`assets-11`) | 3F1D58 | 11 |
| a table's entry (the pause's 2, and 19 more) | 21 | 150 |
| a table of jumps: the scripts' commands (15), and asCondJump's conditions (10) | 23E50A, 23E7DD | 25 |
| constants: the planes' drawing (2 and 2), RestoreBGM (2) and a digit's two ways | 4 | 8 |
| a variable: Timer0Callback (11), and 5040, how a font's tile is drawn (2) | 3A59D9, 23EDBF | 13 |
| a field of the running object: the HUD's +38h (3) and +3Ch (2), a generic object's +3Eh (3), a boss's +32h as it ends (3) | 4 | 11 |
| the scripts' asCall: 36 commands | 23E5DA | 9 |
| **none**: the vertical blank's callback | 2000E7 | 0 |

- **In 4 of the 21 tables, the code bounds the index**: the pause's two, and two by the game mode (0 to 4: GModePtrs_HUD, and
  off_3CE563 as an act ends). It also does for the HUD's two fields (GMode_HUDFuncs, the same mode). **The other 17, the two
  tables of jumps and the table of the +3Eh field have no bound where they are read.** Their index comes from data, from CurLevel, or
  from a byte of an object. I did not follow that further. Each generation says which. All their entries are targets, and it stops past the end.
- **An entry of 0 or FFFFFFFF is no target**: SpringPtrTbl's 5 and 7, and RoomJumpTbl's 19, 20, 21 and 25 (from 0). It stops there.
- **The fields**: as a constant, the code puts an address of the code in a field in 3 stores only, the 3 of +32h. Another one
  stops the generation. A routine that comes from memory is only followed in the stores of the list. **What a field
  has before those stores was not followed.** If it is another routine, it stops.
- **asCall** is a 9 in a line of 1 byte of the listing's data, with a line of 3 bytes after it that has the address of
  an instruction. **They are the same 36 places as the listing's asCall macros.** Another count stops the generation.
  asJump and asCondJump go to a place in a script, not in the code.
- **2000E7 never has a target.** Its variable (4006) has 0: the RAM's clearing, and two stores of 0 (2000E1 and 200168).
  The third store, 20022E, is in code that nothing calls, jumps to or names, which the generation checks. It stays a stop.

**A check that does not use those lists (`check_addresses`)**, in each generation:
- **The instructions have 1586 addresses of the code as a number. 1581 are targets that were found.** The other 5 are the link's
  interrupt and the flash's two routines, which the program copies to the RAM, the voice's handler, and StopDACStream's RETI. Any other stops it.
- **The data's lines of 3 and 4 bytes have the address of an instruction in 356 places, and all are targets** (or vectors'). Another one stops it.
- It leaves out the lines of other sizes, where a number can be an address by chance. In those of 8 bytes or more,
  by 4 bytes, I counted it once: 46 places, and 24 are targets. The other 22 are 3 numbers in the songs' data (3D003C,
  3E0043 and 3E0048), which I take for chance. **It does not see an address in parts, or one that the code works out**, and it only says that a
  target is in some list, not that it is in the right jump's.

**What `check_code_targets.py` listed in f7k, and the reason for each line.** f7k is older than these patches. It has to be
run on the C made with them to see what it still lists.
- **The 54 entries with no case, the 9 callbacks, and the 342 routines** (3F1E2C apart) are found, and so are 39CE5F
  and the planes' four.
- **39F4EA and 39F52E are not cases of InitializeObj's switch.** GenericObjPrgs has pairs: 39F254 reads the first of one, and
  39F257 the second, which goes to +3Eh, where 39F298 calls it. 39F25C has 39F4D4, 39F4D5 and 39F505, and 39F298 has
  39F4D4, 39F4EA and 39F52E. A check that takes the 8 places for the first one still lists those two. **It has to be read, not changed to match.**
- **3F1E2C** is the voice's handler, in a vector: a case, and not a row. **3F1F0A** is written where there is no memory.
- **3CD401, 3D0008, 3D002C, 3E0511, 3E0809, 3E1801 and 3E0000** are no number in any instruction (3E0809 is only where a JR
  goes). Step 3 found numbers of that kind in the C: an old high half with another low one. I did not go through these seven in the C one by one.
- **3F1CE0, 3F1F79 and 3F2195** are copied to the RAM (`COPIED_HANDLERS` and `REDIRECTS`).
- **The data's numbers that start a function**: all of the real tables' are targets now. 20024D (IntVectors) is a
  vector's, and 3CFFFF is chance, in two pieces of tiles. **Inside a function**: RoomJumpTbl's two, off_23EFC7's one and
  off_39FF48's one are targets now. The rest are in tiles, maps, sounds and layouts, by their labels. I take them for chance, and did not read them
  one by one.
- **Its 24 switches that are not followed.** The game's 8 are above: asCall, the font's tile, the HUD's two,
  BossObj_Wait, the boss's end, timer 0 and a digit. SYSTEM_CALL's, the 5 handlers through a vector, and the SWI 1's are in
  `assets-11`. **The other 9 are the BIOS's boot, its setup's screens and objects, its logo and Bios_DoVBJob**: `assets-4` and
  `assets-11` take them out of the C. If one is still there, it has to be explained.
- **The places with no target**: only 2000E7 stays, of the game's. The BIOS's 4, and its 5 routines, are in the
  code that those two patches take out.

| | with `assets-11` | `assets-15` | `assets-16` |
|---|---|---|---|
| functions | 2902 | 3113 | 3117 |
| of the functions with `assets-11`, those whose instructions change | | 142 | 145 |
| functions with nothing known that calls them | 353 | 158 | 99 |
| banks that change | | 0 | 0 |

**19 jumps get 64 new targets** (apart from `assets-15`'s three). 4 of the targets ran in a scenario, but not through their jump. They are in
`assets-16-targets.txt`, each with its entries in the table or where it is loaded. A jump with more targets can also change the signature of
its function, and of the ones that call it. I cannot say which ones without the data flow.

**Checked, each on its own** (no data flow): all 138 recorded targets of these 34 jumps are in their own list. 76 planted
faults stopped: each of the 21 tables, the 3 reads of fields and the 2 tables of jumps one entry short; the first entry of
each of the 21 in the middle of an instruction; a table of jumps with entries of another size; one asCall more or one less; a
jump out of each of six lists, one in two, and a line that is no jump; another variable, field, store, read or load; a store of a field left
out; another value for 2000E7; and recorded targets that were not found (one from the other half of GenericObjPrgs, for each of its two
calls). `check_addresses` stopped on 5 more: Plr_LookUp, a room, or all of timer 0's targets left out, and a line missing or wrong in its
list. The faults of `assets-15` stop as before.

### The kind of each target, and what nothing gets to (patch `assets-17-kinds`)

**Not generated, compiled or run.** `decompile_program.py` 0.6.0, `recompile.py` 0.4.0 and `tools/unreached.txt` (new).
It changes no target, no case, no row and no bank: it is a structure, with checks and two lists in each generation's output.

**The seven routines that only scenarios put there are a list in the program now (`POKED_ROUTINES`), each with its reason.**
A new scenario, or one less, does not change the C. The scenarios in `tests/controls` are only checked: one that pokes a routine that is neither
the game's nor in the list stops the generation, with its file, frame and address. So does a poke of a part of a routine, or a line of the
list that is one of the game's or no instruction. **A line that no scenario pokes any more does not stop it, as that
would make the C depend on the scenarios again.** The output says how many scenarios each one has.

**`program.kinds`** is `{kind: {target: the places that go to it}}`. A place is a jump or a call by its address, a vector
in RAM, or an entry of the BIOS's table. A target can be of several kinds.

| kind | targets | where they come from |
|---|---|---|
| `object routine` | 1655 | the object loop's call: exactly `program.object_routines` |
| `object routine of a scenario` | 7 | the same call: exactly `program.poked_routines` |
| `interrupt handler`, `vector handler` | 9, 8 | the BIOS's table, and the vectors in RAM |
| `system call` | 14 | SYSTEM_CALL's table (11) and the SWI 1s |
| `timer 0 callback`, `pause menu` | 11, 5 | 3A59D9, and 23BDAE and 23BE29 |
| `script command`, `script routine` | 43, 9 | the scripts' (15, and 10 conditions), the special stage's (5 and 13), and asCall |
| `routine in an object's field` | 11 | the HUD's two fields, a generic object's and a boss's |
| `table's entry`, `routine chosen by the code` | 127, 10 | the other tables; and the constants and the font's tile |
| `BIOS object` | 0 | the C has none of the BIOS's objects |
| `unknown` | 97 | `tools/unreached.txt` |

- **For spa-types**: the functions that start with the running object in XIZ are the first two kinds (1662), and their own sets are
  `program.object_routines` and `program.poked_routines`. **A routine in an object's field, a table's entry, a menu and the scripts'
  can also run with the object in XIZ. That is not checked for each one, so they are not in those sets.**
- **One target has two kinds today**: 39F4D4, a routine that only returns (an object's field, and a table's entry).
- **Which kind a jump is for is kept by hand** (`JUMP_KINDS`). **If a jump gets another wrong kind by hand, nothing sees it, unless it is
  the objects' kinds**: those have to be exactly their own sets, and their routines cannot be of any other kind. It also stops on a jump with
  no kind, and on a target in a kind that no place of it is for, out of one that it is for, or with no place.

**The functions that nothing known gets to: 97 of 3117.** They are found from the start of the game and the interrupts, through the
code, the found targets, the system calls and the copies to RAM. **What the runs measured does not change that list.** But if a
run starts one of them, the generation stops, as a target is missing.

| reason | functions | what it says |
|---|---|---|
| `dead` | 95 | nothing calls, jumps or goes on to it, and its address is not a number in an instruction, nor in a line of 3 or 4 bytes of the data |
| `from` | 1 | 29175B (DivMod): only 29176C (NumToDecStr) calls it, and it is dead |
| `nowhere` | 1 | 3F1F0A: StopDACStream stores it where there is no memory |

- **Each reason is worked out again in each generation, and compared with the file's.** A new function, one that goes away, or
  another reason stops it. So a target that is lost in one of these ways is seen. Read a function before its line goes in the file.
- **"Dead" has the same limits as `check_addresses`**: an address in parts, one that the code works out, or one in
  another line of the data is not seen.
- Other names in `names.txt` can change how the dead code is split, and so the file. With the main checkout's `symbols.txt` and with mine, the
  97 are the same.

**The register banks: "measured" now means that the function's own first instruction ran.** Before, it was enough for
any instruction of its body to have run, and that can be code that it shares with another function. spa-runtime found it. **40
functions are not measured any more, and no function and no instruction changes its bank**: 35 have what their callers give, and the other 5 are dead
ones of the file. An instruction that ran keeps the bank it ran with. (spa-runtime has 28 such functions in f7k, which has other functions. 20 are the same here,
20 are only here, and its other 8 are not among mine.)

| how the bank is known | with `assets-16`'s rule | now |
|---|---|---|
| measured | 2518 | 2478 |
| inferred from what calls them | 500 | 535 |
| what calls them does not agree | 0 | 0 |
| not known (0 in the C) | 99 | 104 |

**The 104 are the 97 of the file, and 7 that are not dead**: 20024D, 3F1CE0, FF22CD and FF2D03 are an interrupt's or a
vector's handlers, which start in any bank; only two of those call 3F1D00 and FF2C4D; and FF27A2 is the host's power off. **Any
other function that the game gets to with no known bank stops the generation, and so do callers in more than one bank.**
There is none today. Working the banks out from the code for all the functions, with the measured ones only as a check, is not done.

**Against spa-runtime's two lists** (`runtime-33-compare.txt`), which come from other data and another way, one by one:
- **Its 101 with no way in to their first instruction, and the 97 of the file: 96 are in both.** Its other 5 (23B026,
  3A59DB, 3A5A16, 3A5A29 and 3D6E2A) are targets here, as code stores them, **but only dead code does: nothing starts them
  in the game.** They stay targets, which does no harm, and they are not in the file. The one that is only here is 3F1F0A, StopDACStream's, which
  its list does not have as it looks for the address too.
- **Its 95 with no known caller, and the 99 here by the same rule: the 95 are all in both.** The other 4 here are functions of the BIOS:
  FF22CD (the 60h handler), FF2D03, FF2C4D, and **FF27A2 (Bios_Shutdown), which was the one that was not explained**.
- **No missing target was found in either of the two.** Both look for calls, jumps and addresses, so both miss an address that is worked out.

**Checked, each on its own** (no data flow): 170 planted faults stopped, each with its address. 156 are a target of each kind moved
to each other one (it was already in that one for 39F4D4), or taken out. The others: a line of the file missing, not needed,
twice, or with another reason; a dead function whose address the data has, or that a run started; callers in more than one bank; a
found routine with no known bank; a callback as an object's routine; a target with no place; an unknown one as an object's
routine, and the other way round; a jump with no kind; and a table's jump as the object loop's. 6 more stopped for
the pokes: a routine that is not in the list (also with frames as `+N`), half a routine, a line left out, one of the game's,
and no instruction. With other scenarios, the seven are the same. **The one that was not found is the one
above: a table's jump given the kind of a script's.**

### What each address of the code is for (patch `assets-18-uses`)

**Not generated, compiled or run.** `decompile_program.py` 0.7.0: one more check (`check_uses`). It changes no target.

**The writes that `object_stores` does not follow are too many to read one by one.** They could reach an object's first
4 bytes, or a vector, if their base pointed there. The game's, leaving out the ones that are followed:

| shape | writes | with a constant base (none is an object's start) | with a base that is not followed |
|---|---|---|---|
| through a register with a displacement (not XIZ) | 1020 | 127 | 893 |
| at the register (1 or 2 bytes) | 137 | 25 | 112 |
| through one that moves (1 or 2 bytes) | 60 | | 60 |
| two registers | 4 | | 4 |
| block copies | 54 | not used here | |

- **Through XIZ, with a displacement: 5363, and none writes the object's first 4 bytes.** The one write at it, 3F2271, is in the flash's code,
  where XIZ is not the object. Of the 708 at a fixed address, none is in an object's first 4 bytes.
- Of the 893, **852 have a displacement from 4 to 4Bh**: that cannot reach the first 4 bytes of the object whose start is the base. **But I did not
  follow what each base is.** 19 have one from 1 to 3 (I did not read what each of those bases is), 20 are the flash's commands (2AAAh and 5555h), and 2 are at -1 (DemoKeys').

**So the check goes the other way: from the addresses.** A store that is not followed can only put a routine in an object, or a
handler in a vector, if its value comes from somewhere:

| where the code's addresses are | places | what they are for |
|---|---|---|
| in an instruction, as a number | 1936, for 1586 addresses | 1913 are where a target that was found comes from; 15 only compare (a CP, or the LD just before one); 2 are the bases of the tables of jumps; 5 are `OTHER_ADDRESSES`; and 39C455's value is never used, as 39C462 loads over it |
| in a line of 3 or 4 bytes of the data | 356 | 300 are entries of the tables that are read (129 of them through a record), 36 are asCalls, 18 are the vectors' table, and one is the cartridge's start. The last one is no code |

- **That last one is 39F7D6, in LvlObjList**: the entry for level 10h (Test Stage 2) has InitializeObj's address, and the game
  takes it as the place of the act's layouts. Nothing jumps to it from there. The C stops there, as before.
- **Any other place, or a line of the lists that is not used, stops the generation.**
- **What this does not see**: an address that is worked out, or in parts; a routine copied from one object to another; an
  address in a line of another size; and **a second use of a value that a known place also uses** (the same LD's, for example,
  in the store that is followed and in another one). So it is not a proof that there is none. With the recorded jumps,
  and with spa-flags' check of the C, it is the third way that finds no other one.

**The vectors in RAM (6FB8-6FFF).** In the game and the 671 instructions of the BIOS, 4 places name one to write it: the copy
(200081), and 3 stores (3F1CDB, FF2BD8 and FF2BE1). WAVE_OUT's is in `TABLE_WRITES`. 176 writes through a register, and 12 more
block copies, have a constant base that is not there.
**1135 writes through a register (1127 in the game and 8 in the BIOS) and 41 block copies have a base that is not followed, and I cannot rule them out.** Nothing
in the code bounds them. Of those writes, 87 are of 4 bytes, all in the game. Those of the game through XIZ, the running object's (6709),
are not in that count. For a handler to change, its address would have to come from one of the places above, or be worked out or copied.

**The map queue, read.** VBlankInt calls 23E9A1 to empty it when the main loop waits for a frame (FrameInc is 0) and the game is not paused.
It takes one from the count (5036) and goes back, as that is below 0. The main loop puts 0 in the count (2001E6) before each
wait (before the first one it is 0 by the clearing of the RAM), except when it goes back for a pause, when VBlankInt does not empty it. AddToMapQueue (23E9B7), the only code that adds to the count, is dead.
**So 23E8F3 and the four routines of 23E945 and 23E98F never run in the game.** They stay as targets, as their calls
name them, and they cannot be reached by playing. Emptying it once for each wait is from the code of VBlankInt, where FrameInc goes
up in the same interrupt.

**The 7 numbers of the C that no instruction has, read one by one in f7k.** None is the address of code:
- **3CD401 and 3E1801**: XWA still has the routine that was just stored (3CD439, 3E1897), and A is 1, the plane. SetCameraMove takes A
  alone.
- **3D0008 and 3D002C**: IX is an X position, and the upper half of XIX is an old one. The calls take it as 16 bits, or pass it on by
  its name. I did not follow every use of the whole register.
- **3E0511 and 3E0809**: HL is the size of a block of a map, and the rest is from an old table.
- **3E0000**: the page of a 16-bit addition that gives a place in a table.
- **The other ones inside functions, in the data's lines of 8 bytes or more and in `check_code_targets.py`'s list, were not read
  one by one.**

**Checked, each on its own**: 11 planted faults stopped, each with its address: a place of a routine, and one of a callback, that
gives nothing; a line of each of the two lists left out, and one that is not used; asCall's, a table or the tables of jumps left out; the
vectors' table in another place; and a comparison of another register.

**Three more numbers, in the C with `assets-1` to `19` (s2), read one by one.** None is an address. Each is a 16-bit
load over an old upper half, and AddSpriteObject takes only those 16 bits: 3D0898 (sub_3DEB68, `LD DE,0898h` at 3DEBB5), 3E0008
(sub_3E4ED9, `LD IX,8` at 3E4EF3) and 3E000A (sub_3E4F11, `LD IX,0Ah` at 3E4F48 and 3E4F72).

**`call_39E214` gives 0 for bank 3's XWA, XBC and XHL** to sub_39E214, which takes them down to Comm_Init and SYSTEM_CALL. Comm_Init's three
calls were read in the dumps: 17h (FF2D3A) loads A, and only bit 0 of W is used after it, which it writes; 19h (FF2D6C) takes B and XHL, which
Comm_Init has just loaded, and C is loaded before its use (FF2C86); and 11h (FF2C0C, FF2C17) loads A and XDE before it uses them. **So what those
zeros replace changes no result, write or branch on that path.** This is for those three calls alone. SYSTEM_CALL has one signature for all of its routines, and
some of the others do read them. What is left in bank 3 after the calls, and who could read it later, was not followed.

### The scenarios' pokes of the fixed objects, and the box (patch `assets-26-pokes`)

**`check_pokes` did not look at the player (6708) or at the object after it (6754)**, only at the 30 records and 499C: a scenario could put
any routine in the first two, and the generation did not stop. `decompile_program.py` 0.8.2 looks at all of them. The three fixed
addresses are in `FIXED_OBJECTS`, and have to be exactly the ones that AddToGlobalLst2's calls give. **Checked**: 8 planted faults
stopped: each of the three poked to a routine that is in no list, and in part, and an address more and one less in that list. A poke of 6708 to 3996C5 (free movement) passes,
as it is one of the game's routines. The seven poked routines, and the scenarios of each one, are the same.

**The box** (`assets-26-scenarios/box_5-2.txt`, **not run**). It is object 74 of the layouts, and there are 9, all in act 5-2.
(`object_scenarios.py` counts from 0, so it says 73.) **Sonic only grabs it (39D3DD, to 39A45B) when he is flying in the wind**: that is
39A422, which starts in an area of object 73 (39D3A6, to 39A40B). The wind takes him to the left, 8 pixels a frame, and up or down
moves him 1. `objects_5-2` starts both of the wind's routines, and neither of the box's. So the script puts him 60 pixels to the right of a
box, at its height, in an area of wind, three times:
- 1290: the box at 3680,879, with nothing pressed. It should break after 60 frames;
- 2090: the one at 3040,879, with A to let go (39A4D6, and back to 39A40B);
- 2890: the one at 3520,911, up and down.

It should get to 39A40B, 39A422, **39A45B and 39A484**, and to 3D121C, 3D12E0, 3D1302 and 3D1325 (the box held, and its pieces). **The frames when
he starts again are from `objects_5-2`, and the rest was worked out from the code. If the reference does not get there, the script is what
has to change.** Nothing but the pokes of the star post and the pit is needed, so a player can do this with the pad alone in act 5-2.
The way there was not followed.

**Free movement** (`assets-28-scenarios/free_movement.txt`, **not run**). Plr_FreeMovemnt (3996C5) and its state, 3996E2, are in no run. **The game only
opens it on the development hardware** (20001F at FFh, with A and B held as he jumps: Plr_CheckJump). That byte is in the cartridge, and a script can only
poke 4000-7FFF. So the script pokes the player's routine (the 4 bytes of 6708, in one frame) in act 1-1. **It does not test how it opens, nor what
Plr_CheckJump does before it.** It moves him in the eight directions (15 pixels a frame, with no collision), as 291641 and 399720 give them. By
those tables he is never lower than where he starts. A ends it the first time, and B the second one (39970B, to Plr_Stop), and he falls. It should get to **3996C5 and 3996E2**
twice, through 399720 in its eight ways, and CheckBGDeath's comparison with 3996E2 (39C4E3). `check_pokes` takes it, as 3996C5 is one of the game's routines. The 8 frames of
the first move and the frames of the poke were worked out, and not seen: if the reference does not get there, the script is what has to change.

**The name entry and Japanese** (`assets-30-scenarios/`, five scripts, **not run**).

**What was missing.** `CheckLanguage` gives 0 when 6F87 is 0 (Japanese), and 4 if not. With 0, NameEnt_Init makes the five key objects
(3DC73B, 3DC857, 3DC973, 3DCA8F and 3DCBAB), with pages 0 and 1 (kana) and 2 (ABC). If not, it uses page 3. **Their end keys are
three pieces of code**: 3DC250, then 3DC2AF (pages 0 and 1); 3DC2D9, then 3DC338 (page 2); and 3DC3A5, then 3DC404 (page 3). So the two
missing states and the five objects need a console in Japanese, which its setup can give. No poke is needed for that.

**No trace that I checked has a letter typed.** The comments of `trial_end` and `rooms_trial` say that A is typed at 900. The pictures of
`trial_end` show the name entry fading in at 904-930, **so that A comes too early**. None of the 16 traces in those folders has 3DC608, which types on
the ABC pages. `trial_end`, `rooms_ranking` and `pause_trial` have 3DC3B2, the default name. `rooms_trial`'s trace was not there, so it was
not checked. I have not changed the comments, as they are not my files. The new scripts start at 960.

**What the keys do** was read from NameEnt_Main into a model (a helper script, not in the repository), with the addresses of its
branches. **The steps of the scripts come from it, and so do the addresses of NameEnt_Main that they have to reach.** A press lasts 4 frames, and a button
only repeats if it was held in all of the reads from one repeat to the next, which are 6 (23C398). So a press is one step, as long as there is no more than one read a frame. Between them, the four
name scripts go through every branch that the model names but 3DC3B2, which the runs have. **The model is my reading: a mistake in it would be in the
scripts too, and the run is what checks it.** The C has to do two things that it shows as the original does them:
- **on the Japanese ABC page, right from the end key goes to place 50h, where there is nothing** (3DBF9E takes 15 from 5Fh). The cursor
  can go through 50h-5Ah, with no letter: A types nothing there (3DC602), and right goes on to the keys. The English page
  does not have this (3DBF88), and neither do the kana ones (3DBF31). `japanese_name_abc` does it;
- **deleting the only letter of the name, when it is an ABC one, reads the byte before the name** (691D, at 3DC6DB). With 2 or 3 in it, 691D would be
  set to 0, and the name's next letter would go there, one byte before. `name_entry` and `japanese_name_abc` do it, with whatever
  is there. They do not test a 2 or a 3.

**What can put a 2 or a 3 at 691D: nothing that I found, but that is not a proof.**
- **Each start of the game's program sets 4000-6BFF to 0** (200060-20006E), and 691D is inside of that;
- the listing's one use of unk_6918 by name is 3D9CA3. It writes 6918-691C, one byte for each of its 5 steps, and symbols.txt says that its routine
  (3D9C8E) is unused. DrawDecNumber (3CAF07) is the closest one before, and writes 690A-690E;
- in the game and in the BIOS's code that it reaches, **no write to a fixed address or to one that `Values` could follow gets to it**. The game's 6711 writes
  through XIZ, where it is the running object, stay far below. By a fixed distance they go up to +4Bh, inside of its record (the last one, the dummy's,
  ends at 4999). Two more (3CF540 and 3CF589) add a byte, which is not enough to get there. **The places that change XIZ, where it may not be an
  object (`XIZ_CHANGES`), and the stack's writes, were not looked at here.** The followed block copies with a
  fixed destination were checked by their own destination and length where I read them (6A60, 509A and 6937, and the ones to 6E00, 6FB8 and the K2GE
  are far from it);
- **not followed: 1135 writes through a register (1127 in the game and 8 in the BIOS), and 41 block copies.** They are the same as
  in the list of open remainders, where some have more than one line. `check_uses` does not help: it follows addresses of the code, and this would
  be one of the RAM.

**So it is an open remainder.** `--watch 691D 691D` in the reference, with those two scripts, would show if it ever changes there. **That would be a
check of those runs, and not a proof.**

The five scripts:
- `name_entry` (from setup.nv): the English page, with both ways to delete, five letters, A with five typed, B with none (back to the
  room select), and a name of two letters;
- `setup_japanese` (no NVRAM): writes `setup_ja.nv`, which the other three start from. **It has to run first.** The language is screen 1
  of the BIOS's setup. Right marks Japanese (FF3D4E), and A keeps that mark in 5C01 (FF3800). Screen 2 starts on its first choice. With that one, 6F87 is 0 if
  5C01 is FFh, and 1 if not (FF3B93-FF3BAD). **6F87 is also in a sum of the BIOS's settings (FF3318)**, so a poke there could leave
  that sum wrong. **I could not tell from the recorded run if the A at 450 of `setup.txt` ends the greeting or picks English**:
  the music hides the other sounds, and the picture moves nearly all the time. So nothing is pressed until 1000. The greeting's last wait
  has a limit of 210 frames (FF37D6), so it should have ended by then. **I have not seen it.** If the A at 450 was the greeting's, the script has one A too many at its end. After the
  first A, the gaps are `setup.txt`'s. Most of the other places that I read pick tables (the date's two are 6 bytes apart), but **I did not
  follow all of them. 6F87 has to be 0 at the end of its run before the other three are run**;
- `japanese_name_kana`: pages 0 and 1, with a letter of each kind (2 bytes, and 3 with each of the two marks), and **the longest name:
  five of 3 bytes, 15 and a 0, which are the 16 that NameEnt_Main copies**. Then `trial_end`'s lines, for the TOP 5 with the name. The byte
  before each kana is a text code, 2 or 3 (byte_3DB920): **Txt_KanaSet1 (23F014) and Txt_KanaSet2 (23F020)**. The end of the
  trial copies the 16 bytes of 6AD6 to its entry (23BA3D, in `trial_end`'s trace), GetTop5Data gives the entry's address in XIX, and r0F_Top5_Names
  prints it (3D9A05, also in that trace);
- `japanese_name_abc` and `japanese_name_default`: page 2, and the two Japanese ends with nothing typed (3DC2E6 and 3DC25D).

`check_pokes` takes the five. Their only pokes are the debug menu's (499C) and `trial_end`'s own.

**What these scripts do not get to**:
- **r11_Trial_EnterName (3D6BFF): I found no way to it.** Its number, 11h, is in none of the buttons of the four room menus, nor is it their B's
  room. My search found no instruction in 3C8000-3F2FFF that writes it as a constant to a +0Ch. It found writes there from a register too, and I only
  looked at some of them. **I did not work out every value that they can have, so it is not a proof.** The static targets still have it,
  as it is in RoomJumpTbl;
- **PuzPartByLang (3D5A49) is not only for Japanese.** It is called for a piece that is drawn or held, in both languages (3D55C7 and
  3D587F). spa-runtime found that `rooms_puzzle` has no pieces, so its puzzle scripts are the ones for it. **For the Japanese pictures, they
  have to be run from `setup_ja.nv` too**;
- **nullsub_2 (23EFFA) is code 0 of the texts' table of codes, and neither of the two callers of that table's routine
  (23EF1D and 23EF94) gets to it with a 0**: both return first (23EEF7 and 23EF6F);
- **code 6 (23F038): I found no text of the cartridge that has it.** I looked for the fixed address, up to 8 instructions before each
  call to PrintText, and read the 64 texts of that kind as PrintText does. Their codes are 1 to 5 and 7. For the calls that take it from a table, I read every entry of the 10 tables of
  addresses near them: 239 texts (the same one can be counted more than once), with codes 1 to 4. The extracted texts of `assets/texts` have no code 6 either. An address that looked like a
  text with it was a pair of numbers (word_3CF3BA). **It is not a proof, as these are not covered**: an address from another branch of the code;
  the 12 other calls (PrintTextChar's, 5 in the debug options, the 2 of the best times' rows, the rank mark's, the ranks', the region error's, and the top
  five's names, 3D9A05); and the texts printed straight to the tiles (the code at 23EED7-23EF20, which I did not follow to its callers);
- **a name is printed from the save, and nothing that I read checks its bytes** (3D9A05; for 3D8CA1, only the call to GetTop5Data just before it was read). The entry of the name can only give
  letters, the two codes 2 and 3 before a kana, and its marks, by my model. **An edited save can give any code**, and so could another console, if its
  names are not checked as they are taken (not followed). **Codes 8 to 0Fh take a jump address past the table of 8** (23EFE7), where the code of that routine is. The original jumps to it.
  The C works out the same address. With runtime-16 it would stop at that read, if those bytes are not in the pieces. Without it, the read gives 0,
  and the jump stops (`ngp_invalid_jump`);
- the other Japanese texts (the menus, the data reset, the pictures, the link and the errors).

### The register banks, from the code (patch `assets-22-banks`)

**Not generated, compiled or run.** `decompile_program.py` 0.8.0. **The banks of all the instructions come from the code
and from the BIOS's dump. With the runs' `.banks` files, or with none, they are the same**, so the files only check them. (`recompile.py`'s
`function_banks` stays for its own translator, and for `lift_check.py`. They still take them from the runs.)

| what | how it is known |
|---|---|
| the bank the game starts in | **0: the BIOS has `LDF 0` just before it goes to the game.** FF1C7A is PUSHW (6C02), PUSHW (6C00), LDF and RET: the generation takes the bank from there, and stops if it is another thing. The runs go that way (FF1C84 to 200040). The other two that I found by their use of 6C00 (FF1D03 and FF1E59) also have `LDF 0`. They were read, and are not checked |
| what sets it | **7 LDFs, all to bank 3**: 5 in the game (3F1D41, 3F1D5E, 3F1F0C, 3F1FED and 3F222D) and 2 in the BIOS's code of the C (FF2774, the SWI 1's handler, and FF2DCF, the A/D's). An INCF, a DECF or a load of SR would stop it. There are none |
| what keeps it and takes it back | PUSH SR and POP SR, followed as a stack on each way, also from one function into another. A POP SR with nothing saved stops it |
| what a function starts with | the bank of each call, jump or code that goes on to it, for each one of them (the calls to the copies in the RAM, the SWI 1's handler and its routine, and the vectors' too) |
| what it must be at each return | **the one it was called in, with nothing left saved**, or it stops, **in the BIOS's code as in the game's**. So a call leaves the bank as it was. A RETI takes back the bank of what it interrupted (the SWI 1's, of its caller), and stops if anything is left saved |
| the interrupts | they can come in any bank that the game is in: 0 or 3. **The code of each handler is followed from both**, and each way has to be right. What only they get to is in bank 0 in the C, or in the one its LDF sets |

**The result**: 49019 instructions that the game gets to, **and each one is in one bank only** (48477 in bank 0 and 542 in bank 3); 1004 that only the
interrupts get to; and 627 of the 97 functions that nothing gets to (`tools/unreached.txt`), in 0. By functions: 2957, 63 and 97. **This walk and the one that makes
that file have to agree, function by function.** 37264 of the instructions were measured in a run, and all agree.

- **A measured bank has to be one that the code gives.** For the interrupts, that is from the banks that the runs measured at each
  handler's first instruction: 0 for all that ran. An interrupt that a new run measures in bank 3 is followed from there too.
- **4 measured ones are not the C's**, all in Bios_ComTxNext (FF2C17, FF2C1C, FF2C3E and FF2C43). The game calls it in bank 3, and
  so does the send's interrupt (Bios_ComTxInt, FF2CFD) in its own: 0 in the C. The C has bank 3 for all of it. The call from the
  interrupt is the only one of its kind, and is in `OTHER_BANK_CALLS` with its reason: the function reads no register of its bank
  before it writes it, but for the part of XWA that it keeps, and the handler pushes A and XDE before it and pops them after it. Another call like that
  stops the generation, and so does a line that is no such call. The reason was read, and nothing checks it.
- **6 instructions have another bank than with `assets-17`**: those 4, FF27A2 (the power off, which the host does), and FF2E32
  (a RETI just after POP SR). **None of them uses a register of the bank**, so the C should not change.
- **Nothing checks that the handlers keep the registers they use**, nor that they take none from what they interrupt. The
  C needs that for what only they get to, in bank 0.
- The check of PUSH SR and POP SR of `assets-15` stays, for the game's LDFs.

**Checked, each on its own**: 40 planted faults stopped, each with its address. With no run: each PUSH SR and POP SR around an
LDF, in the game and in the BIOS, taken out; an LDF in an object's routine and in a function that many call; an INCF; a RETI with
something saved; the BIOS's `LDF` gone, or the jump to the game at another place or address; and a call in another bank that is not
in the list, or a line that is none. With the runs: 4 of the 5 LDFs that I took out, those 5 set to bank 2, the BIOS's `LDF 1`, a
wrong measured bank, two where there is one, and one in code that nothing gets to. And the two walks in disagreement, and an object's routine in bank 3.
- **3F222D's LDF is the one that can be taken out and nothing changes**: INT_LV_SET's two callers are in bank 3 already.
- **Without the runs, an LDF that is missing inside its PUSH SR and POP SR is not seen** (3F1F0C, for example): the function
  goes back in the right bank. The instructions are decoded from the dump, so it would have to be decoded wrong.

### Open remainders: what is not proved

The only list with these numbers. It says what is left open, and not that there is a fault there.

| what | number | why it is open |
|---|---|---|
| the writes that could reach an object's routine, not followed | 893 with a displacement (not XIZ), 112 at the register, 60 through one that moves, 4 with two registers, and 54 block copies | their bases are not followed. `check_uses` narrows it, but does not close it ("What each address of the code is for"). The 137 at the register that were counted have 25 with a constant base, which is no object's start |
| the writes that could reach the vectors in RAM (6FB8-6FFF), not followed | 1135 (1127 in the game and 8 in the BIOS), and 41 block copies | the same. **Many of them are the same as those of the line above: the two must not be added up** |
| the numbers of the data that are an address inside a function, in `check_code_targets.py`'s list | not counted here: f7k's 58 with 4 of them targets now | they were not read one by one. `check_uses` only knows the uses in the instructions and in the lines of 3 and 4 bytes |
| the tables and jumps with no bound in the code | 17 of the 21 tables of jumps, the 2 tables of jumps, the +3Eh field's, and 3 of the objects' routines' | "The indexes that the assets give" says which of them come from the assets alone |
| the targets that no run has started | 334 of `assets-15`'s 356, and 60 of `assets-16`'s 64 | less the ones that the new scenarios get to |
| the registers a handler has to keep | 63 functions that only the interrupts get to | above |
| the bytes of the Z80's driver with no known reader | 15 (0080-008E) | no reader was found; that is not a proof that they are unused |
| what could change the target of the Z80 driver's call at 02D2, which it writes itself (02D3) | 5 targets | all five are known, and are the C's cases. The driver's writes through registers, the game's to the shared RAM after the copy, and the returns were not followed. It also takes 05E5's targets as complete |
| an edited or damaged save's level, and the duel's act from the other console | the menu's 242 levels over 0Dh (two do not start a game), and 0 to FDh in the duel | the original checks neither. What it does cannot all be bounded: "What an edited save and the other console can start". With runtime-16, the C stops at a byte of the cartridge that the pieces do not have |
| an edited save's name, or another console's | codes 8 to 0Fh of a text, and 6 | nothing that I read checks the printed name's bytes. Codes 8 to 0Fh jump through an address past the table. What another console can give was not followed |
| a 2 or a 3 in the byte before the name (691D), read as its only letter is deleted | 1135 writes and 41 block copies not followed. **The same ones as above: do not add them up** | nothing that I followed writes it, and the game's start sets it to 0: "The name entry and Japanese" |
| r11_Trial_EnterName (3D6BFF) | 1 room | I found no way to it, but not every value of the room's number was worked out. It stays in the targets |
| PuzPartByLang (3D5A49) | in both languages | it needs a piece drawn or held: spa-runtime's puzzle scripts, also run from `setup_ja.nv` |
| text code 6 (23F038) and nullsub_2 (23EFFA) | 2 of the 8 codes | nullsub_2: its two callers return first with a 0. Code 6: no text that I read has it, but not all of them were read, and an edited name can have it |
| the other Japanese texts | the menus, the data reset, the pictures, the link and the errors | no script has them yet |

**Closed, so not in that list: the 22 places in lines of 8 bytes or more** (3D003C, 3E0043 and 3E0048, "What each address
of the code is for"). They were checked one by one: each is **two whole numbers of 16 bits in the list of instruments of a sound group** (10
groups; from byte 7, as many as byte 6 says). The sound code reads them as 16 bits. None is an address.

### A check of a function on its own, for what no run reaches (for spa-runtime, not written)

**What it does**: a state (the registers of all the banks, the SR, the work and the shared RAM, and the K2GE's and the
I/O's bytes) goes into MAME's core and into the C. Both start at the same function, and what they leave is compared: all the
memory, and the registers and flags that the C's signature says it hands back.

**What it needs:**
1. **From the generator**: a table with each function's address, its C wrapper, and which register, bank and bits each
   parameter, result and global variable is. The writer has that when it makes the `table.c` wrappers. It would be a file
   of its own, for that build only. The registers that no signature names are not compared: **a result
   that the C drops is not seen here, and handed_back.py stays the check for it.**
2. **On MAME's side**: start at the address with a return address that is no code, and stop there at the RET (a RETI
   with the SR under it, for a handler), or after a number of instructions, which is a failure. The stack's bytes under
   the one it starts with are left out: the C does not push. No interrupts and no time: the devices do not move.
3. **The bus**: each read of I/O or of the K2GE's registers gets a value by its order, the same on both sides, and each
   write there is recorded. The two lists have to be the same, in the same order. Without that, only the functions
   with none of it can be compared.
4. **On the C's side**: the work RAM is restored after each case, a wait stops it as a failure, and so does an
   `ngp_object_end` that the case does not ask for (it would come out by a `longjmp`).
5. **The inputs.** With random values, addresses point nowhere. Each case has to say which registers point at
   something (an object, a buffer, a table), or start from a RAM that a scenario saved, changing only what the function
   reads and where it goes. **Each case has to say which blocks of the function it went through**, so that one that only
   takes the first exit is not taken as checked.
6. **It has to be able to fail**: with one line of the C changed by hand (an add for a subtract, a wrong bank), it has to.

**What it would cover.** By a first count, from each function's IR on its own: 420 functions have no measured bank, so
no run ran them with `--banks`. Of those, **263 have, with what they call, no jump or call through a register, no wait,
no object's end, no SWI and no register or K2GE address as a constant**. **That is the most it could be, not the list**:
it does not see addresses that come in a pointer (LoadPause_Story is one of them, and it writes to the K2GE's tiles), or
loops that wait with no effect. Those are for point 3. DivMod, NumToDecStr, CmpStrings, Obj_AddSpeedY, AddToMapQueue and
the Top 5's (PickTop5Entry, PickTop5Times, SkipTop5Dup) look like the first ones to do. Bios_ComGetDat, Bios_ComMakeBuf and the three
of the serial receive come after them: they change I/O (the interrupt's level, RTS) and need point 3 (and the receive's
byte, which comes from the port). **I have not checked that any of these runs in such a test.** The 157 others need the
targets first (104 have a call through a register, 88 a jump) and, for 46, the object's end.

## The Z80 driver's code (patch `assets-6-driver`)

`sound/SoundDriver.bin` (2549 bytes) was copied raw to `assets/raw` and, whole, to the pieces. **`extract_assets.py`
0.7.0 and `data_assets.py` 0.4.0** leave its code out of both. **Nothing was run with the C, and the runtime's part
is not written.**

**Every byte of the 2549:**

| bytes | what | where now |
|---|---|---|
| 95 | what the program reads, in 15 tables | `tables/sound_driver.txt`, and the pieces |
| 1895 | instructions (the bytes that are not 0) | nowhere: zeros in the pieces, and `z80_code.txt` says where |
| 559 | zeros in the dump too: 114 of instructions, 445 of variables, the stack's room and what is between them | zeros |

- The 1895 are all inside an instruction of `build/decompiled_sound/listing.s`: none is data or of no known use
  (checked by a script against that listing, not by `--check`). 1895 + 114 + the 8 below = its 2017 bytes of code.
- **The 15 tables**: the 12 notes' values (004E), four values for the noise (0243), the streams' 8 commands, each
  with its operand's width and its handler (0381), two lists of jumps (0033, 05BA), two variables' first values (0027,
  00C0), the length (008F), and **8 bytes of instructions that the C reads from the RAM**: the operands the driver
  writes over (06A9, 2 bytes; 06CD, 06D0, 06D3 and 06D6) and its call at 02D2 (02D3, 2 bytes). They are numbers and
  addresses the C has as a variable's first value, not its code.
- **15 bytes have no known reader** (0080-008E, `SndDrv_Unread`): no instruction names them. The one match of that
  address in the code is an instruction's opcode and displacement. A pointer worked out at run time could reach them,
  so they stay, as numbers, with that reason. `unread` is not claimed for them.
  They are also in `--sound-state-skip 0080 00BF` (the stack's room), so the state's hash says nothing of them.
  **They are an open remainder, 15 bytes**: that they are skipped and that no reader was found do not make them unused.
- **The C reads nothing else there by a fixed address.** Each variable of `sound.h` and each number of the C that is
  one of the 1895 places was looked at: they are jump targets, flags' values and two numbers, and none is read. What
  it reads through a pointer (the streams, the channels) cannot be read off the code: the scenarios' sound and state
  are the check. No record of the Z80's own reads was made.
- **A jump the driver's tables do not have did nothing, in silence.** The C calls `sound_invalid_jump` there, at its
  two switches (from 02D2's call and 05E5's `jp (hl)`). It was empty, and spa-runtime has it stop now (its piece 13).
- **The 14 targets that the runs recorded at 05E5 are exactly the 14 entries of the three tables** (from the dump's bytes
  and the driver's listing):

  | table | entries | targets | the index, and its bound |
  |---|---|---|---|
  | 0381, the streams' commands | 8 | 033C, 034A, 03C3, 03E8, 03FB, 0454, 04BA and 0504 | 3 bits of the stream (08AA): **bounded by the code** |
  | 0033, the calls of the sound data | 2 | 050B and 06EF | the first byte of an entry of 09FB, SndDrv_CmdData's: 0 or 1 in its 3 entries. **Bounded by that data, and only for entries 0 to 2** (below) |
  | 05BA, four kinds of commands | 4 | 0297, 02DE, 02E8 and 06D8 | B over 2. 05C2 has four callers: B is 5 to 1 at 028F (0 to 2), and 7 at 05A4, 063D and 0642 (3). **0 to 3, bounded by the code** |

- **Entry 09FB + 2n**: n is the command's bits 1 to 5, for an even command of C0h or more. Those commands come from
  PlaySound's numbers under 20h (CalcZ80SndCmdID doubles them, with C0h): n is that number, so it must be 0, 1 or 2. Of
  PlaySound's 344 calls, the ones with a constant under 20h give 0, 1 and 2 only. No sound in the scripts is under
  20h, and neither are the delayed sounds (83h and 88h), the delayed songs (31h) and SndTestSongs' 33 (20h to 43h, with an
  index that its code keeps at 0 to 20h).
  The debug sound test plays its songs (20h to 42h) and its effects (80h to D0h), and nothing from its banks: see
  "The tables". A sequence's command is
  at most 123 (SeqBufSize is 62), under C0h, and LoadSoundGroup's own are C1h, C3h, C5h and C7h: all odd. **An even command with n from 3 on would read
  the sound data after the table**: no check in the driver. No number of 3 to 1Fh was found.
- **The other switch is the call at 02D2**, whose operand (02D3) the driver writes itself. **It has five targets.**
  spa-runtime found them (`runtime-39.md`), and I checked them apart, with the listing's 1194 instructions and the driver's bytes:

  | HL is set at | goes to the store at 02BA by | target |
  |---|---|---|
  | 02B7 | going on to it | 0399 |
  | 02E3 | 02E6, JR | 0705 |
  | 02E8 | 02EB, JR | 0954 |
  | 05E8 | 05F2, JP (nothing between them changes HL) | 069A |
  | 06E4 | 06E7, CALL | 06FA |

  They are the sound C's five cases (`CALLBACKS` in `tools/decompile_sound_program.py`). **Only 02BA has the address 02D3**: those two bytes
  are nowhere else in the driver, and 02D4's are nowhere. Those are the only five fixed ways into 02BA. The only fixed jump to a place
  between it and the call is the loop's own (02DB, to 02C3). The driver's own bytes have 0399 there before the first store.
  Another target stops the C (`sound_invalid_jump`). **It is not a proof, for three reasons**:
  - the jump at 05E5 must not go to 02BA-02D2. None of its 14 known targets does, but 0297, 02DE and 02E8 lead to 02BA with their own HL.
    So this is only as sure as 05E5's targets (above, with the limit on the even commands);
  - no write through a register, by the driver or by the game in the shared RAM after it copies the driver, may change 02D3 or 02D4. Those
    were not followed;
  - no return may go to a changed address. The returns were not followed.
- The other calls and jumps in it have a fixed target.
- **`assets/raw` is gone.** It had a raw copy of all 2942 files of `assets.txt` (6.8 MB), also of those with a form,
  and nothing read them. A file only has one when it has no form, which none is now. `--check` fails on a raw copy of a
  file with a form, so **an `assets/` folder from before fails until `raw/` is deleted**.
- **Its pieces are one chain in `follows.txt`**: LoadSoundDriver copies them one after another. It does not change.
- **Checked**: both `--check`s, and the pieces' also with `--from-dump`, `--no-refs` and both. Each of these made its
  `--check` fail: a command's handler changed, the `z80` line out of records.txt, a raw copy added, a line out of
  `z80_code.txt`, a byte of a driver's piece that is not zero, a pair out of `follows.txt`.

**What the runtime and the reference need (not written, and the tools' side works without them):**

1. **`timing.txt` does not change, and nothing has to be run again for it.** Its `driver` line has the first 64 bytes of
   the driver, 52 of them not 0. It is written from the cartridge into `build/`, for MAME's side alone, and no game file
   has it. `ngpref` as the reference keeps recognising the real driver by it.
2. **`spa` needs nothing.** It does not recognise the driver: from the game's first start of the Z80, it runs the
   decompiled program.
3. **`ngpref_decompiled --run-decompiled --decompiled-sound`** must not compare those 64 bytes, as they are
   zeros in its RAM: today it would run MAME's Z80 on zeros. It can compare the 24 bytes of `SndDrv_StreamCm` (0381),
   which the driver only reads, between the RAM and the loaded piece. No bytes go in a file. In the same run, a
   driver that is not there must stop the run, not go on with MAME's Z80 in silence.
4. **The state's hash.** In the reference, each byte of the shared RAM in `z80_code.txt`'s ranges whose last write
   came from CopyZ80Data's LDIR (3F1C1E) is hashed as 0. Any other write (the game's, the Z80's, the BIOS's) makes it a
   byte like the others. Nothing is left out: a stray write there is still seen. The C's side hashes its RAM as it is.
   It is `runtime-8-copies`'s marks over the shared RAM, for that PC and
   only in the ranges of a file: that copy also writes the 95 bytes and the instruments, which must be compared. The C
   makes it as any other copy of data, so it needs no `ngp_code_copied`. A load that is missing shows in the 95 bytes,
   but not a second one over the same bytes. The state's reference of the 54 has to be made again
   with that and the copies' options: once, if both are ready.
5. **`sound_invalid_jump` has to stop**, with the address, as `ngp_invalid_jump` does on the other CPU. It is empty.
6. **MAME's Z80 under the decompiled program** (`--run-decompiled` with no `--decompiled-sound`) needs the
   code: the pieces of `--from-dump`, which have it again. Until 3 and 4 are in, use those for every run. With them
   `z80_code.txt` has no lines, and nothing changes.

## The BIOS

**From 10-12-2026 the assets hold nothing of the BIOS** (the port must not need its dump, not even to extract the
assets). `tools/forms/records.txt` has no `file bios` section: `assets/tables/bios.txt` and the pieces `assets/pieces/bios.txt` are
gone. The C defines the four tables it reads (BiosCallTable, BiosVectors, BiosIntLvRegs and SysCallRetAddr) by their
names, the runtime's boot has the boot's palette (FF50B5), and no C reads the other five. `extract_assets.py` 0.15.0 and
`data_assets.py` 0.12.0 need only the cartridge's dump. The table below, and the notes that follow, say what was in
those files and why; they are history for the generator, whose tools still read the BIOS.

The traces say which bytes were read, not when. An earlier version of this section used the C's own calls, and that
graph comes in part from what the scenarios ran. **It does not rest on it any more: "What is kept, with no trace" has the
evidence.** What still rests on a trace, a run or the model is marked there.

- **What the game calls**: the system calls 0 (power off), 1 (the clock's speed), 2 (the time), and, through
  `SYSTEM_CALL`, 4 (an interrupt's level) and the link's. It calls neither the font's (5) nor the BIOS's flash
  routines: the SDK's library has its own (it only loads their numbers, 6 and 8).
- **What it reads, until the console goes off** (`assets/tables/bios.txt`, 292 bytes):

  | address | bytes | what | read by |
  |---|---|---|---|
  | FFFE00 | 108 | the 27 system calls' routines, by name | Bios_SysCallInt, SYSTEM_CALL |
  | FFFF00 | 132 | the 33 interrupts' handlers | the interrupts |
  | FF1284 | 48 | 6 interrupt level registers, each with its copy in the RAM | Bios_IntLvSet |
  | FF279E | 4 | the return address the system calls push, from inside an instruction | Bios_SysCallInt |

  They are whole, though the scenarios read 44, 35, 8 and 4 of their bytes: what each reader can index, not what was
  seen.
- **10 bytes more**, only because the C's registry asks for five tables of the BIOS's boot when it loads
  (`word_FF5741`, the three of the BIOS's own header, `byte_FFFFFF`). They go when that C goes.
- **Not needed, 9549 bytes** the scenarios read, all before the hand-over or after the power off: its Z80 driver
  (4096, code), the font (2048), the logo's tiles and dots (1728), the setup's texts, tiles and pages, and the palettes.
  They had no form to keep: after the hand-over nothing reads them. `bios.c`'s boot writes what the BIOS leaves
  without them. FontToTile (the font's reader) and the logo are reached only by the boot and by system call 5.
- **The boundary is the power off, and the power button's interrupt stays** (patch `assets-4-poweroff`). Two earlier
  versions of this were wrong: one left out `Bios_PowerInt`, and one said that the button was counted while it was
  held and that setup.txt goes through Bios_Shutdown. "How the console goes off" has the ways, and what is done in each.
  - **What the game does on the way: nothing.** Its loop waits for its frame, sets FrameWaitCnt and FreezeCounter,
    looks at `User_Shutdown`, makes the call and then stays in a one-instruction loop (2001FD). It saves nothing
    and writes no flash there. A call from the vertical blank can come between two of the game's flash routines, as
    in the original, but not inside one: both mask the interrupts (3F1F0E, 3F1FEF) until their end.
  - **What the BIOS does after Bios_Shutdown starts** is its own: the sound off and the K2GE's reset, its own
    vertical blank jobs, the Z80's driver put back, the palette buffer cleared, its low battery screen, the settings'
    sum (6C14), and the sleep's marks and counts. **The host stops before all of it**: a RAM image that the C side
    saved there would not be one that a real BIOS takes as kept. `setup.nv` comes from `ngpref` with the real BIOS, so
    it does not change. **The bit that the alarm's path shares with it was not read one by one.**
  - **The change.** `POWER_OFF`: Bios_Shutdown (FF27A2) and Bios_Sleep (FF1074) are the host's call,
    `ngp_power_off()`, which **must not return**. `POWER_STOPS`: the cold start (FF204A, bit 4 of WDMOD clear) and the way
    out of the sleep (FF1980, 6C7C not 5AA5h). The C stops there with its address. For the first, the only
    writes to WDMOD that the game's and the kept code's instructions name are the game's four, with 14h and F0h.
  - **Bios_SetVBlHnd's three handlers go.** It is not in what is kept, by the walk below. At the hand-over the
    vector has Bios_DoVBJob, but with the interrupts masked (the SR is F842h, IFF 7). System calls put the SR back as it was
    and the game's first EI 0 is at 200182, after it has copied its own 18 vectors at 200081 (an LDIRW from IntVectors to
    6FB8). A soft reset (CheckGameReset) masks them first too. F842h was read in a run's hand-over. The rest was
    read in the listing.

### How the console goes off

Each way ends in one of the two entries of `POWER_OFF`, so both are the host's call. **No check may rest on which one
it is, except the one that says so: the first instruction of the power off, in the reference (`--power-off`) and in
the C, have to be the same.**

| what starts it | the way | ends in |
|---|---|---|
| **the button's NMI, with a good battery reading** | Bios_PowerInt: bit 2 of B3 off; the stack and WDMOD checked; two readings of the battery (and a third, with a delay, if B4 is not 0Ah); the memory areas and IIMC set; 9FFFF8 and 9FFFF7 read; the second chip's ID asked; 6C1C = 0, 6C20 = FFh, bit 2 of B3 on, and back to the game. Then Bios_PowerHold counts, once a vertical blank | bit 7 of `User_Shutdown`, then the game's loop (2001B0, 2001FC) or the next vertical blank (FF2173), whichever comes first: **Bios_Shutdown** |
| **the same NMI with a low reading or a 0** | at the first reading under 16Eh, the second one under it, or the third one under 210h: FF1E5C, with nothing more of the list above | **Bios_Sleep** |
| the same NMI with XSP out of 4800-6C00 | FF1E61, before the first reading | **Bios_Sleep** |
| **the game's loop** | `User_Shutdown` not 0, for any of the bits 5 (low battery), 6 (ten minutes) and 7 (the button) | **Bios_Shutdown** |
| **low battery, the A/D's interrupt** | a reading under 1E2h, when ReadBatt is not waiting for it (6C61 is not FFh): bit 5 | the game's loop: **Bios_Shutdown** |
| **low battery, the vertical blank** | from the count's end on (6C18 up to 6C1A, 600 or 60 frames), when bit 3 of 6F83 is clear: it starts a new reading, and if 6E80 is not FFh and the **old** one in 6F80 is under 1D3h, it makes the call | **Bios_Shutdown** |
| no button for ten minutes | 36000 vertical blanks (8CA0h) with 6F82 at 0, when bit 6 of 6F86 is on (the game sets it by its option) and bit 6 of `User_Shutdown` is off: bit 6 | the game's loop: **Bios_Shutdown** |

- **What is written before each end, besides the stack.** With the button and a good reading: 6C61, 6C24 and INTE0AD,
  6F89, 6F80, 6C18 and 6C1A (the reading and its interrupt); B3 and B4; the memory areas' registers and IIMC; 6C5C, 6C5D,
  6C59, 6C5B, 6F93 and 6C7E; 6C1C and 6C20; then bit 7 of `User_Shutdown`. With the bad reading: only what the readings
  write (6F80 at 0 after a timeout), B3, and B4 if it was the third. With the vertical blank's low battery: 6C18, and the
  new reading's start. With bits 5 to 7 in the game's loop: what set the bit, and FrameWaitCnt and FreezeCounter.
- **The flash.** No way writes the first chip. The button's good reading sends commands to the **second chip, which
  this cartridge does not have**: 9 writes (FF30BA: FF751D, FF7530 and FF751D, 3 each) and one read of 800000, which is
  not an ID, so 9FFFF6 is never reached. With 9FFFF8 and 9FFFF7 that makes **3 reads and 9 writes there**. Each write
  adds 1 to `flash_writes`, which is in the state's hash, so both sides have to make the same 9. With the pieces,
  today, the 3 reads count as missing (at 400000, 5FFFF8 and 5FFFF7), though the 0 is right: item 4's point 2
  ("The test stages") is what fixes the count. Bios_InitWork's write at 9FFFFE, the third one that was asked about, is
  not in what is kept: only the boot, the cold start and the alarm's path with the console off call it.
- **Which way setup.txt goes, by the run.** The button is pressed at 2400.
  - **With console timing (round 20)**: through the good reading and Bios_Shutdown. That is what the notes of before
    described, and **it is no proof for frame timing**.
  - **With frame timing (round 21's kept files, read by spa-runtime)**: the NMI comes as the button is let go (the end
    of 2404). ReadBatt's loop (FF1E8C-FF1E9A) takes no time there, so the reading never ends, its count runs out, 6F80 is
    0, and it goes to **Bios_Sleep**. The C has the same loop, so the two hashes cannot show it.
  - **If that loop becomes a frame wait** (the coordinator's change, for Sebas to review): the good reading again, if
    the conversion ends before 2FFFFh rounds and its interrupt gets in, and Bios_Shutdown about 31 frames later. I have
    run neither.
  - **The frames with no comparison.** From the one where the reference first runs FF27A2 or FF1074 to 2599. Its number
    and its entry have to come from each run and be the same in the C. If they differ it is a failure, not a reason to
    compare fewer frames. No other scenario presses the button.
- **The polarity.** Bios_PowerHold counts while **bit 0 of B1 is 0**. With it at 1, it clears the count and stops. In MAME and in
  the runtime that bit is 1 **while the button is pressed**, and the NMI comes **on letting it go**. So here, the count
  goes on after it is let go, and pressing it again stops it. A count that only runs once the button is let go
  is not what the code looks like it wants. On a console, the bit may be 0 while it is pressed (and the NMI at the
  press): the names.txt rows take that reading. **Nothing here says which one a console does.**
- **What of `assets-4` depends on the way.** Nothing in its code: both ends are the host's call, and both stops
  are before them. Only these do: which address the reference's `--power-off` gives, the frame where it happens, and
  whether the kept code after the good reading is run by any scenario. **With frame timing as it is today, no scenario
  runs what comes after the first reading** (FF18CB on, the second chip's commands, FF1E6B, and Bios_PowerHold's count).
  Those are checked only as structure and by reading.

### The battery in normal play

**A normal game never goes through ReadBatt's loop, and cannot see a 0.** It was read in the BIOS's bytes and in the
game's 49979 instructions, and not run.
- ReadBatt has 13 callers: 3 in Bios_PowerInt, 4 in the boot, and 6 at FF2828-FF2A48 (the power off's and the alarm's with the
  console off). After the hand-over, with the console on, only the first 3 can run.
- The vertical blank compares the **old** reading and does not wait for the new one. 6F80 is 03FFh at the hand-over
  (`bios.c`), and AN0 is 3FFh in MAME, in the runtime and in `spa`. Only the A/D's interrupt, ReadBatt's timeout and
  Bios_InitSys (not kept) write it. If a reading comes late or never, the old value stays.
- The game does not read the battery or the A/D. It only looks whether `User_Shutdown` is 0.

### What is kept, with no trace

**A walk of the dump's bytes alone, from the 21 entries of the BIOS that the C has, gives exactly the 605 instructions
that `game_bios()` keeps from the traces** (of the 4725 the traces give; 39 of the 235 named functions, with the two
of the host's call). It follows each jump, call and branch both ways, and stops only at the 4
cuts. It finds no jump or call through a register. So **nothing is left out because no scenario reached it, past
those entries**. `game_bios()` took its code and its jumps from the traces, so a trace that was missing could make it
keep less. `assets-11-static` takes them out of it ("The static targets"). What each part rests on:

| what | how it is known |
|---|---|
| what is reached from an entry | the dump's bytes, with no trace |
| **the system calls** | the listing. The game has 5 SWI (all of them 1, with 1, 0, 6, F0h and 2 just before) and 14 calls to SYSTEM_CALL, each with a constant. 6 and F0h need 20001F at FFh. No other instruction has SYSTEM_CALL's address or a direct target in the BIOS, its 3 bytes are in no data, and no 4 bytes of data are the start of one of the BIOS's named functions. **14h and 19h are the two that are missing** (21 and 12 instructions) |
| the two SWI 1 of Bios_VBlankInt | the constant before them: call 0, so the host's call |
| **the vectors** | the dump's table. The ones with no function stop the run with their address: below |
| **the 8 RETs after a PUSHW** | 5 go to the game's vectors (the vertical blank, the Z80's, timers 0 and 2 and the serial send). **Their targets in the C come from the recorded jumps, and FF2CF9, 7 of the 605, was there only by its recorded target** (Bios_ComInit also names it: FF2BDC), until
`assets-11-static`, which takes them all from what writes the vectors. "The link" has them from what writes the vectors. Two are Bios_PowerInt's, to addresses at 3FFF00 and 3FFF20: the C stops there. The last one is the SWI's own (Bios_SysCallInt) |
| the four cuts | read: the two of the power off (above), and the two stops, whose conditions are above. A wrong one stops the run or ends it with the host's call. It does not go on |
| **the data it reads** | the kept instructions name only FF1284, FFFE00 and FF279E (and FF2D03, code, which Bios_ComInit puts in a vector). With the vectors' own table, they are the 4 tables, 292 bytes |
| **the palette buffer** | no kept instruction names 6D26-6D7E or 6DD8-6E72, and none of the seven routines that write it or the one that reads it is kept. A pointer worked out in some other way would not show. **This no longer rests on the C's calls** |

**What was left out, by what would reach it.** These are the other entries: each has no function, so an interrupt
that goes to it stops the run with its address. None of them is silent. The instructions are what each one adds, past the same cuts.

| entry | adds | can it come after the hand-over? |
|---|---|---|
| call 14h, call 19h | 21, 12 | **yes**, with the link (item 6) |
| 60h, serial receive | 3, then its targets | **yes**, with the link (item 6). Nothing here asks for it |
| **28h, the alarm** | 2106 (**323** with the console on) | **on a console it may; here, nothing asks for it.** Below |
| 24h, the watchdog | 17, then Bios_Sleep | on a console, if the game stopped clearing it. MAME's core and the runtime have no watchdog |
| 38h, INT7 | 10 | only with INT7's level, which Bios_ClockGear sets when both its values are not 0. The game's one call gives 0 and 0 |
| 08h, 1Ch | 59, 24, then Bios_Sleep | an instruction that does not exist, and SWI 7: the game has none |
| 0Ch, 10h, 14h, 18h | 3 each | SWI 3 to 6: the game has none |
| 44h, 4Ch, 74h, 78h, 7Ch, 80h | 3 each | timers 1 and 3, and the micro DMA's ends. The kept code names only the registers of INT7, the serial port and the A/D. The others are written through two tables, by a number: Bios_IntLvSet's (call 4, only from SetTmr0Callback, with 2: timer 0) and the game's INT_LV_SET's. WAVE_OUT gives that one its channel's (its only caller asks for channel 2), and StopDACStream 6E94 + 2. **I did not follow what can be in 6E94** |
| 34h, 3Ch, 50h, 54h, 58h, 5Ch, 68h, 6Ch | a RETI | as above |

**The alarm (28h, FF2856).** Its level is 2 at the hand-over, so it would get in.
- **What asks for it**: the clock's alarm, on the INT0 pin. Neither MAME's `ngp.cpp` as built here nor the runtime raises
  INT0. So no check against the reference can run it, and any path in the C would have no check but reading.
- **What sets it**: system calls 9 and 0Bh (FF149B, FF1487) and the handler itself, which sets it again. The game makes neither
  call. Inside the BIOS, their routine (FF1542) is called only from those two and from the handler, so the BIOS's
  own screens do not set one. **Another cartridge could have set one before, as it is kept with the battery.**
  Bios_InitSys clears it, but only the boot and the cold start call it, and I did not follow in which cases the boot does.
  So on a console, it cannot be ruled out.
- **What it does with the console on** (6C7C = 5AA5h): with an SP out of 4800-6C00, Bios_Sleep. Otherwise it updates the
  alarm (FF2AC5, with the clock's date) and then, by 6C47, 6F83's bit 6 and 6C46, either ends with a RETI or goes on to
  the game's vector (6FC8, which is `nullsub_1`, a RETI too). Game state does not change in either, but the alarm's RAM
  (6C3D to 6C48, 6C62 on) and the clock's alarm registers do. It is **355 instructions, 323 of them not in the C**, with no
  jump through a register. The other path (FF2898, with the console off) is most of the 2106.
- **So: it stays out, and stops the run with its address** (`an interrupt's handler no function starts at`), not in
  silence. If the port models the clock's alarm, it has to bring these 355 instructions first.

- **The link is not complete in the C either**: system call 14h (get data, FF2CB4) and 19h (FF2D6C) have no case in
  `SYSTEM_CALL`'s switch, and the serial receive's handler (vector 60h, FF22CD) is no function: the BIOS's code comes
  from what the traces ran. A call there does nothing, silently.

How sure: "What is kept, with no trace" says what each part rests on. Which of the code runs was not seen. The check is the
scenarios on the new pieces: 0 reads over the bus where the assets have nothing, and no stop.

## The pieces against the rule ("not anchored to the ROM")

**What a piece's address is.** It is an index: the program keeps addresses in its RAM, its C has them as numbers and
the data holds them, and `ngp_assets_data_at` finds the piece by it. There is no image, no mirror and no bank, and the
dumps are not plugged in. The rule allows that (an identity that an index resolves). **Four things still depend on the
layout, so as it stands the rule is not met:**

1. **No asset can grow.** Each form is put at its address, and the loader refuses two pieces that share a byte: an
   edited palette list with one entry more overlaps the next one. Pointers are bytes in the pieces (hex lines
   only), worked out from symbols.txt when they are built. The loader's `ref NAME` lines are not used.
2. **Tables are copied with what follows them.** A table of the registry is its piece and every one after it without
   a gap: 11 of the 18 copies are longer than their piece, and `TMap_271DB4`'s is 127669 bytes for a piece of 270.
3. **Readers that go from a piece into the next.** 41 of the 805 places of the game that read the cartridge read two
   neighbouring bytes of two pieces. This is an upper bound: many are separate reads. Some go on for real
   (a boss's moves into the ones after them, the first half of the tube into the second, a sequence's header into its
   file), and some take 4 bytes of a smaller value. Past the tables, 35 bytes and the 201 zeros stand for the code
   after them.
4. **Numbers that are parts of addresses.** A sprite is the low word of its address in 200000-20FFFF, some tables hold
   distances between labels, and the C of `build/r25/c1` has 5973 constants in the cartridge's range against 241
   uses of a name's `_ADDRESS` (the count takes any such constant, so a few may be other numbers).

And besides, the pieces are hex lines that a tool builds from the forms: the game does not read the PNG, the WAV and
the texts themselves.

**Spinball does the same.** The loader is the Mega Drive's that this one comes from, with the same index, the same
refusal of an overlap and the tables copied the same way. Its `data/pieces.txt` has an address a piece (1255). It
differs in the text: `u16`, `u32`, `text` and `ref` lines besides `hex`. But only 49 lines are `ref`, the rest of
its pointers are numbers, and its tool's header says the runtime takes the pieces "until it reads those files". Points
1, 2 and 4 hold there (3 was not measured). Typed lines in place of hex would change how the pieces look, not the rule.

**What it would take**, in this order, each step with the same hashes (nothing was rewritten: it waits for the main
session):

1. **Pointers by name** (patch `assets-5-pieces`; the runtime's part is not written).
2. **What goes on, said** (the same patch; a table's copy that ends with its own piece is the runtime's part).
   Both are below.
3. **A place for what grows.** A piece that no longer fits gets an address outside the dumps' ranges. Its pointers
   follow by name, which needs the C's constants to be variables that the index gives (`NAME_ADDRESS`, the
   5973), and the sprites an index in place of their low word. The address is then only an identity: the original's
   while nothing changes, so that the state stays the same.
4. **The forms themselves.** The runtime reads the PNG, WAV and text. Steps 1 to 3 do not need it, and it is the
   largest of the four.

Step 3 is what meets the rule, and it changes the decompiler and Spinball's loader too.

### Steps 1 and 2 (`data_assets.py` 0.3.0): checked by the tool, not loaded by the runtime or run

**Pointers by name.** The forms say where each pointer they write by a name is, and how wide. Where it points at a
piece's place or a code place, the pieces have it by name: 6618 pointers (6577 before `assets-9-pointers`, below).

| item | bytes | how many | what |
|---|---|---|---|
| `ref NAME...` | 4 | 2684 | the address (the loader has it already) |
| `ref24 NAME...` | 3 | 1553 | the address |
| `ref16 NAME...` | 2 | 2322 | the low word of an address in 200000-20FFFF: the sprites' |
| `dist16 NAME FROM` | 2 | 59 | how far NAME is from FROM, 0 to FFFFh |

- A name is `NAME` or `NAME+0xNN`. `code.txt` has the 299 code places they name (the loader reads it already). 14 more
  are numbers still: they point at the RAM, the registers or code with no name. What a form has as a number was never
  counted, and a number in the C is step 3's.
- **What the runtime needs**: `ref24`, `ref16` and `dist16` in `read_item`, each one refused when it does not fit (as
  `worked_out()` in the tool does). Until then, `--no-refs` writes the pieces as before (all hex), with `code.txt`
  empty. Its `--check` needs the same option. Without it, the loader of today stops on the first `ref24`.
- `--check` works the names out as the loader would, and compares the bytes with the dump. It failed on a name that is
  not there, another name in place of the right one, a code place moved and a line out of `follows.txt`.

**41 pointers were left out (`assets-9-pointers`)**, as the forms had them as numbers. **A piece could not have been
moved safely without them:**
- **39 are in the levels' layouts.** The parameter of the objects that move the player along a path (14h, 16h, 17h,
  37h, 5Eh and 5Fh, all 39 of them) starts with the 3-byte address of a point of the level's paths (`ObjParams`).
  Obj14_Load reads it so. The layouts have it as `point N BYTE` now, with the point's number in the level's own file.
  They are 39 `ref24` items. A point that is not there does not parse.
- **2 are in `off_3A0BAE` and `off_3A0BBE`**: a word, then a pointer, so it was cut in two. They are a `bytes` line and
  a `ptr` now.
- **How they were found.** 16 pieces that scenarios read had no name, number or `follows.txt` line that gets there. Three
  were the paths. The other 13 are explained: 9 are the numbers past a table's end, 3 are sprites that the C names by
  their low word (step 3, below), and the last one (`AniScr_3A591C`) is the byte after a 3-byte address, at 23E5C0.
- **The check now**: every pointer that the listing's data writes with a label (2670 `DD`, 1531 `D3`, and 2365 `DW`
  of a label's low word or a difference) has an item at its place. Only those 2 did not. A script checked that, not
  `--check`. **It cannot see a pointer that the listing has as plain bytes, as it did the 39.** Looking for 3 bytes that are
  exactly the start of a piece gives 100 more places, nearly all of them in pictures, maps and sounds. In the rest,
  one is in LvlObj_AR2, across an object and the next list, and one in SndDrv_InsData. I take them for chance, as I do
  an address in one parameter of objects 3Dh and 61h: their other ones are not addresses. A pointer to the middle of a piece would not show there.
- **Checked**: both checks with 0 failures, the pieces' also with `--no-refs`, `--from-dump` and both. A point changed
  in one layout, a point that is not there, and one of the 2 pointers changed made `extract_assets.py --check` fail.
  For the first one, `data_assets.py --check` did too.

**What goes on into what.** `follows.txt` has 358 pieces (344 before the Z80 driver's) that must come right after another ("SECOND FIRST"). `--check`
fails if one does not. They come from:
- the forms' last lines (`tools/forms/order.py`, new), with what ends each kind in its reader: a script with no end
  (a wait of 0 is one, as it lasts forever), a list of hit boxes, boss 6's scripts (a delay of 0 ends them), the
  special stage's, the moves, the tube, a text with no 00 (a menu's lines are often one text with many labels);
- each sequence's header and its file (LoadSoundGroup reads on), and the font's tiles, one array by the letter's
  code, which is also one PNG;
- `tools/forms/follows.txt` (new, 6 lines, each with why). **Two levels copy more tiles than they have.**
  LoadLevelTiles copies a tile for each word of the collision before FFFFh: 447 in every level. Level 5-1 has 224, so
  3568 bytes of its collision and its second plane's blocks go to the K2GE as tiles. Level 7 has 320, so 2032 bytes do,
  into its first plane's blocks. The other eleven copy less than their file. An edit that moves those files, or
  changes them, changes the K2GE's memory. The other line is the SEGA voice's length and samples. (The Z80 driver had
  one. Since `data_assets.py` 0.4.0, its pieces are in `follows.txt` by records.txt's `z80` line.)
- **What the runtime needs**: to read `follows.txt` and refuse a piece that is not right after its first one. Today's
  loader does not read it.

**The places that read two neighbouring bytes of two pieces: 40 now.** It was 41: a label inside a table of records.txt
no longer cuts a piece (39F81C's was cut in two, and the second half had a code label's name). Each one was looked at:

| what it does | places |
|---|---|
| goes on, and `follows.txt` has it | LoadLevelTiles 2918B4 (5 of 5 pairs), CopyPauseChars 23BCEF (5 of 5), as9_CondTaken 23E7E8 (3 of 3), the script's call 23E5CF, Boss4_NextMove 3A2800, CopyNumTiles 23EE56 (1 each), CopyZ80Data 3F1C1E (1 of 2: the other is the driver's end and the instruments, two copies), PrintText 23EF56 (91 of 122: the rest are separate texts, the first read in full) |
| takes the byte or two after its value, and drops them | 23E5C0, 3E2A83, 3DD65E, 3A25D8 (3-byte addresses read as 4 bytes), 3D99FD, 3D9A34, 3D9A86 (words read as 4 bytes), 3F1E33 (the voice's sample after the last), PrintText 23EF65 and 23EF6A (the look for a voicing mark; what is next in 91 of their 155 pairs is also its own text) |
| reads several pieces, each on its own | SetPaletteList, LoadFadePalList, StepLvlPalAni, LoadFontTiles, CopyTileMap, CopySprites (an empty sprite: its count is 0), DoAnimScript, Plr_AngledSpr, Obj10_Main, Puzzle_SlotMap, ssobj_GetSize, Credits_Blink, and the collision tests, BGCollChk1 to 4 (8 places), which take the shape again after 8 steps at most |
| the test stage's layout, which points at the wrong place | LoadObjects 39F0D7 and 39F12E (item 4; one of 39F12E's pairs is in `follows.txt` as a script's) |

This is what the 54 scenarios read. The forms' last lines do not depend on them, but a reader that goes on for a reason
that no form says, and that no scenario runs, would not be in either list.

**A table's copy must end with its own piece, and it must be checked.** `load_tables()` copies a piece and all that
follows, and adds 4 zeros. Nothing checks an index into it.
- **This already goes wrong**: in test_stage1, InitializeObj reads `TABLE32(ObjectPtrList, ...)` at bytes 636, 668,
  676, 1016 and **65532** (object number 0) of a block of 607 (603 and the 4 zeros). That is memory that is not the
  copy's: anything may come out, the same or not from a run to another, and the last one can be no memory at all.
  The notes of part B say it reads zeros, which is wrong. (An earlier version of these notes had only the first three.)
  Found from the C and the recorded reads. The run of `dec_f2` had the same hashes, so what it read did not change them
  that time.
- **What the runtime needs**: `TABLE8/16/32(table, offset)` as `DATA8/16/32(table##_ADDRESS + (offset))`, which finds
  what the original has past the end, or stops. In c4 only `off_23EFC7` and `ObjectPtrList` use them. Then the copy as
  long as its piece, with no zeros: the other 16 are read at 0 or at a fixed place inside it, but TimeTr_NumL, whose
  index is a number. Its four calls give it at most 10 values (a zone, an act, the continue screen's seconds and a 0),
  as far as they can be read. It is not checked by the C: `TimeTr_NumL[]` is not a `TABLE` macro.
- **With AddressSanitizer** (or a guard page after each copy), test_stage1 has to show it before the fix and not after.

## Step 3: a place for what grows (item 5, the design)

**This is a design. No code is written for it, and nothing was generated, built or run.** The numbers were counted in
c4's C, in the listing and in the pieces of `assets-9-pointers`, by scripts that are not in the repository. What was
not measured says so.

### In short

- **Of the C's 5979 numbers in the cartridge's range, 1598 uses are addresses of data that can move.** 4250 are code,
  which never grows. Each real one is named by an instruction's 32-bit operand in the listing. **The value alone does
  not tell them apart**: at least 20 uses in the pieces' range are an old high half with another number below.
- **2172 of the 5282 pieces of the cartridge (1.27 MB, 1921 groups) are reached only by names in the data**, with no
  sprite among them. They can move **with no change to the C**. That is the first step.
- An address stays the original's while its group fits where it is, so the state does not change until something grows.

### The numbers of the C

| numbers of c4's C in 200000-3FFFFF | uses |
|---|---|
| code: the objects' routines, the handlers, the switches' cases. It never grows, so it stays a number | 4250 |
| **in a piece** (the next table) | **1622** |
| a page (xx0000): the high half of an address in two halves, or ROMBase's and the BIOS's 200000 | 36 |
| in no piece: the save area, the flash's end, calls that stop, old high halves | 71 |

| the 1622 in a piece | uses | real? |
|---|---|---|
| exactly the address of a label that an instruction names (1054 labels) | 1590 | yes |
| a label and an offset (SineVals+128, LevelTable+10, TCard_TileList+3, SlotMachTiles+48 and +96, PuzParts_Ofs2+2, PuzParts_TMaps+2, SndDrv_CmdData+2) | 8 | yes |
| the BIOS's: the title in the header (200024, 2), and the flash's blocks by its size (27C000, 2FC000) | 4 | they never move |
| an old high half with another number below (`xwa0 = 0x3D0082u`) | 20 | **no** |

**What uses the 1622** (so it has the 24 above that are not addresses to move): 1165 are put in a variable as they are,
248 are read through with an index, 86 are written to the RAM, 70 are put in a variable with an index or a sum, 41 are
compared or in a sum's flags, and 12 are other uses. Of the 41, **7 are real comparisons, all of equality** (six with
the player's boxes, and one with a sprite's whole address). 30 are the flags of a sum, and 4 are in two reads that are
not a comparison.

**The instructions name 1094 labels of data.** That is the list to check against. They are all in the C: 1054 as the
whole number, **20 as their low word alone** (sprites), **13 as a page and a low word**, and 7 by a name of program.h.
The last three would be missed by a search for the number. No instruction has a length from the difference of two
labels.

### How the C would get each value

1. **The mark comes from the instruction, not from the value.** The lift marks the 32-bit operand (LD, LDA, ADD, SUB, CP,
   or a memory place) that is the address of a label of data. A folded constant keeps the mark and an offset. It
   must not become a plain number:
   - whole: `NAME_ADDRESS`, or `NAME_ADDRESS + 10u`;
   - its low word alone: `(uint16_t)NAME_ADDRESS`;
   - a 16-bit sum in the same page: `PAGE_ADD(NAME_ADDRESS, x)`. The macro is in `game.h`, and is what
     `0x3D0000u | (uint16_t)(0x7023u + x)` is;
   - another 16-bit value over it: the mark goes with the old half, as `LINKED(NAME_ADDRESS, 0x82u)`, or as the number
     when nothing reads that half.

   Replacing by value where the same function names the address would not be enough: **97 of the 1590 uses are in
   another function** (shared code), and for 15 I did not find the function. It would also miss the low words.
2. **`NAME_ADDRESS` is a variable**, set to the original's address in the program itself, which the loader changes
   **by name** when the pieces say that the piece moved. Nothing in it changes when nothing moved.
3. **A build for small machines makes the same names constants** (`#define NAME_ADDRESS 0x...u`). Its loader must
   refuse any piece that moved. The C is the same, so one build's checks say what they say for both, but an edit that
   grows needs the other.

**The cost (estimated, not measured):** about 4.4 KB of RAM (1094 variables), plus about 9 KB for the names' and
variables' pointers and 14 KB for the names, which can stay in flash. At the start, only the pieces that moved are
looked for. At each use there is one more read from RAM: on an ESP32 a 32-bit constant is already read from the
program, so it is one read more, not an operation in place of none. The constants' build costs nothing. **The larger cost is
there today**: each byte read is a search among 5291 pieces (up to 13 comparisons, so up to 52 for 4 bytes). Count
the searches of a frame, with a counter, before choosing anything (for example keeping the last piece found). The
data itself (1.9 MB read from text to the heap) does not fit in an ESP32's own RAM either. That is the port's, and is
not decided here.

### Addresses in the RAM, and the ones compared

- **In the RAM**: the objects keep 32-bit addresses, and the scripts' jumps have 24-bit ones. They work with any address
  up to FFFFFF, and the RAM has whatever address the piece has. The places to move pieces to: **400000-7FFFFF**, where
  the console has nothing (it reads 0). Today's bus does not ask the assets there, so it has to, for the pieces
  that moved, and stay 0 for the rest. The test stages' wrong reads can land there. Only with something moved, that could
  change what they do.
- **Compared**: the 7 equalities work, as both sides have the same value. A comparison of two addresses that are
  both in the RAM (a cursor with its end) was not looked for. It works while the two are in the same group. Moving
  everything (check 3) is what would show the rest.
- **In the save**: not looked for. Check 3 must compare the save too: with nothing else edited, it has to be the same
  with everything moved.

### What moves together, and what cannot

- **A group is a chain of `follows.txt`**: it moves whole, in order, with its byte of zero after it. A piece that is up
  to 64 KB does not cross a 64 KB page if it did not before, as many readers add 16 bits only. 23 pieces cross one
  today, and the 5 that are over 64 KB have to.
- **Cannot move**: the header (200000-200295, which the BIOS reads by its place), the save area, and the BIOS's pieces.
- **Also stuck, for now**: ObjectPtrList, its 8 pointers past its end and what they go through up to number FFh and 0, as
  the index gets there from the table's place (only the test stage). Boss6_FistOfs and the 2 bytes before it can
  move only together: that pair is not in `follows.txt` today, and **has to be added before anything moves**.
- **The distances** (59 `dist16`, and the readers that add them) have to fit in 16 bits. The tool stops if one
  does not.

### The sprites' low words

A sprite's number, in the data (2322) and in the RAM, is the low word of its address. CopySprites (23C06E) has the
page from SpriteCollectn: `IZ` is the number over it. It is the only instruction that names the collection, but the
page of the others was not followed one by one. So:
1. **All the sprites stay in one page, each with its low word**, and when one grows they all go together to a new page,
   with the same low words. Only `SpriteCollectn_ADDRESS`'s page and the code's whole addresses of sprites change. The
   numbers in the data and in the RAM stay the same.
2. **What grows goes after the last one**, CB34-FFFF: **13516 bytes** (there are 51352 bytes of sprites). Today that is
   where SpriteTiles is, so nothing can go there before the page moves. The tool stops when they are used up.
3. **An index in place of the low word** (a number that gives an address) would take that limit away. It changes
   what CopySprites does, and any new sprite's number. **I would leave it out**: the limit is written down, and
   it is more than a quarter of what there is.

### What "one row more" can do

**Having room for a row is not the same as the game reading it.** 223 of the 700 tables' layouts end by themselves (an end
mark). The others have their size in the program or in their own data. A row more in one of those is loaded, but the
program does not go there, unless something in the data asks for it. The scripts, the lists with an end and the
texts can grow. Other limits stay the console's: the tiles the K2GE has, the palettes, its sprites, and the RAM's
objects. **The tool must say which it is when a form grows**, so that a row that nothing can read is not taken
for one that works.

### The steps, and how each one is proved

### How an edit goes in (step A's first patch, the design)

**This is a design. No code is written for it.** It has the coordinator's rules, and what each one needs. It comes before moving or growing
anything.

**What happens today, tried in a temporary copy of the assets:**
- Any edit that changes a byte is refused, as the bytes that the forms build are compared with the dump.
- **That comparison is the only thing that sees a form of another length.** With one `asWait` more in AniScr_398726.txt, the forms
  built with **0 failures**, and only 1 byte was different (398D85): the form that comes after it wrote over the rest. **So the check of the
  lengths has to be in before the comparison with the dump changes.**

| rule | how it is done |
|---|---|
| **`--check` stays as it is** | byte for byte the dump, and 0 failures. It is the proof that the forms lose nothing |
| **our own builds accept no difference** | `--exact`, for the stages and the tests: what the forms build is the dump's, byte for byte, as today, and anything else writes nothing. **Without it, the pieces can have edits** |
| **each form has its place and its length** | each form has to build as many bytes as it has today, and no two can write the same byte. Where they cannot, it says which, and writes nothing. This is checked with and without `--exact` |
| **an edit is never in silence** | it gives the number of files, records and bytes that are different, with the files, the sections and each place. With none, it says "no edits". The same is in a file beside the pieces, and nothing of the dump is in it: names, places and counts |
| **an edit is told from a form that the tool reads wrong** | below |
| **nothing that the program is made from changes** | below |
| **the indexes** | `bounds.py`, with and without edits |
| **the game does not know** | its pieces have nothing of the dump to compare with. It only refuses files that are missing or cannot be read, and pieces that do not fit together |

**Rule 2, as it was asked, needs one thing more.** The tool cannot tell an edit from a form that it reads wrong by the
bytes: both are a difference. **It needs to know the files that it wrote itself.** `extract_assets.py` would write
`assets/extracted.txt`: each file's name and its SHA-256, with the tool's versions. (It stays in `assets/`, with the user: nothing of it goes in the
repository.) Then:
- **a file that is as it was extracted, and builds another byte: the tool is wrong**, and that stops it in every mode;
- **a file that changed**: an edit, with its count, which can be of 0 bytes (a comment, for example);
- a file that is missing, or that the list does not have, stops it;
- without that list, or with one of another version of the tool, only `--exact` works. The assets have to be extracted again for an edit.

It does not see a wrong form in a file that was also edited. Its other bytes still have to be the dump's outside of
the sections that changed, so the count goes by section, and by record where the form has them. **What a section has wrong inside an edit
cannot be told from the edit.** `--exact` on an extraction with no edits stays the proof of the tool itself, so it has to
pass on the same version first.

**What an edit cannot change in this first patch, with a message that says what and where:**
- **the length or the place of a form or a piece** (that is the rest of step A);
- **an address of the code**: in the tables of routines, the objects' definitions and the scripts. The C's cases and rows
  come from the dump's data, and another target would stop it. asCall can use any of the 9 (`CALLED`), as they all have a case. The same goes for a 0 or
  an FFFFFFFF in their place;
- **anything else of the data that the generation takes a fact from**: the voice's records (TABLE_WRITES and NOWHERE), the
  vectors' table, the header, and LevelTable's and the objects' definitions' places in their tables. The
  generation has to write the list of these places, so that it is not kept by hand in two tools. **Nothing writes it yet. I have
  only listed the ones I know of.**
- **the tables of the sound driver** (95 bytes), as its C is made from them;
- **the numbers that give another table its bound**: Demo_LevelList, SndTst_IDStart and SndTst_IDEnd, and SndDrv_CmdData, with a limit for
  each one that is like `bounds.py`'s.

**An address of other data** can be another one, when it is the start of a piece or a place inside one, and of the kind that the form
takes. **It can also give a reader another length, a list with no end, or data of another kind**, and the tool cannot
see all of those. A reader that goes past its piece into another one is not stopped. One that gets where there is no
piece stops, with the missing reads of runtime-16. **So an edit that the tool accepts is not proved to be safe. It has to say so in the README.**

**Pictures, maps, palettes and sounds**: the same number of bytes. Each one's form already checks some of it (the size of a picture,
for example), but not all of them check the length. The check above is for all of them.

**What stays the same for our own proofs**: the 54, the structure test and the new scenarios always use pieces made
with `--exact`. **A run with edits proves nothing against the reference.** The script of the stages has to ask for the file beside the pieces to say "no
edits", and not only trust the option.

**The checks, each with its fault:**
1. **With no edit**: "no edits", and the pieces byte for byte the same with `--exact` and without it. Both fail with a file or the list of the
   extraction missing.
2. **One value of the same length changed** in a file of each kind: its count, its file and its place are right, and only its pieces
   change. `--exact` and `--check` refuse it. **A fault in the tool that counts it as 0 has to be found** by comparing
   the pieces with the ones of before, apart from the tool's count.
3. **A form that is read wrong on purpose** (a change in its code), with its file as it was extracted: it has to stop, and not be an
   edit. Then, with the list of the extraction changed by hand to match, only `--exact` finds it.
4. **One command more, and one less**, in a script with another one right after it, as in the test above, and in one at the end of its
   run; a bigger picture; a longer sound: each refused for its length, with no piece written.
5. **Each rule of `bounds.py`** through an edited file. (Its 35 faults of today change the bytes, or one line.)
6. **An address of the code changed** in one table of each kind, and an asCall to a routine that has no case: refused.
7. **In the game**: a colour changed in a scenario where it can be seen. The picture changes there, and the state stays the same. **With no change
   in the picture, the test proves nothing.** There is no check of the dump in the game's files to take out: that has to be looked for.

**Decided with the coordinator**: `extracted.txt` is the way to tell an edit from a form that is read wrong. The generation writes the list of
its facts, the lengths are checked first (with the `asWait` test as their planted fault), and **no code is written before runtime-16 is in**.

**`assets/extracted.txt`**, which `extract_assets.py` writes as its last step:
- first, the versions of extract_assets.py, and of each module of `tools/forms` that makes or reads a form, and the format's own version;
- then a line a file: its path in `assets/`, its size and its SHA-256. All of the files that it wrote, and no other: not `pieces/`, and
  not the list itself. **It has nothing of the dump, not even its hash.** It is in `assets/`, which git ignores.

It is taken away before the first file is written, and is only written when the extraction ends well. So one that was cut leaves no list.

| what happens | `--exact` and `--check` | making pieces that can have edits |
|---|---|---|
| no list, or one that cannot be read | work: they compare everything with the dump | stops: it says that there is no list of the files as they were extracted |
| a file that the list has and is not there | stops, as today (its form is missing) | stops, with its name |
| a file that the list does not have, in a folder of the forms | stops, with its name | stops, with its name |
| a tool or a format of another version | work, and say so | stops: it says which one it was, and which one it is now |
| a file that is as it was extracted, and builds another byte | stops | stops: the form is read wrong |

**No check is ever left out in silence**: each of the two says which checks it made, and which ones do not apply to it.
The messages say what is wrong, and not how to put it right, as everywhere else in this project. **To extract the assets again goes in the README.**

**Extracting again must not lose an edit.** Today it writes over what is in the folder. From then on:
- it writes over a file only when it is as the list says. If any file is not, it **stops before it writes anything**, with the names. So the
  same happens when there are files and no list;
- an edit is taken to the new version in another folder: the new one is extracted there, and the edited files are carried over. **The tool does
  not do that by itself.** If a form has changed, an old file may not be read, or mean another thing. The index and length checks do not see
  all of that, so the README has to say it.

**The facts that the generation takes from the data** (the file that the pieces' tool reads to know what cannot be edited). It is
`facts.txt`, beside `table.c`: **addresses, lengths and what each one is for, with no value from the dump.** It is not kept by hand:
- **everything in the generation that takes a value of the data reads it through one reader, which keeps its address**. The places that take one to
  decide something (an entry of a table, a vector's record, a definition's program) give what it is for. One that reads the data in any
  other way stops the generation;
- **the checks that go through all of the data cannot use that reader**, as everything would be a fact (`check_addresses`, `check_uses`,
  `vector_targets` and the search for asCall). They only look for an address of the code. So the rule for an edit is the same: **a line
  of 3 or 4 bytes cannot get such an address, or lose one, or change it**, but for asCall's, and no asCall can be added or taken away yet (its count
  is a fact);
- **it has the hash of the C that it goes with, in facts.txt and not in table.c** (decided by the coordinator): a SHA-256 for each generated
  file (its `.c` files by theme, `table.c` among them, and `program.h`), and one over all of them, which is the SHA-256 of those lines in the order of their names.
  Each one is worked out **with the line ends made the same** (CR LF as LF), so that a checkout with CR LF gives the same one;
- **the generation takes facts.txt away before it writes the first file, and writes it last.** So one that was cut leaves none;
- the pieces' tool works out the hashes from the C's folder. It stops when one is not the same, when a file is missing, or when the folder
  has another file with one of those names. **A missing facts.txt stops every mode that needs it. The game never needs it**;
- **it has two kinds of lines**: what the generation read to decide something, and the lines of 3 and 4 bytes that have an address of
  the code (asCall's too). The checks that go through all of the data find the second kind. The bytes of neither kind change in the proof below.

**How to prove that the list has all of them** (accepted by the coordinator, who runs the generation when this is written). **Every byte of
the data that is not in the list is changed, all of them at once**, and the generation has to give the same: the targets, the kinds, the
banks, the unreached functions, the C byte for byte, and the same facts.txt. If a fact is missing from the list, its byte has changed.

**The sets of changes. Each one changes every one of those bytes, so one set is enough for each byte to have changed once.** I ask for
four, as one change can leave a decision as it was (a comparison with a number, or "is it 0?"):

| set | the new value of a byte | what it is for |
|---|---|---|
| 1 | all of its bits are flipped | a big change |
| 2 | its lowest bit is flipped | a small one |
| 3 | 0, or FFh if it was 0 | ends of lists, and "is it 0?" |
| 4 | one by a seed and its address, which is not the original nor any of the other three's | values that the other three do not give |

Each byte gets **at least three different new values** (checked for the 256 values, when no second choice is needed, below). Two of the first three can be the
same. **That is not a proof for every value of every byte**: a decision that none of the four changes would not be seen.

**How the changed bytes are kept valid for the tools**:
- **only bytes of the data change**, never an instruction's. The dump's CRC and the listing's lengths are checked first, on the real one.
  The change is made in memory after that. The changed dump is never written to a file;
- **the lines with an address of the code stay as they are**, as they are in the list. **No other line of 3 or 4 bytes may get such an
  address**, and the search for asCall has to find the same calls. If a new value would break that, the next one is taken, in a fixed
  order. **How many bytes took a second choice is printed, with a count for each rule that made it needed** (a new address of the code
  in a line of 3 or 4 bytes; a change in the calls that the asCall search finds). **A byte with no valid value stops the run**, with
  its address and its rule. None is left out in silence;
- **it is an option for this proof only**, and it writes to its own folder, never to the one that is built. The analysis cache is off, or
  its key has the set: otherwise it could give the result of the real data. The same set always gives the same bytes.

**What to run**: the part with no generation (the targets, the kinds, the banks and the unreached functions) with the four sets. Then
the whole generation with the four. **The coordinator runs all four** (about 8 minutes
each with the machine free). If one is left out, the report names it, and the proof does not cover it. Before them, its two planted faults: one read that goes round the reader (one that reaches the C), and one line taken out of the
list. **Each has to make at least one set fail, and the result says which one.**

**What is still open in this design**: what an edit does with an address of other data when the reader has
another length (above); and a tool that reads a form wrong inside a section that was edited, which nothing finds.

**Step A. Only what the data names: no change to the C (the smallest one).** It is 1921 groups, 2172 pieces. None of them is named by an instruction
(checked against the 1094 labels). **250 more groups are sprites that the data names by their whole address, and they
are left out**: CopySprites takes the low word of every sprite, and the code has two of these by it. I had counted them
before that check. How each reader of the 2172 goes through its data was not followed one by one: check 3 of
step B (everything moved) would do it for what the scenarios run.
`data_assets.py` gives a new address to a group that does not fit any more. `--move NAME` does it to a group
that did not change, for the checks. It refuses any group that a number of the C, a page, a low word, a distance, the
registry or a wrong index gets to, or that nothing is known to reach, and says which. **That list has to be made each time from the
C it goes with**, not kept by hand. In the runtime, the bus, `DATA` and the index answer in 400000-7FFFFF for the
pieces that are there.

The test asset is **AniScr_3D33E0**, the Coconuts' loop, in `assets/scripts/obj1D_Coconuts.txt`. Its piece is alone in
its group. Two scripts and the object's definition name it, no number of the C does, and the `attract` scenario reads it.
I did not look at a picture of that frame. If the Coconuts are not seen there, choose another one before step A.

1. **Nothing edited**: the pieces, `code.txt` and `follows.txt` byte for byte the same as before step A, and the 54 the
   same in state, picture and sound.
2. **Moved, nothing else changed** (`--move AniScr_3D33E0`), in `attract`: the picture and the sound are the same in
   every frame. The state is the same until the first frame where the game has its address, and different there. With 0
   missing reads and 0 addresses outside the RAM. **If the state never changes, the script never ran, and the test proves
   nothing.**
3. **One row more**: `asSpriteWait 6 sprites/0031_043C.spr` before its `asJump`, which is 4 bytes. **It has to move by
   itself**, as AniScr_3D33F8 comes right after it. `attract` gets to its end with 0 missing reads, and a frame has that
   third sprite in its turn. Compare that frame's picture with one from check 2, and have a person look at it. **An
   exit with 0 alone is not enough.** The animation's times can change the rest of the demo, so the frames after it
   cannot be expected to be the same.
4. **It fails where it has to**: the same row with the tool of today fails by the overlap. A row in a script that the C
   names by a number is refused, with the number's place. With a wrong pointer (the address of before), a
   missing read stops the run, as item 4's stop has to be in first.

**Step B. The C's addresses (`NAME_ADDRESS`).** Then up to 1051 groups more, the ones that a number of the C, a page or the registry
reaches, with the 20 false numbers in that count, less the fixed ones. Checks:
1. Put each name's number back in the new C (with `PAGE_ADD` and the low words worked out): the result has to be today's
   C, except where a change is expected, one by one.
2. The numbers left in the data's range are exactly the ones in the list of exceptions (the 24 above), each
   with its reason. The generation stops at any other. All 1094 labels are in the C by name, except the ones a check says
   are never used. One exception taken out of the list must make it fail.
3. **Everything that can move, moved at once** (`--move all`), and the 54 scenarios: the same picture and sound in
   every frame, 0 missing reads, and the same save. The state's hash cannot be the same, as the addresses in it change,
   and it has to change. If the RAM is compared, only words that are addresses of the moved pieces may differ, each
   with its name. **What no scenario runs is not proved by this**: check 2 is what covers it.

**Step C. The sprites' page and the distances**, with the same checks, and a sprite with one more part. Fill the page's last
byte, and then one byte more: the second has to be refused.

**Step D. What can grow**: the tool's message for each kind of form, and a list in the README of what the limits are.
The forms with fixed counts stay as they are, with the reason.

### What each part changes, and what I need

| part | whose |
|---|---|
| placing the groups, `--move`, the list of what the C reaches, the messages | `data_assets.py`: mine |
| the bus, `DATA` and the index in 400000-7FFFFF, the moved names, the constants' build that refuses a move | spa-runtime |
| the mark on the lifted operands, and how it is printed | `tlcs900/function.py` and `emit.py`: mine, with your yes. `lift.py` too, and it is not one of my files |
| keeping the mark through the folding of constants, sums and low words | **the core's data flow: nobody has it**, and it is the biggest change. It has to be decided before step B |
| `program.h`'s names as variables, and `UNREAD_ADDRESSES` | spa-types, with `memory.py` and the records |

**Step A does not need step B's decisions.** I recommend doing it first, with checks 1 to 4, after item 4's stop. The
other steps wait for what it shows. Spinball has the same loader, so it would need the same changes, apart from this.

## The tables: their types, and what bounds each index

**The types are `assets-12-types`** (names.txt only). 20 tables, each with its count (the form's length) and its reader's
width and sign. In each row's comment there is what bounds its index. **A type is not a proof**: where the index is not
proved to be inside, the read has to stay by address. With the types or without them, the pieces are the same, byte for byte (c4's and f6k's registries).

**Bounded by the code**: PadDirTable (AND 0Fh), SineVals (a byte, and 64 more for the cosine: 319 of 320) and
Obj53_Ways (AND 3).
**Bounded by the code and by its limits, which are data** (SndTst_IDStart and SndTst_IDEnd): the debug sound test's
SndTst_MusName (20h to 42h, 35 of 35), SndTst_SFXName (80h to D0h, 81 of 81) and SndTst_BnkName (0 to 20h, 33 of 33).
Each number starts at its first value (3CF403-3CF410) and moves one at a time. It does not move if it is
equal to its limit. A group that LoadSoundGroup refuses moves it one back. The bank is also taken from SndTst_MusGpLst and
SndTst_SFXGpLst, whose highest values are 32 and 31. Those are the only writes to the four numbers (+38h to +3Bh) in the
sound test's code. A limit changed in the assets takes the bound away.
**Bounded only by the assets** (an edit can break it): Obj32_Angles and off_3DE46D (the layouts' parameter of the object 32h: 0 to 3),
Obj33_Wobbles (the bounces' ways: 0 to 3), Obj_OscSizes (the layouts' parameter for 6Ch and 6Dh, 0 to 3, or 0, 4 or 5: 6 entries).
**Not bounded where it is read**: TCardAct_Kind (CurLevel), off_3CE563 (the game mode), Puzzle_SlotPal and
Puzzle_HeldPal (a part's number over 16, 0 to 15 in the code, with 6 sets), Boss6_SupBits (+3Ah over 4: up to 63, with 8), Obj4F_OfsY,
off_3D5CE5 and RankList2. **Read in order until one is over the
value, so it may go on past the end**: Obj26_Stages (its FFh does not stop a value of FFh), with off_3DA442 at
the place it ends, and Obj68_Ends (its last is 77).

**The ones with no type**, as names.txt has none for them (**an array of 16-bit numbers would be wrong**):

| table | its record |
|---|---|
| PuzParts_Ofs1, PuzParts_Ofs2 and PuzParts_TMaps | 128 addresses of 3 bytes (u16 low, u8 high). The first two are 384 bytes; the last one has one more that nothing reads (385). Not 192 u16 |
| Puzzle_TabsL (3D5D21) and Puzzle_TabsR (3D5D63) | 11 and 6 records of two 3-byte addresses (6 bytes each). As candidates they were u16, u8, u16, u8: the same bytes |
| Obj33_Sides (3DE644) | 7 records: the angle up to which it is (u8), and the 3-byte address of its bounce. Read in order |
| Obj68_Parts (3E2B28), PuzzView_Sprs (3E46F1) | 4 addresses of code, and 8 of sprites, of 3 bytes each |
| Obj_OscSizes (3E311A) | pairs of bytes: typed as `u8[12]` |
| TimeTr_NumL (3CEBB9) | 10 u16 and a byte that nothing reads (21). Its index is a byte: not bounded in its function |

- **`rom_291294` is SineVals + 128 bytes** (element 64, its cosine), **and `rom_3D5F15` is PuzParts_Ofs2 + 2** (its first
  address's high byte). Neither is a table of its own. The first has to be read as `SineVals[n + 64]`. The second, with n from 0 to 127, is
  the byte at 3n + 2 of PuzParts_Ofs2, with the word at 3n.
- **`rom_3D5F15` breaks the pieces with names.** It is in f1's and f6k's registries, and the loader wants a piece that starts there. That cuts
  PuzParts_Ofs2's first address in two, so `data_assets.py` stops ("3D5F13: a pointer in two pieces") and writes
  nothing. **With f6k's `table.c` only `--no-refs` works.** The C must stop asking for that table. It is the writer's
  (memory.py gives a name made of its address to any one it does not know), not a change of the pieces.

**The copies read by a computed index.** **f6k has none**: they are all read by their address now, which is checked. f1 has 11:

| table | its index in f1 | what there is | bound in the code |
|---|---|---|---|
| off_23EFC7 | 6 bits | 8 | none: a text's control code |
| rom_291294 | 15 bits (an angle) | 256 to the end of SineVals | not followed |
| ObjectPtrList | a byte less 1, 14 bits | 122 | none (test_stage1 goes past it 5 times) |
| off_3CEA50 | 7 bits | 4 | none. It comes from TCard_LvlAni's bytes |
| byte_3CEA58 (TCard_LvlAni) | a byte, CurLevel | 14 | CurLevel. 0Eh to 10h would go past it |
| TimeTr_NumL | a byte | 10 | none: its four callers give a digit |
| SndTst_BnkName | a byte, the sound test's bank | 33 (f1's copy has 82, as it goes on past its end) | 0 to 20h: the code, and its limits in the data (above) |
| PuzParts_Ofs2 and `rom_3D5F15` | 3 times a byte | 128 addresses | none: the byte joins a part's low 4 bits and a byte of Puzzle_PicLang. Not followed |
| off_3E15AC | 6 bits | 2 | none: a byte of the object's definition |
| byte_3E46E5 (PuzzView_SprIdx) | a byte, a sum | 12 | not followed |

**ObjectPtrList's five reads past its end in test_stage1** (39F7FC, 39F81C, 39F824, 39F978 and 3AF57C): their 4 bytes are
the dump's in the pieces in the four modes (normal, `--no-refs`, `--from-dump` and both). Taking out of records.txt the row of any of
the first three makes `data_assets.py` stop, with its place and the two that read it. The last two are other tables'
bytes. The recorded reads are what finds them, so a place that no scenario reads would not be seen.
**The 4 zeros after each copy** are the loader's. I have not looked at whether spa-runtime's loader still adds them. An
index that is not proved has to be read by its address all the same.

## The indexes that the assets give (patch `assets-21-bounds`)

`tools/forms/bounds.py` (new) and `tools/data_assets.py` 0.6.0. **With a number in the assets that is not in its table, the
game reads what comes after the table, and the C stops there. The tool now says so when it builds the pieces**, with the place
and what can be there. It writes nothing then.

**Today it also refuses any change to an asset at all**: it compares what the forms build with the dump, byte by byte, and
writes nothing if one is different. So an edit could not get to the C before this patch either. **This check is for when step A
lets an edit through. That comparison then has to go, for what was edited, and this one has to stay.**

**It reads the bytes that the forms build, as the game does**, so a number that is written another way in a form does not get
past it. Only the scripts are read from their files, by the line: a command's start is only known there. A `bytes` line in a file of the
scripts is refused, as it cannot be checked. No file has one today.

| the table | where its index comes from | what the tool checks |
|---|---|---|
| ObjectPtrList (122) | the object's number in an act's layout (13 layouts, 1793 objects) | 01 to 7A |
| GenericObjPrgs (39F25C, and 39F298 by +3Eh) | byte 12 of a definition that has no program. **None of the 122 is like that, so no number in the list gets there** | 0 to 3 |
| SpringPtrTbl (39CBE3) | byte 10 of a spring's definition; and a 2 in the code | 0 to 4, or 6 |
| off_39FF38 and off_39FF48 (39FF24, 39FF36) | bytes 10 to 12 of the definition of an object that starts a path, all three together | 0 to 3 in the lowest 6 bits |
| off_3E15AC (3E1321) | byte 10 of 5A's and 5B's definitions | 0 or 1 |
| BossObjPtrList (3A0661) | the first byte of object 12's parameter | 0 to 7 |
| Obj32_Angles and off_3DE46D | the first byte of object 32's parameter | 0 to 3 |
| off_3E2D08 (3E2C19) | the first byte of object 66's parameter, and then what its code gives it | 0 to 4, for that byte |
| Obj_OscSizes | the second byte of the parameter of 6C and 6D; a fixed number for the others | 0 to 5 |
| Obj33_Wobbles | the ways of the round bumper's bounces, through its seven sides | 0 to 3, and the last side up to FF |
| off_3A25C8 (3A25C6) | boss 2's palettes, also where the list goes on to another one | a time to 7F, or FC to FF |
| Boss4_MoveList (3A281D) | boss 4's moves, the same | 0 to 5 (80h and over goes on to another place) |
| off_3A41D9 (3A41D7) | boss 6's 32 attacks, less 1 | 1 to 4 |
| off_23EFC7 (23EFF8) | a text's character under 10h | no 08 to 0F, in any text. The two-byte texts of records.py's `text16` are not here. |
| the scripts' commands (23E50A) | the form has them by name | nothing else: only a `bytes` line could give another, and it is refused |
| asCondJump's conditions (23E7DD) | a name or a number in the script | 0 to 9 |
| the tube's and the special stage's (3C9438, 3C9BD8) | the forms have their commands by name | the same as for the scripts, for the stage's. The tube's form has no line of bytes |
| **what asCall calls** | an address in the script | one of the 9 that have a case. Another one has to be added to the program, and to `CALLED` |
| **asWriteByte, asWriteWord and asWriteLong** | a place in the object, in the script | not the routine (00-03), and not past its end (4B) |

**These do not come from the assets alone, and are not checked here. The stop stays in the C:**
- **CurLevel**: LevelTable, and PlayLevelBGM's table. It is in the RAM, and a save can change it ("CurLevel: each write and its bound").
- **The room** (RoomJumpTbl, +0Ch) and **the puzzle's view** (off_3E463D, +0Ch): the code puts them in an object. The writers were not all followed.
- **off_3DA442** and **Obj68_Parts**: the index is how far a list of the assets is gone through, for a value of the RAM. A last number that is under
  that value goes past the list's end. **A list alone cannot say if it will.**

**What it does not check**: what a script writes in another field of an object that is an index later (+0Dh of the player is its
path's kind, for example), by asWrite or by the code; an object that the code makes with another place for its layout's entry; and the other
numbers of the assets that are no index of the tables above (a picture's, a sound's or a palette's, for example). **So the assets that it
accepts are not proved to be safe.** `CALLED` is the same 9 as the C's, and from `assets-24` each generation stops if they are not.

**Checked**: 0 failures with the real assets. The pieces with c4's `table.c` are the same, byte for byte, as with the tool from
before. Their `--check` has 0 failures. **35 planted faults were found, each with its place**: one or more for each line of the table
but the last one of the special stage's and the first one of the scripts' (a `bytes` line is one of them), and a byte that no form builds. 7 good lines of a script gave none.
One line of a script changed in a copy of the assets stopped the whole tool, with its file and line, and also with the difference from the dump.

**What targets read from a register that their caller left**: `assets-20-register-inputs.txt` (a list for spa-flags, not
a patch). It is by the text of the instructions, up to each way's first call. **r18_Duel_ActMenu (3D6C95) is the one that
f7k has wrong**: it writes at XIY+3Ch, with the XIY that ClearPlanePals leaves. f7k gives it 0, as nothing called it. r12 (3D6C11) gets it
as a parameter. `assets-16` makes both targets. SSClrMsg1_Init, SSClrMsg2_Show and DoSSCheckpoint write at XIY+14h with
the XIY of the object before them. f7k has the shared one there.

## The files this part changed

- new: `tools/forms/records.py`, `tools/forms/records.txt`;
- `tools/static_targets.py` is new, and `tools/decompile_program.py` (0.3.0), `tools/recompile.py` (0.3.0) and
  `tools/console/tlcs900/function.py` change (patches `assets-3`, `assets-4` and `assets-11`; the first two again in
  `assets-15`: 0.2.0 and 0.4.0, in `assets-16`: 0.3.0 and 0.5.0, and in `assets-17`: 0.6.0 for the
  second one, with `tools/unreached.txt` and `tools/recompile.py` 0.4.0, in `assets-18`: 0.7.0, in `assets-22`: 0.8.0, in `assets-24`: 0.8.1, and in `assets-26`: 0.8.2);
- `tools/forms/bounds.py` is new, and `tools/data_assets.py` is 0.6.0 (patch `assets-21`);
- changed: `tools/extract_assets.py` (0.8.0: `--bios`, `tables/`, the stray files, and only the
  lines of `symbols.txt` that start with an address are its rows: `scoped` lines, or any other word's, are skipped), `tools/data_assets.py` (0.5.0:
  `--from-dump`, nothing from the dumps without it), `tools/forms/script.py` (0.2.0: `ObjectData`, `unread`),
  `names.txt` (607 data rows), `symbols.txt` (regenerated with them) and these notes.
- `tools/rom_census.py` and `assets.txt` were not changed. `rom_census.py` was not run again.

Both tools now find the BIOS's dump in `rom/` by its size and CRC32, and `extract_assets.py` needs it (until 10-12-2026:
they need only the cartridge's now, see "The BIOS"). To repeat the
checks, into an empty `assets/` (delete the old one: its stray files fail):

```
py tools/listing_map.py
py tools/extract_assets.py
py tools/extract_assets.py --check
py tools/data_assets.py
py tools/data_assets.py --check
```

With a C that still copies its code or goes on to the BIOS's power off, or for MAME's Z80 under the decompiled
program, the last two take `--from-dump`.

# Part B. The census, the named tables and the index (first session)

## What was true then

After the hand-over, the decompiled C reads no cartridge or BIOS dump. `ngpref_decompiled --run-decompiled` takes
the program's data from `assets/pieces/` (`--assets DIR`, `assets/` by default). Up to the hand-over, MAME's core
runs the BIOS on the dumps. Once it has loaded the pieces, it sets `ngp_board.cartridge` and `ngp_board.bios` to
NULL: the board then serves both spaces from the pieces, while the save area and the flash's IDs stay its own.
Run this way, the three scenarios give the reference's hashes:

| scenario | frames | hashes | reads over the bus where the assets have nothing |
|---|---|---|---|
| neo_south_island | 3000 | the same | 0 |
| zone1 | 5721 | the same | 0 |
| attract | 7000 | the same | 0 |

The reference is `ngpref --timing frames --state-skip 6B4C 6BFF`; the decompiled run is
`ngpref_decompiled --timing frames --runtime-board --run-decompiled --state-skip 6B4C 6BFF --assets assets`.
Two negative tests:
- One byte of the `SndDrvSize` piece changed: the hashes differ from frame 455, the hand-over.
- `--assets` pointing at a folder with no pieces: the run stops with "the game's data in build/none: … cannot be
  read".

`py tools/extract_assets.py --check`: 0 failures. `py tools/data_assets.py --check`: 5343 pieces, 1921741 bytes,
0 failures (part A has the counts now).

## The meter (`py tools/noise_report.py`)

| key | before | now | why |
|---|---|---|---|
| rom_names | 18 | 0 | each table has a name (below) |
| rom_reads | 76 | 0 | `ROM8/16/32` and `rom_at` are gone from `game.h` |
| data_reads (new) | — | 70 | the data read by an address the program works out, through the index of the pieces (`DATA8...`, `data_at`) |
| bus_access | 18226 | 18232 | +6 reads that went to the bus (below) |

The +6 bus reads:
- `ngp_read32(0x3FFF00u)` and `ngp_read32(0x3FFF20u)` were `rom_3FFF00` and `rom_3FFF20`. They are in the
  cartridge's save area, which is the flash the board keeps: its bus is the right way to read it, and the old
  `rom8()` went through `ngp_cartridge_byte` for the same byte.
- Four reads of `WAVE_OUT`'s `xiy` (the SEGA voice). The pointer analysis no longer shows them below 3F8000, so
  they go over the bus, which the pieces serve.

`data_reads` is a new key: the meter fails until the baseline is saved with it. Nothing was saved here
(`--save` not run), since the baseline is the main session's.

## 1. The census

`tools/rom_census.py` (new) writes the report (`--out`, `docs/rom_census.txt` by default; this round's copies are in
`build/census_base.txt` and `build/census_new.txt`, 1026 lines). It reads:
- `ngpref --rom-reads` files (`build/runs/*.reads`). The board's `data_read` hook now reports the BIOS's bytes too
  (machine.c), so `--rom-reads` lists both spaces.
- the functions' entries;
- symbols.txt, assets.txt and the listing's map;
- the decompiled C.

**What the program reads (the 3 scenarios): 170533 bytes, read by 445 instructions in 181 functions.**

| kind | bytes |
|---|---|
| binary files (binclude) | 141824 |
| the listing's data | 13926 |
| the BIOS | 8292 |
| the save area (the board's flash) | 6277 |
| code | 214 |

The 214 code bytes:
- 3F1F79-3F1FEB, read by 3F1F54, and 3F2195-3F21F6, read by 3F2032: the code the program copies to RAM 6E00
  (tools/recompile.py's overlays).
- 3E3B9A, read by 23E5C0.

The largest readers:

| function | bytes | what |
|---|---|---|
| LoadLevelTiles | 24168 | the levels' TileData.bin and Coll.bin |
| sub_291AE2 | 23680 | the levels' BlkTileMap.bin |
| loc_23ED1F | 23167 | the art's tile sets (.til) |
| CopySprToVDP | 22080 | sprites/Tiles.bin |
| DoDACStream | 13031 | sound/SegaSound.bin |
| CopyTileMap | 11820 | the art's maps (.map) |
| CopyZ80Data | 9396 | the Z80 driver and the songs |
| SomeLvlDraw, GetLevelTileXY | 7108, 6512 | the levels' BlkPlane1/2 |
| CopySprites | 6689 | the sprites (.spr) |
| (RAM 6E5A), CalcSRAMChkSum, SRWorkRefresh | 6144, 6072, 2800 | the save area (word_3F8000, word_3FA000) |
| sub_FF3491, sub_FF8DA1, sub_FF574D... | 4096, 2048, 1088... | the BIOS's own data (30 of the readers are the BIOS's or in RAM) |

**What the C read by address and by name before this round:**
- 76 `ROM8/16/32` in 66 functions. The most: sub_3CAD12 8, sub_FF2E77 7, sub_3DAFA9 4, sub_3DCF3D 4,
  FadePalLine 3, InitializeObj 3.
- 18 `rom_` tables.
- 8335 `ngp_read8/16/32` (reads only).

Almost all of the 76 were reads through a pointer the analysis knew to be in the ROM (`ROM16(xhl0)`), not fixed
addresses. They are now `DATA16(xhl0)`: 70 reads in 40 functions, plus two `TABLE32`. The full lists by function
are the report's last section.

## 2. The named tables

The decompiler's output is what changed, not the generated C:
- **`tools/console/tlcs900/emit.py`**: `ROM_MACRO` is `DATA`, `ROM_FUNCTION` is `data_at`, and `LOADED_TABLES` is on.
  A table is read by its name from its pointer (`NAME_data`), and `TABLE8/16/32(NAME, offset)` reads at a width
  other than its elements'.
- **`tools/decompile_program.py`**:
  - symbols.txt's untyped data labels name the tables the code reads at their addresses (`data_names()`, passed
    to `memory.Memory`).
  - A data line with a type becomes a `table` line (`typed_symbols`).
  - The cartridge's data ends at the save area (`SAVE_AREA`, 3F8000): the save area is the board's, read over the
    bus.
  - `table.c` gets the registry (`game_tables`, core's `memory.table_registry`).
- **`names.txt`**: 10 new rows, in a section of their own at the end. I regenerated `symbols.txt` with
  `tools/listing_map.py --names names.txt`; it changed by exactly these lines (11 lines). No other name changed.

  | address | name | type |
  |---|---|---|
  | 200022 | HdrVersion | u8 |
  | 200023 | HdrSystemCode | u8 |
  | 271DB4 | (TMap_271DB4 kept) | u8[2] |
  | 3E863D | SndDrvSize | u16 |
  | FF279E | SysCallRetAddr | u16[2] |
  | FF5741 | word_FF5741 | u16 |
  | FFE1DA | BiosHdrStart | u32 |
  | FFE242 | BiosHdrCatalog | u16 |
  | FFE244 | BiosHdrVersion | u8 |
  | FFFFFF | byte_FFFFFF | u8 |

  Each row's comment says what it is and which function reads it. The BIOS has no listing, so its rows are `data`
  lines at FFxxxx. symbols.txt's header still says data lines are the cartridge's: listing_map.py writes that
  header, and it was not touched.

The registry's 18 tables:
- the cartridge: ROMBase, off_20001C, word_200020, HdrVersion, HdrSystemCode, off_23EFC7, TMap_271DB4,
  ObjectPtrList, TimeTr_NumL, SndDrvSize, SndDrv_CmdData, SeqBufSize;
- the BIOS: SysCallRetAddr, word_FF5741, BiosHdrStart, BiosHdrCatalog, BiosHdrVersion, byte_FFFFFF.

`rom_3FFF00` and `rom_3FFF20` are gone: they were the save area.

## 3. The index of the assets (the first working step)

- **`tools/data_assets.py`** (new) writes `assets/pieces/`.
  - **Where the bytes come from.** Each binary file of assets.txt is built from its form (PNG, text, WAV), as
    `extract_assets.py --check` builds them, and the listing's palettes, scripts, texts, tables and tile data from
    theirs. The bytes with no form came from the dump, and were counted (part A: none does now without
    `--from-dump`):
    - 21077 bytes of the listing's data;
    - 214 bytes of code read as data;
    - the BIOS's 8764 bytes.
  - **Which bytes are data** (then; part A changed it). In the cartridge: the listing map's data and binclude rows below the save area. In
    the BIOS, which has no listing:
    - FFFE00-FFFFFF (the system calls' table and the vectors);
    - what `--rom-reads` saw read in the scenarios run;
    - the registry's tables.
  - **The pieces.** A piece starts at every label, binary file and table of the registry, and takes the name
    there; otherwise it is called after the last named piece and its offset (`SndDrvData_8F`), or `bios_ADDRESS`.
  - **The files.** `pieces.txt` lists each piece (NAME ADDRESS FILE), and each subject has its file of hex lines:
    sprites, art, level, sound, script, text, data, tiles, listing, bios. They are a build of the forms for the
    runtime, not a form to edit: an edited PNG reaches the game when data_assets.py runs again.
  - **`--check`.** The forms build the dump's bytes, and the pieces are what the forms build. Every registry table
    is a piece of its name. No piece is in the save area.
- **`tools/console/ngp/runtime/src/data_assets.c`** and **`include/ngp/data_assets.h`** (new) read the pieces. They
  are the Mega Drive's loader (Spinball's), with the TMP95C061's byte order, and `code.txt` is optional.
  - `test/test_data_assets.c` (new) checks:
    - the items' bytes;
    - the order;
    - the refs;
    - the runs;
    - an overlap and a missing section, which are refused.
  - It is not in CMake yet. `.cranker/rom/check_data_assets.py` builds it and runs it: all checks pass.
- **`ngp/game.h`**:
  - `rom_at`, `rom8...` and `ngp_game_bios` are gone.
  - `data_at()`, `DATA8...` and `TABLE8...` are in their place, with `game_table` and `ngp_game_load_data()`.
- **`src/game.c`**:
  - `data_at()` reads the cartridge's space through `ngp_cartridge_place()` (its IDs, its save area, else the
    pieces) and the BIOS's through the index. A byte no piece holds stops the program (`fault`).
  - `ngp_game_load_data()` loads the pieces and copies each table of the registry (its piece and the ones that
    follow it with no gap, 4 bytes of zeros after). It then sets `ngp_board.hooks.data_at`.
  - The interrupts' vectors are read with `DATA32`.
- **`ngp/machine.h`, `src/machine.c`**:
  - the `data_at` hook, and `ngp_cartridge_place()`;
  - `data_missing` and `first_missing`, which count the bus's reads where the assets have nothing (they read 0);
  - a program of the flash outside the save area compares with `stored_byte`;
  - the BIOS's reads call `data_read` too.

  With a dump plugged in, nothing changes.
- **`ngp/reference/decompiled.hxx`, `ngpref.cpp`**:
  - `--assets DIR`;
  - the dumps taken out of the board at the hand-over;
  - the summary line: "the program's data: N pieces of the assets, B bytes; M reads over the bus where they have
    none".
- **`runtime.cmake`**: `data_assets.c` is in `ngp_game`.

## What was left then (part A resolves 1 and 2, and takes up 3)

1. **The BIOS's data comes from three scenarios' reads.** The BIOS has no listing. A BIOS byte that is read in
   another scenario and that no piece holds stops the C (`data_at`), or reads 0 over the bus and is counted. Next
   step: run `ngpref --rom-reads` on the 54 scenarios (two at a time) and rebuild the pieces; better, a static
   classification of the BIOS's bytes (the analysis already knows its instructions).
2. **21077 bytes of the listing's data, and the 214 code bytes, have no form and are copied from the dump.**
   - The 21077 bytes are the readers step 7 translates (plan.md, the seventeenth round).
   - The code bytes are the copy the program makes to RAM 6E00: the C calls the copy's source, and the bytes
     exist only for the RAM's state to be the same. That is an explained remainder.
   - The BIOS's 8764 bytes are copied from the BIOS dump, as hex.
3. **The pieces are a build of the forms (hex), not the forms themselves.** The runtime reading the PNGs and texts
   directly would remove `data_assets.py` as a step.
4. **Up to the hand-over, MAME's core runs the BIOS on the dumps** (that is the reference). The boot in C
   (`ngp/bios.h`) is for the port: the SDL build has to call `ngp_game_load_data("assets")` before
   `ngp_game_entry`, and plug in no dump.
5. **The save area's first contents come from the dump** (`ngp_insert` copies 3F8000-3FFFFF into the board's
   RAM). For the port, they have to come from a save file, or from an erased flash.
6. **The table copies end where the pieces do.**
   - TABLE32 on `off_23EFC7` and `ObjectPtrList` with an index past the data would read zeros, where the original
     read the code after it.
   - No scenario does, and the hashes match.
7. **Of the 54 scenarios, only the three named above ran.**
8. **`tools/rom_census.py`'s function of a PC is the nearest entry below it.** A function split into parts by the
   analysis is listed under the part's entry.

## The files this round changed

- Repository:
  - new: `docs/notes-rom.md`, `tools/data_assets.py`, `tools/rom_census.py`;
  - changed: `names.txt`, `symbols.txt` (11 lines), `tools/decompile_program.py`, `tools/noise_report.py`.
- console-decomp (tools/console):
  - new: `ngp/runtime/include/ngp/data_assets.h`, `ngp/runtime/src/data_assets.c`,
    `ngp/runtime/test/test_data_assets.c`;
  - changed: `ngp/runtime/include/ngp/game.h`, `ngp/runtime/src/game.c`, `ngp/runtime/include/ngp/machine.h`,
    `ngp/runtime/src/machine.c`, `ngp/runtime/runtime.cmake`, `ngp/reference/decompiled.hxx`,
    `ngp/reference/ngpref.cpp` (`--assets`, and the `--rom-reads` comments), `tlcs900/emit.py`.
- Not in the repository: `assets/pieces/`, the build (`build/decompiled` regenerated, `build/runs/*.reads`,
  `build/ref`, `build/dec`).

## How to repeat it

```
py tools/decompile_program.py --trace .../r20/ref2/*.trace --jumps .../r20/ref/*.jumps .../r22/ref/*.jumps --banks .../r21/banks/*.banks
py tools/extract_assets.py
build/bin/ngpref --nvram build/setup.nv --script tests/controls/SCENARIO.txt --timing frames --state-skip 6B4C 6BFF --hashes build/ref/SCENARIO.h --rom-reads build/runs/SCENARIO.reads
py tools/data_assets.py
py tools/data_assets.py --check
build/bin/ngpref_decompiled --nvram build/setup.nv --script tests/controls/SCENARIO.txt --timing frames --runtime-board --run-decompiled --state-skip 6B4C 6BFF --assets assets --hashes build/dec/SCENARIO.h
py tools/rom_census.py
```

The decompile reads the main checkout's traces, jumps and banks (about 17 minutes here).
