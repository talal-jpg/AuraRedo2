<!-- claude-projects-attribution: {"github_login":"talal-jpg"} -->
_Requested by **Talal** · [project thread](https://claude.ai/code/project/chan_01Spzu5fNbYB2wfTMSDFqGLc?thread=cmsg_01Spzu5fNbYB2wfTMSDFqGLcFQHnUwAEGsVSV9nm9CRX8s)_

## Summary

Airship round 3: the drivable ship is no longer low poly. Your ask was "keep the general shape of the ship but have the
same level of details as the burrower ... but take the type and shape of details from the reference image 1." What
changes for players:

- **Same shape, much more detail.** Every zone has dense plates, bays, hatches, pipes, rivet dots and thin navy plate
  lines, at zone 1 density. Up close the ship has 238,430 skinned triangles (round 2: 104,730) plus 258,238 in the hull
  details, which are one Nanite mesh. It has 3 LODs, switching at 30 m and 80 m.
- **Yellow and rust.** Golden yellow hull, brick rust, beige deck, charcoal metal and orange fan housings. The colours
  were tuned in StartupMap against your approved renders.
- **Stairs** from the main deck up to the turret deck with the two machine guns: two flights and a landing. You can
  walk them parked or in flight, and so can a friend in a two-player game.
- **Open fan backs.** From behind you see the stator, hub and blades. The fan collision did not change.
- **Your answers "1. yes, 2. yes, 3. make them steel":** the keel block is rust, the fan blades have a collar ring and
  tip caps, and the stair hand rails are light steel.
- **Cannons, helm and turrets** are recoloured like the renders.
- **Clean outlines only.** Thin navy plate lines and no comic ink. The outline around round parts (fans, pods, hull) is
  on. The thin hand rails and pipes get none, because there it came out dashed. One switch turns all outlines off.

Controls, health, guns and collision are as before, apart from 16 new stair boxes. There is no C++ change.

## How to see it

- Open StartupMap and press Play. Get onto team 0's ship, or type `Aura.Airship.Board 0` to take its helm.
- From the helm, walk forward along the main deck about 10 m to the stairs. They lead to the turret deck.
- Daylight: `/Game/Assets/MyShip/Drivable/Maps/L_AirshipTest`. In any map, `Aura.Airship.Spawn` puts a ship in front of
  you.
- Two players: Play As Listen Server with 2 players.
- The captures are in `Docs/Airship/round3/media/ue/`. Start with `r3ue_fix_vs_renders.jpg` (the game next to the
  approved renders), `r3ue_fix_keel_low.jpg` and `r3ue_fix_silhouette_rails_pipes_ab.jpg`.

## Test results

All runs were PIE in the airship clone, following the lean rule: one solo run and one two-player run, with re-runs of
only the checks that failed. No threshold was changed.

- **Asset scripts:** as_93, the read-only check of everything, **PASS 52, FAIL 0, WARN 0**. It also confirms that your
  own assets (M_Airship, SM_Airship, the comic textures, M_AirshipDrivable, M_AirshipProps, CR_Airship, ABP_Airship,
  IMC_Airship) are unchanged. The import scripts: as_90 PASS 30, as_91 PASS 31 with 1 expected WARN, as_91b PASS 10,
  as_91c PASS 11, as_92 PASS 12, none with a FAIL.
- **Solo (as_95, standalone): 38 PASS, 0 FAIL, 4 INFO.**
  - Everything from round 2 still works: cannons, turrets (fire, heat, overheat, hits on ship 2), traces and test
    bullets on the hull, a turret and the player, the helm, and walking on the planks.
  - Stairs, parked and in flight: the player walks up and down with their own move input, on the floor every frame. Jumping on a ramp,
    the hand rails and the guard rails all work.
  - Fan backs: lines from behind hit the fan's collision box at its face, and bullets from behind do damage.
- **Two players (as_96, listen server): 20 PASS, 1 FAIL (accepted), 3 INFO.**
  - The client sees the same ship, with the same collision, as the host.
  - The client walks the stairs while the host flies at 30-49 m/s, and rides both decks through two 90 degree turns.
  - The client mans a cannon and a turret and fires both. Damage to the client's ship shows on both machines.
  - The FAIL: walking down at 48 m/s the server made one movement correction of 1.763 cm. UE's default limit is
    1.73 cm. Nothing shows on screen. Accepted, no change.
  - This session ran before the fixes below and was not repeated.
- **Fixes after the first runs:**
  - A 10.9 cm lip at the top of the stairs made the player pop up in one frame. The collision box now starts where the
    ramp meets the deck, and the Blender generator writes the same numbers. The largest step per frame is now the
    ramp's own 14.6 cm (limit 22.5).
  - The outline dashed along the thin hand rails and pipes. The material now skips them, and any part only a few pixels
    across.
  - 16 palette colours were tuned in two measured rounds in StartupMap. The average colour error to the renders fell
    from 16.1 to 3.8, and in daylight from 18.0 to 10.8.
  - The hull details no longer write distance fields (saves up to 0.5 ms with Lumen).
- Full results, every check and the knobs: `Docs/Airship/round3/RESULTS_R3.md`. The runbook to run it all again:
  `Docs/Airship/round3/EDITOR_STAGE_R3.md`.

## Performance

GPU ms per frame in the editor, L_AirshipTest, medians. The flying rows are compared with the parked round 2 numbers.
The Lumen column is the final state (hull-detail distance fields off), except the 1-ship chase view, which was measured
with them on.

| View | Round 2 ship | Round 3 ship | Change | Round 3, Lumen GI on |
|---|---|---|---|---|
| Chase camera 65 m, 1 ship | 18.09 | 18.96 | +4.8 % | 20.50 |
| Chase camera 65 m, 4 ships | 18.72 | 19.99 | +6.8 % | 21.50 |
| On the deck, 1 ship | 15.57 | 17.32 | +11.2 % | 18.66 |
| On the deck, 4 ships | 16.37 | 19.10 | +16.7 % | 20.35 |
| Flying, chase camera, 1 ship | 18.09 | 18.61 | +2.9 % | not measured |
| Flying, 4 ships | 18.72 | 19.78 | +5.7 % | not measured |

- The chase views stay under 10 %. On the deck it is +11 % alone and +17 % with 4 ships, mostly from shadows. Options
  are listed in RESULTS_R3.md section 5; none was taken yet.
- The game thread grew by 1.7 to 2.1 ms in the editor. Most of that is the editor's own UI tick, not the ship. The
  ship's own share is about 0.25 ms per ship.
- Lumen: the game's settings allow Lumen GI only at GI quality High. Your saved settings are at quality 1, so today you
  play without it and the "Round 3 ship" column is what you get. With GI High, Lumen adds 1.3 to 1.7 ms and the ship
  looks lighter.
- Textures: about 80 MiB, shared by all ships.

## Knobs

- All look values are live parameters on `Content/Assets/MyShip/Drivable/Materials/MI_AirshipR3_Look`. A change shows
  at once on every ship, also in PIE.
  - Look: `LitMix` 0.35, `ShadeLift` 0.95, `LiftSat` 1.4, `LiftLock` 1.
  - Outlines: `HasSilhouette` on (the one switch), `SilWidthPx` 1.4, `SilSkipMask` 896 (palette slots 7 steel,
    8 copper and 9 brass get no outline), `SilThinStart` / `SilThinEnd` 0.35 / 0.6 (no outline on very thin parts).
  - Plate lines: `InkPxNear` 2.2 px, `InkPxFar` 1.2 px, `InkColor` #1C2230. Comic ink: `HasComic` off and
    `ComicAmount` 0 on `MI_AirshipR3_Hull`.
  - Colours: the 24 palette slots `Pal_00_paint_yellow` to `Pal_23_spare_23` (linear RGB). The table with every value is
    in RESULTS_R3.md section 6.4.
- To keep a change through a re-run of the import scripts, also put it into `as_90_r3_textures_material.py`
  (`AS90_PALETTE_TUNED`, `AS90_LOOK_DEFAULT`, `AS90_SIL_SKIP_SLOTS`, `AS90_SILHOUETTE`).
- Hull-detail distance fields: off on the `HullDetail` component of `BP_AirshipPawn` (script knob `AS91B_AFFECT_DF`).

## Not tested / open

- **Not tested:**
  - Shimmer and LOD pops in motion. Every capture is a still, because a window grab takes 7-8 s. Please watch two
    ships passing at 80-120 m.
  - Far ships at 200-300 m (the flight reached 130 m).
  - Two players after the fixes, with 100 ms lag, a late join, or the client firing at the host's ship.
  - The look with Lumen GI on (measured, not tuned), a packaged build, and an in-game side-by-side with the Burrower.
- **Open:**
  - Frame time on the deck with 4 ships is over the 10 % line.
  - A few colours are still a little off: paint_yellow, brass and copper in StartupMap; in daylight the rust leans a
    touch pink and the untuned ochre is very saturated.
  - A faint broken ink line runs along the rust stair stringers up close.
  - Two questions for you: keep the outlines as they are (none on rails and pipes) or turn them off everywhere? And do
    you play with GI quality High (Lumen)? If so, the colours can be re-tuned for it.

## Content and files changed

**Content assets** (all in `Content/Assets/MyShip/Drivable/`):

- Changed: `SK_Airship` (3 LODs, the new material slots), `PA_Airship` (16 stair boxes on the Hull body),
  `BP_AirshipPawn` (new `HullDetail` component, no collision, no distance fields), `Turret/SM_AirshipTurret_Base`,
  `Turret/SM_AirshipTurret_Gun` (recoloured).
- New: `SM_AirshipR3_HullDetail` (the Nanite hull details); `Materials/M_AirshipR3`, `MI_AirshipR3_Look`,
  `MI_AirshipR3_Hull`, `MI_AirshipR3_Moving`, `MI_AirshipR3_HullDetail`, `MI_AirshipR3_Props`;
  `Textures/T_AirshipR3_HullInk`, `T_AirshipR3_DetailInk_H`, `T_AirshipR3_DetailInk_M`, `T_AirshipR3_PropsInk`,
  `T_AirshipR3_HullComicMask`.
- No map, no C++, no Config file, and none of your assets changed.

**Large files (Git LFS):**

- In the editor-stage commit: the Content assets above, about 188 MB. `SK_Airship.uasset` alone is 160 MB (round 2:
  26 MB), `SM_AirshipR3_HullDetail.uasset` 15 MB, the 5 textures 12 MB. Plus 37 captures in
  `Docs/Airship/round3/media/ue/`, 8.5 MB.
- In commit 79701e4 (round 3 Blender and export, already on this branch): 8 FBX files in `SourceArt/Airship/r3/`
  (48 MB), the 5 ink PNG files in `SourceArt/Airship/textures/r3/` (11.5 MB), and 406 renders and sheets under
  `Docs/Airship/round3/media/` (101 MB).
- Every later re-save of `SK_Airship` adds another 160 MB object. Please check the repo's LFS quota before merging.

**Scripts and docs:**

- Unreal scripts: `Docs/Airship/scripts/ue/as_90` to `as_96` and `as_9x_r3lib.py`. The PIE runners:
  `Docs/Airship/scripts/harness/run_r3_pie_solo.sh`, `run_as95_insession.sh` and `run_r3_pie_mp.sh`.
- The stairs lip fix in the Blender generator: `SourceArt/Airship/scripts/detail_z7_stairs.py` and
  `detail_assemble.py`, and `Docs/Airship/round3/stairs_collision.json`.
- Docs: `RESULTS_R3.md`, `EDITOR_STAGE_R3.md`, `EXPORT_R3.md` (sections 15.9 and 15.10), `ZONE_7.md`, `FULL.md`,
  `Docs/Airship/HOW_TO_FLY.md` (the forward deck now has stairs), and the result files `r3_perf.json`, `r3_pie_solo.json` and `r3_pie_mp.json`.

## Notes

- **Base:** redo3 f25622e (PR #20 and PR #21). Commit 79701e4 (the round 3 Blender detail pass and the export) rides
  along. It holds docs, Blender scripts, the FBX and PNG inputs and the media; it has no game impact on its own.
- **Your local files are not touched.** Nothing in your working tree was written. Your uncommitted files (StartupMap,
  DefaultEngine.ini, BP_MyCharMech, the GA and GE assets, MyHexPlatform.h, BurrowerSettings.h and the others) are not
  in this PR.
- **Your local Lumen setting:** your uncommitted DefaultEngine.ini has `r.DynamicGlobalIlluminationMethod=1`. It is left
  as it is; redo3 and this branch have 0. With your saved GI quality of 1, Lumen GI does not run either way.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
