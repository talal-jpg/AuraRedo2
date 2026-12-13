# Burrower C++: notes for the editor session

Clone: `/home/claude/AuraRedo2`, branch `claude/project-thread-78otz4` (not committed). Nothing was compiled: no
Unreal Engine or engine headers in the container. Engine APIs used are old, stable ones. Where I relied on memory,
the API is listed under "Unsure" below.

## Files

New:
* `Source/Aura/Public/Burrower/BurrowerSettings.h`. Header only, like the project's other UDeveloperSettings
  (MyHexBridgeSettings, MyHexMinimapSettings have no .cpp).
* `Source/Aura/Public/Burrower/BurrowerCharacter.h` + `Source/Aura/Private/Burrower/BurrowerCharacter.cpp`
* `Source/Aura/Public/Burrower/BurrowerAnimInstance.h` + `Source/Aura/Private/Burrower/BurrowerAnimInstance.cpp`
* `Source/Aura/Public/Burrower/BurrowerSpawnSubsystem.h` + `Source/Aura/Private/Burrower/BurrowerSpawnSubsystem.cpp`
* No `ABurrowerAIController`. A plain `AAIController` possesses the Burrower, and the steering lives in the character.

Changed:
* `Source/Aura/Public/Actors/MyHexPlatform.h` / `Private/Actors/MyHexPlatform.cpp`:
  * public `int32 ActivateTilesInWorldBox(const FTransform& BoxToWorld, const FVector& BoxExtent)` and
    `bool CouldWorldBoxTouchTiles(...) const`
  * private `FBox TilesLocalBounds` (filled in `BuildTileInfos`, 2 lines)
  * a new section after `IsTileCollapsed`: namespace `HexBoxTest`, the exact hex-prism vs oriented-box SAT test.
  * This is hex_api.md section 6, copied as written. It goes through `ActivateHex`, so replication, props, bridges
    and the minimap all keep working. It does nothing before `bBridgesReady`.
* `Source/Aura/Aura.Build.cs`: `PrivateDependencyModuleNames += "AIModule"` (for `AAIController`). ControlRig is not
  needed: the C++ never touches the rig.
* `Aura.uproject`: `{"Name": "ControlRigPhysics", "Enabled": true}` right after ControlRigDynamics.

## Design (what the code does)

### UBurrowerSettings
* Project Settings > Game > Burrower. Saved to `DefaultGame.ini [/Script/Aura.BurrowerSettings]`.
* Settings: `bEnabled`, `BurrowerClass` (soft class), `AllowedMaps` (empty = every map), `FirstSpawnDelay` 10 s,
  `SpawnInterval` 30 s, `PlayerRespawnGrace` 5 s, `SpawnDistanceBehind` 3000 cm, `SpawnHeightOffset` -150 cm,
  `MinSpeedForVelocityDirection` 150 cm/s, `MaxAlivePerPlayer` 1, `bRespawnAfterDeath`, `DespawnDistance` 0 (never),
  `bOnlyCombatPawns` (only pawns with IMyCombatInterface, so menu/spectator pawns get no Burrower), `PollInterval` 0.25 s.

### UBurrowerSpawnSubsystem (UWorldSubsystem, Game + PIE worlds)
* Runs only on a listen server or standalone (OnWorldBeginPlay returns on `NM_Client` and, with a warning, on
  `NM_DedicatedServer`: there the health bar widget component creates no widget and `AMyEnemyChar::BeginPlay`
  dereferences it). It async-loads BurrowerClass and polls on a looping timer.
* Spawns (auto and SpawnNow) only where the GameMode is an `AMyGameMode` with `DA_MyEnemyCharacterClassInfo` set
  (`HasEnemyClassInfo`, one warning otherwise). The kill path dereferences it without a check.
* Polling, not delegates: every PollInterval it walks `GameState->PlayerArray`, with entries keyed by a weak
  APlayerState (the PlayerState survives respawns).
* Per entry:
  * The last living pawn. A new one counts as a respawn: the countdown becomes at least PlayerRespawnGrace, and the
    Burrowers are retargeted.
  * The living Burrowers (weak pointers).
  * A countdown, and a death count.
* Each poll, a Burrower that is dead or gone is dropped and the countdown re-arms to at least SpawnInterval. A
  Burrower beyond DespawnDistance is destroyed and re-armed the same way. Aboard a living ship (fourth re-review,
  2026-11-29, `BurrowerSpawnPrivate::IsBeyondDespawnDistance`) it is measured from the ship circle's centre (hull centre
  + `ShipOrbitHeightOffset`), against `DespawnDistance + (ship spawn distance - SpawnDistanceBehind)`. From the pawn,
  the ship spawn below is about 51.5 m from a pilot's hull centre and about 77 m from a bow gunner, so a
  DespawnDistance under that (50 m, say, well above SpawnDistanceBehind) removed every ship-borne spawn at the next
  poll and re-armed SpawnInterval, forever. Now a value above SpawnDistanceBehind keeps a parked ship's spawn as it
  keeps an on-foot one (with the default heights, where the ship spawn is level with the circle). Behind a moving ship
  a fresh Burrower starts at rest and falls back about v^2 / (2 x ShipChaseAcceleration) before it catches up: 10 m at
  40 m/s, 16 m at 50 m/s, 35 m at 75 m/s, so DespawnDistance needs that much more room there (review of 67ba819; no
  code change). The default 0 never checks.
* The others get `SetTargetPlayer(livingPawn or null)`. With a null target the Burrower brakes and waits.
* The countdown runs only while the player has a living pawn, there is room under MaxAlivePerPlayer, and
  (bRespawnAfterDeath or nothing died yet). At 0 it spawns and resets to SpawnInterval. If the class is unset or not
  loaded, it retries after 1 s and logs one warning.
* Players who leave have their living Burrowers destroyed.
* Spawn location: `pawn location + behind * SpawnDistanceBehind + (0, 0, SpawnHeightOffset)`.
  * behind = against the horizontal velocity above MinSpeedForVelocityDirection, otherwise against the horizontal
    facing.
  * The Burrower spawns facing the player (yaw only).
  * `SpawnActorDeferred` with `AlwaysSpawn`, then `MarkSpawnedBySubsystem()` + `SetTargetPlayer()` before
    `FinishSpawning`.
* Ship-borne spawn (2026-11-29): a gunner's velocity is 0 and a deck rider's leaves out the ship's motion, so behind
  him could be inside the hull or ahead of the bow. When `UAirshipSubsystem::FindShipCarrying(pawn)` is a valid ship
  that isn't `IsAirshipDead()` (a pilot's pawn is the ship itself, which it returns) and `GetShipHullCircle` works,
  behind = `GetBehindDirection(Ship, MinSpeedForVelocityDirection)` (the hull is the simulating root: its velocity,
  else its bow), from the hull centre at `max(half diagonal + ShipOrbitMargin + OrbitCaptureMargin,
  SpawnDistanceBehind)` (about 51.5 m, just outside the capture ring), height `+ ShipOrbitHeightOffset +
  SpawnHeightOffset - FollowHeightOffset` (the ship circle's plane with the defaults, as a player spawn is level with
  his circle). Those four are protected on ABurrowerCharacter, so the spawner reads them on BurrowerClass's CDO
  (`GetDefault<ABurrowerCharacter>(Class)`) through public getters the compiler checks (fourth re-review; before, a
  by-name reflection lookup that read 0 with a warning on every spawn after a rename):
  `GetShipCaptureRadius(HullHalfDiagonal)` (half diagonal + `ShipOrbitMargin` + `OrbitCaptureMargin`, each margin at
  least 0), `GetShipOrbitHeightOffset()`, `GetFollowHeightOffset()`. `BurrowerSpawnPrivate::FindShipSpawn` (ship,
  circle centre, distance) is shared by the spawn and the despawn check. Behind is against the hull's velocity above
  MinSpeedForVelocityDirection, so a ship going astern (reverse, or the ASTERN order notch, up to 12 m/s) gets it
  ahead of its bow: behind its motion, never inside the hull. A dead or hull-less ship takes the player path. The
  spawn log line ends with the mode (`player, ...` or `ship <name>, ...`).
* Console commands (not in shipping):
  * `Aura.Burrower.SpawnNow [PlayerIndex]` ignores the countdowns, bEnabled and MaxAlivePerPlayer.
  * `Aura.Burrower.KillAll` calls `Die()` on every living Burrower: the normal death path, no XP.
  * Both work only in the server's world (the listen-server window).

### ABurrowerCharacter : AMyEnemyChar (user decision)
* Ctor:
  * `CharacterClass = Warrior`, `CharacterLevel = 1`, `LifeSpan = 10`.
  * `bAlwaysRelevant = true` (only a few exist; this avoids any net-cull issue with a 20 m flyer).
  * `AutoPossessAI = PlacedInWorldOrSpawned`, `AIControllerClass = AAIController`.
  * `bUseControllerRotation* = false`.
  * CMC: DefaultLandMovementMode Flying, MaxFlySpeed 1400, MaxAcceleration 4000, BrakingDecelerationFlying 2000,
    GravityScale 0, no orient-to-movement.
* Capsule (actor location) on the head body of the physics asset (mesh (830, 0, 187)):
  * radius 160, half height 190
  * QueryOnly, object type Pawn, **ignores every channel**, no overlap events. So it flies through the tiles it cuts,
    players, and the level.
* Mesh:
  * relative location (-830, 0, -187), rotation 0 (the mesh faces +X).
  * QueryOnly, object type Pawn, ignore all, Visibility Block, WorldDynamic Overlap, PhysicsBody Overlap, overlap
    events on (per gas_patterns.md: aim traces and Electrocute/Shards use Visibility, projectiles overlap).
  * Players are not blocked by the body.
* `RotorBox` (UBoxComponent):
  * **Attached to the mesh with no socket**, at relative (977.9, 0, 180.5), the rotor centre from
    Burrower_rig_info.json. This differs from the brief ("socket/bone Rotor"), for two reasons:
    1. A server doesn't refresh the bones of a mesh it doesn't render (AlwaysTickPose), so a bone attachment goes
       stale there.
    2. The Rotor bone's local axes come from Blender, so the box extents would be on unknown axes.
  * While alive, the rig keeps the rotor at its rest place (J0_Head is not waved) and only spins it. The disc is round,
    so the box covers it.
  * Extent = RotorHalfSize (27.9, 105.8, 105.8) + RotorBoxPadding (50) on every side, applied in OnConstruction and
    BeginPlay.
  * NoCollision, no overlap events, hidden in game.
* Rotor check (server, every RotorCheckInterval = 0.05 s, from Tick; the timer keeps its remainder):
  * `TActorIterator<AMyHexPlatform>` over every platform (no physics query, so the tile collision settings don't
    matter), filtered by top/bottom, then `AMyHexPlatform::ActivateTilesInWorldBox`, which first tests the box
    against the grid's bounds and then does the exact test and the activation.
  * `bSweepRotorBox`: the box is stretched back along its X over the distance moved since the last check (jumps
    over 20 m are ignored), so fast movement can't skip a tile, and forward by the forward speed times
    max(RotorCheckInterval, DeltaTime), so a tile goes when the padded box reaches it rather than a check later.
  * `bCutTopPlatforms` / `bCutBottomPlatforms` filter the platforms.
  * CVar `Aura.Burrower.DebugRotorBox 1` draws the box on the server: green, red when it cut, yellow for the swept box.
