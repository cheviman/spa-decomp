"""
Name:        program_files.py
Description: the decompiled C's files by theme: which file of build/decompiled/ each of the program's functions goes
             to (the objects' engine, the player, each zone's objects, the bosses, the menus and screens, the sound...)
Version:     0.1.1
Created:     02-12-2026
Modified:    10-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The program has no source files to follow: Valley Bell's disassembly is one listing (spa.asm). But its code is laid out
by theme, as the original's linker put its pieces together (the player's routines from 399000, the bosses' from
3A0614, the BIOS from FF0000), with the screens, menus and objects of the later pieces mixed (3CC000-3E8FFF). So a
function's file is the first of these that says one:

  1. its name: the longest prefix of THEMES's that it starts with (Obj4A_ is the Cosmic Casino's charge spring, Boss4_
     the Aerobase boss, NameEnt_ the time trial's name entry; a whole name is a prefix of its own);
  2. its address: the stretch of THEMES's ranges it is in (the engine's pieces, whose names have no prefix in common);
  3. for a function with no name (sub_ADDRESS), the file of the function before it: a routine the listing never named
     is a piece of the one it follows (the program's order);
  4. DEFAULT: what nothing above claims. tools/check_program_files.py lists it, to be given a prefix or a range.

The objects' zones are those of Valley Bell's level editor (SonLVL's obj.ini: "NSI: Vertical Ramp", "CC: Elevator",
"[Enemy] Coconuts"): an object of one zone goes to that zone's file, a badnik to badniks.c (several zones use most of
them), the objects every zone has (springs, spikes, monitors, the signpost) to objects_common.c. The bosses are Valley
Bell's Boss0 to Boss6 and b7 (Neo South Island to Chaotic Space).
Each file's functions go in the order of their addresses; its description is its header's and program.h's.
"""
import bisect
import re

from hardware import JOBS, POCKET_FILES

DEFAULT = "misc"
UNNAMED = re.compile(r"sub_[0-9A-F]{6}$")

