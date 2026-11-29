# The naming round (29-11-2026): notes for the main session

Names and comments only, in `names.txt`; `tools/listing_map.py` writes `symbols.txt` with them. Nothing here was
committed. **Most names and comments were not checked one by one against the listing** (see "What was checked, and
what was not"): the task asked for every one, and that was not done.

## Open first

- **Ten functions fewer in the C, not explained.** The drafts come from a C of 3099 functions, so there are 3099
  comments. The C of 18:54 (`build/decompiled_names1`: the first 293 rows, the ROM session's data rows and the main
  session's bios-as-var change) has 3089 in `entries.txt`. The main session's comparison puts the -10 in its step
  with the 293 rows and the bios change together. Which ten they are, and why, was not looked at. Until it is, a
  func row cannot be taken as only a name, and up to ten comments may name a function that C no longer has
  (`check_comments` in `listing_map.py` cannot see that: it accepts `sub_ADDRESS` for any address with no func line).
- **`comment` lines broke two readers of `symbols.txt`.** `extract_assets.py` (`read_all_symbols`) and `ram_refs.py`
  (`load_symbols`) took `comment` for an address and stopped with a ValueError. Both are fixed in this worktree
  (0.4.1 and 0.1.1: `comment` skipped beside `struct` and `field`). When these notes were written, I did not know
  whether main had the fix, or whether the main session had read the two messages about it. Without it, main's
  `extract_assets.py` fails with the merged `symbols.txt`, and its `data_assets.py`, which calls the same reader,
  should too (not run). `recompile.py`, `decompile_program.py` and `rom_census.py` were read and are not affected.
  Of `tools/core` and `tools/console`, only `disassemble.load_names` was looked at (it takes `comment` lines).
- **func lines at FF0000 and above.** `read_cartridge_symbols` takes the BIOS's functions as cartridge labels, so the
  label after the cartridge's last one is now a BIOS address. The `--check` has to show whether that matters.

## Not done in this session

- The noise report on the final C (the one with this round's second batch). This session's own regeneration was
  stopped after about three minutes, so there is no before and after for the second batch.
- `extract_assets.py --check`: stopped before it gave a result. With the fixed reader and this worktree's
  `symbols.txt` (without the ROM session's data rows), the extraction alone ended with exit 0: 147 script runs, 42
  text runs, 218 data runs and 126 songs and effects, the totals of the earlier rounds. That is not the check.
- The 54 scenarios. No scenario was run here.
- The declared widths of the named RAM in the new C (see "The RAM").

## What changed

| File | Change |
|---|---|
| `names.txt` | 280 func rows for labels Valley Bell had named (268 new, 12 that were code rows), 13 BIOS system calls, 2243 more function names, 165 RAM names, 3099 comments; the header explains the new forms |
| `symbols.txt` | regenerated. The cartridge map matched main's and `assets.txt` did not change |
| `tools/listing_map.py` 0.3.0 | a func row at a code label makes it a function; `comment` lines go to the end of `symbols.txt` |
| `tools/extract_assets.py` 0.4.1, `tools/ram_refs.py` 0.1.1 | skip `comment` lines |
| `docs/notes-names.md` | this file |

- The C takes function names from func lines only. A function that starts at a code label was `sub_` in the C even
  when Valley Bell had named the label. `locret_` labels were not promoted as they were.
- The BIOS's system calls: the routine is entry n of the table at FFFE00 in the user's dump, and n's name is the
  listing's `VECT_` comment. `Bios_SysFontSet` (entry 5) has no such comment. Its name says what its C does (it loads
  the BIOS's font into the tiles), and the SDK name behind it is from memory.
- Valley Bell's names `nullsub_1` to `nullsub_7` were kept.

## The numbers

| | Round 22 | C of 18:54 |
|---|---|---|
| `sub_` functions | 2632 | 2329 |
| `unk_` names | 204 | 185 |
| `rom_` names | 18 | 0 |
| without a comment | 3099 | 3089 |

- That C does not have the second batch. After it, `symbols.txt` has 96 comments on functions still called `sub_` and
  18 of the 185 `unk_` addresses left without a name, plus two names that were dropped. **Neither is a count of the
  final C.** An earlier estimate of 86 `sub_` (2329 less 2243) ignored the ten functions above.
- In the C of 18:54, seven counts are above the baseline: `flag_names` +15, `bus_access` +33, `wide_access` +12,
  `page_links` +10, `partial_writes` +8, `context_registers` +28, `casts` +14. `data_reads`, a new count, is 70. So
  "no other count up" was not met there.
- From `build/decompiled_prev`, the main session measured that the ROM merge gives `rom_names` -18, `rom_reads` -76,
  `data_reads` +70 and `bus_access` +6. The first 293 rows and the bios-as-var change together give the rest:
  `sub_` -303, `unk_` -19, functions -10, `flag_names` +15, `bus_access` +27, `wide_access` +12, `page_links` +10,
  `partial_writes` +8, `context_registers` +28 and `casts` +14. There is no C between those two. Three of the 12
  `wide_access` come from the bios change (`unk_6DA0`, read by bytes); the other nine were not traced.
- The `rom_` names are the ROM session's work, not this round's.

## The rules

Function names:

- Valley Bell's style, at most 15 characters: CamelCase with his prefixes and abbreviations (Plr, Obj, Spr, Cam, Gbl,
  Lvl, Pal, Snd, SS, Coll, Pos, Spd, Ani). His own names were kept. A name the code does not show stays `sub_`.
- An object's routine takes the prefix of the loader or named routine it hangs from, never its neighbour's in the
  file. A script worked that out by following calls and addresses from each named function through the unnamed ones.
  A state is named for what the object does in it. A state set on the player's record takes `Plr_`; an object the
  player's code spawns takes its own prefix (`LUIntro_Eggman`). A routine several objects share takes none.
- Valley Bell numbers objects as their `ObjectPtrList` slot plus one (checked: obj71 is at slot 70h). His comments in
  `BossObjPtrList` give the bosses: 0 Neo Green Hill, 1 Secret Plant, 2 Cosmic Casino, 3 Aquatic Relix, 4 Aerobase
  (Silver Sonic), 5 Gigantic Angel, 6 Last Utopia.
- Level Y was read as counting upward, and screen sprites' Y downward. Names and comments with up, down, rise, fall,
  above or below depend on it. Agents inferred it from `GetPosY_Invert`, the gravity and several scenes; this session
  did not check it separately. `DrawMapRowBtm` and `DrawMapRowTop` are swapped if it is wrong for them.

Comments:

- One English sentence for each function, in the game's terms, with names from the listing: no address, hexadecimal
  number, register, field offset or `sub_`-like name. The rule was 160 characters, but the check let 170 through and
  the longest has 170.
- `Unused:` means no call, no use of the address and no `DD` table in the listing was found. Computed jumps can be
  missed. It was wrong for 57 functions until the `DD` tables were added, and for five more (`asCond_LE` to
  `asCond_ULE`, 23E800-23E810), which `as9_CondJump` reaches by index. 97 comments start with it. The listing does
  not cover the BIOS, so calls from BIOS code outside the C are not seen. An agent found FF97FD calls FF361E and
  FF2248 calls FF3097.
- The reverse also happens: the timer 0 callbacks 3A59DB, 3A5A16 and 3A5A29 only point to each other, and
  `RunScreens` (3D6E2A) is used only by an unused function. Their comments do not start with `Unused:`.

## What was checked, and what was not

Twelve Claude subagents wrote the final drafts from the listing (for the BIOS, from its C), in 151 batches, and
another two named the RAM. Ten more had been stopped early; batches 039, 040, 041, 063 and 064 come from those.

By scripts, over everything:

- The form: one row per function in order, the names' form and uniqueness, the comments' rules. It does not test
  meaning: the agent of 134-142 found wrong comments of its own that had passed, fixed them, and said it had not
  rechecked every comment.
- The prefix: of 659 names with an `ObjNN_` or `BossN_` prefix, 635 have an owner with that prefix. That shows the
  prefix only, not the rest of the name. The other 24 were kept. In the listing: `Boss5_Dive` goes back to
  `Boss5_Main`, `Obj39_WalkToPlr` is inside Grounder's code, and code after `Obj63_Load` uses `Slider_Blades`. The
  code that starts `SonicTurnSuper` is in boss 6's part of the listing; that it is `Boss6_SuperLoad` is the agent's
  word. The Obj40 and Obj75 routines are used from data within their objects' address ranges. Obj71-73 hang from
  loaders named this round, and `Boss2_PalScrEnd` (3A25E2) from a table, as its agent reported.
- The identifiers in the comments exist. `SysCallRetAddr` is one of the ROM session's data rows.

By the session itself:

- Some drafts were read for sense, most without going back to the instructions: 000-003 and 039-041 whole; in 008-012,
  015, 017, 020, 021 and 024 the new names; in 048-050 the new names with cut comments. The other batches were not
  read, apart from the rows named here.
- Twelve names the agents were unsure of were looked at in the listing. `SndTest_Dancer` became `SndTest_Char`, and
  the comments of `SndTest_Load` and `TailsCut_Fly` changed. The code supports `ContSel_ZoneSpr`, `AllClear_Emer`
  (seven objects, under the emerald scene's music), `b7_Expl`, `SetPauseFadeOut`, `ChkCanContinue` and `ActClr_Story`.
  **`ContSel_Label`, `r19_GetMapIdx`, `ActClr_Mode1` and `ActClr_Mode2` were kept but not settled:** what the label
  shows, the second value and what modes one and two are.

**The BIOS (243 functions) is the least reviewed.** It is not in Valley Bell's listing, so nothing there was checked
against it. Of its names, the session compared only `Bios_SysFontSet` and `Bios_ReadJoypad` with the C in full, and
only the start of `Bios_StpInitVar`. The agents were told to use only the C, but they also read `rom/ngpcbios.rom`
(vectors, tables, texts, tiles, code bytes). The RAM agents used the dump as well, and the BIOS RAM one also used
MAME's BIOS listing in `build/r13/cmp_again`. Some meanings (video, the flash chip's IDs, the non-maskable interrupt
as the power button) rest on general knowledge of the console or the CPU.

The main session compared 24 random new names and comments (14 BIOS, 10 game) with the C and found none wrong. Its
sample only had functions of at most 34 lines, so 589 longer ones were out of it. In a few, the C alone does not
show everything the comment says.

### What the agents said they were less sure of

Not resolved unless it says so above.

- Game: 23F014 and 23F020 (which set of kana is which), 2915B7 (its table read as an arctangent), 3998C5 (which way
  the view pans), 399E94, 39A699 and 39A6C1 (the plane's height), 39A7F3, 39A885, 39B33E and 39B387.
- Level and camera: the springs 39CC2B, 39CC5E, 39CC85 and 39CCAA (they face the opposite way from Valley Bell's
  labels), 39CC34 (the spring's strength ignored), 39D105 and 39D10B (one-way camera flags), the continues counter
  byte_67B0 (39D218, 39D21D, 39D229), the fans (39D370, 39D3A6, 39D3DD) and 39E173 (4 means Tails).
- Bosses: Boss1's swinging platforms (3A1CB9-3A1F8A), Boss4's charged moves (3A2A54-3A302E), Boss5's bomb
  (3A3AF1-3A3DA9), Boss6's bad-ending states (3A4999-3A4AC1), its arm and fist (3A4B5A-3A4F63) and 3A5328. Forward and
  back for bosses 4 and 6 only follow the sign of the speed.
- Objects and scenes: 3D2656, 3D2722, 3D449E, 3D451D, 3D4E70, 3D4E88, 3D500C, 3D554C, 3D560A, 3D6F92, 3D7B75, 3D7B9F,
  3DA11D, 3DA178, 3DA37D-3DA39D, 3DAA8A, 3DB3BF, 3DCF0A, 3DD9BE, 3E0ACC, 3E24D7-3E28EF, 3E335E-3E3416,
  3E3C97-3E3CF2, 3E5498 and 3E81BD (the same thing under two words), 3E7260-3E7343, 3E7627, 3E8278, 3F1D40 and the act
  cards at 3CF989-3CFA7D. What the pictures show at 3DFED3-3E0031, 3E1938 and 3E3A3E-3E3AEA comes from the extracted
  PNGs, not the code. "Adv" in the rooms was taken as the advanced time trial.
- Code of another state after the function's own return, where the C's function boundaries should be checked: 3A4934,
  3A4AC1, 3A4C45, 3DB13A, 3DC404, 3DC6A6, 3DD972 and 3DEC23.
- `GetCountStep` (3CEB59): it sets the step in one register and its callers read another, so the count always goes up
  by one. It may be a bug of the original, kept as it is.
- BIOS: FF1074, FF115A, FF1800, FF1898 (its comment leaves out the cold start, the stack and the special cartridge),
  FF2E77, FF35D6, FF3773-FF3852, FF39C2-FF3C51, FF3DF4 and FF3E2C (scroll directions), FF5021, FF5135, FF5170,
  FF54B4-FF5574, FF559F, FF55C1, FF6840, FF685E, FF6D61 and FF7543.

## The `sub_` left

They are 96: 77 unused and 19 used. Most unused ones are a lone RET or jump, or a fragment that does not show a job
of its own.

Unused: 23B011 23B9DA 23E487 23E898 23E9B6 23F09E 23F0A3 39BE14 39C1C6 39D14B 39D489 3A25F2 3A2A53 3A32CA 3A3AEC
3C9E96 3CC8FD 3CC93C 3CCA73 3CD0D2 3CD0F2 3CD8FD 3CD947 3CDD2F 3CDEA8 3CE125 3CE166 3CE1D6 3CE26F 3CE2C5 3CF718
3CFC4F 3D3330 3D33CE 3D4B1C 3D4B47 3D4E3E 3D4FDF 3D67A8 3D6804 3D6E4F 3D7840 3D795F 3D8A34 3D8A97 3D8ADE 3D8B04
3D8B2A 3D8C3D 3D8C7D 3D9188 3D91E1 3D97D5 3D9C8E 3DA7C9 3DC6A6 3DD6A7 3DD96A 3DD9BC 3DD9BD 3DDA73 3DE993 3DF754
3DFD7F 3E28EE 3E2989 3E37F7 3E4D93 3E4DFE 3E4E83 3E6863 3E6AD0 3E6FA3 3E7053 3E81BC 3E8277 FF279D

Used, with a comment of what each does. The agents did not find a purpose clear enough for a name:

- 23B026 23B474 23BB50 23F038 39C3F3 39C3FD 39C9C4 39D09B 39D0AA 39D0B9 39D40C 39D482
- FF1ECB FF201B FF26FA FF2B26 FF2B5F FF35D5 FF3CAE (three of them do nothing)

Some comments on unnamed functions say "a timer" or "a flag" for the same reason.

## The RAM

Of the 185 `unk_` addresses, 165 have a name. **No RAM row of this round has a type.** A name can still change the
width the C declares: `typed_symbols` gives a var or bios line with no type the widest access, while an address with
no name goes through `add_unnamed`. The main session is to compare the widths and run the scenarios.

- Left without a name, inside suggested arrays: 4D4D, 4D5A, 5DC2, 691F-6923, 6DCA, 6DCE, 6DD2-6DD7. Their use not
  clear: 6C2C, 6C60.
- Dropped: `CartHdr_Start` (6C00 is also the top of the stack, so `memory_sp` would be set from its name) and
  `FlashProtect1` (6C5A; nothing in the repository gives call 0Dh its name).
- The BIOS and the game use the same bytes at different times. 4E00-4E0A (inside `PalObj_Plane1`), 5000, 5074,
  5C00-5E06 and 640C-6663 have the BIOS's names, and only BIOS code uses them by address in the C. A script checked
  this in the 18:54 C; it does not see uses through a pointer or an index.
- Both use 6C49, 6DA0 and 6FE4. `IntVec_*` are inside `BIOSIntVectors`, each read at its own address.

### Types the agents suggested (not applied)

They come from the agents' reading of the accesses, and the session did not check them. Elsewhere, u8 unless listed:

- u32: RootObj has none; LogoBtnRoutine, BObjHead_State, BObjTail_State, PlayerBodyBox, SSTiles1_Src, SysCallPtr,
  IntVec_VBlank, IntVec_Z80, IntVec_Timer0, IntVec_Timer2, IntVec_SerialRx, IntVec_SerialTx
- s16: LogoDotsPosX, LogoDotsPosY, PowerUpPosY. s8: BiosMapTxCnt, BiosSprTxCnt, DuelLastAct
- u16: RootObj_Prev, RootObj_Next, SprObjRAM_Key, LogoNextTile, LogoDotTiles, SetupPlane2X, SetupPlane2Y,
  SetupPrevItem, SetupJoypad, SetupFld_Size, BObjFull_Parent, BObjHead_Prev, BObjHead_Next, BObjHead_Prio,
  BObjTail_Prev, BObjTail_Next, BObjTail_Prio, BObjFreeWrPos, BObjFreeRdPos, BiosSprTblPtr, CartHdr_CatNo,
  SettingsSum, IdleFrameCnt, BattRdCnt, BattRdPeriod, PwrHoldCnt, PwrOnHoldCnt, AlarmCart_CatNo, PowerOnState,
  PowerState, BootCart_CatNo, RAMKeptMark, ClkSet_Year, BattVoltage
- arrays of u8: CommSendBuf[12], CommRecvBuf[12], DuelSendBuf[4], SetupClkText[128], SetupClkBuf[6],
  NameEntryBuf[16], AlarmCart_Name[12], PalColEntries[18]

Points to look at before any of them goes in:

- The Comm buffers' 12 bytes only reach the next variable; the sends that were checked carry at most four bytes of
  data. The fill of `SetupClkText` is 160 bytes and runs over the `SetupFld_*` bytes.
- `BiosMapTxCnt` and `BiosSprTxCnt` are compared as signed but also zero-extended. `SetupClkField` is u8, but its sign
  is tested. `SetupJoypad` is written as a word and tested at 5C0F as a byte. The first write to `LogoDotTiles` is a
  long. `LogoDotsPosY` only ever gets 0, and s16 is there to match X.
- `SndCmdRdPos` (6DA0): the C has it as 32 bits because one routine clears 6DA0-6DA3 at once. 6DA1-6DA3 have no name.
- `AlarmCart_CatNo` and `AlarmCart_Name` are sized from the BIOS listing. In the C, only the first one's low byte is
  cleared.

The names the agents were least sure of: `BiosObjSprBusy`, `LogoCounter` (its meaning changes with the state),
`SetupPrevItem`, `SetupFld_Attr`, `SetupFld_Flags`, `BootHookMark1` and `BootHookMark2`, `WTime_HomeDST`, `ClkNow_Sec`,
`SubBattLowCnt` and `SubBattFlags`. Nothing reads `Flash2FoundFlg`, `FlashSizeCopy1` or `FlashSizeCopy2`. The alarms,
the clock reading, the alarm program, the birth date, the world time and `K2GEMode` rest partly on the BIOS listing
or the dump, not only on the C.

## How it was done: the worker, the load and stray files

- **The local worker.** Before the user said not to use it, this session sent it two trial batches. Their drafts were
  not used (one gave Boss4's states the prefix of Boss5). After the user said no worker that day, one subagent
  (batches 063-075, later stopped) sent it seven requests, until 18:09; the session had not passed the instruction on.
  Those outputs are 063, 064, 065, 067, 069, 072 and 074, in the scratchpad's `wk` folder. **063 and 064 were compared**
  with the final drafts: 063 has no matching addresses, and 064 shares no new name and has an average comment
  similarity of 0.03. **065, 067, 069, 072 and 074 were not compared.** Agents told not to use the worker wrote those
  drafts. No other worker request was found in the session's usage log.
- **Stray files.** The agent of 134-142 was told to write only in its drafts folder, but it created 11 helper files in
  the scratchpad and then deleted them: `conv.py`, `fix.py` and `src134.txt` to `src142.txt`. It could not rule out
  having overwritten `src135` to `src138`, `src140` or `src141` if files with those names existed. The session's own
  files are all there; the other agents' could not be checked. No sign of this was found in the repository.
- **Load.** Twelve subagents at once were too many for the shared machine; ten were stopped, and from then on at most
  two ran. An `extract_assets.py` run also looped for over an hour looking for the repository's root, because the
  copy of the tools lacked its links to `tools/core`. It was stopped too.

The drafts, the tasks' facts, the reviewer's changes and the scripts are in this session's scratchpad (`names/`),
which can be cleared at any time. They are not in the repository.
