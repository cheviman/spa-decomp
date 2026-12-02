/**
 *    Name:        frame_waits.c
 *    Description: Sonic Pocket Adventure's frame waits (ngp/frames.h): the branches back of the loops where the
 *                 program waits for an interrupt, for the Z80 or for the time to pass
 *    Version:     0.1.0
 *    Created:     28-11-2026
 *    Modified:    28-11-2026
 *    Author:      Sebastian Toyos
 *
 *    license:BSD-3-Clause
 *    The loops of the listing and of the BIOS's code the program runs that write no memory and call nothing,
 *    of at most six instructions, and that read what something else changes: the VBLANK handler (FrameInc),
 *    the Z80 (the shared RAM, the communication byte) or the BIOS's interrupt handlers (the battery's reading
 *    among them: the A/D's end); and the BIOS's delay loop. The others such loops are the game's own work
 *    (searches of a table, a division by subtraction, a sum), which takes no time.
 */

#include "ngp/frames.h"

const uint32_t ngp_game_frame_waits[] =
{
	0x200115,       /* WaitSomeFrames: CP (FrameInc), W; JR C: until the VBLANK handler counts FrameWaitCnt */
	0x200121,       /* WaitSomeFrames: CP (FrameInc), 0; JR Z: and one frame more */
	0x3F1956,       /* WriteZ80CmdWait: until the Z80 confirms the command (6A17), or XDE runs out */
	0x3F1977,       /* WriteZ80SndCmd: until the Z80 answers on Z80Comm, at most 100 times */
	0x3F1CAA,       /* WaitForZ80Tick: until the Z80's timer value (70C3) changes, or XDE runs out */
	0xFF1A6F,       /* the BIOS: NOP; NOP; DJNZ BC, a delay */
	0xFF1142,       /* the BIOS: BIT 6, (8010h); JR NZ: until the K2GE's VBLANK ends, or XDE3 runs out */
	0xFF1157,       /* the BIOS: BIT 6, (8010h); JR Z: until the K2GE's VBLANK begins, or XDE3 runs out */
	0xFF1E9A,       /* Bios_ReadBatt: BIT 7, (6F89h); JR NZ: until the A/D's interrupt keeps it, or XBC runs out */
	0xFF35EC,       /* the BIOS: CP (64E6h), 0; JR NZ */
	0xFF53E4,       /* the BIOS: BIT 7, (6DA2h); JR Z */
	0xFF53F0,       /* the BIOS: CP (4E01h), ...; JR C */
	0xFF53FD,       /* the BIOS: CP (4E01h), ...; JR C */
};

const unsigned ngp_game_frame_wait_count = sizeof(ngp_game_frame_waits) / sizeof(ngp_game_frame_waits[0]);