* Follow (server Tick, `UpdateFollow`):
  * goal = target location + (0, 0, FollowHeightOffset = -150), optionally minus KeepBehindDistance along the
    target's behind direction.
  * Yaw and pitch each turn toward the goal at TurnRate (40 deg/s) at most, separately (one arc on the sphere is
    nearly all pitch for a goal behind and slightly above/below, and the pitch clamp would stall the yaw). The
    pitch goal is clamped to ±MaxPitch (25), roll 0. `SetActorRotation(heading)`, so the rotation follows the path
    (the CMC replicates it).
  * `AddMovementInput(heading, throttle)`. The throttle distance is measured from the front of the blades
    (distance to the goal minus |RotorBox centre - actor| minus RotorHalfSize.X, about 176 cm): throttle = 0 inside
    StopDistance (**0**) and ramps to 1 at SlowdownDistance (1500). So the padded box reaches past the goal and a
    player who stands still loses their tile.
  * MaxFlySpeed goes from FollowSpeed (1400) up to CatchUpSpeed (3200) between CatchUpStartDistance (3000) and
    CatchUpFullDistance (8000).
  * With no living target: no input, so the flying braking stops it.
  * Placed in a level (not spawned by the subsystem) with `bAutoTargetNearestPlayer`: it picks the nearest living
    player once a second while it has no target.
* GAS: per gas_patterns.md section 9.
  * The ASC and UMyAttributeSet come from AMyEnemyChar.
  * Server, after `Super::BeginPlay`: Primary -> Secondary -> Vital at CharacterLevel. Each comes from the per-class
    overrides (`PrimaryAttributesEffect` / `SecondaryAttributesEffect` / `VitalAttributesEffect`) or, when unset,
    from the GameMode's `DA_MyEnemyCharacterClassInfo`, with null checks.
  * Damage: the existing pipeline, unchanged.
* Health bar: AMyEnemyChar::BeginPlay dereferences the widget without a check.
  * If BP_Burrower sets no widget class, BeginPlay first sets `UMyUserWidget::StaticClass()` (empty, but no crash).
  * The component is placed at (0, 0, 400), Screen space, NoCollision.
* Death:
  * `Die()` (server) runs once only. It sets `bBurrowerDead` (replicated, for late joiners), then
    `Super::Die()` (SetLifeSpan + MulticastHandleDeath).
  * `MulticastHandleDeath_Implementation` (override only, no UFUNCTION redeclared) and `OnRep_BurrowerDead` (or
    BeginPlay when the first bunch carried it) both call `HandleBurrowerDeath()`, once per machine
    (`if (bIsDead) return`). It:
    * stops and disables movement, turns off the rotor box, hides the health bar
    * then either:
      * `bUseMeshRagdollFallback` (default **true**): mesh PhysicsOnly first, then the base
        `AMyCharBase::MulticastHandleDeath_Implementation` (SetSimulatePhysics, WorldStatic block, capsule off,
        Dissolve, bIsDead, OnDeathDelegate)
      * or (false): capsule + mesh NoCollision, Dissolve, `bIsDead = true`, broadcast. The mesh stays kinematic,
        so the Control Rig ragdoll is seen.
    * then `BP_OnBurrowerDied` (BlueprintImplementableEvent).
* `TargetPlayer` is replicated (`DOREPLIFETIME`), `GetTargetPlayer()` / `IsBurrowerDead()` are BlueprintPure.
* `bRefreshBonesOnServer` (default false): sets `VisibilityBasedAnimTickOption = AlwaysTickPoseAndRefreshBones` on
  the server, so the hit bodies follow the wave there too. It costs the rig every frame.

### UBurrowerAnimInstance (parent of ABP_Burrower)
* `NativeUpdateAnimation` (game thread) copies velocity size, dead flag, and the character's Rotor / Body Wave
  properties into a private struct. In the editor preview it uses `GetDefault<ABurrowerCharacter>()`.
* `NativeThreadSafeUpdateAnimation` integrates from the copies only.
* Public `Transient BlueprintReadOnly` properties, named exactly like the CR_Burrower variables:
  * `RotorAngleDeg` (deg, wrapped [0, 360))
  * `RotorSpinSpeed` (current deg/s; spins up at RotorSpinAcceleration, down to 0 after death)
  * `WaveTime` (**cycles**, wrapped to [0, 1); rate = BodyWaveIdleFrequency + speed(m/s) * BodyWaveCyclesPerMeter,
    capped at BodyWaveMaxFrequency). The rig's `WaveTimeToRadians` stays 2π.
  * `WaveAmplitudeDeg` and `WavePitchAmplitudeDeg`: **already speed-scaled**, from BodyWaveIdleAmplitudeFraction at
    rest to full at BodyWaveFullAmplitudeSpeed, smoothed, 0 after death. So **skip recipe Step 5.2** (the rig's
    optional speed gate).
  * `WavePhasePerJointDeg` (65)
  * `Speed` (cm/s)
  * `bIsDead`
  * `DeathTime` (**seconds since death, 0 while alive**)
* Answers to control_rig_recipe.md open questions 1 and 2: WaveTime in cycles, DeathTime in seconds since death, and
  the amplitude is already scaled by speed.

## What the editor session must create or set

1. Build. Accept the ControlRigPhysics plugin and restart.
2. Import `SourceArt/Burrower/Burrower_UE.fbx` as SK_Burrower. Create PA_Burrower as in control_rig_recipe.md Step 1.3
   (bodies on J0..J4 only, capsules, 20° constraints) and set it as the mesh's physics asset. The C++ hit collision
   and the fallback ragdoll use it as well.
3. **BP_Burrower**, parent `ABurrowerCharacter` (suggested `/Game/Assets/Enemies/Burrower/BP_Burrower`):
   * Mesh: Skeletal Mesh = SK_Burrower, Anim Class = ABP_Burrower. Keep the C++ relative location (-830, 0, -187),
     rotation 0. Check in the viewport that the head sits in the capsule.
   * RotorBox: check in the viewport that it covers the rotor disc (relative (977.9, 0, 180.5) on the mesh). Tune
     RotorHalfSize / RotorBoxPadding in Details > Burrower|Rotor. **Do not set a Parent Socket on it** (not `Rotor`,
     not `J0_Head`): it stays on the mesh with no socket, because a server that doesn't render the Burrower doesn't
     refresh its bones. Older text in control_rig_recipe.md Step 7 said otherwise; it is fixed.
   * HealthBar: Widget Class = `WBP_HealthBar` (gas_patterns gives `/Game/Level/UI/UserWidgets/Enemy/WBP_HealthBar`,
     not verified), Draw Size as on the other enemies.
   * **Leave the collision presets of the Capsule, Mesh and RotorBox as inherited.** The C++ sets them, and a
     Blueprint override wins.
   * StartupAbilities empty: no GA_HitReact, since its montage waits forever.
   * **Do not** call `InitializeEnemyAttributes` in the BP graph. The C++ already applies the attributes, and doing it
     twice stacks them.
   * Leave DissolveMaterialInstance unset: the base dissolves material slot 0 only, and the Burrower has many slots.
   * Optional: a dedicated GE for the Burrower's health (PrimaryAttributesEffect / VitalAttributesEffect overrides).
     The gun deals 1 per hit.
   * `bUseMeshRagdollFallback`: keep it true until CR_Burrower's ragdoll works, then set it false. With both, the two
     ragdolls fight over the bones.
4. **DA_CharClassInfo** (`/Game/Level/GAS/Data/DA_CharClassInfo`) must have an entry for the Burrower's
   CharacterClass (C++ default Warrior), with an XPReward curve. Otherwise `UMyBPFuncLib::GetXPRewardForCharacterClass`
   hits `checkf` on the kill. The GameMode must be an AMyGameMode with that data asset set; otherwise there is a
   null dereference on the kill (shared code).
5. **ABP_Burrower**: parent `BurrowerAnimInstance`, Control Rig node (CR_Burrower), with the pins wired to the
   properties of the same names (recipe Step 6).
6. **Project Settings > Game > Burrower**: Burrower Class = BP_Burrower. Optionally AllowedMaps = StartupMap (empty =
   every game map, including menus, if their pawns implement the combat interface).
   * This writes `[/Script/Aura.BurrowerSettings]` to DefaultGame.ini. Commit that.
7. Packaging: add `+DirectoriesToAlwaysCook=(Path="/Game/Assets/Enemies/Burrower")` (or wherever BP_Burrower lives).
   Only the config soft pointer references it, and the project cooks maps only.
8. **No sockets are needed.** The C++ does not use any bone or socket names. The rig uses `root`, `J0_Head`..`J4_Tail`,
   `Rotor` and the pipe chains.
