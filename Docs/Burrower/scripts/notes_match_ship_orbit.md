# Ship circling in a match: what relies on the "no ship-borne targets in a match" rule (2026-11-29, read-only survey)

## 1. The rule and everything that depends on it
The rule lives in one spot: `Source/Aura/Private/Burrower/BurrowerCharacter.cpp:637`
`if (UMyTeamLibrary::IsMatchActive(Pawn) && UAirshipSubsystem::IsShipBorne(Pawn)) return false;` (inside IsLivingTarget, :626).

These call sites all inherit it:
- `BurrowerCharacter.cpp:691` FindNearestLivingPlayer (combat interface required). Ship-borne players are never picked.
- `BurrowerCharacter.cpp:733` the 1 s auto-retarget in Tick. A target who boards is dropped and the Burrower retargets.
- `BurrowerCharacter.cpp:793` UpdateFollow. No target means no input and the Burrower brakes, so the orbit/ship mode never runs in a match.
- `BurrowerSpawnSubsystem.cpp:235` per-player tracking (`LivingPawn`). Aboard counts as "no pawn": no spawn, the countdown holds, and Entry.Pawn is not updated or retargeted. Boarding never registers as a "new pawn" either. The ship pawn (pilot) would become a new pawn when the flag is on, which triggers a retarget plus the respawn grace.
- `BurrowerSpawnSubsystem.cpp:453` SpawnNow (console `Aura.Burrower.SpawnNow`). It skips ship-borne players.
- Comments that would go stale: `BurrowerSpawnSubsystem.h:27`, `BurrowerCharacter.h:92-96`, `BurrowerCharacter.cpp:633-636`, `AirshipSubsystem.h:68` ("the Burrower ... skip it"), `Docs/Airship/CPP_NOTES.md:1222,1398`, `Docs/Airship/round2/SPEC_B.md:62,1284,1675,1768,2144`.

Match and airship C++ never calls into the Burrower for this. The `IsShipBorne` uses in `MyGameMode.cpp:2744` (fall death) and `MyHexPathSpawner.cpp:291` (path growth only on foot in a match) are separate rules. One indirect link: with path growth on foot only, lane ships wait at the cruise end, so a Burrower circling a ship would hold near the path end. No match code assumes the Burrower ignores ship-borne players, and nothing would break in C++.

## 2. Where a flag would go
- `Source/Aura/Public/Burrower/BurrowerSettings.h`, next to `bOnlyCombatPawns` (:78-80):
  `UPROPERTY(Config, EditAnywhere, Category = "Spawning") bool bTargetShipBorneInMatch = false;`
- Read it in one place, `BurrowerCharacter.cpp:637`:
  `if (UMyTeamLibrary::IsMatchActive(Pawn) && UAirshipSubsystem::IsShipBorne(Pawn) && !GetDefault<UBurrowerSettings>()->bTargetShipBorneInMatch) return false;`
  All five callers follow without further edits. Optional: if only the spawn side should differ, add a parameter to IsLivingTarget instead, but that isn't needed for "circle ships in matches".
- To consider: the lane ships fly about 225 m out (comment :634). With the flag on, the Burrower carves through platforms on its way to them. That is the reason the rule exists.

## 3. Airship harness checks that rely on the old rule
- `Docs/Airship/scripts/ue/as_74_pie_match.py:42` (doc) and `:121` (schedule) cover T5.2_burrower. The check is at `:1076-1102`: in a match, after the player boards, every Burrower target must be None (`:1100` `all(t is None for t in tg)`) and SpawnNow must spawn no new one (`n1 <= n0`). This check FAILS when the flag is on. It needs to be gated on the flag, or inverted so the target stays the ship or the pawn.
- SPEC_B T5.2 row: `Docs/Airship/round2/SPEC_B.md:1768`.
- Logged results: `_AirshipWork_logs/scratch/r2b/mock7x/Saved/Match/b74_main/b74_result.json` (key "T5.2_burrower", from a mock run).
- `as_60_pie_mp_round2.py` and `as_62_pie_swarm.py` (plus copies in `_AirshipWork_logs/scratch/r2/mp_fix/`) mention Burrowers only to turn `bEnabled` off, so they have no dependency on the rule. No other harness checks it.