# (file, description, prefixes, ranges): a range is (first address, the address after it)
THEMES = [
	# ---- the system and the engine ----
	("system", "the program's start, the frame loop, the interrupts, the Sega logo and the save memory's errors",
	 ["Gbl_", "SegaScr_", "SRAMErr_", "ShowSRAMErrMsg", "LoadSegaScreen", "FadeToTitle", "LoadMonoPalette",
	  "SetVBlankCallbk", "DoDelayedSound", "CheckGameReset", "CheckLanguage", "DispLangErrMsg", "LoadMessageBG"],
	 [(0x200000, 0x200300), (0x23AE00, 0x23B054)]),
	("save_data", "the saved data: its checksum and blocks, the options, the best times, emeralds and what was seen",
	 ["SRInit_", "InitSRAMData", "SRWork", "SRWrite_", "ResetSRamError", "CalcSRAMChkSum", "WriteSRAM",
	  "ReadConfigData", "GetSRAMAddress", "CheckSRAMBlock", "SaveConfigData", "ClearTrialData"],
	 [(0x237574, 0x237706), (0x23B744, 0x23BBB8)]),
	("bios_calls", "the game's calls of the BIOS: system calls, flash writes, interrupt levels, the sample output",
	 ["SYSTEM_CALL", "WAVE_OUT", "WRITE_FLASH_RAM", "Flash", "CLR_FLASH_RAM", "SYS_PATCH", "INT_LV_SET",
	  "CalcIntLvlBits"], []),
	("bios", "the BIOS's routines the game reaches: interrupts, clock, power, battery, joypad, link and flash",
	 ["Bios_"], [(0xFF0000, 0x1000000)]),
	("math", "the random numbers, the sine table and angles, division and the decimal and BCD numbers",
	 ["InitializeRNG", "SetRNGState", "AdvanceRNG", "GetRandom", "DoSineLookup", "j_DoSineLookup", "CalcAngle",
	  "CalcArcCos", "DivMod", "NumToDecStr", "ConvToBCD8", "ByteToBCD", "SubBCDLong", "FramesToTimeBCD",
	  "GetCountStep"], []),
	("input", "the joypads, and the keys of the demo play",
	 ["InitAllJoypads", "InitJoypad", "ReadJoypad", "SetJoypadMask", "DemoKeys_", "IsDemoModeOn", "GetJoypadDir",
	  "KeyMask2Dir", "LoadDemoPlay", "DemoPlay_"], []),
	("link", "the link cable: sending and receiving, the connection's screens, two consoles' best times merged",
	 ["Comm_", "LinkDisconError", "SerialComm", "Serial_", "r10_", "r13_Link", "r19_Link", "MergeTop5Act",
	  "PickTop5", "SkipTop5Dup", "r13_Conn_", "r2C_", "ShowLnkDiscnScr", "r13_Son", "Game_InitLink",
	  "Game_SyncLink", "ClrDuelLinkFlag",
	  "LinkUnusedNop"], []),
	("sound", "the sound: the Z80's driver and its command queue, the sound groups, the music of each level",
	 ["PlaySound", "PlayLevelBGM", "plbgm_", "PlayInvincMusic", "RestoreBGM", "AllowBGMRestore", "DrownJingle",
	  "DoDrownJingle", "CheckBGMRestart", "IntReturnDAC"],
	 [(0x3F1800, 0x3F1F00)]),
	("sprites", "the sprites: the sprite list sent to the video chip each frame, and the objects' sprites and frames",
	 ["AddSprObj", "AddSpriteObject", "AddObjectSprA", "AddPlrSprObjXIZ", "AddPlayerSprObj", "DoSpriteAnimat",
	  "SetupObjAni", "ClearSprites", "CopySprToVDP", "CopySprites", "ClearSprObjects"],
	 [(0x23BFC8, 0x23C230)]),
	("animation_scripts", "the animation scripts: their commands (frames, waits, jumps, sounds) and conditions",
	 ["SetAniScriptObj", "SetAnimScript", "DoAnimScript", "AniScriptJmpTbl", "asJ", "as9_", "asCond_", "as_"],
	 []),
	("palettes", "the palettes: loading, fading in and out, blending and the objects' palette references",
	 ["Pal_", "FadeIn", "FadeOut", "StartFadeIn", "StartFadeOut", "SetPalList_", "CopyPalTileSet"],
	 [(0x23E138, 0x23E4DA)]),
	("tilemaps", "the scroll planes' tile maps: windows, the map's queue of rows and columns, tile copies and clears",
	 ["ClearBackgrnd2", "ClearScrollMaps"],
	 [(0x23C464, 0x23C530), (0x23E850, 0x23ED68)]),
	("text", "the text and the numbers drawn with tiles and sprites: the font, the control codes, the kana",
	 ["Txt_", "PrintNum_", "PrintBCD", "PrintHexNum4", "DrawLargeNumber", "Draw16x24Num", "WriteBigDigit",
	  "DrawDecNumber", "DrawDigitSpr", "Draw2DigitNum"],
	 [(0x23ED68, 0x23F0B0)]),
	("line_effects", "the effects made during the frame: the timer 0's split of scroll plane 2, and the scroll bands",
	 ["SlideBands_", "SetScrlBands", "StopScrlBands", "ScrlBands_Int"],
	 [(0x3A5984, 0x3A5A40)]),
	("camera", "the cameras of the scroll planes: their places and limits, their moves and shakes",
	 ["CamFollowPlr", "SetCamOneWay", "SetCameraLock"],
	 [(0x291068, 0x291200)]),
	("level", "the level: its tiles, palettes and maps loaded and drawn as the camera moves, its blocks",
	 ["LvlInit_", "InitLvlPalAni", "DoLvlPalAni", "StepLvlPalAni", "GetBGPalIDs", "IsPosInWater", "GetCurrentLevel"],
	 [(0x2917A9, 0x291D50), (0x398608, 0x398700)]),
	("objects", "the objects' engine: the object list, the level's objects, generic states, boxes and collisions",
	 ["Obj_", "Coll_", "ChkBoxOverlap", "CheckCollision", "ChkHitBoxList", "GetHitBoxCoords", "WriteHitboxData",
	  "PlrHitboxCheck", "IsOnScreen", "ChkObjInView", "ConvertToScrPos", "ChkPosOffScrn", "GetOffScrDist",
	  "OffScrKillTree", "SetObjScrX", "StateDoNothing", "InitPtsSprite", "ShowPtsSprite", "DeactAndKillObj",
	  "BadnikFree"],
	 [(0x237706, 0x237900), (0x39F036, 0x39F800)]),
	# ---- the player ----
	("player", "the player's states: walking, rolling, jumping, the spin dash, corkscrews, paths and skid dust",
	 ["Plr", "Plr_CScrew", "PathMove_", "PathSwap_", "o14_", "GetPathData", "SkidDust", "DoSkidDust",
	  "GetAirBubble"],
	 [(0x3993CE, 0x39B4C8)]),
	("player_status", "the player's frame: rings, lives and death, springs, power-ups, what objects do to it",
	 ["Death_", "PowerUp_", "DoSpring", "ScatterRings", "LostRing", "RingSparkle", "TileRingSparkle",
	  "WaterSplash",
	  "DrownJingle_Del", "PlrNop1", "PlrNop2", "Plr_BlinkCnt", "Plr_CSPlane2Pos", "Plr_CtrlLockCnt"],
	 [(0x39C1C6, 0x39D849)]),
	("player_collision", "the player's and objects' collision with the level: sensors, tile angles, push boxes",
	 ["BGCollChk", "AirColl", "ChkPushHb", "ClrPushHbList", "PushPlrOutOfBox", "ChkFloorSens", "CalcPlrMoveSpd",
	  "GetCollDataPtr", "Obj_AirColl", "Obj_AirBGColl", "Obj_PutOnFloor", "Obj_GetHbCoords", "Obj_Hb",
	  "Obj_LoadCollRad", "Obj_LandOnFloor"],
	 [(0x39B4C8, 0x39C1C6)]),
	("player_scenes", "the player in the zones' scenes and openings, Chaotic Space's flight and Super Sonic",
	 ["Plr_GA2", "Plr_LU", "Plr_AR", "Plr_SC", "Plr_Scn", "Plr_CS", "CSEmld_", "Death_Super", "Plr_KnuxHold",
	  "Plr_KnuxWait", "Plr_PlnStand", "Plr_PlnMoveToX", "Plr_PlnJumpOff", "Plr_SetFixedSpr",
	  "Plr_FixSprIdle", "Plr_GrabbedInit", "Plr_ThrownStart", "Plr_ThrownFly", "SonicTurnSuper"],
	 []),
	("hud", "the head-up display: rings, time, lives, the air under water, the duel's rival, debug numbers",
	 ["ShowHUD", "DoHUD_", "ShowRingCounter", "ShowLifeCounter", "RemoveHUD", "ShowPlayerPos", "ShowDebugNum",
	  "ShowPlr2Shadow", "DoAirInWater", "DoRingAnimation"],
	 [(0x39D849, 0x39DF2C)]),
	("game", "the game mode: a level's start, play, death, game over, the act's end; score, lives, lamp posts",
	 ["Game_", "CalcClearTime", "DoActClear", "SetClearPose", "GetLevelTime", "CheckTimeOver", "EndActClear",
	  "GetClearTime", "GetLampPostID", "ActivateLmpPost", "ResetGameCntrs", "ClearScore", "ResetLifeCntr",
	  "GetContinues", "UseContinue", "AddContinue", "AddScore", "GetScore", "ResetLvlCntrs", "MakeScreenWhite",
	  "GetDifficltMode", "GetLvlProgress", "SetLvlProgress", "ClrLvlTimer",
	  "LvlInit_None"],
	 [(0x39DF2C, 0x39F036)]),
	("pause", "the pause menus of the story, the duel and the special stage",
	 ["PauseEnable_", "PauseMenu_", "ShowPause_", "LoadPause_", "UnpauseGame", "CheckPauseBtn", "PModeDuel_",
	  "ShowP_"],
	 [(0x23BBB8, 0x23BFC8)]),
	# ---- the objects of the zones ----
	("objects_common", "the objects of every zone: springs, spikes, monitors, signposts, capsules, platforms",
	 ["Obj01", "Obj02", "Obj03", "Obj04", "Obj0C", "Obj0D", "obj0D", "Obj0E", "Obj0F", "Obj10", "Obj11", "Obj12",
	  "Obj13", "Obj2A", "Obj3C", "Obj4B", "Obj4D", "Obj68", "Obj_PltfrmLoad", "Obj_PltfrmMain", "Obj_OscInit",
	  "Obj_OscMove", "CircPlat_", "SetPlatOnCircle", "DrawPlatChain", "Plat_OffScrKill", "ExecMonitorItem",
	  "DoSSRingWarp", "CanShowSSRing"],
	 []),
	("badniks", "the badniks (the enemies) and their shots",
	 ["Badnik", "DoBadnikFrame", "DoFlyBadnikFrm", "Shot", "SetShotPal2", "LoadShotPals", "PlaceShot",
	  "SetShotMaxFall", "SetShotSpd", "Slider_Blades", "ChkPlrInFront", "Obj1D", "Obj1E", "Obj1F", "Obj20", "Obj21",
	  "Obj39", "Obj3A", "Obj3B", "Obj40", "Obj41", "Obj4F", "Obj62", "Obj63", "Obj64", "Obj65", "Obj66", "Obj75"],
	 []),
	("zone_neo_south_island", "Neo South Island's objects: ramps, pipes, platforms, breakable walls, the corkscrew",
	 ["Obj14", "Obj15", "Obj16", "Obj17", "Obj18", "Obj19", "Obj1A", "Obj1B", "Obj1C", "Obj22", "Obj27"], []),
	("zone_secret_plant", "Secret Plant's objects: its platforms and blocks, stairs, doors, bullets and pipes",
	 ["Obj23", "Obj24", "Obj25", "Obj26", "Obj28", "Obj29", "Obj2B", "Obj2C", "Obj2D", "Obj2E", "Obj37", "Obj38",
	  "Obj6E", "Obj6F", "SP_", "ShowSPBullet", "Obj_OscLoad_SP"], []),
	("zone_cosmic_casino", "Cosmic Casino's objects: bumpers, flippers, the charge spring, the slot machine",
	 ["Obj2F", "Obj30", "Obj31", "Obj32", "Obj33", "Obj34", "Obj35", "Obj36", "Obj4A", "Obj4C", "Obj4E", "Obj70",
	  "CC_", "Obj_OscLoad_CC", "InitChargeSprng", "InitSlotReels", "GetPlrSpdAngle", "GetAngleToPlr",
	  "CalcBumpSpd"],
	 []),
	("zone_aquatic_relix", "Aquatic Relix's objects: platforms above and under water, pillars, the springboard",
	 ["Obj3D", "Obj3E", "Obj3F", "Obj42", "Obj43", "Obj44", "Obj45", "Obj46", "Obj47", "Obj48", "Obj49", "AR_"], []),
	("zone_sky_chase", "Sky Chase: Tails's plane and its scenes, and the rings of the sky",
	 ["Obj67", "TlsPln_", "LoadTailsPlane", "ShowPlnPropeller", "TailsCutscn", "TailsCut_", "DoYLimit240"], []),
	("zone_aerobase", "Aerobase's objects: propeller platforms, the speed booster, fans, boxes, the rocket's flame",
	 ["Obj69", "Obj6A", "Obj6B", "Obj6C", "Obj6D", "Obj71", "Obj72", "Obj73", "Obj74", "Obj76", "Obj77", "Obj78",
	  "Obj79", "AB_", "ABPropPlfrm_", "ABBox_", "ClrABDelays", "ShowABSpeedBst", "Obj_OscLoad_AB"], []),
	("zone_gigantic_angel", "Gigantic Angel's objects: crushers, arrows, platforms and switches, lava, the corkscrew",
	 ["Obj50", "Obj51", "Obj52", "Obj53", "Obj54", "Obj55", "Obj56", "Obj57", "Obj58", "Obj59", "Obj5A", "Obj5B",
	  "Obj5C", "Obj5D", "Obj5E", "Obj5F", "Obj60", "Obj61", "Obj7A", "Obj79_SubLoad", "Obj79_Wait", "Obj79_Delay",
	  "PlfmPiece_", "GA_", "GAPlat_Draw", "DoCrusherSprite", "ShowCorkscrFrame", "GA2_Cutscene", "GA2Cutscn_"], []),
	("zone_chaotic_space", "Last Utopia's opening and Chaotic Space: the level, its scenes and its rings",
	 ["LUIntro_", "LvlCS_", "LoadLevelCS", "LoadCS_TileMap", "CS_Ring", "CSRingCnt"], []),
	# ---- the bosses ----
	("bosses", "the bosses' engine, and the bosses of Neo South Island, Secret Plant and Cosmic Casino",
	 ["Boss_", "BossObj", "BossEscape", "BossExplode", "BossPal", "LoadBoss", "UpdBossTileMap", "DrawBossTileMap",
	  "ClrBossTileMap", "InitBossPlane", "DoBossCam_", "CopyCamLimits", "ChkObjInCamX", "NegIfFaceLeft",
	  "PlrKnockAway", "SetDebrisShape", "Opts_BossHitCnt", "SetBossHits", "AddScore1000", "Eggface_", "Boss0",
	  "boss0", "Boss1", "Boss2"],
	 [(0x3A0614, 0x3A0B00)]),
	("boss_knuckles", "Aquatic Relix's boss, Knuckles, and his cutscenes (the emerald, Sonic punched)",
	 ["Boss3", "Knux", "objKnuckles", "LoadKnuxPalette"], []),
	("boss_silver_sonic", "Aerobase's boss, Silver Sonic", ["Boss4"], []),
	("boss_gigantic_angel", "Gigantic Angel's boss, and Eggman at its trigger", ["Boss5"], []),
	("boss_last_utopia", "Last Utopia's boss, its scripts, and Eggman's escape after it",
	 ["Boss6", "LoadBoss6", "DoBoss6"], []),
	("boss_chaotic_space", "Chaotic Space's boss", ["b7_"], []),
	# ---- the special stage ----
	("special_stage", "the special stage: its flow, the scripts of the tube and its objects, the tube's tiles",
	 ["SpcStg", "SSTube", "stc0", "ssc0", "DoSpcStgScript", "LoadSpcStage", "GoingToSpcStage", "SetSpcStageWarp",
	  "ClrTileMapReqs", "CopyReqTile", "CopyScr1Buf", "CopyScr2Buf", "DoSSTubeScript"], []),
	("special_stage_objects", "the special stage's objects, and Sonic in the tube",
	 ["SpcStgSonic", "SpcStgPlrShadow", "SpcStg_Object", "ssobj", "SSSonic", "SSShadow", "SSLostRing", "SSRingCnt",
	  "SubSSRings", "SSGetScrPos", "SSProjectPos"], []),
	("special_stage_messages", "the special stage's messages, checkpoints and results screen",
	 ["SSMsg_", "SSLtr_", "SSRes_", "SSChkpt_", "DoSSCheckpoint", "SSClrMsg"], []),
	# ---- the screens and menus ----
	("title", "the title screen and its animation, the title menu and the press start prompt",
	 ["Title", "ts_", "ShowPressA_Text", "SwitchToTitle", "DoTitleLogoWait", "LoadTitle", "ShowTitleAnim",
	  "ChkCanContinue",
	  "SetUnreadFlag"], []),
	("title_cards", "the acts' title cards, and the act clear: its screen for each game mode and its tally",
	 ["TCard", "TitleCard_", "ShowTitleCard", "LoadTitleCard", "LoadTCard_PTS", "GetTCardTileMap", "TallySnd_",
	  "ActClr_", "StartActClear", "Need50_"], []),
	("options", "the options screen, its values, the data reset and the yes or no questions",
	 ["OptScr_", "ShowVal_", "MenuFlash_", "DataRst_", "YesNo_", "AddYesNoMenu"], []),
	("debug", "the debug menu, its level select and options, the direct menu and the hit boxes drawn",
	 ["dbm_", "DbgOpt_", "DbgScr_", "Opt_", "GetDbg_", "DrawAtkBox", "DrawBodyBox", "DrawHitBoxes", "ShowDbgMenu",
	  "LoadDebugMenu", "DebugMenu", "ShowLvlSelMenu", "ShowDebugOption", "ShowDirectMenu", "DrawSSSelMenu",
	  "SwapPalRedBlue",
	  "DbgPalRot"], []),
	("rooms", "the rooms: the managers that run the menus and screens, the room select, the act menus",
	 ["r01_", "r02_", "r04_", "r05_", "r08_", "r09_", "r0A_", "r0B_", "r0D_", "r0E_", "r11_", "r12_", "r17_", "r18_",
	  "r1B_", "r1C_", "r1E_", "r1F_", "r20_", "r21_", "r22_", "r23_", "r24_", "r25_", "r26_", "r27_", "r28_",
	  "r29_", "r2A_", "r2B_", "RoomMenu_", "DoRoomJump", "ShowGoToRoom", "GoRoom_", "DoRoomSelection", "ActMenu",
	  "TrialRoom_", "TrialShortcut", "RunScreens", "DoDelayedBGM",
	  "RoomSkipEmpty", "StartScreenSig"], []),
	("time_trial", "the time trial: the act select, the act's details and ranks, the act cleared and the shortcut",
	 ["ActSel_", "r06_", "r07_", "TimeTr_", "TrZoneTxt_", "TrClr_", "TrlShct_", "ShowRankText", "GetLastTrialAct"],
	 []),
	("best_times", "the best times and the top 5 screens, their rank marks, and the top 5 sent over the link",
	 ["r0C_", "r0F_", "GoalMark", "BestMark", "StepRankMarkAni", "Top5Mark", "StepTop5MarkAni", "Top5Upd_",
	  "Top5_KeepRanks"], []),
	("name_entry", "the name entry of the time trial's records", ["NameEnt_"], []),
	("duel", "the duel mode: its act select, the ring duel, the duel's start and results, the rival",
	 ["r03_", "r19_", "RngDuel_", "InitDuel_", "Game_Duel", "ChkDuelRings", "GetDuelRingGoal", "GetDuelResult",
	  "DoDuelLink", "InitDuelMode", "ShowDuelHUD", "GetPlr2Pos", "GetRings_OthPlr", "IsDuelGameMode",
	  "ShowRingSprite"], []),
	("puzzle", "the puzzle: its board and parts, the parts held, the puzzle room and the pictures' viewer",
	 ["Puzzle", "PuzHeld", "PuzzView_", "r1D_", "InitPuzzleMem", "GetPuzSlotPart", "CheckPuzzlePart",
	  "SetPuzzlePart", "StockPuzPart", "KeepGotPuzParts", "GetFreePuzSlot", "GetDonePuzzles", "GetPuzzleMask",
	  "ChkPuzBoardDone", "PuzPartByLang", "GetBoardPic", "GetPuzzleOpts", "ShowPuzzleGame"], []),
	("continue", "the continue screen and the level select of a continued game",
	 ["ContScr_", "ContSel_", "ShowContinueScr", "ShowContLvlSel"], []),
	("sound_test", "the sound test", ["SndTest_", "ShowSoundTest", "SoundTest_Main", "SndTst_"], []),
	("endings", "the endings, the credits, the all clear screen and the scene before Chaotic Space",
	 ["BadEnd", "GoodEnd", "End1_", "End2_", "EndPic_", "Credits_", "DoCredits", "GetMore_", "DoBadEnding",
	  "DoGoodEnding", "AllClear_", "CSIntro_",
	  "CSIntroCftNop", "CSIntroNop", "CreditsPostNop", "CreditsPreNop", "EndPicsNop", "GetMoreNop"], []),
]


