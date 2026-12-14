# The addresses kept as numbers (14-12-2026): measures for batches 11 to 13

[notes-typed-c.md](notes-typed-c.md), "Past the registers", leaves one decision open: pointers or indices. This is what
there is to decide it with. Sebas chose the three proposals of section 4 on 14-12-2026.

Measured on `build/decompiled` as it was on 14-12-2026, with `table.c` left out of the counts of uses, and on
`assets/pieces` for what is inside the cartridge. The counts come from scripts that read the C as text: they are exact
for the patterns they name, and a value that goes through a register before it is stored is counted where the register
takes the constant.

## In short

- **The objects:** 13,012 of the 14,301 `OBJECT(x)` are the running object. What is stored as an object's address is a
  handful of 16-bit fields. An index costs nothing that matters on a PC and a lot on the Z80 (366 T-states to follow a
  link against 140 by pointer).
- **The routines:** nearly every state is a constant. One 16-bit number per routine holds them all, fits the 4 bytes
  `State` has, and is what both builds can dispatch.
- **The ROM's data:** 6,594 pointers inside the cartridge, 2,322 of them already 16 bits. The RAM fields that hold one
  are 4 bytes and some of them point into RAM. A 4-byte reference that each build fills its way keeps the layouts.

## 1. The objects (batch 11)

### The pool

| Record | Where | What it is |
|---|---|---|
| `RootObject` | 401Ah | the list's head; the object loop starts there |
| the pool | 4066h-494Dh | 30 records of 4Ch (76) bytes, linked into the free list by `InitObjList` |
| `NoObject` | 494Eh | what a failed allocation hands back |
| `GlobalObject` | 499Ch | static |
| `PlayerObject` | 6708h | static |
| `PowerUpObject` | 6754h | static |

So there are 35 records, and they are not one block of memory.

- **Allocate:** `AddObjToGblList` (490 calls) takes the head of `FreeObjList` (16 bits, FFFFh ends it) and links the
  record after the running object. `AddToGlobalLst2` (5 calls) does it for a static record.
- **Free:** `RemoveObject` unlinks the record and, unless it is static (`Flags` bit 0), puts it back on the free list.
  `RemObjSlots` counts the free ones.
- **The loop:** `call_code(State)` of the record, then `Next`, from `RootObject` on.

### What holds an object's address

All are 16 bits, the low word of a RAM address.

| Where | Reads | Writes | Note |
|---|---|---|---|
| `Object.Creator` (+08h) | 343 | 1 | 300 of the reads are `LINKED(xiz, OBJECT(xiz)->Creator)` |
| `Object.Next` (+06h) | 5 | 6 | plus `RootObj_Next`, written once by name |
| `Object.Prev` (+04h) | 1 | 3 | plus `RootObj_Prev`, written once by name |
| `FreeObjList` (RAM) | 2 | 3 | |
| `Plr.StandObj` (+40h) | 17 uses | 10 | the player's one is also the global `PlrHolderObj` (6748h), compared twice |
| `SonicLink` (+38h, +40h in `ssobj`) | 15 uses | 7 | the special stage's families |
| `PushBox.Owner` (`PushHitboxes`, RAM) | 2 uses | 1 | the one outside an object or a scalar |

The BIOS's sprite records (`BObj`) have their own `Prev`, `Next` and `Parent`; the game's C does not use `BOBJ()`.

### Arithmetic on object addresses

- **Between records, almost none:** `InitObjList` steps by 4Ch; `FreeObjList`'s FFFFh is compared; `PlrHolderObj` is
  compared with `xiz` twice. No slot is found from an address by dividing or by looking it up.
- **Into a record, a lot:**
  - 74 `xiz + k` in 18 files (20 of them `+38h`, 7 `+40h`, 7 `+3Eh`). Part of them are hit boxes that live in the record
    itself: 12 writes are `BodyBox = xiz + 32h/38h/40h`.
  - 33 `OBJECT(y - k)`, 26 of them `OBJECT(xiy - 1Eu)`: the animation code is handed the address of a record's +1Eh.
  - 41 RAM globals are fields of a static record by another name (`PlayerPosX`, `PlayerBodyBox`, `PowerUpPosX`, ...),
    with 267 uses.