9. (Dropped: the rotor no longer finds platforms by a physics query, so the `HexPillarsISM` collision settings
   don't matter.)

## Test

* PIE, listen server + 1 client. Run `Aura.Burrower.SpawnNow` in the server window. Then
  `Aura.Burrower.DebugRotorBox 1` to watch the cuts, and `Aura.Burrower.KillAll` for the death and ragdoll. The
  respawn comes SpawnInterval later.
* `AMyCharPlayer::DebugDieAfterBeginPlaySeconds = 3` is the C++ default. If BP_MyCharMech doesn't set it to 0, players
  die every 3 s and the spawner keeps pausing.
* Log category `LogBurrowerSpawn` (spawns, missing class) and `LogBurrower` (missing attribute effects).

## Unsure / to check while compiling

* UHT declares `MulticastHandleDeath_Implementation` virtual in AMyCharBase's generated body. That is standard for
  RPCs, so the subclass `override` should compile.
* Engine APIs used from memory. They are all long-standing, but I could not check them against 5.8 headers:
  * `UAnimInstance::NativeThreadSafeUpdateAnimation(float)`
  * the `USkinnedMeshComponent::VisibilityBasedAnimTickOption` public member
  * `UWidgetComponent::GetWidgetClass/SetWidgetClass/SetWidgetSpace`
  * `APlayerState::IsOnlyASpectator`
  * `UGameplayStatics::GetCurrentLevelName(World, true)`
  * `FStreamableManager::RequestAsyncLoad(TArray<FSoftObjectPath>)`, same call as MyHexBridgeSubsystem
  * `UWorld::GetAuthGameMode<T>`
  * `DrawDebugBox` with an FQuat.
  * `FAutoConsoleCommandWithWorldAndArgs` / `FAutoConsoleCommandWithWorld` and their delegate signatures
  * `FVector::Dist`, `FTransform::GetUnitAxis` (the latter is used in MyHexPlatform.cpp too)
* Confirmed by identical uses in the project: `FMath::FindDeltaAngleDegrees(double, double)`, `FRotator::NormalizeAxis`,
  `FMath::Fmod(float, float)`, `TActorIterator<AMyHexPlatform>` + EngineUtils.h, `World->GetAuthGameMode<AMyGameMode>()`.
* The plugin name `ControlRigPhysics` in Aura.uproject is not verified: only its `Source/ControlRigPhysics` module
  folder was staged, no .uplugin. If the editor reports a missing plugin, check the .uplugin name under Engine/Plugins.
* Velocity vs heading: the flying CMC turns the velocity toward the input through acceleration, so at CatchUpSpeed
  the body can slip sideways a little in tight turns. If it shows, raise MaxAcceleration on the CharacterMovement
  component or lower TurnRate.
* The actor pivot is the head, so a turn swings the tail (about 18 m behind) quickly. TurnRate 40 keeps it moderate.
  Simulated-proxy mesh smoothing also rotates the mesh about its own origin, not the capsule, so expect a few cm of
  head offset during smoothing on clients.
* The capsule ignores everything, so nothing can stop the Burrower and it can't push players. The mesh ignores Pawn,
  so players pass through the body. If the body should block players, set the mesh Pawn response to Block in
  BP_Burrower (it could jitter players it overtakes).
* Damage already in flight after death can still reach the corpse through a cached target, and every fatal hit pays
  XP again in `UMyAttributeSet::PostGameplayEffectExecute` (shared code, all enemies). The Burrower's Die is guarded
  and its corpse loses query collision. The real fix is one line in shared code:
  `if (IMyCombatInterface::Execute_IsDead(Props.TargetAvatarActor)) return;` before the damage block. I left it to
  the lead.
* Dedicated server: AMyEnemyChar::BeginPlay crashes for every enemy if the widget component creates no widget there
  (base class issue, not touched). The project uses listen servers. The spawner is off there; a Burrower placed in a
  level would still crash like any other enemy. The real fix is one line in the base:
  `if (HealthBar) { HealthBar->SetWidgetController(this); }`. Then the dedicated-server return in
  `UBurrowerSpawnSubsystem::OnWorldBeginPlay` can go.
* `ActivateTilesInWorldBox` collapses tiles that a running chain had reserved right away. See hex_api.md to skip them
  instead. It skips tiles that `IsTileCollapsed` (local or replicated record), so a tile whose ActivateHexLocal
  failed isn't appended to ActivatedTiles again at every check.

## Review fixes

Fixed (10 findings checked; 9 led to a change, 1 was a note only, none rejected as wrong):
1. **Shadowed `PlayerState`** in `ABurrowerCharacter::FindNearestLivingPlayer`: the loop variable is now
   `OtherPlayerState`. APawn::PlayerState is an inherited (private) member, and MSVC C4458 counts inherited ones. The
   project builds on Linux, so this matters only for a Windows build, but the rename costs nothing. No base field of
   AMyCharBase / AMyEnemyChar matches any other local, old or new.
2. **Yaw stall in UpdateFollow** (major): confirmed. For a goal behind and slightly above (forward x (-cos e, 0, sin e)
   = (0, -sin e, 0)), the arc turn was pure pitch, the clamp undid it every frame, and the Burrower flew away
   straight. Yaw and pitch now turn separately at TurnRate each (`FindDeltaAngleDegrees` for yaw, the pitch goal
   clamped to ±MaxPitch). The `TurnTowards` helper is removed, and so is `FMath::ClampAngle`.
3. **Spawning without the GameMode setup** (major): confirmed (`UMyBPFuncLib::GetXPRewardForCharacterClass` casts
   and dereferences without a check). New `UBurrowerSpawnSubsystem::HasEnemyClassInfo()` gates the auto-spawn
   (in `bAutoSpawn`) and `SpawnBehind` (so SpawnNow too), with one warning. `InitializeBurrowerAttributes` now logs
   an Error when the class info is missing, and the missing-effect log is an Error too.
4. **StopDistance measured from the head**: confirmed (the padded box front is ~226 cm ahead; with 400 the rotor
   stopped ~174 cm short of the goal). The throttle distance is now measured from the blade front (without the
   padding, ~176 cm ahead), and the StopDistance default is 0, so the padded box reaches 50 cm past the goal. Not
   the reviewer's padded-front measure: with that, the box front only creeps toward the goal asymptotically and can
   stop short of a tile edge at the goal. The catch-up speed still uses the head distance. Running players are still
   trailed by a few metres (throttle ramp to SlowdownDistance), by design: their tiles fall behind them.
5. **Dedicated server crash**: confirmed (MyEnemyChar.cpp:34-35). I chose the subsystem side: `OnWorldBeginPlay`
   returns on `NM_DedicatedServer` with a warning, and the header comment no longer says "dedicated server". The base
   class is not touched (brief: neutralise in the subclass); the one-line base guard is under "Unsure" for the lead.
6. **Rotor timing**: confirmed. The tile-check timer keeps its remainder (`FMath::Fmod`, 0 when the interval is 0),
   and with `bSweepRotorBox` the box is also stretched forward by forward speed x max(RotorCheckInterval, DeltaTime).
   `CheckRotorTiles` now takes DeltaTime. The debug draw shows the stretched box in yellow, and the CVar help text
   says so.
7. **Physics query for platforms**: confirmed as a silent dependency on Blueprint collision settings. Replaced with
   `TActorIterator<AMyHexPlatform>` (EngineUtils.h, as MyGameState/MyGameMode/MyHexBridgeBuilder do). It calls
   `ActivateTilesInWorldBox` directly, which already starts with the same bounds test as `CouldWorldBoxTouchTiles`,
   so the bounds test isn't run twice. `CouldWorldBoxTouchTiles` stays in the API and is unused. `RotorQueryMargin`,
   the root-component filter, the `CollisionQueryParams.h` / `Engine/OverlapResult.h` includes and editor-session
   item 9 are removed.
8. **Hex skip check**: confirmed (ActivateHex appends to the replicated TArray before ActivateHexLocal, which can
   return early). The loop now skips `IsTileCollapsed(Coord)`, and the comment says what it does.
9. **Recipe Step 7 RotorBox bullet**: confirmed it contradicted the code. Rewritten in control_rig_recipe.md (and the
   matching line under the multiplayer pitfalls). Editor-session item 3 above now warns against a parent socket.

Not changed:
* Finding 2 (engine APIs from memory) is a note, not a defect. No engine headers are available here to check them
  (only the ControlRigDynamics/ControlRigPhysics plugin headers). The list is under "Unsure" above, with the APIs this
  pass added. The new code uses project-confirmed APIs where it could.

Still uncertain:
* Nothing was compiled. The new calls are typed for UE5 doubles (FRotator/FVector components, `FMath::Clamp` with
  all-double arguments).
* MSVC C4458 for an inherited private member: the rename makes the question moot.
* That a dedicated server's UWidgetComponent creates no widget (Slate not initialised) is from memory. It matches the
  existing note about the base class.

## Death velocity and path-follow bend (2026-11-22)

Two playtest fixes from Talal: the ragdoll dropped straight down (the flight velocity was lost), and the body bent like
a fish sideways but stayed rigid up and down. C++ side in `BurrowerCharacter.h/.cpp` and `BurrowerAnimInstance.h/.cpp`;
the rig (`CR_Burrower`) and ABP pins are separate steps (bw_04 / bw_05).

### Death velocity (ABurrowerCharacter)
* New `Burrower|Death` properties: `bInheritVelocityOnDeath` (true), `DeathVelocityScale` (1, linear velocity only),
  `bInheritTurnOnDeath` (true). Plain C++ getters (no UFUNCTION): `GetDeathVelocity()` (world cm/s, already times
  the scale) and `GetDeathAngularVelocity()` (world deg/s).
* Every machine, every tick while alive (`SampleDeathMotion`, at the end of Tick, after the server's steering):
  * `LastMovingVelocity` = the last `GetVelocity()` above 10 cm/s.
  * Turn rates from the actor rotation change: yaw and pitch (deg/s), clamped to 2 x TurnRate (spawn/teleport),
    smoothed with a 0.12 s time constant. The server samples every tick. A client's actor only turns when a
    movement update arrives (replicated rotation, quantized), so it samples from one change to the next, or after
    0.25 s without one (then 0).
* `HandleBurrowerDeath` (once per machine) calls `CaptureDeathMotion()` first, before `StopMovementImmediately`:
  * V = `GetVelocity()`; on a client below 10 cm/s (the server's stop already replicated) `LastMovingVelocity`.
  * Omega = `UpVector * YawRate - GetActorRightVector() * PitchRate` (deg/s). Signs: physics moves a point at offset
    R at Omega x R (Chaos `GetWorldVelocityAtPoint` = V - R x W). Z x X = +Y matches yaw growing toward +Y; nose up
    needs X toward +Z, and Y x X = -Z, hence -Right. Worked example in the code: heading +X, tail R = (-1800, 0, 0),
    yaw +40 deg/s gives (0, -1257, 0) (tail swings to -Y about the head), pitch +20 deg/s gives (0, 0, -628).
  * For a body lying on a constant turn of radius |V|/|Omega|, V + Omega x R is the rotation about the turn's centre,
    so every body moves along the arc (checked numerically: 0.0000 deg off the tangent at 5.4, 10 and 17.9 m behind).
* Mesh fallback (`bUseMeshRagdollFallback`): right after `Super::MulticastHandleDeath_Implementation()` (which calls
  `SetSimulatePhysics(true)`), `ApplyDeathMotionToMeshBodies()` loops `USkeletalMeshComponent::Bodies` (public
  `TArray<FBodyInstance*>`), skips invalid bodies and `PhysType_Kinematic` setups, and sets
  `SetLinearVelocity(V + Omega_rad x (GetCOMPosition() - ActorLocation), false)` and
  `SetAngularVelocityInRadians(Omega_rad, false)`. 5.8 has no `FBodyInstance::SetAngularVelocityInDegrees`.
  Chaos pushes the velocities before the kinematic -> dynamic state in the same dirty data and does not reset them,
  so the bodies start their first simulated step with it. `FBodyInstance::IsInstanceSimulatingPhysics` is avoided
  on purpose: it calls a PHYSICSCORE_API function and Aura does not link PhysicsCore.
* Control Rig ragdoll: `UBurrowerAnimInstance::DeathVelocity` / `DeathAngularVelocity` (0 while alive) are set in the
  same update as `bIsDead`. The pivot for Omega x R is the actor location = the capsule centre = mesh component
  (830, 0, 187). Rig side: each body's initial velocity = DeathVelocity + Rad(DeathAngularVelocity) x (body centre -
  pivot), angular velocity = Rad(DeathAngularVelocity).

### Path-follow bend (UBurrowerAnimInstance)
* New `Burrower|Path Follow` properties on the character (public, read by the anim instance): `PathFollowStrength` 1,
  `PathFollowMaxYawDeg` 14, `PathFollowMaxPitchDeg` 10, `PathFollowSampleSpacing` 40 cm (min 10),
  `PathFollowTailLength` 457 cm, `PathFollowInterpSpeed` 12. Wave defaults raised: `BodyWaveAmplitudeDeg` 12,
  `BodyWavePitchAmplitudeDeg` 5 (BP_Burrower doesn't override either, checked in the .uasset name table).
* New anim instance outputs (rig variables of the same names): `FollowYawDeg1..4`, `FollowPitchDeg1..4`,
  `DeathVelocity`, `DeathAngularVelocity`.
* Game thread (`NativeUpdateAnimation` -> `UpdatePathFollow`):
  * Reference pose read once per mesh asset (`RefreshRefPose`): `FAnimationRuntime::GetComponentSpaceTransformRefPose`
    of J0_Head..J4_Tail from the mesh's `FReferenceSkeleton`; if any bone is missing, all five fall back to
    (1000,0,180) (660,0,193) (260,0,200) (-260,0,200) (-560,0,202). Arc lengths J1..J4 = 340.2 / 740.3 / 1260.3 /
    1560.3 cm, tip = J4 + PathFollowTailLength (2017.3).
  * Head point H = mesh component transform x ref J0 (the mesh, so a client's mesh smoothing is part of the path).
    A new trail point whenever H is PathFollowSampleSpacing from the newest one; trimmed to body + 2 m + one
    spacing (about 57 points at 40 cm, hard cap 512). First update or a jump over 20 m (spawn, teleport): the trail
    restarts as a straight line behind the head, so the body starts straight.
  * Targets T1..T5 on the polyline at those arc lengths behind the current H (past the oldest point it carries on
    along the mesh's -X).
  * For segment k (J_k -> J_k+1, the tip after J4): d = T_k+1 - T_k in component space, then seen from the parent
    segment's frame: e = Delta(k-1)^-1 d with Delta(0) = identity (J0 not turned: the head stays on its heading) and
    Delta(k) = Delta(k-1) * Quat(+Z, Yaw_k) * Quat(+Y, Pitch_k), exactly how the wave stage composes joint angles.
    Yaw_k = atan2(-e.y, -e.x), Pitch_k = atan2(e.z, |e.xy|).
  * Signs, verified: for a segment along -X, Quat(+Z, a) gives (-cos a, -sin a, 0), so atan2(y, x) rises by a and
    the tail goes to -Y; Quat(+Y, b) gives (-cos b, 0, sin b), so the elevation rises by b (tail up). Both match the
    brief.
  * Measured against -X, not against the slightly bent rest segments (J1 -> J2 rises 1 deg, J3 -> J4 0.4 deg):
    with the rest directions a straight path would give about +-1 deg and flatten the modelled shape. The angles are
    deltas on top of the rest pose, so a straight path gives exactly 0.
  * For pure yaw or pure pitch paths this equals the brief's "global_k - global_k-1". In a climbing turn the brief's
    additive form misses the rig's pose by up to 0.21 deg at J4 (helix R 20 m, 20 deg climb); the parent-frame form
    is exact (0.00).
  * Target = angle x PathFollowStrength, clamped to +-PathFollowMax*Deg per joint (the ideal, unclamped bend carries
    on to the next joint). Editor preview (no Burrower): 0 and the trail is cleared. Dead: target 0.
* Thread-safe update: `FInterpTo` toward the targets at PathFollowInterpSpeed (0 = at once); after death at a fixed
  4/s, so the bend fades while the ragdoll takes over.
* Cost per frame: 5 targets on a ~45-60 point polyline, 4 quaternion steps, one append + trim walk when a point is
  added. No allocations after the first frames (`EAllowShrinking::No`).
* Test numbers (Python re-implementation, `pathfollow_sim.py` in the session scratchpad, unclamped unless noted):
  * Straight line at yaw 30 / pitch 10: all 0.
  * Steady yaw turn at TurnRate 40: 1400 cm/s (R 20.05 m): yaw J1..J4 = -15.43 / -13.14 / -11.75 / -10.79
    (J1 clamped to -14); 3200 cm/s (R 45.8 m): -6.75 / -5.76 / -5.12 / -4.73. Turning toward +Y gives minus (the
    tail swings to +Y, the inside). Matches the chord estimate -(s_k+1 - s_k-1) / 2R; J1 gets more because the head
    segment stays on the tangent. Not equal per joint because the segments are not equal.
  * Pull-up from level to a 25 deg climb (R 20 m): pitch J1 +15.4 peak, then the bend travels back (+5.5 / +11.6 /
    +7.4 at J2..J4), then all 0 on the straight climb. Plus = tail lifted against the rigid pose: the past path is on
    the centre side of the head's backward line, so the tail stays on the lower, level path instead of swinging
    under it. Levelling off from a climb (concave down) gives the mirror image (-15.4 ...), the tail below the
    head-line extension.
  * S-curve (left 60 deg then right 120 deg): yaw sign flips at J1..J4 0.21 / 0.56 / 0.87 / 1.16 s after the
    inflection (arc length / speed: 0.24 / 0.53 / 0.90 / 1.12): the front bends first.
  * Speed independence: 4 m into the turn, 700, 1400 and 3200 cm/s at 60 fps agree to 0.02 deg; 3200 cm/s at 20 fps
    (1.6 m per frame) to 0.2 deg.
  * A teleport (head jump over 20 m): all 0 right after, the trail restarts straight.

### Compile check
* Both .cpp files compiled with the unity rsp (`Module.Aura.3.cpp.o.rsp`) with the source swapped and the outputs in
  the scratchpad, SDK clang 20, from `Engine/Source`: no errors, no warnings (-Wall -Werror -Wshadow). New undefined
  symbols are all exported by libUnrealEditor-Engine.so.
* No UFUNCTION added. The `GENERATED_BODY()` lines did not move (anim instance 26, character 39), so the old
  .generated.h still matched. UHT regenerates on the next real build; restart the editor for the new anim instance
  UPROPERTYs (legacy hot reload).

## Orbit and bridge touch (2026-11-28)

Talal's asks: "burrower circles the player once get to a certain distance near the player and also circles the ship
(when ship is being driven by the player or the player is on the ship) with a bigger circle distance because ship is way
bigger", and "as soon as burrower overlaps any part of the bridge the whole bridge should also collapse". Decided: the
player circle is level with the chase goal, so the rotor cuts a ring of tiles round him (intended); "any part" = the
whole body (the physics asset's capsules where the bones are) plus the rotor box, against the bridge's collision.
C++ only in `BurrowerCharacter.h/.cpp`; the bridge side (`AMyHexBridge::CollapseWholeFrom`, `IsCollapsingOrCollapsed`,
replicated `bWholeCollapse`) is the bridge agent's, see hex_api.md.

### Orbit (server, `UpdateFollow`)
* New `Burrower|Orbit` properties: `bOrbitEnabled` true, `OrbitRadiusPlayer` 2500, `OrbitCaptureMargin` 800,
  `OrbitLeadAngleDeg` 30, `OrbitSpeed` 1400, `OrbitTurnSpeedFraction` 0.9, `ShipOrbitMargin` 1500,
  `ShipOrbitHeightOffset` 0, `ShipChaseSpeed` 6000, `ShipChaseAcceleration` 8000. `bOrbitEnabled` off = the old chase
  exactly (no ship speeds or acceleration either).
* The circle, every update (`ResolveOrbitCircle`):
  * **Ship** (mode 2) when `UAirshipSubsystem::FindShipCarrying(Target)` is a living ship (`!IsAirshipDead()`) that is
    driven (`HasPilot()`: the target is the ship itself, or anyone aboard; or, 2026-11-29, the target **is** the ship
    and `GetController() != nullptr`: its player at the helm before the pilot is seated, an AI) or that the target
    character rides (attached to it up the attach chain: the seated pilot, a gunner; or `IsRiding` /
    `IsPassengerCandidate`). FindShipCarrying only returns a ship for those cases anyway, so the test mostly screens out
    a ship target nobody drives.
    Centre = the hull's **local** bounds centre (`GetHull()->CalcBounds(FTransform::Identity)`, then the hull's world
    transform: the world box would grow as the ship yaws) + `ShipOrbitHeightOffset`; radius = the flat half diagonal of
    the local extent (sqrt(X^2 + Y^2) x scale, about 28.5 m) + `ShipOrbitMargin` = about 43.5 m; centre velocity =
    `Hull->GetComponentVelocity()`. Since the third re-review (2026-11-29) the centre (without the height offset) and
    the half diagonal (without the margin) come from one public static helper,
    `ABurrowerCharacter::GetShipHullCircle(const AAirshipPawn* Ship, FVector& OutCentre, double& OutHalfDiagonal)`
    (false, both zero, with no ship or no hull; it doesn't test alive or driven), so `UBurrowerSpawnSubsystem` places
    ship-borne players' Burrowers with the same maths. `ResolveOrbitCircle` calls it after its alive / target tests,
    with the same expressions in the same order, so its results are unchanged.
  * **None** (mode 0, 2026-11-29) when the target is a ship that is not one of those (no pilot and no controller, dead,
    no hull): the plain chase toward its actor location, never the 25 m player circle (before: round its actor
    location, inside the 51.6 x 24 m hull). OrbitCentre / OrbitRadius are 0 then.
  * **Player** (mode 1) otherwise: centre = target location + `FollowHeightOffset` (-150), radius `OrbitRadiusPlayer`.
* In / out (hysteresis), horizontal distance from the actor (head) to the centre:
  * In under the **capture distance** = radius + margin (33 m player, 51.5 m ship). Round a ship (2026-11-29) also by
    time to contact: radius + max(margin, closing speed x 1.5 s), closing speed = (velocity - centre velocity) . (unit
    vector to the centre), flat (`ShipCaptureLookAhead`), so it turns onto the circle and slows to the ship-frame speed
    before it gets there instead of flying through it. Typically 60-75 m.
  * Out beyond the **exit distance** = max(radius + 2 x margin, 1.15 x radius (`OrbitExitMinRadiusFraction`: a small
    margin can't make it flip-flop), capture distance + margin (so it can't leave the update after a far capture)), and
    not while it is still within margin of the closest it came since it entered (`OrbitHoldDistance`: the closest,
    at least radius + margin). Why the hold: after a far capture it slows to the ship-frame speed, its closing speed and
    so the capture distance shrink, and without the hold it left and entered again every few updates (simulated: 1-3
    extra entries per approach). Player circle: 33 m in, 41 m out as before (the hold is radius + margin there).
  * The hold is capped while the head falls away from the centre (re-review 2026-11-29): with a closing speed (relative
    velocity towards the centre) below 0, exit = max(that, min(hold + margin, radius + 3 x margin)), 67.5 m round the
    default ship; closing in, the hold stays uncapped. Uncapped always, a capture far out that never gets closer (the
    ship turns away or boosts to 74-92 m/s) keeps it circling out to the capture distance + margin, at the circle's cap
    (FollowSpeed + ShipChaseSpeed = 74 m/s) instead of the chase's (CatchUpSpeed + ShipChaseSpeed = 92 m/s). The player
    circle is unchanged (its hold + margin is radius + 2 x margin, under the cap). Simulated (`orbit_sim_cap.py`, the
    4 starts x 11 straight ship speeds 0-70 m/s, first captures at 51-121 m): the reviewer's plain cap (always) made a
    capture beyond 67.5 m leave and enter once more about 0.1 s later, 14 times in 14 of the 44 runs (exits at
    67.5-78.5 m, back in 1-2 m closer); capped only while falling away, none, every row as uncapped (the real drop-outs:
    4, ships at 50-70 m/s pulling away; head-on, 90 deg turn, ramp, harness q window). Time circling beyond 67.5 m after
    a capture when the ship then boosts to 76-85 m/s or turns away: 0.17-2.7 s uncapped, 0.13-0.5 s with either cap.
    Without any hold the re-entries were 22 times in 16 runs (up to 3 per approach).
  * Also out when the target or the mode changes (a player stepping onto a deck); entry is then looked at again on the
    next update. The direction is picked at entry: the sign of (velocity relative to the centre (minus the hull velocity
    round a ship), or the heading below 1 m/s, x to-the-centre).Z, the sign of the rate of its angle round the centre, so
    it keeps turning the way it already turns. Kept while circling. Log lines (LogBurrower): `circles the player|ship
    (radius R, direction +-1, D cm from the centre, capture at C)` and `stops circling (new target|new mode|out of
    reach, D cm from the centre, leaves beyond E)`.
* Goal while circling: the point `OrbitLeadAngleDeg` ahead of its current angle round the centre, at the circle's
  height, steered at by the existing yaw/pitch code (now `SteerToward`, shared with the chase), throttle 1 round a
  player (no StopDistance / SlowdownDistance). Two corrections on the point's radius (both measured, not guessed):
  * Pure pursuit of a point Lead ahead on a circle of radius Rg settles on Rg x cos(Lead) (there the line to the point
    is the tangent), so the point sits on R / cos(Lead) to fly round R (13 % wider than R at 30 deg).
  * The flying movement bends the velocity toward the heading only by its acceleration, so the velocity lags the
    heading in the turn and the circle came out about 10 % wide (2753 cm for 2500 at 4000 cm/s2). The point's radius
    takes the error back once: (2R - distance) / cos(Lead), clamped to 0.5..1.5 R. Gain 1 is stable down to
    1000 cm/s2 and a 15 deg lead; gain 2 oscillated there.
* Speed round the circle, relative to its centre (`OrbitCircleSpeed`, 2026-11-29): K = OrbitTurnSpeedFraction x
  Rad(TurnRate) x R (2730 cm/s round the ship, 1571 round a player), Vs = |centre velocity| flat (0 round a player).
  The world velocity is the centre's plus u along the tangent; where the tangent points against Vs it is only
  |Vs - u| and the world heading must turn at u^2 / (R |u - Vs|). So u = the largest value <= OrbitSpeed with
  u^2 <= K |u - Vs|: if Vs <= K / 4 (6.8 m/s round the ship) and OrbitSpeed >= (K - sqrt(K^2 - 4 K Vs)) / 2,
  u = min(OrbitSpeed, (K + sqrt(K^2 - 4 K Vs)) / 2) (above the ship's speed: it loops round in the world); else
  u = min(OrbitSpeed, (sqrt(K^2 + 4 K Vs) - K) / 2) (below it: it weaves along with the ship, the world velocity never
  reverses). Floor 300 cm/s. Round a player (Vs 0) that is min(OrbitSpeed, K) = 1400, as before (v / R = 32 deg/s,
  inside TurnRate 40). Round the default ship circle: 1400 at 0-6.8 m/s, then 578 at 7, 778 at 10, 902 at 12, 961 at
  13, 1019 at 14, 1076 at 15, 1341 at 20, 1400 again from 21.2 m/s. Why: at u = OrbitSpeed = 1400 a ship at 11.5-14 m/s
  (Galleon SLOW 14, ASTERN 12, strafe 12) asks for a world speed near 0 whose direction swings 180 deg on that side of
  the circle, a heading rate the 40 deg/s can't give: it flew out past radius + 2 x margin, chased and came back every
  lap (simulated 39-112 m at 12 m/s, 43-151 m at 13 m/s).
* Round a ship (mode 2): the same pursuit at u **in the ship's frame**. Wanted = ship velocity + u toward the lead
  point; it steers along Wanted (flat: goal = location + Wanted x T, T = min(distance to the lead point / u, 3 s),
  which is where the lead point will be when it gets there; 2026-11-29: also when the 3 s cap binds, which before bent
  the heading off Wanted at low u) toward the circle's height T ahead (+ the ship's climb x T). MaxFlySpeed = |Wanted|,
  clamped to 300 .. FollowSpeed + ShipChaseSpeed (7400). Throttle (2026-11-29) = max(cos of the flat angle between the
  heading and Wanted, 0): while it still turns toward Wanted it doesn't speed up along a heading that points elsewhere
  (the CMC analog input scales the speed cap with the throttle; 0 = no input, the flying braking). Deviation from the
  first brief, kept: |ship velocity| + orbit speed is only the upper bound of |Wanted|; with it it raced ahead where it
  must fall back.
* Chasing a ship (outside the circle, 2026-11-29: in the ship's frame): it aims at the **near tangent point** of the
  circle, Centre + R x (cos, sin)(angle of the head round the centre + side x acos(R / distance)), side = the way it
  goes round now (the entry rule's sign; kept while its relative velocity is within 0.05 (sine) of the line to the
  centre, so a head-on approach doesn't flick between the two tangent points; set to the circle's direction when it
  drops out, so it comes back round the same way). Desired = ship velocity + catch-up speed (1400 -> 3200 over 30 ->
  80 m from the tangent point) toward it; steered along as round the ship (T = min(distance / catch-up speed, 3 s),
  at least 0.1 s), MaxFlySpeed = |Desired|, clamped to 300 .. CatchUpSpeed + ShipChaseSpeed (9200), throttle =
  max(cos(heading, Desired), 0). Before: toward the hull centre at catch-up + |ship velocity| even when the ship flew
  toward it, captured 8 m outside the circle: head-on at 50 m/s the head passed 1.0 m from the hull centre, then
  overshot to 365 m.
* Ship mode (circling or chasing): CMC MaxAcceleration = max(the Blueprint's value, ShipChaseAcceleration 8000); the
  Blueprint's value (read on the first follow update) otherwise, and with no target.
* Simulated 2026-11-29 (scratch `bwfx/orbit_sim.py`, not kept; `python3 orbit_sim.py [old|new|both|ablate]`): a 2D
  port of UpdateFollow (chase, capture / exit, orbit and ship chase, the ea04681 code and this one), SteerToward's yaw,
  and UE 5.8's flying `CalcVelocity` + `ApplyVelocityBraking` (friction 0.15, braking friction x 2,
  BrakingDecelerationFlying 2000, analog input = throttle, the 1.01 overspeed tolerance, fluid friction), 60 fps. The
  ship's velocity turns with its heading at once (harsher than the real hull), full-steer yaw rate from
  `GetYawRateMaxDeg`'s table (30 / 45 at 15 m/s / 35 from 48 m/s). Ship R 4345. "Held" = distance from the centre
  from capture + 10 s to the end (90 s), over 4 starts (side, behind, ahead flying at it, far side); drop-outs = exits
  after the first capture, per start.

  | case | ea04681 held / drop-outs | 2026-11-29 held / drop-outs |
  |---|---|---|
  | player still (R 2500) | 26.3 m / 0 | 26.3 m / 0 (unchanged) |
  | player still, in at 32 m/s straight at him | dips 15.1, peaks 38.2, then 26.3 | same |
  | ship parked (driven) | 44.2 m / 0 | 44.2 m / 0 (captured at 59 m) |
  | ship 5 m/s | 43.9-44.4 / 0 | 43.9-44.4 / 0 |
  | ship 7 m/s | 37.0-50.0 / 0,0,1,0 | 41.9-44.7 / 0 |
  | ship 10 m/s | 39.8-74.6 / 0,0,1,0 | 42.5-44.0 / 0 |
  | ship 12 m/s | 39.1-111.9 / 4,3,4,3 | 43.3-44.2 / 0 |
  | ship 13 m/s | 42.6-151.1 / 4,3,4,3 | 43.3-44.3 / 0 |
  | ship 14 m/s | 43.2-105.3 / 0,0,1,0 | 43.3-44.4 / 0 |
  | ship 15 m/s | 43.4-113.1 / 0,0,1,0 | 43.3-44.5 / 0 |
  | ship 20 m/s | 34.1-45.1 / 0,0,1,0 | 43.2-45.0 / 0 |
  | ship 30 m/s | 43.1-59.0 / 0,0,1,0 | 43.1-45.5 / 0 |
  | ship 50 m/s | 11.9-93.9 / 2,0,1,0 | 42.7-46.4 / 0,0,1,0 |
  | ship 70 m/s | 39.3-261.6 / 1,0,1,0 | 39.3-65.4 / 1,0,1,0 |
  | head-on 50 m/s (from 300 m, offset 0 / 5 / 20 m) | closest 1.0 / 2.6 / 7.5 m, out to 365-397 m, 1 drop-out | closest 42.7 m, captured at 70 m, 0 drop-outs, then 42.7-46.4 |
  | head-on 20 m/s | closest 5.2 m, out to 236 m, 1 drop-out | closest 43.2 m, 0 drop-outs |
  | 90 deg full-steer turn at 13 m/s (8 lap phases x left/right) | 33-166 m, 52 drop-outs in 16 runs | 28-60 m, 1 drop-out in 1 run |
  | same at 20 m/s | 13-91 m, 3 in 3 runs | 38-65 m, 1 in 1 run |
  | same at 50 m/s | 4-99 m, 40 in 16 runs | 22-88 m, 1 each in 8 runs (re-captured at 51-64 m) |
  | ship 0 -> 15 m/s over 20 s / 5 s, and back | 43-152 m, 1 drop-out | 43.0-46.1 m (36-44 once), 0 |
  | ship holding K / 4 (6.8 m/s) +- 0.5 or 2 m/s | 43.8-44.5 / 0 | 40.8-54.9 / 0 (u flips 1365 <-> 565 at K / 4) |
  | ship 15 m/s, boost to 96 m/s for 15 s | 31-122 m, 1-2 drop-outs | 26-117 m, 1 drop-out (gets away, comes back) |

  Ablation (each 2026-11-29 part off alone): without the speed rule 13 m/s is back to 4 drop-outs per start and the
  13 m/s turns to 63; without the throttle scaling 50 m/s holds 42.7-127 m and passes 2.9 m from the hull centre;
  without the tangent aim head-on 20 m/s passes 33.8 m from it and a 30 m/s ship from ahead 10.1 m; without the hold 1-3 extra entries per approach; without
  the time-to-contact capture about the same as with it (it is the reviewer's, kept: it starts the turn-in earlier at
  closing speeds over 5 m/s). The harness q window (capture, 4 s settle, 10 s measure, band R +- 25 %) stays 100 % in
  the band for parked / 5 / 15 / 30 m/s ships from 5 starts each (ea04681: 48-78 % out at 15-30 m/s from ahead).
* **Accepted limits** (brief: spiralling/chasing allowed):
  * A player running steadily at 6 m/s is circled loosely (19-60 m, so it drops out past 41 m, chases and enters
    again; unchanged). The player circle doesn't add his velocity (brief); the ship formula would do that if he wants
    tighter circles round a running player.
  * A ship faster than about 70 m/s (boost 96, cap 110) leaves the circle; the chase tops out at CatchUpSpeed +
    ShipChaseSpeed = 92 m/s, so a boosting ship gets away until it slows down.
  * A ship rammed straight at it from close by (inside about 120 m at 30-70 m/s) can still pass the head 16-22 m from
    the hull centre (simulated; the hull's flat half size is 25.8 x 12 m, so off the bow or stern that is inside it):
    there is no collision between them, so it is harmless. From farther away the ship chase turns it round in time
    (head-on from 300 m: never closer than the circle).
  * Full-steer 90 deg turns at 50 m/s: on the outside of the turn it needs more than the 7400 cm/s cap and more than
    TurnRate (its own turn radius at 64 m/s is 92 m, over the 43.5 m circle), so in half the lap phases it drops out
    once and is re-captured at 51-64 m; on the inside the hull swings to 22 m from the head.
  * A ship holding about K / 4 (6.8 m/s round the default circle) flips u between about 1365 and 565 cm/s as its speed
    crosses it: looser (41-55 m), no drop-out. A hysteresis on the branch would smooth it if it shows.
* State for tests (server, Transient, VisibleInstanceOnly + BlueprintReadOnly, no replication, no UFUNCTION): `OrbitMode`
  (uint8: 0 chasing or no target, 1 player, 2 ship), `OrbitCentre` (the circle's centre **at its height**), `OrbitRadius`
  (the flown radius R, not the pursuit point's), `OrbitDirection` (+1 the angle round the centre grows, as yaw does:
  clockwise seen from above; -1 the other way; 0 not circling). Centre and radius are set while chasing too (the circle
  it would fly), all zero with no target, with orbit off, or for a ship target nobody drives. Python names:
  `orbit_mode`, `orbit_centre`, `orbit_radius`, `orbit_direction`, `orbit_enabled` (read the server world's Burrower).
  `OrbitHoldDistance` and `ShipChaseSide` (2026-11-29) are plain private members (no UPROPERTY), reset with the rest.
* CVar `Aura.Burrower.DebugOrbit 1`: the server draws, each update, the circle (green player, cyan ship, grey while
  chasing), the capture ring (thick) and the exit ring (thin) actually in use, the centre, the goal it steers at and a
  line to it (yellow; round a ship and in the ship chase that is the velocity direction, not a point on the circle),
  the tangent point the ship chase aims at (orange), and a text "ORBIT PLAYER|ORBIT SHIP|CHASE|CHASE SHIP dir r dist
  v" above the head (host window only; DrawDebugString duration 0 = this frame).
* Unchanged: `IsLivingTarget` (ship-borne targets don't count while a team match runs, so no ship circle then), the
  rotor cutting, death, the path-follow bend (it bends with the circle like any turn).
* Compile check 2026-11-29 (orbit fixes): `BurrowerCharacter.cpp` with the SDK clang 20 and the real
  `Module.Aura.1.cpp.o.rsp` (source and outputs swapped to the scratchpad): no errors, no warnings (-Wall -Werror
  -Wshadow). No UFUNCTION or UPROPERTY added for the orbit; `GENERATED_BODY()` still on line 39, so the 2026-11-28
  build's UHT output matched. Nothing run in Unreal.

### Ship-borne targets in a match (Talal's choice, 2026-11-29)
* `UBurrowerSettings::bTargetShipBorneDuringMatch` (Config, default true, also set in `Config/DefaultGame.ini`). On:
  during a team match a player who drives, pilots, mans a gun on or rides a ship stays a Burrower target, and the
  Burrower chases and circles the ship (OrbitMode 2) exactly as outside a match. So in a match Burrowers may carve a
  path through the platforms out to the ships in the lanes (~225 m out). Off: the old SPEC_B B5.5 rule exactly
  (ship-borne players are no targets while `UMyTeamLibrary::IsMatchActive`: their Burrower waits, SpawnNow and the
  spawn countdown skip them, and the target goes null when they board).
* Read in one place, `ABurrowerCharacter::IsLivingTarget`; all its callers follow: FindNearestLivingPlayer, the 1 s
  retarget, UpdateFollow, and UBurrowerSpawnSubsystem's player tracking (`LivingPawn`) and SpawnNow. Other match rules
  (teams, lives, friendly fire, path growth on foot only, fall death) are untouched. With path growth on foot only, lane
  ships wait at the cruise end, so a Burrower circling a ship holds near the path end.
* Balance (third re-review, 2026-11-29): a Burrower circling a ship in a match flies a ring about 43.5 m round the
  hull centre, at the hull's height, so it can come between that ship and an enemy ship's cannonballs or turret rounds
  aimed at the hull and stop them. That is by design on the projectile side: a cannonball explodes on the Burrower's
  mesh like on any GAS actor (`AAirshipCannonball`'s Pawn overlap), and turret traces and projectiles hit its physics
  asset bodies. So the ship a Burrower hunts gets some cover from the other team's fire. If that hurts the balance,
  the knob is `ShipOrbitHeightOffset` (cm, the ring's height relative to the hull's bounds centre; default 0): a ring
  above or below the hull leaves the hull-to-hull lines clear. Nothing is changed for it now.
* Spawn: the spawn side (`UBurrowerSpawnSubsystem`, the spawn agent's part of this round) now spawns a ship-borne
  player's Burrower behind the ship, out past its circle (from `GetShipHullCircle`, above), not behind the player.
* Owned by the airship thread, left as they are (it updates them after this PR merges):
  `Docs/Airship/scripts/ue/as_74_pie_match.py` T5.2_burrower (t_burrower, ~line 1076: after boarding in a match it
  expects every Burrower target to go null and SpawnNow to spawn none, so it fails with the flag on);
  `Docs/Airship/round2/SPEC_B.md` B5.5 / B9.4, `RESULTS_B.md` line 58, `Docs/Airship/CPP_NOTES.md` (1222, 1398) and the
  comment in `AirshipSubsystem.h` (~68, "the Burrower ... skip it") still describe the old rule.

### Known limits (review 2026-11-29)
* **Client end-tile / whole-collapse divergence under packet loss.** The whole collapse reaches a client through the
  bridge's reliable `MulticastCollapseWholeFrom` (or `bWholeCollapse` + `WholeCollapseOrigin`), an end tile through the
  platform's replicated tile activation, which runs `NotifyEndTileCollapsed` there. The two are on different actor
  channels and not ordered against each other. When the Burrower touches a bridge and then cuts its end tile (it usually
  does, it flies on through), a client with loss or lag can get the tile first: it collapses the bridge from that end
  (`bCollapseFromStart`), and the multicast then finds `bEndTileCollapsed` and does nothing, while the server and the
  other clients run the front from the touch point. The pieces and debris differ on that client for the second or two
  of the collapse; the server's destroy after `FinishCollapse` still removes the bridge everywhere, and the planner side
  (`NotifyBridgeCollapsing`, server) is the same either way. Cosmetic; not fixed.
* **Walkway lead-out direction when a retained start tile is re-bridged from another side.** A collapsed bridge's end
  tile stays in `AMyHexPlatform::RetainedPathStarts` with that bridge's side, so the walkway isn't rebuilt when it is
  destroyed. The planner blocks only the collapsed bridge's own two end edges, so a later batch (`RegisterPlatform`, as
  the path grows) can build a new bridge on the same tile toward another neighbour. `UpdatePathStartTiles` takes the
  side from `RetainedPathStarts` first ("the first bridge found on a tile gives its side"), so the walkway on that tile
  keeps leading out toward the old, gone bridge instead of the new one. The new bridge still connects (its end is on the
  tile); only the walkway / prop lead-out points the old way. Fix if it shows: drop a retained start when a live bridge
  registers on the same tile with another side (or let live bridges win the side).

### Bridge touch (server, `CheckBridgeTouch`, from Tick next to the rotor check)
* `Burrower|Bridges` properties: `bCollapseBridgesOnTouch` true, `BridgeCheckInterval` 0.1 s (remainder carried like the
  rotor timer), `BridgeTouchPadding` 50 cm. Alive only (Tick returns once dead).
* Shapes, built once at BeginPlay on the server (`BuildBridgeTouchShapes`): every `FKSphylElem` of every
  `SkeletalBodySetups` body of `GetMesh()->GetPhysicsAsset()` whose Collision Response is not Disabled (since
  2026-12-13 PA_Burrower also holds the Control Rig's 14 hose bodies, Disabled and Kinematic, which this skips), kept
  in its bone's space (`GetTransform()`; the capsule
  axis is the element's Z, so no hand-made rotation is needed). Fallback with a warning when the asset has no capsules:
  PA_Burrower's numbers (J0 (830,0,187) r160 core 40, J1 (460,0,195) r185 core 30, J2 (0,0,200) r175 core 170,
  J3 (-410,0,210) r125 core 50, J4 (-785,0,205) r85 core 290, axis = component X), put in bone space with the
  reference pose so they still follow the bones. Since 2026-11-29 also `BridgeBodyLength`: the diagonal of the box round
  every capsule (reference pose) and the rotor box, mesh space (PA_Burrower: 2071 x 370 x 370 cm, 2136 cm). The head is
  inside that box and a bent chain only gets shorter, so no part of the body is ever farther than that from the head.
  The capsule log line gives it.
* **Pose (2026-11-29, review item 3; decided fix: option a).** The capsules sit on the bones
  (`GetComponentSpaceTransforms()`). A server that doesn't render the Burrower doesn't refresh them: a dedicated server,
  or a listen host whose camera isn't on it, which is the usual case for a client's Burrower. ACharacter's mesh option
  is `AlwaysTickPose` and `bRefreshBonesOnServer` is off, so the pose is the last one rendered, or the reference pose.
  The 2026-11-28 note said that costs "tens of cm at the tail". That was wrong while circling: the body bends round the
  ring, and the straight pose is off by about 1.9 m at J2, 3.7 m at J3 and 5.8 m at J4 (R 26 m). So bridges just
  outside the ring collapsed falsely and ones inside were missed. Now `UpdateBridgePoseRefresh` runs every server tick,
  after `UpdateFollow` and before the bridge check:
  * BeginPlay reads the Blueprint's option once (`BridgeBaseAnimTickOption`), before `bRefreshBonesOnServer` sets its
    own. With `bRefreshBonesOnServer` on nothing is ever switched ("always"). Since the re-review the snapshot is only
    printed in the switch's Verbose log line: the switch itself saves the mesh's option at each switch on
    (`BridgePoseSavedTickOption`) and puts that back at the switch off. A Blueprint option that already is
    `AlwaysTickPoseAndRefreshBones` needs no early out of its own (second re-review nit, 2026-11-29): the mesh then
    refreshes while the switch is off, which the next bullet leaves alone, and if that option is lowered later the
    switch works as for any other. Before, the BeginPlay snapshot turned the switch (and the yield) off for good.
  * Review 2026-11-29: someone else's refresh is left alone. If the mesh is already `AlwaysTickPoseAndRefreshBones`
    while the switch is off (a Blueprint or the PIE harness's `force_refresh_bones` set it after BeginPlay; the
    non-orbit configs do that on the server copies), nothing is switched. A switch off restores the saved option
    only while the mesh still has the switch's `AlwaysTickPoseAndRefreshBones`. Before this fix, the first switch off
    after passing a bridge undid the harness force, and the old configs' server bone checks saw an unrefreshed pose.
  * Re-review 2026-11-29, someone else's option is kept in the other cases too:
    * An option set after BeginPlay (say `OnlyTickPoseWhenRendered`) is what a later switch on saves and its switch
      off restores. Before, the switch off put back the BeginPlay snapshot over it.
    * While on, a mesh that no longer reads `AlwaysTickPoseAndRefreshBones` was changed by someone else. The switch
      lets go without restoring anything (`bBridgePoseRefreshOn` false) and yields (`bBridgePoseYielded`, one Log
      line: `the mesh's VisibilityBasedAnimTickOption was changed to N while the bridge check refreshed its bones`).
      The hold timer keeps counting as if it were on, and the yield ends where the switch would have gone off: once
      no live bridge has been within reach for `BridgePoseHoldTime`. Without the yield, the next update (the bridge
      still near) would switch on again over their option.
    * While yielded, `IsBridgePoseUsable` is true only when the bone revision moved since the last bridge check (a
      listen host rendering it). Otherwise the capsules are left out and the rotor box alone counts, until the yield
      is over.
    * Still open: a force to `AlwaysTickPoseAndRefreshBones` set while the switch is on can't be told from the
      switch's own value, so the switch off still undoes it.
  * The refresh is wanted while `bCollapseBridgesOnTouch` is on and a live bridge is near:
    `AMyHexBridge::GetLiveBridges` (the subsystem's list, no actor iterator) has one whose `GetPiecesBounds()` is valid
    with `ComputeSquaredDistanceToPoint(head) <= reach^2`. Reach = BridgeBodyLength x mesh scale + BridgeTouchPadding +
    speed x (max(BridgeCheckInterval, DeltaTime) + `BridgePoseLeadTime` 0.1 s): 21.9 m hovering, 28 m at 32 m/s, 40 m
    at 92 m/s (the fastest ship chase). An invalid box (graph not generated yet) has no pieces to touch.
    * Re-review 2026-11-29: circling (`OrbitMode != 0`) no longer switches it on. The reach holds every part of the
      body from the head for any pose (a bent chain only gets shorter), so a circling body with no bridge within reach
      can't touch one. The circling term kept the full rig evaluating on the server every frame while it circled with
      no bridge near, which is its usual state near a player. The server's hit bodies get a slower refresh of their own
      instead (the "circling refresh" bullet below).
    * Checked before dropping it, what else on the server reads the bones while circling:
      * The rotor box (`CheckRotorTiles`, the bridge check's box, `UpdateFollow`'s blade reach) is attached to the mesh
        with no socket, so it follows the component transform.
      * The death motion (`SampleDeathMotion`, `CaptureDeathMotion`) uses the actor's velocity and rotation.
        `ApplyDeathMotionToMeshBodies` reads the simulating bodies' COMs. Those start from the last refreshed pose
        whatever the switch did, since the death switches it off before the ragdoll starts. A dedicated server doesn't
        simulate them. A listen host that renders the Burrower has it fresh anyway.
      * The anim instance reads only the component transform and the reference pose.
      * `UGA_Beam`'s server hit check (`IsNearActorCollision`) reads the option. On a mesh that isn't
        `AlwaysTickPoseAndRefreshBones` and wasn't rendered, it uses the bounds sphere, so it stays right.
      * No `GetSocket*` / `GetBone*` reads of the Burrower in the source.
      * The server copy's physics asset hit bodies do need it (second re-review, 2026-11-29). An unrendered server
        mesh never re-evaluates its bones (`ShouldUpdateTransform` is `bRecentlyRendered` or
        `AlwaysTickPoseAndRefreshBones`); moving the component only carries the old pose along (`OnUpdateTransform`).
        So without a refresh they keep the last refreshed pose: straight from spawn, or from an old bridge pass, metres
        off the visible body (about 5.8 m at J4, R 26 m). The server hit tests that read them: `AMyProjectile`'s
        overlap (damage + destroy), `AAirshipCannonball`'s Pawn overlap and its splash overlap,
        `AAirshipTurret::TraceShotLine` (Visibility), `UMySplashDamageLibrary::GatherCharacters` (the beam splash:
        `GetDistanceToCollision` on the nearest body), `UGA_Shards`' 100 cm and `UGA_Electrocute`'s Visibility
        overlaps. Only the beam's direct hit (`IsNearActorCollision`, above) falls back to the bounds sphere. A shot at
        the visible tail of a circling Burrower would then miss on the server, one 5 m outside it would hit, and a
        splash near the tail would measure to the straight bodies. Players shoot it mostly while it circles them, and
        gunners while it circles their ship.
    * **Circling refresh** (second re-review, 2026-11-29). With the switch off and not yielded, while
      `OrbitMode != 0`, `UpdateBridgePoseRefresh` calls `GetMesh()->RefreshBoneTransforms()` itself once the bone
      revision hasn't moved for `CirclePoseRefreshInterval` (0.1 s; `CirclePoseRevision`, `CirclePoseIdleTime`). The
      tick option is not touched, so the switch, the yield and the harness's tick-option judgement (default far from
      live bridges) are as before.
      * Corrected in the third re-review (2026-11-29). The second re-review's note said the call "evaluates on the
        game thread at once, after waiting for the mesh's own anim task if one runs". It doesn't when that task is
        pending: it then only finishes the task and returns, and the bones stay as they were. Checked in the 5.8
        source (`Engine/Source/Runtime/Engine/Private/Components/`):
        * Unrendered under `AlwaysTickPose`, the mesh's tick (`SkinnedMeshComponent.cpp:1875-1897`) runs `TickPose`,
          skips `RefreshBoneTransforms` (`ShouldUpdateTransform` is `bRecentlyRendered` or
          `AlwaysTickPoseAndRefreshBones`, `:1805-1808`) and calls `DispatchParallelTickPose`
          (`SkeletalMeshComponent.cpp:3118-3179`). That sets `bDoEvaluation` and `bDoInterpolation` false
          (`:3157-3161`) and, with parallel anim evaluation on and a tick function, dispatches the worker task plus a
          game-thread completion task that the mesh's tick waits for (`DispatchParallelEvaluationTasks`, `:3061-3097`).
          The worker only runs the anim instance's `ParallelUpdateAnimation`, no evaluation
          (`PerformAnimationProcessing`, `:2536-2582`).
        * The mesh ticks after the CMC (`Character.cpp:155`), and the CMC before the actor (`bTickBeforeOwner`,
          `MovementComponent.cpp:35` and `:188`), but the mesh and the actor aren't ordered against each other. When
          the mesh ticked first, its task can still be pending (`IsRunningParallelEvaluation`) during the actor's Tick.
        * `RefreshBoneTransforms()` with no tick function (`:2862-3041`): no parallel evaluation without a tick
          function, so `bBlockOnTask` is true, and `HandleExistingParallelEvaluationTask(true, true)` (`:2925-2928`,
          defined at `:4995-5045`) waits for the pending task, runs `CompleteParallelAnimationEvaluation` and returns
          true. So `RefreshBoneTransforms` returns without evaluating.
        * `CompleteParallelAnimationEvaluation` (`:4980-4993`) runs `PostAnimEvaluation` (`:3181-3381`). With
          `bDoEvaluation` and `bDoInterpolation` false that takes the else branch (`:3364-3378`): finalize the anim
          instances and dispatch queued notifies. There is no `bNeedToFlipSpaceBaseBuffers` (`:3327`), no
          `UpdateKinematicBonesToAnim` (`:3337` / `:3343`) and no `FinalizeAnimationUpdate` (`:3354` / `:3360`). So no
          buffer flip (`SkinnedMeshComponent.cpp:4900-4949`) and no revision move (`UpdateBoneTransformRevisionNumber`,
          `:4947`). The bodies stay where they were.
        * Then nothing evaluated, and the revision didn't move. The next try came 0.1 s later in the same order, so in
          a stable tick order the bodies could stay stale for the Burrower's whole life.
        * A dedicated server is normally not affected: `FApp::ShouldUseThreadingForPerformance` is false there
          (`Core/Private/Misc/App.cpp:290-302`; `-useperfthreads` or a forked server with threads after the fork turn
          it back on), so `DispatchParallelTickPose` updates on the game thread and leaves no task. PIE (one process,
          threads on) and a listen host are affected.
      * Fix: `UpdateBridgePoseRefresh` reads the revision before the call. If it hasn't moved after
        `RefreshBoneTransforms()`, it calls it once more. The first call has finished the pending task by then, so
        the second evaluates on the game thread: `DoParallelEvaluationTasks_OnGameThread`, then `PostAnimEvaluation`'s
        evaluation branch, which moves the kinematic bodies and the bounds (`FinalizeAnimationUpdate`, or
        `FinalizeBoneTransform` at the end of `RefreshBoneTransforms` when physics blends) and the revision.
        * The anim instance isn't updated twice: `PostUpdateAnimation` (from the finished task) clears `bNeedsUpdate`
          (`Animation/AnimInstance.cpp:885-892`), and `PerformAnimationProcessing` updates only when `NeedsUpdate()`.
        * The engine's own completion task, when it runs later, finds no task and does nothing
          (`FParallelAnimationCompletionTask::DoTask`, `SkeletalMeshComponent.cpp:426`).
        * The revision moves at most once per frame (`UpdateBoneTransformRevisionNumber` keeps the frame's first
          previous value, `SkinnedMeshComponent.cpp:1133-1151`). The refresh only runs in a frame where it hasn't moved
          yet (else `CirclePoseIdleTime` would have been reset), so a refresh that flips always shows.
        * Counted for the PIE harness (`Burrower|Bridges`, Transient, VisibleInstanceOnly, BlueprintReadOnly):
          * `CirclePoseRefreshCount` (`circle_pose_refresh_count`): refreshes after which the revision moved.
          * `CirclePoseRefreshRetryCount` (`circle_pose_refresh_retry_count`): of those, the ones that needed the
            second call.
          * `CirclePoseRefreshStaleCount` (`circle_pose_refresh_stale_count`): tries where the revision still hadn't
            moved after the second call, for example update rate optimizations skipping that frame's evaluation,
            `bEnableAnimation` off, no bones, a leader pose. The first one logs a Warning with the tick option,
            `bEnableAnimation`, URO, the anim instance, leader pose, whether an anim task was pending at the first
            call, the bone count and the revision. The idle timer is reset either way, so it tries again 0.1 s later,
            not every frame.
          * The pending-task field is read before the first call (fourth re-review). It used to be read after the
            second, where it is always 0: with no tick function `bBlockOnTask` is true, so the first call waits for a
            pending task and releases it, and a call without a tick function never dispatches one. Only the
            AutoRTFM / Verse transactional path differs.
      * Gate (third re-review): the refresh runs only while the mesh's option is `AlwaysTickPose`. Under the other
        options left at this point (`AlwaysTickPoseAndRefreshBones` returns earlier), the anim graph doesn't update
        while unrendered. Checked in `SkeletalMeshComponent.cpp`:
        * `OnlyTickPoseWhenRendered`: no `TickPose` at all (`ShouldTickPose`, `:1883-1916`, needs `<= AlwaysTickPose`
          or rendered).
        * `OnlyTickMontagesWhenNotRendered`: montages only (`AnimInstance.cpp:706-725`, `ShouldOnlyTickMontages`
          `:1676-1683`).
        * `OnlyTickMontagesAndRefreshBonesWhenPlayingMontages`: refreshes the bones itself while a montage plays
          (`ShouldUpdateTransform`, `:1876-1878`) and doesn't tick otherwise.
        * A refresh under those would evaluate a graph that hasn't moved, so it is skipped, with one Log line per
          Burrower (`circling with the mesh's VisibilityBasedAnimTickOption at N, which doesn't update the anim graph
          while unrendered`). It is logged only when the refresh would otherwise have run, so not while a listen host
          renders it.
        * `ShouldTickPose()` is not the test. It is false for the rest of the frame once the mesh has ticked its pose
          (`PoseTickedThisFrame`, which is exactly the case above). It is also true while a montage plays under
          `OnlyTickMontagesWhenNotRendered` (montages only) and under
          `OnlyTickMontagesAndRefreshBonesWhenPlayingMontages` (full update + self refresh, so the revision moves
          anyway: `UAnimInstance::UpdateAnimation`'s early out, `AnimInstance.cpp:709`, needs
          `ShouldOnlyTickMontages`, or `ShouldOnlyTickMontagesAndRefreshBones` with no montage playing).
      * Considered, not done: `GetMesh()->PrimaryComponentTick.AddPrerequisite(this, PrimaryActorTick)` on the server,
        so the mesh ticks after the actor and no task can be pending at the refresh. It looks safe for each point
        checked:
        * No cycle: CMC, then the actor, then the mesh; nothing in Aura makes the actor wait for the mesh.
        * `SampleDeathMotion` reads only the actor.
        * The bridge switch's revision wait would only get shorter.
        * Clients would keep the engine order.
        * The anim update (`NativeUpdateAnimation`'s path follow) would see this tick's turn.
        * Not done all the same: it would make the server's bridge check always see the mesh's own refreshes one frame
          late, and change the order of everything on the mesh on the server and the listen host, for a case the retry
          already covers in either order. So the tick order stays as it was tested.
      * About 10 refreshes a second instead of one per frame, and none while something else refreshes the bones (a
        listen host rendering it moves the revision every frame; the switch near a bridge). The hit bodies trail the
        body by at most 0.1 s; circling, the bend in mesh space changes slowly, so that is the body wave's phase, not
        metres. None with `bNoSkeletonUpdate`, nor while chasing (as at HEAD: the chase refreshed only near a bridge).
      * Not gated on `bCollapseBridgesOnTouch`: it is for the hit bodies, not the bridge check.
  * While wanted and for `BridgePoseHoldTime` (1 s) after, the mesh gets `VisibilityBasedAnimTickOption =
    AlwaysTickPoseAndRefreshBones`; then the option saved at the switch on. The hold stops it flicking at the edge of
    the reach. At death (`HandleBurrowerDeath`) it goes back at once, so the corpse keeps the option the mesh had
    before the switch (unless someone else changed it meanwhile; a yielded switch puts nothing back). There is no
    EndPlay override; the death is the only other switch off. Clients never switch.
  * **One-tick delay.** The mesh ticks in TG_PrePhysics after the CMC, but not in any order against the actor's Tick,
    so the first refresh comes later in the switching frame or in the next one. The anim instance kept updating under
    AlwaysTickPose (`DispatchParallelTickPose` runs the parallel update without evaluation), so that first refresh
    already has the wave and the path bend. The rig's hose and cable dynamics may pop once on the server; they carry no
    bridge capsules. `SetBridgePoseRefresh(true)` remembers `GetBoneTransformRevisionNumber()`, which moves with every
    refresh (`FlipEditableSpaceBases`, once per frame). `IsBridgePoseUsable` is false until it moves, and that check
    skips the capsules in both passes and tests only the rotor box. The rotor box needs no pose: it is attached to the
    mesh, not to a bone. The lead time puts the switch at least one check before the body can reach the bridge, so the
    skipped check can't be the one that would have touched it.
  * After 0.5 s (`BridgePoseMaxWaitTime`) without a refresh the pose is used as it is, with one warning. That covers
    `bNoSkeletonUpdate` or a mesh that doesn't tick.
  * With the refresh off (not yielded), no live bridge has been within reach for the hold, so the pose is used as it
    is: it can't reach a live bridge's pieces. A listen host that renders the Burrower refreshes anyway; the switch
    costs nothing then.
  * Cost: the full rig evaluation per frame on the server while it is on. Since the re-review the server refreshes the
    bones every frame only while a live bridge is within reach of the body (plus the 1 s hold), not while it circles:
    circling a player or a ship away from the bridges costs the circling refresh, about 10 evaluations a second (on
    the game thread, not the anim worker). The PIE harness now leaves the server copies' option alone
    (`orbit.server_default_tick`) and records the switch.
* **Pass 1, collision (kept).** Capsule world = element x the bone's component-space transform x the mesh's component
  transform; radius and half height + padding. Plus the RotorBox (scaled extent + padding), stretched back along its X
  over the distance moved since the last bridge check (under 30 m): chasing a ship it moves up to about 9 m per check,
  more than the head is wide.
  * Query: `World->OverlapMultiByObjectType(..., FCollisionObjectQueryParams(ECC_WorldStatic), MakeCapsule / MakeBox at
    the shape's rotation, FCollisionQueryParams(.., this))`. It tests the bridge's real collision exactly: the wooden
    bridge's deck cubes and the stone bridge's invisible walk colliders are PCG ISMs with the BlockAll profile
    (WorldStatic, per-instance bodies). 6 queries (5 capsules + box) per 0.1 s per Burrower. WorldDynamic is left out on
    purpose: the hex tiles are WorldDynamic (hundreds of instance bodies round the rotor) and no bridge piece is. The
    tile props (WorldStatic) come back too and are skipped by owner.
  * A hit counts when its component's owner is an `AMyHexBridge`, or an actor attached to one (a torch), that is not
    `IsCollapsingOrCollapsed()`. Touch point = the closest point of the touched instance's body to the shape's centre
    (`GetBodyInstance(NAME_None, true, ItemIndex)->GetSquaredDistanceToBody`), else the shape's centre.
  * Checked 2026-11-29 (attached-actor pieces): `FindOwningBridge` walks the owner and then up to two attach parents
    (`GetAttachParentActor`). That covers a torch's own component (torch -> bridge) and a component of a torch's child
    actor (child -> torch -> bridge). It is a few pointer reads per hit, so no change was needed. It doesn't filter out
    replicated attached actors the way the bridge's `GetPieceActors` does. Nothing replicated is attached to a bridge
    (no project code attaches anything to one), and an overlap with such an actor would be at the bridge anyway. Today
    there is nothing on the torch for pass 1 to hit: B_BridgeTorchFire is a scene root, a point light and a timeline.
* **Pass 2, every piece (2026-11-29, review item 4: "any part of the bridge").**
  * Shapes: the same capsules as world segments (centre +- the capsule's Z x the scaled half core, radius x scale +
    padding) and the same swept rotor box (+ padding). The box's transform scale is ignored; the extent is world size,
    as `FindGeometricTouch` takes it. `BodyBounds` is the AABB round all of them.
  * Bridges: every `GetLiveBridges()` bridge whose `GetPiecesBounds()` is valid and meets BodyBounds, and that pass 1
    didn't touch. Each gets `FindGeometricTouch(starts, ends, radii, box, extent, point)`, which tests every PCG piece,
    colliding or not, as its mesh bounds box through the instance transform (hex_api.md section 9). On a touch the
    bridge is touched at that point.
  * So the stone bridge's visible spans, edge stones, snow and rock layers (all NoCollision) now count. A body passing
    under the stone deck through the rock layers alone collapses it (harness `stone_below`). The 2026-11-28 "misses by
    design" no longer holds.
  * Since 2026-11-29 the bridge's pieces also include the parts of the actors attached to it. These are the graph's
    spawned actors, which `GetPieceActors` gathers the same way `StartCollapse` does (and did at HEAD): the actors
    attached to any of the bridge's components (`AActor::GetAttachedActors`, not recursive), valid, not replicated.
    A part is a mesh drawn in game or anything with physics collision, plus the same for the actors of their child
    actor components. Each is an oriented box from its own bounds, at the component's transform at the time of the
    query (hex_api.md section 9, "Attached actors"). `GetPiecesBounds()` includes them, so the pose switch's "near"
    test sees them too.
    * The pieces are cached again when the number of components attached to the bridge's root changes after the graph
      generated (`RefreshPiecesIfAttachChanged`, one compare per call). That catches a late attach to the root, which
      is where PCG's Spawn Actor attaches. A late attach to another bridge component is gathered at the next cache
      (a later root change, or a new generation) but doesn't trigger one; nothing attaches there today. Kept that way
      rather than gathering root attachments only, so the collapse still removes every attached actor as at HEAD.
    * Nothing changes for today's bridges: the torch fire actor has no part (a light), and the torch stick was already
      an ISM piece. The Burrower side is unchanged.
* Then, after both passes, each touched bridge once: `CollapseWholeFrom(point)`. Log:
  `<Burrower> touched <Bridge> at X=.. Y=.. Z=.. (its collision|a piece): the whole bridge collapses`. The harness
  matches "touched" + "the whole bridge collapses".
* Timing, the fixed interface: `BridgeCheckLastMs`, `BridgeCheckMaxMs`, `BridgeCheckCount` (Transient,
  VisibleInstanceOnly, BlueprintReadOnly, `Burrower|Bridges`; Python `bridge_check_last_ms`, `bridge_check_max_ms`,
  `bridge_check_count`).
  * `FPlatformTime::Seconds()` runs around the whole check: the pose test, both passes, the debug draw.
  * It stops before the `CollapseWholeFrom` calls. Those are a one-off per bridge that starts its collapse and
    multicast, not the check's cost.
  * The per-tick `UpdateBridgePoseRefresh` (one GetLiveBridges and a box distance per bridge) is not in it.
* Still missed:
  * A bridge whose graph never generates in play, for example one placed with editor-generated PCG. OnGraphGenerated
    never fires there, so it has no PiecesBounds: only pass 1 sees it, and it never counts as near for the switch.
    The same holds when the server's generation was cancelled or aborted (only the "Process Graph was called but
    aborted" warning; unlikely, the spline has its points by BeginPlay).
  * Bridge debris, which is spawned on a separate holder actor.
  * A component added to an attached actor after the pieces were cached, and PCG GPU / procedural instances
    (`UPCGProceduralISMComponent`, not an ISM) if a bridge graph ever switches to them.
* Debug: `Aura.Burrower.DebugRotorBox 2` draws the checks' capsules and box (magenta, red where pass 1 touched a bridge
  piece) and an orange sphere at a pass-2 touch point. A check that skipped the capsules draws none.
* Compile check 2026-11-29 (pose switch + pass 2): `BurrowerCharacter.cpp` with the SDK clang 20 and the real
  `Module.Aura.1.cpp.o.rsp` (source and outputs swapped to the scratchpad). The clone's UHT output is from the
  2026-11-28 build. Result: no errors, no warnings (-Wall -Werror -Wshadow).
  * Its undefined `AMyHexBridge` symbols (`GetLiveBridges`, `FindGeometricTouch`, `CollapseWholeFrom`,
    `IsCollapsingOrCollapsed`) match the definitions in the bridge agent's `MyHexBridge.o` from the current source.
  * New engine calls (`GetBoneTransformRevisionNumber`, inline) and fields (`VisibilityBasedAnimTickOption`) are public.
  * No UFUNCTION added. The three timing UPROPERTYs are new, and `GENERATED_BODY()` is still on line 39 (the forward
    declaration of `AMyHexBridge` is inline, `TArray<class AMyHexBridge*>`), so the old generated.h matched. UBT
    regenerates UHT; restart the editor for the new UPROPERTYs. Nothing was run in Unreal.
* Compile check 2026-11-29, second re-review (circling refresh, early out, comments): `BurrowerCharacter.cpp`,
  `BurrowerAnimInstance.cpp`, `BurrowerSpawnSubsystem.cpp`, `MyHexBridge.cpp`, `MyHexBridgeSubsystem.cpp`,
  `MyHexMinimapSubsystem.cpp` and `MyHexPlatform.cpp` (the changed files and every includer of the changed headers),
  one at a time, the same way: no errors, no warnings. New engine calls: `RefreshBoneTransforms()` (public, ENGINE_API)
  and `bNoSkeletonUpdate` (public). The header adds two plain members below `GENERATED_BODY()` (line 39); the
  `OrbitCaptureMargin` and `bRefreshBonesOnServer` comments changed, which only changes their tooltip in the next UHT
  run. Nothing was run in Unreal.
* Compile check 2026-11-29, third re-review (circling refresh retry + gate + counters, `GetShipHullCircle`, the
  static-parts comments in `MyHexBridge.h`): `BurrowerCharacter.cpp`, then every includer of `BurrowerCharacter.h`
  or `MyHexBridge.h` (`BurrowerSpawnSubsystem.cpp`, `BurrowerAnimInstance.cpp`, `MyHexBridge.cpp`,
  `MyHexBridgeSubsystem.cpp`, `MyHexMinimapSubsystem.cpp`, `MyHexPlatform.cpp`), one at a time, the same way: no
  errors, no warnings. New engine calls: `ShouldUseUpdateRateOptimizations()` (public, ENGINE_API),
  `IsRunningParallelEvaluation()`, `GetNumComponentSpaceTransforms()` (public, inline), `bEnableAnimation`,
  `LeaderPoseComponent` (public). The three counters are new UPROPERTYs and the two log flags plain members, all below
  `GENERATED_BODY()` (still line 39). `GetShipHullCircle` is a plain static (no UFUNCTION), its `AAirshipPawn`
  declared inline (`const class AAirshipPawn*`), so no line moved above it. `MyHexBridge.h` only changed comments
  (`GENERATED_BODY()` still on line 99). UBT regenerates UHT; restart the editor for the counters. Nothing was run in
  Unreal.
* Compile check 2026-11-29, fourth re-review (ship-borne despawn from the ship circle, `GetShipCaptureRadius` and the
  two height getters instead of the by-name reflection lookup, the stale warning's pending-task field read before the
  first call, comments in `BurrowerSpawnSubsystem.h` and on `DespawnDistance`): `BurrowerCharacter.cpp`,
  `BurrowerSpawnSubsystem.cpp`, then every other includer of `BurrowerCharacter.h`, `BurrowerSpawnSubsystem.h` or
  `BurrowerSettings.h` (`BurrowerAnimInstance.cpp`, `MyGameMode.cpp`, `MyGameModeLobby.cpp`), one at a time, the same
  way: no errors, no warnings. `BurrowerSpawnSubsystem.o`'s undefined `GetShipCaptureRadius` and `GetShipHullCircle`
  match the definitions in `BurrowerCharacter.o`. The new getters are plain members (no UFUNCTION) below
  `GENERATED_BODY()` (line 39); `BurrowerSettings.h` (line 23) and `BurrowerSpawnSubsystem.h` (line 37) only changed
  comments below theirs, so no UHT change beyond the `DespawnDistance` tooltip. The three counter UPROPERTY names are
  unchanged. Nothing was run in Unreal.

### Compile check (2026-11-28)
* Nothing run in Unreal. `BurrowerCharacter.cpp` compiled with the SDK clang 20 from `Engine/Source`, the real
  `Module.Aura.1.cpp.o.rsp` with the source swapped and the outputs in the scratchpad: **no errors, no warnings**
  (-Wall -Werror -Wshadow). This clone's own UHT dir is from 2026-11-21 and has no Airship generated headers, so the
  include dir was a scratch overlay (`bwob/tools/make_uht_overlay.py` -> `bwob/bc_uht`: byte-identical headers take
  AuraRedo3's generated.h, changed ones get the line numbers remapped). The Burrower header adds only UPROPERTYs (no
  UFUNCTION) and its `GENERATED_BODY()` stays on line 39, so no stale-UHT symbol is involved there. The call to
  `CollapseWholeFrom` / `IsCollapsingOrCollapsed` compiled against the bridge agent's new declarations in MyHexBridge.h
  (present at check time). New engine symbols (`FBodyInstance::GetSquaredDistanceToBody`,
  `FAnimationRuntime::GetComponentSpaceTransformRefPose`, `FOverlapResult::GetItemIndex`,
  `USkinnedMeshComponent::GetPhysicsAsset`, `DrawDebugCircle` / `DrawDebugCapsule`) are exported by
  libUnrealEditor-Engine.so. Real verification = the lead's UBT build (UHT regenerates; restart the editor for the new
  UPROPERTYs).