def _tables():
	prefixes, ranges, descriptions = {}, [], {DEFAULT: "the functions no theme claims (tools/program_files.py)"}
	for path, description, names, stretches in THEMES:
		if path in descriptions:
			raise SystemExit(f"program_files.py: two themes named {path}")
		descriptions[path] = description
		for prefix in names:
			if prefix in prefixes:
				raise SystemExit(f"program_files.py: the prefix {prefix} is {prefixes[prefix]}'s and {path}'s")
			prefixes[prefix] = path
		ranges += [(first, end, path) for first, end in stretches]
	ranges.sort()
	for (_, end, one), (first, _, other) in zip(ranges, ranges[1:]):
		if first < end:
			raise SystemExit(f"program_files.py: the ranges of {one} and {other} overlap at {first:06X}")
	return prefixes, ranges, descriptions


def themes(entries, names):
	"""{entry: (file, how)}: the file each function goes to (without .c) and which rule said it ('name', 'address',
	'before' or 'default'), for the functions at 'entries' with the C names 'names' ({entry: name})."""
	prefixes, ranges, _ = _tables()
	starts = [first for first, _, _ in ranges]
	found = {}
	before = DEFAULT
	for entry in sorted(entries):
		name = names[entry]
		claim = max((prefix for prefix in prefixes if name.startswith(prefix)), key=len, default=None)
		index = bisect.bisect_right(starts, entry) - 1
		if claim is not None:
			found[entry] = (prefixes[claim], "name")
		elif index >= 0 and entry < ranges[index][1]:
			found[entry] = (ranges[index][2], "address")
		elif UNNAMED.match(name):
			found[entry] = (before, "before")
		else:
			found[entry] = (DEFAULT, "default")
		before = found[entry][0]
	return found


def placed(entries, names):
	"""themes(), with the functions that are only hardware in the Pocket's side's files (tools/hardware.py's JOBS):
	where a function's code is, and not what it is about."""
	return {entry: (JOBS[names[entry]], "job") if names[entry] in JOBS else found
	        for entry, found in themes(entries, names).items()}


def source_files(entries, names):
	"""[(path without .c, description, entries)], as the core's decompile.source_files gives them (for its
	write_sources and grouped_prototypes): each theme's functions in the order of their addresses, the files in the
	order of their names."""
	descriptions = {**_tables()[2], **POCKET_FILES}
	groups = {}
	for entry, (path, _) in sorted(placed(entries, names).items()):
		groups.setdefault(path, []).append(entry)
	return [(path, descriptions[path], groups[path]) for path in sorted(groups)]


def is_program_source(path):
	"""True for a .c file of the program's functions in the decompiled C's folder (every .c there but table.c and its
	calls of the routines, table_calls.c)."""
	return path.name.endswith(".c") and path.name not in ("table.c", "table_calls.c")