An index of the pool cannot say any of the second group: these stay C pointers to a field, whatever a link is.

### Index against pointer

On the Z80, `OBJECT(a)->PosX += 1` compiled by SDCC 4.5 (the port's compiler, default options), T-states counted from
its assembly. The 62 of the increment and the `ret` are in every row.

| How the record is reached | T-states | Of them, reaching the field |
|---|---|---|
| as today, `ram_at(xiz)` in a 32-bit global | 135 | 73 |
| a pointer in a global | 99 | 37 |
| a pointer as the parameter | 83 | 21 |
| `pool[index]`, the index in a global | 224 | 162 |
| following `Creator`, as today | 198 | 136 |
| following `Creator`, a pointer | 140 | 78 |
| following `Creator`, an index | 366 | 304 |

SDCC multiplies by 76 with shifts and adds each time. A table of 35 addresses would bring an index to some 70 T-states
(estimated, not compiled). A pointer is 2 bytes there, the size of the field today.

On a PC an index is a multiplication and an addition before the load: not measured, and nothing at this game's size. A
pointer is 8 bytes there, which does not fit a 2-byte field: the field would grow and everything after it in the record
would move.

## 2. The code addresses (batch 12)

### Where a routine's address is kept and how it is called

| Kept in | Called by |
|---|---|
| `Object.State` (+00h, 4 bytes) | the object loop: `call_code(State)`, over `table.c`'s `ngp_game_code`, 1,672 entries (a binary search on the PC; on the Game Gear `ngp_game_call`, range tests and a switch in banked pieces) |
| the interrupt vectors (`IntVec_*`) | the runtime, through the same table, and switches |
| `Timer0Callback` (RAM) | a switch, 11 routines |
| `LvlObj.FrameProc`, `DoHUD.TimeRout`, `DoHUD.RingsRout` | a switch each, 3, 3 and 2 routines |
| `AtkBox`, reused by some bosses | a switch, 3 routines |
| ROM tables and structs (`TABLE32`, `ROMLONG`, `BOSSDEF->Program`, `OBJPROG->InitCode`, `ANIJUMP->Target`, ...) | switches |

The C has 66 switches whose cases are routine addresses, 226 distinct routines. They are already C calls; only the value
switched on is an address.

### How many routines go into each

- `->State = ...`: 1,742 writes. 1,733 are a constant (1,259 distinct), one is the FFFFFFFFh of a removed record, 8 a
  variable.
- Through a register, mostly on the way to `AddObjToGblList` as the child's state: 1,123 `xwa0 = X_ADDRESS` (812
  distinct).
- The player's state written by the record's name, `PlayerObject = ...`: 29 writes, 19 distinct.
- `State` is read 4 times to compare it, and by the object loop.
- All told, 1,549 distinct routines are written as a state by a constant; more come from the ROM's tables.
- The cartridge's data holds 380 pointers to code (218 of 4 bytes, 162 of 3), to 275 places.
- The C names about 1,780 routines by `_ADDRESS`; `table.c` has 1,672.

### A state number per family, or a function pointer

`State` is at +00h of every record, outside the unions: what it holds does not move any field, as long as it fits 4
bytes.

- **A function pointer:** 8 bytes on a PC, so it does not fit. On the Game Gear SDCC's function pointer cannot reach a
  banked routine (`extract_spa_objects.py` builds the switch for that reason).
- **A number per family:** grouping the states by their names' first part gives 304 groups, the largest `Plr` 113,
  `Boss6` 102, `Boss4` 74. A byte would hold the state, but the record would need the family too, and objects take states
  of other families (`KilledObjState` is every object's end).
- **One number per routine:** 16 bits, one list for all. The 4-byte slot keeps its size.

## 3. The ROM's data (batch 13)

### How the C reads it

679 uses of 72 ROM struct macros (all over `data_at`):

| Kind | Structs | Uses | Record, bytes | 32-bit fields |
|---|---|---|---|---|
| plain values (`ROMBYTE`, `ROMWORD`, ...) | 7 | 192 | 1-4 | 1 |
| level data | 4 | 155 | 2-34 | 10 |
| tiles, maps, sprites | 10 | 69 | 4-9 | 1 |
| animation scripts | 8 | 62 | 2-8 | 3 |
| special stage scripts | 10 | 54 | 1-16 | 10 |
| object and boss definitions | 7 | 50 | 5-28 | 19 |
| palettes | 6 | 26 | 2-6 | 2 |
| sound and DAC | 5 | 24 | 2-16 | 3 |
| menus and text | 8 | 20 | 2-12 | 3 |
| collision and hit boxes | 3 | 16 | 2-10 | 2 |
| save and records | 4 | 11 | 4-20, and `SaveBlock` 3,040 | 2 |

| Table access | Uses | Tables | What the tables' entries are |
|---|---|---|---|
| `TABLE32` | 142 | 104 | 80 pointers to data, 16 to code, 2 both, 6 with no pointer the assets name |
| `TABLE16` | 88 | 40 | 34 none, 5 data, 1 both |
| `TABLE8` | 36 | 30 | 28 none, 2 data |

Besides them: `IN_PAGE` 33, `PAGE_ADD` 2, `DATA8/16/32` 9, 15 expressions that wrap a ROM table's address within its
64 KB page, and about 94 of the 280 `ngp_read8/16/32` take a register or a worked-out address (some of those read the
ROM; which ones was not sorted out).

### Sizes

The assets' pieces (`assets/pieces`, what the port loads instead of the cartridge): 5,282 pieces, 1.98 MB.

| Group | Pieces | Bytes |
|---|---|---|
| levels | 91 | 1,102,415 |
| tiles | 321 | 331,168 |
| sprites | 1,872 | 234,136 |
| maps | 543 | 163,746 |
| data | 306 | 40,861 |
| script | 961 | 28,179 |
| music | 36 | 25,995 |
| tables | 676 | 24,349 |
| voices, listing, text, effects, sound | 476 | 26,731 |

The median piece is 23 bytes, 566 are over 255, and 19 are over 16 KB (one bank of the Game Gear): the levels' block
tile maps and planes, `SpriteTiles` (180,116 bytes, the largest) and `IntLvlRegTbl`.

### Pointers inside the cartridge

| Form | To data | To code |
|---|---|---|
| 4 bytes | 2,442 | 218 |
| 3 bytes | 1,391 | 162 |
| 2 bytes (the low word of an address in 200000h-20FFFFh: the sprites') | 2,322 | 0 |
| 2 bytes (a distance from a table's start) | 59 | 0 |

6,594 in all, in 916 pieces; 3,960 data pieces are pointed at. Only 39 point inside a piece rather than at its start.

### ROM addresses in RAM

`struct Object` has 72 fields of 32 bits, at 11 offsets (25 of them at +38h, 19 at +3Ch), over 225 variants. The ones
used most:

| Field | Uses | Writes | What is written |
|---|---|---|---|
| `BodyBox` (+2Eh) | 193 | 82 | 36 ROM constants, 17 zero, 12 a box inside the record, 17 a table or a variable |
| `LvlData` (+2Ah) | 136 | 30 | 13 ROM constants, the rest a table or a variable |
| `AtkBox` (+32h) | 119 | 77 | 26 zero, 21 ROM constants, 3 a routine, 1 a RAM address, 24 a table or a variable, 2 added to in place |
| `AniScript` (+1Eh) | 21 | 19 | all a variable: the script's cursor |

Others: `NameEnt.NamePtr` (36 uses, RAM), the special stage's script pointers, the bosses' `ScriptPtr` and `MovePtr`,
the levels' `ListPtr` and `FlagPtr`. Outside objects: `LEVELCUR->Header`, `TILEMAP->Data`, `MAPSLOT->Map`,
`TILEREQ->Src` and some of the 32-bit RAM variables.

The C also does arithmetic on them: a script cursor moves (`xix + 3u`), a box is taken at a distance
(`AtkBox + 0xAF0u`), the low half alone is used (`AniScrLow`, 15 uses), and the top byte is masked off
(`& 0xFFFFFFu`, 117 times in all).

### What the Game Gear's build has to lay out

Today spa-gg puts the cartridge's 2 MB as it is in 16 KB banks of its 4 MB ROM, finds a bank from the address
(`spa_bank_gg[address >> 14]`), and copies a struct to RAM to read it (`data_copy`, up to 34 bytes) or reads one field
paging the bank once (`extract_spa_objects.py`). With C data, the build places 5,282 pieces instead: all but the 19
large ones can be kept from crossing a bank, and those need consecutive banks and an offset wider than 14 bits.

How a reference to the ROM could be held on the Z80:

| Form | Bytes | For | Against |
|---|---|---|---|
| the Pocket's address (today) | 3-4 | nothing to lay out | keeps the Pocket's map; a table look-up and shifts to page |
| bank and offset | 3 | pages directly; fits the 4-byte fields and the cartridge's 3-byte pointers; a bank number can be set aside for RAM | the build must place everything and write the numbers |
| piece number | 2 | smallest | a table of some 16 KB and a look-up per read; a moving cursor and the 39 inside pointers need an offset too, 4 bytes |
| 16-bit offset within one block | 2 | what the 2,322 sprite pointers already are | only within 64 KB |

## 4. Decided (14-12-2026): the three proposals

### Batch 11: a pointer where the code runs, an index where it is stored on the PC

- The running object is a `struct Object *`, and so is any object a function works on. That is 13,012 of the 14,301 uses
  from the start, and on the Z80 the cheapest form there is (83-99 T-states against 135 today).
- A stored link (`Prev`, `Next`, `Creator`, `StandObj`, `SonicLink`, `Owner`, `FreeObjList`) is a 16-bit `ObjRef`,
  read and written through two macros. On the Game Gear it is the pointer itself (140 T-states to follow, 366 as an
  index). On the PC it is an index into one array of the 35 records, FFFFh for none.
- The 2-byte fields stay 2 bytes: no union moves, and both builds lay the record out alike.
- The static records join the array, and their 41 global names become fields of it.
- An address into a record (`xiz + k`, `xiy - 1Eu`) becomes `&self->field`: a C pointer, never a reference to store.
  The exception is the hit box a record keeps for itself, which is stored: it goes with batch 13's reference.
- The check's RAM image turns each reference back into the Pocket's address: a table of 35.

### Batch 12: one 16-bit number per routine

- `RoutineRef`, a number in one list of every routine kept as a value (1,672 in `table.c`, about 1,780 with those only
  switched on). `State` keeps its 4 bytes and uses 2.
- On the PC the list is an array of function pointers. On the Game Gear it is a switch over the number (dense, unlike
  today's over addresses) or a table of bank and address, about 5 KB, with a small routine that pages and jumps. Neither
  was compiled or timed.
- The other routine pointers take the same type, so the 66 switches change only their cases, and the generator writes the
  cartridge's 380 code pointers as numbers.
- Not numbers per family: 304 groups and states shared between them.

### Batch 13: a 4-byte reference of the build's own

- `RomRef`, 4 bytes in the RAM fields and in the C data. On the PC, a 32-bit offset into the data the build lays out. On
  the Game Gear, a 16-bit offset, a bank byte and a spare one. The C reaches it through accessors, so neither layout
  shows.
- One bank number stands for RAM: `BodyBox` and `AtkBox` point at boxes inside records.
- The 2-byte sprite pointers stay 2-byte offsets into their block.
- Not piece numbers: the table and the second look-up cost the Z80 what bank and offset save.

The other way, native pointers in the ROM's `const` structs, reads better on the PC but needs the RAM fields widened to
8 bytes there, which moves fields in every variant that has one, and the Game Gear still needs the bank beside them. It
was not taken. Should it come back, what to measure first is which fields are read through more than one variant's name
(`BossBase` and `Boss0` share theirs).

## Not measured

- The PC's cost of an index, and the Game Gear's cost of today's `ngp_game_call` against a numbered switch.
- Which of the `ngp_read*` by a worked-out address read the ROM.
- Which fields are read through more than one variant of the union.
