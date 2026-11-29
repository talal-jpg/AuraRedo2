# Hex tile activation API for the Burrower's rotor box

Source read: `Source/Aura/Public/Actors/MyHexPlatform.h` (all), `Source/Aura/Private/Actors/MyHexPlatform.cpp` (all of the
activation, grid, tile info, props and lead code; the paving section 2599-4588 only skimmed, it doesn't touch activation),
`MyHexBridgeSubsystem.cpp` (registration, InitPlatformEntry, IsPlatformCollapsing, edges), `MyHexBridge.cpp` (tile
collapse binding), `MyHexMinimapSubsystem.cpp` (tile collapse binding), `MyHexBridgeBuilder.cpp` (edges),
`MyHexPillarBreakSubsystem.h` (break budget), `MyGameState.cpp` (lead activation).
Line numbers below are for the clone at `/home/claude/AuraRedo2` as it is now.

No engine headers are in this container. Every engine API used below is an old, stable one (FTransform, FBox, FVector,
UWorld::OverlapMultiByObjectType, FOverlapResult::GetActor / GetComponent, which the project already uses in
GA_Electrocute.cpp / GA_Shards.cpp with `#include "Engine/OverlapResult.h"`).

---

## 1. How a tile is activated today (server)

| Step | Where | What it does |
|---|---|---|
| Gate | `BeginPlay` 192, `NotifyBridgesReady` 487, `NotifyLeadLanded` 498, `TryStartCollapsing` 511 | `bBridgesReady` (set by UMyHexBridgeSubsystem after the platform's batch is planned, or in BeginPlay when there is no subsystem / `bWaitForBridgesBeforeCollapsing` is off) and `bLeadLanded` (AMyGameState calls NotifyLeadLanded on every platform behind the lead's platform, `SplineDistance <= lead - CollapseStartBehindLead`, so the lead's own platform waits; a platform with no SplineDistance starts once the lead has been on it and stands on another platform). `LeadLandedTime` is stamped when it latches. Both true (or `!bCollapseOnlyWhenLeadLands`) -> `StartCollapsing`. |
| Start | `StartCollapsing` 355 | Once (`bCollapseStarted`), `FreezePath()`, chain length from the tile count (`GetCollapseChainLength` 473: tiles / `CollapseChainsPerPlatform`, clamped 1..15), looping `UpdateCollapse` timer whose first chain is `FirstCollapseDelay` after `LeadLandedTime` (so a platform whose bridges were late catches up). |
| Chains | `UpdateCollapse` 389, `GetCollapseDuration` 434, `GetCollapseSpeedAlpha` 445 | Every `CollapseUpdateInterval`: progress += elapsed / duration, then chains until the reserved tiles reach the target (first chain at once, every tile reserved at progress 1). The duration is the same for every platform size, so platforms at one SplineDistance start and finish together. It goes from `CollapseDurationNearLead` (up to `CollapseEaseStartDistance` behind the lead's platform) to `CollapseDurationFarBehind` (at `CollapseFarBehindDistance`), the speed easing in (`CollapseEaseExponent` or `CollapseSpeedCurve`). Stops when `HexMap` is empty. |
| Pick | `ActivateRandomChain` 1718, `CountFreeTiles` 1703, `GenerateChain` 1637, `GetNeighbors` 1596 | Random start among live tiles not in `PendingActivationTiles`, random walk of up to the chain length of live, unreserved neighbours; that many free tiles or fewer left = all of them. The chain is added to `PendingActivationTiles` (server only, not replicated). |
| Stagger | `ActivateChain` 1771 | First tile now, tile i after `i * CollapseTileStep` (0.1 s; weak-lambda timers calling `ActivateHex`). |
| Activate | `ActivateHex` 1817 | Authority; returns (dropping any reservation) if already in `LocalActivatedTiles` or not in `HexMap`; `ActivatedTiles.Add(Coord)` (replicated); `ActivateHexLocal(Coord)`; `PendingActivationTiles.Remove(Coord)`. |
| Local | `ActivateHexLocal` 1891 | Reads the instance's world transform and custom data, `RemoveHexInstance` (ISM uses `SetRemoveSwap`, so the last instance moves into the hole; `HexMap` / `InstanceToHex` are repaired, 2046-2106), adds to `LocalActivatedTiles`, plays the far break or queues the Geometry Collection break (UMyHexPillarBreakSubsystem) or the skeletal fall, and broadcasts `OnHexTileActivated`. |

Replication: only `ActivatedTiles` (TArray<FIntVector>, append only, `ReplicatedUsing = OnRep_ActivatedTiles`) carries
the activation state. Clients run `ApplyActivatedTiles(true)` -> `ActivateHexLocal` for every coord they haven't done
(`LocalActivatedTiles` is per machine). Late joiners: the initial bunch arrives before BeginPlay builds the grid, so
`BeginPlay` calls `ApplyActivatedTiles(false)` (tiles removed without effects). The platform is `bAlwaysRelevant`.
`PendingActivationTiles`, `bCollapseStarted`, `bBridgesReady` and `bLeadLanded` are server only.

Who listens to `OnHexTileActivated` (every machine): the platform itself (`HandleTileActivated` 4774: removes the tile
from `TileInfos`, drops a pending prop regeneration, breaks the tile's props near / far / remove-only), every bridge
ending on the platform (`AMyHexBridge::OnPlatformTileActivated` MyHexBridge.cpp 251 -> `NotifyEndTileCollapsed` -> the
bridge collapses or is destroyed), and the minimap (`UMyHexMinimapSubsystem::OnTileActivated` 249: clears the cell).

## 2. Activating a tile outside the normal collapse flow

`ActivateHex` is self-contained and already used without chains: `DebugBreakTiles(0)` (2364, console
`Aura.BreakTopPlatform 0`) calls it on every tile. Nothing downstream assumes chains:

* Chains read `HexMap` and `PendingActivationTiles` live, so holes are fine. A tile that a running chain has reserved
  and the rotor takes first: `ActivateHex` removes it from `PendingActivationTiles`; the chain's later timer calls
  `ActivateHex` again, which returns at the `LocalActivatedTiles` check. Safe.
* `UpdateCollapse` counts tiles gone some other way as reserved (so the rest keeps to the schedule) and stops when
  `HexMap` is empty, so a platform the rotor emptied stops its own timer.
* Props, bridges and minimap react through `OnHexTileActivated` on every machine, whoever called `ActivateHex`.
  The first fallen tile freezes the props (`AreTilePropsFrozen` checks `LocalActivatedTiles`), same as a chain.
* Bridges: an end tile cut by the rotor collapses that bridge (players on it fall). Its walkway stays
  (`UnregisterPathBridge` -> `RetainedPathStarts`). Culling ("bridges holding a platform alive", `IsAnyPlayerOnPlatform`)
  only looks at players and bridges, not tiles, so it is unaffected.
* AMyGameState / lead: ranks players by the SplineDistance of the platform they landed on; nothing counts tiles.
  Rotor activations don't call `StartCollapsing` or `NotifyLeadLanded`, so a bitten platform keeps its own gate.
* Bottom vs top platforms: same code path; only the break assets differ. The API handles both; the burrower can
  filter with `IsBottomPlatform()` if it should cut only one chain.

**One real hazard: tiles must not fall before the bridges are planned.** `UMyHexBridgeSubsystem::InitPlatformEntry`
(MyHexBridgeSubsystem.cpp 5018, comment "Nothing has collapsed yet, so the cached EdgeInstances indices are valid")
reads `Platform.EdgeInstances` (instance index -> missing neighbours, cached at the end of `BuildHexGrid`) through
`InstanceToHex`. A removal swaps the last instance into the hole, so after one fallen tile the cached indices point at
other tiles: edges would be attributed to the wrong tiles and bridges built from wrong spots. Platforms register in
BeginPlay and are planned within `MaxBuildDelay` (0.5 s), then get `NotifyBridgesReady`. The new API therefore does
nothing until `bBridgesReady` (the same gate the normal collapse waits for). With `bWaitForBridgesBeforeCollapsing`
off, `bBridgesReady` is set in BeginPlay and the race is open, exactly as it already is for the normal collapse.
(AMyHexBridgeBuilder, the debug/editor bridge builder, also reads the cached EdgeInstances; existing behaviour.)

Other side effects worth knowing:
* `UMyHexBridgeSubsystem::IsPlatformCollapsing` is `bCollapseStarted && ...`, so a platform with rotor holes that
  hasn't started collapsing can still be paired by later bridge batches; they use live edges only (`LiveEdges` skips
  collapsed edge tiles, `DeadTiles` marks fallen tiles). Acceptable.
* Break budget: `TopPillarBreak.MaxSpawnsPerFrame = 2`, `MaxQueueTime = 0.5 s` (shared by top and bottom). A rotor
  check takes a handful of tiles, so the queue keeps up; a break older than 0.5 s is dropped (tile just vanishes).
  Effects only play near the local player (`BreakEffectsMaxDistance` 50 m, far breaks to 200 m), so a rotor far from
  everyone costs only the instance removal and the replicated coord.
* `ActivatedTiles` grows by one FIntVector per tile, max 331 per platform at GridSize 10 (well under
  `net.MaxRepArraySize` 2048).
* Without Geometry Collections set, the fallback skeletal-mesh fall pillar is QueryAndPhysics and blocks every
  channel (object type: the USkeletalMeshComponent default), so it can stop a burrower capsule that blocks that type.
  The GC pieces don't block pawns (`bBlocksPawns` false).

## 3. Tile geometry: spaces and bounds

* `HexPillarsISM` is the root component, so ISM component space = actor space. `AddHexInstance` adds instances
  relative to the component.
* Instances: location `(HexToWorld(Q, R), 0)`, yaw `-60 * OutwardSide` (pillar +X towards the outline), scale
  `(HexRadius/100, HexRadius/100, Z)` with per-tile Z on top platforms and one Z (`HexRadius/100 * HexPillarBottomScaleZ`)
  on bottom ones. Pivot at the top of the pillar (the mesh hangs below).
* `FHexTileInfo` (built once in `BuildTileInfos` 2401, removed from `TileInfos` when the tile falls, on every machine):
  * `LocalBounds`: the mesh bounding box through the instance transform **with the rotation removed**. The pillar is a
    regular hexagon with flat sides on +-X, so its 60 degree turns cover the same ground; the box is X +-apothem,
    Y +-circumradius, Z = full pillar height. Actor space.
  * `LocalTopCenter`: `(instance X, instance Y, LocalBounds.Max.Z)`. Actor space.
  * `Apothem`: mesh X half size times the instance X scale (actor space cm, same on every tile of a platform).
* `HexMap` (coord -> current instance index) and `InstanceToHex` (index -> coord) are live; indices change on every
  removal, so never cache an instance index. Use coords.
* To world: `HexPillarsISM->GetComponentTransform()` (= actor transform). A tile's world OBB from its AABB: centre
  `T.TransformPosition(LocalBounds.GetCenter())`, axes `T.GetUnitAxis(X/Y/Z)`, half sizes
  `LocalBounds.GetExtent() * T.GetScale3D().GetAbs()` (exact even with non-uniform actor scale, because the box is
  axis-aligned in actor space). Instance world transform: `HexPillarsISM->GetInstanceTransform(HexMap[Coord], Out, true)`.
* On the server `TileInfos` keys == `HexMap` keys (both built in BeginPlay, both lose a tile in the same
  `ActivateHexLocal` call).

## 4. Collision: one overlap query to find candidate platforms

* C++ (constructor, MyHexPlatform.cpp 73-79): `HexPillarsISM` is `QueryAndPhysics` and blocks **every channel**.
  Its object type is not set in C++, so it is the one from UStaticMeshComponent's default profile `BlockAll`:
  **WorldStatic**. No custom channels or profiles exist in Config/DefaultEngine.ini.
  The Blueprints (BP_MyHexPlatform, BP_MyHexPlatformBottom) are LFS pointers here, so a Blueprint override of the
  component's collision cannot be ruled out: check HexPillarsISM > Collision in both Blueprints on the user's machine.
* An ISM has one physics body per instance, so `OverlapMultiByObjectType` with a box finds the platform as soon as the
  box touches any pillar's collision, through the physics acceleration structure, without iterating actors. The
  result's `GetComponent()` is the ISM (the platform's root) and `ItemIndex` the instance index (not needed here).
* Filter results by `Cast<AMyHexPlatform>(Overlap.GetActor())` **and** `Overlap.GetComponent() == Platform->GetRootComponent()`:
  the platform also owns its PCG prop ISMs, falling skeletal pillars and Geometry Collection pieces.
* Query on WorldStatic + WorldDynamic object types (covers a Blueprint that switched it), ignore the burrower itself.
* The tile collision may be a little smaller than the mesh bounds the exact test uses, so give the query box a small
  margin (10-25 cm). The query only finds candidates; the exact test in the platform decides.
* Don't use overlap events for this: the RotorBox rides on a moving skeletal mesh, so `bGenerateOverlapEvents` would
  run `UpdateOverlaps` against the tile bodies on every move. The RotorBox can be `NoCollision` (or QueryOnly, ignore
  all, no overlap events) because the burrower queries with its transform and extent explicitly.

## 5. The test: why an exact hex-prism separating-axis test

The pillar is a hexagonal prism; the rotor box is an oriented box. Testing the pillar's AABB (`LocalBounds`) over-reaches
at the hexagon's corners by up to 0.43 x circumradius (43 cm at HexRadius 100), on top of the box padding. The exact
test costs the same:

* Both shapes are **zonotopes** (sums of line segments): the box is the sum of its three half axes; a regular hexagon
  is the sum of three segments one side long, one parallel to each pair of opposite sides, and the prism adds its height.
  Two zonotopes are apart exactly when the cross product of some two of their segments separates them, so testing
  the cross products of every pair of the 7 segment directions (21 axes at most) is exact, not conservative.
* Done in the platform's actor space, where every pillar is axis aligned and shares the same side directions: the axes
  and the box's reach along them are computed once per call; per tile only the centre offset and the tile's half
  height change. The box goes into actor space exactly with `InverseTransformPosition` / `InverseTransformVector` (with
  a non-uniform actor scale it becomes a parallelepiped, still three segments, still exact).
* Per tile: an AABB reject against `LocalBounds` (6 compares), then at most 21 dot products. A platform has at most 331
  tiles. Negligible at 20 Hz.
* Touching counts as overlapping. Directions within ~0.006 degrees of parallel are skipped (their face is a sliver);
  that can only report a touch up to a fraction of a mm early.
* Checked in Python against an independent polyhedron separating-axis test (vertex projections on all face normals and
  edge cross products): 24,000 random boxes (rotated, yaw only, axis aligned, and sheared by a non-uniform frame
  scale), 0 disagreements. In a sample of boxes near a tile's corners about a fifth of the AABB hits missed the actual
  hexagon. Script: `/tmp/claude-0/-home-claude/90ee2597-e224-5d35-9bdb-c168adc8483b/scratchpad/ue/hexsat/test.py`.

Assumption: HexPillar and HexPillarBottom are regular hexagons, flat sides on +-X, centred on the pivot in XY (BuildHexGrid
and `FHexTileInfo::Apothem` already assume this; the grid wouldn't tile otherwise).

Decision on tiles a chain has already reserved (`PendingActivationTiles`, will fall within 1.4 s): **they go now**
(the user asked for activation "as soon as" the box overlaps a tile; otherwise the rotor would visibly pass through
standing pillars). Tiles that already fell are skipped (they are no longer in `TileInfos` / `HexMap`). To skip
reserved tiles instead, add `|| PendingActivationTiles.Contains(Coord)` to the `continue` in the activation loop.

## 6. Code

### 6.1 Header (`Source/Aura/Public/Actors/MyHexPlatform.h`)

Public, after `void DebugBreakTiles(int32 NumChains);` (line 260):

```cpp
	/**
	 * Server. Collapses now every standing tile whose pillar touches the box, through ActivateHex like the
	 * platform's own chains, so it replicates and the props, bridges and minimap follow. BoxExtent is the box's
	 * half size in world cm (a UBoxComponent's GetScaledBoxExtent); only BoxToWorld's location and rotation are
	 * used. Tiles a running chain has reserved go now too. Does nothing until the bridges are built (they are
	 * planned from the untouched edges). Returns how many tiles it collapsed.
	 */
	int32 ActivateTilesInWorldBox(const FTransform& BoxToWorld, const FVector& BoxExtent);

	/**
	 * Cheap test: false when the box can't touch any tile (the bounds of the grid as built). ActivateTilesInWorldBox
	 * does it first itself. Any machine.
	 */
	bool CouldWorldBoxTouchTiles(const FTransform& BoxToWorld, const FVector& BoxExtent) const;
```

Private, after `TMap<FIntVector, FHexTileInfo> TileInfos;` (line 1200):

```cpp
	/** Every tile's LocalBounds together, as built (BuildTileInfos). Doesn't shrink as tiles fall. */
	FBox TilesLocalBounds = FBox(ForceInit);
```

### 6.2 `BuildTileInfos` (MyHexPlatform.cpp 2401): two added lines

```cpp
void AMyHexPlatform::BuildTileInfos()
{
	TileInfos.Reset();
	TilesLocalBounds = FBox(ForceInit);                       // added

	...
		Info.LocalBounds = Box;
		TilesLocalBounds += Box;                              // added
		Info.Apothem = static_cast<float>(MeshBox.GetExtent().X * InstanceTransform.GetScale3D().X);
	...
```

### 6.3 New section in MyHexPlatform.cpp

Insert after `IsTileCollapsed` (ends at line 2263), before `// GetEdges`. No new includes (CoreMinimal covers FBox,
FTransform, EAxis; the ISM header comes through MyHexPlatform.h).

```cpp
// =============================================================================
// Activation by a box (server; the Burrower's rotor)
// =============================================================================

// Named, not anonymous: the unity build compiles this file together with others
namespace HexBoxTest
{
	/** A world box in the platform's actor space (a parallelepiped there when the actor has a non-uniform scale). */
	struct FBoxInActorSpace
	{
		FVector Centre = FVector::ZeroVector;

		/** Centre to the middle of each face, one per box axis. */
		FVector HalfAxes[3] = { FVector::ZeroVector, FVector::ZeroVector, FVector::ZeroVector };

		/** Exact axis-aligned bounds of it. */
		FBox Bounds = FBox(ForceInit);
	};

	/** A candidate separating axis: the box's reach along it, and a pillar's per cm of half side and of half height. */
	struct FAxis
	{
		FVector Dir = FVector::ZeroVector;
		double BoxReach = 0.0;
		double SideReach = 0.0;
		double UpReach = 0.0;
	};

	using FAxes = TArray<FAxis, TInlineAllocator<21>>;

	static FBoxInActorSpace ToActorSpace(const FTransform& ActorToWorld, const FTransform& BoxToWorld, const FVector& BoxExtent)
	{
		static const EAxis::Type BoxAxes[3] = { EAxis::X, EAxis::Y, EAxis::Z };

		FBoxInActorSpace Box;
		Box.Centre = ActorToWorld.InverseTransformPosition(BoxToWorld.GetLocation());

		FVector Reach = FVector::ZeroVector;

		for (int32 Axis = 0; Axis < 3; ++Axis)
		{
			// Undoes the actor's rotation and scale, so it is exact whatever the actor transform
			Box.HalfAxes[Axis] = ActorToWorld.InverseTransformVector(BoxToWorld.GetUnitAxis(BoxAxes[Axis]) * FMath::Abs(BoxExtent[Axis]));
			Reach += Box.HalfAxes[Axis].GetAbs();
		}

		Box.Bounds = FBox(Box.Centre - Reach, Box.Centre + Reach);
		return Box;
	}

	/**
	 * Separating axes of the box against this platform's pillars. Both are sums of segments: the box of its three
	 * half axes, a pillar of its height and of three horizontal segments, one along each pair of opposite sides
	 * (a regular hexagon is the sum of three segments one side long). Two such shapes are apart exactly when the
	 * cross product of some two of their segments separates them, so these are all the axes needed (21 at most).
	 * Every pillar of a platform has the same directions; only the lengths differ.
	 */
	static void MakeAxes(const FBoxInActorSpace& Box, FAxes& OutAxes)
	{
		FVector Dirs[7];
		int32 NumDirs = 0;

		// The pillar: along each pair of opposite sides (the side's outward direction turned 90 degrees), then up
		for (int32 Side = 0; Side < 3; ++Side)
		{
			const FVector2D Out = AMyHexPlatform::GetHexSideDirection(Side);
			Dirs[NumDirs++] = FVector(-Out.Y, Out.X, 0.0);
		}

		Dirs[NumDirs++] = FVector::UpVector;

		// The box (a zero extent adds nothing)
		for (const FVector& HalfAxis : Box.HalfAxes)
		{
			if (!HalfAxis.IsNearlyZero())
			{
				Dirs[NumDirs++] = HalfAxis.GetUnsafeNormal();
			}
		}

		for (int32 A = 0; A < NumDirs; ++A)
		{
			for (int32 B = A + 1; B < NumDirs; ++B)
			{
				const FVector Dir = FVector::CrossProduct(Dirs[A], Dirs[B]);

				// Parallel: no face between them
				if (Dir.SizeSquared() < 1.e-8)
				{
					continue;
				}

				FAxis& Axis = OutAxes.AddDefaulted_GetRef();
				Axis.Dir = Dir;
				Axis.UpReach = FMath::Abs(Dir.Z);

				for (int32 Side = 0; Side < 3; ++Side)
				{
					Axis.SideReach += FMath::Abs(FVector::DotProduct(Dir, Dirs[Side]));
				}

				for (const FVector& HalfAxis : Box.HalfAxes)
				{
					Axis.BoxReach += FMath::Abs(FVector::DotProduct(Dir, HalfAxis));
				}
			}
		}
	}

	/** Does the box touch the tile's pillar: a regular hexagon of Info.Apothem, as tall as Info.LocalBounds? */
	static bool TouchesPillar(const FAxes& Axes, const FBoxInActorSpace& Box, const FHexTileInfo& Info)
	{
		const FVector Offset = Box.Centre - Info.LocalBounds.GetCenter();

		// A side is 2 * Apothem / sqrt 3 long; each segment reaches half of it either way
		const double HalfSide = Info.Apothem / FMath::Sqrt(3.0);
		const double HalfHeight = Info.LocalBounds.GetExtent().Z;

		for (const FAxis& Axis : Axes)
		{
			if (FMath::Abs(FVector::DotProduct(Axis.Dir, Offset)) > Axis.BoxReach + HalfSide * Axis.SideReach + HalfHeight * Axis.UpReach)
			{
				return false;
			}
		}

		return true;
	}
}

int32 AMyHexPlatform::ActivateTilesInWorldBox(const FTransform& BoxToWorld, const FVector& BoxExtent)
{
	// Server only. Not before the bridges are built: UMyHexBridgeSubsystem reads the edges through the instance
	// indices BuildHexGrid cached (EdgeInstances), and a removed tile reorders them.
	if (!HasAuthority() || !bBridgesReady || IsActorBeingDestroyed() || !HexPillarsISM || TileInfos.IsEmpty())
	{
		return 0;
	}

	const HexBoxTest::FBoxInActorSpace Box = HexBoxTest::ToActorSpace(HexPillarsISM->GetComponentTransform(), BoxToWorld, BoxExtent);

	if (!Box.Bounds.Intersect(TilesLocalBounds))
	{
		return 0;
	}

	HexBoxTest::FAxes Axes;
	HexBoxTest::MakeAxes(Box, Axes);

	// Gathered first: ActivateHex takes the tile out of TileInfos (HandleTileActivated) and HexMap
	TArray<FIntVector, TInlineAllocator<16>> Touched;

	for (const TPair<FIntVector, FHexTileInfo>& Pair : TileInfos)
	{
		if (Pair.Value.LocalBounds.Intersect(Box.Bounds) && HexBoxTest::TouchesPillar(Axes, Box, Pair.Value))
		{
			Touched.Add(Pair.Key);
		}
	}

	int32 NumActivated = 0;

	for (const FIntVector& Coord : Touched)
	{
		// A tile a chain has reserved goes now; the chain's timer then finds it gone
		if (LocalActivatedTiles.Contains(Coord))
		{
			continue;
		}

		ActivateHex(Coord);

		if (LocalActivatedTiles.Contains(Coord))
		{
			++NumActivated;
		}
	}

	return NumActivated;
}

bool AMyHexPlatform::CouldWorldBoxTouchTiles(const FTransform& BoxToWorld, const FVector& BoxExtent) const
{
	if (!HexPillarsISM || TileInfos.IsEmpty())
	{
		return false;
	}

	return HexBoxTest::ToActorSpace(HexPillarsISM->GetComponentTransform(), BoxToWorld, BoxExtent).Bounds.Intersect(TilesLocalBounds);
}
```

Notes on the code:
* `TileInfos.IsEmpty()` is the "nothing standing" test and also guarantees `TilesLocalBounds` was filled (avoids
  touching `FBox::IsValid`).
* Success is counted through `LocalActivatedTiles`, which `ActivateHexLocal` only adds to after the instance is
  removed (`ActivateHex` returns void).
* `ActivateHex` stays protected; the new methods are members, so no access change. `GetHexSideDirection` and
  `FHexTileInfo` are public, so the free helpers can use them.

### 6.4 Burrower side (server, every RotorCheckInterval)

Includes: `Engine/OverlapResult.h`, `Engine/World.h`, `CollisionQueryParams.h`, `Components/BoxComponent.h`,
`Actors/MyHexPlatform.h`.

```cpp
void ABurrowerCharacter::CheckRotorTiles()
{
	if (!HasAuthority() || !RotorBox)
	{
		return;
	}

	const FTransform BoxToWorld = RotorBox->GetComponentTransform();
	const FVector Extent = RotorBox->GetScaledBoxExtent();

	// The tiles are WorldStatic and block everything; WorldDynamic too in case a platform Blueprint changed it
	FCollisionObjectQueryParams ObjectParams;
	ObjectParams.AddObjectTypesToQuery(ECC_WorldStatic);
	ObjectParams.AddObjectTypesToQuery(ECC_WorldDynamic);

	FCollisionQueryParams Params(SCENE_QUERY_STAT(BurrowerRotorTiles), /*bTraceComplex=*/false, this);

	// A little bigger than the box: the tile collision may sit inside the mesh bounds the exact test uses
	TArray<FOverlapResult> Overlaps;
	GetWorld()->OverlapMultiByObjectType(Overlaps, BoxToWorld.GetLocation(), BoxToWorld.GetRotation(), ObjectParams,
		FCollisionShape::MakeBox(Extent + FVector(RotorQueryMargin)), Params);

	TArray<AMyHexPlatform*, TInlineAllocator<4>> Platforms;

	for (const FOverlapResult& Overlap : Overlaps)
	{
		AMyHexPlatform* Platform = Cast<AMyHexPlatform>(Overlap.GetActor());

		// The tile ISM is the platform's root; skip its props, falling pillars and debris
		if (Platform && Overlap.GetComponent() == Platform->GetRootComponent())
		{
			Platforms.AddUnique(Platform);
		}
	}

	for (AMyHexPlatform* Platform : Platforms)
	{
		Platform->ActivateTilesInWorldBox(BoxToWorld, Extent);
	}
}
```

(`RotorQueryMargin`: a float UPROPERTY, e.g. 25 cm.) No platform pointers are kept between checks, so platforms
culled by `bAutoDestroyWhenLeftBehind` are never a problem. Without physics (or for a debug path), the same can be
done with `TActorIterator<AMyHexPlatform>` + `CouldWorldBoxTouchTiles`.

Speed: the box can't skip a tile while `speed * RotorCheckInterval < 2 * Extent.X` (rotor 38 cm deep + 2 x 50 cm
padding = 138 cm -> up to ~27 m/s at 0.05 s). For faster, stretch the box back along its X over the distance moved
since the last check (centre moved back by half of it, `Extent.X` grown by half of it) for both calls.

## 7. Notes for the Burrower author (outside this API, but they decide whether it works)

1. **RotorBox on a skeletal bone is stale on the server.** ACharacter's mesh uses `AlwaysTickPose`, which only
   refreshes bone transforms when rendered. On a dedicated server (and a listen server that isn't looking at the
   burrower) a component attached to bone `Rotor` stays at the last refreshed pose; on a host that sees it, it spins
   and sways with the Control Rig. For a deterministic gameplay box, attach RotorBox to the mesh with no socket at the
   rotor's reference-pose centre (980, 0, 180.5) cm, or attach to the socket and set the mesh to
   `AlwaysTickPoseAndRefreshBones` on the server (costs the full pose every frame). The rotor bone is parented to
   root, so its reference pose doesn't follow the head wave anyway; the padding covers the sway.
2. The burrower's capsule should not be blocked by the tiles (it cuts through them): ignore or overlap WorldStatic
   (and the skeletal fall pillars' object type, if Geometry Collections aren't set).
3. RotorBox collision: `NoCollision` or QueryOnly without overlap events (see section 4).

## 8. Whole-bridge collapse (2026-11-28)

For "as soon as the burrower overlaps any part of the bridge the whole bridge should collapse". Bridge side only;
the Burrower decides what counts as a touch (PA capsules + rotor box against the bridge's colliding ISMs: wooden
cube ISMs, the stone bridge's walk colliders) and calls this on the server.

| What | Where | Notes |
|---|---|---|
| `void CollapseWholeFrom(FVector WorldPoint)` | `AMyHexBridge`, BlueprintCallable, BlueprintAuthorityOnly | Server. Does nothing on a client, while the bridge is being destroyed, or once any collapse has started (`IsCollapsingOrCollapsed`), so calling it every check while touching is fine. Rounds the point to whole cm (what `FVector_NetQuantize` sends), sets `bWholeCollapse` + `WholeCollapseOrigin` (replicated, normal condition), `ForceNetUpdate`, then `MulticastCollapseWholeFrom` (NetMulticast, Reliable). |
| `bool IsCollapsingOrCollapsed() const` | BlueprintPure | `bEndTileCollapsed \|\| bWholeCollapse \|\| bCollapsing`: true once an end tile fell or a whole collapse started, also after it finished. Use it to skip bridges in the touch check. |
| `RunWholeCollapse(Origin)` | private, every machine, once | Reached from the multicast (the server's own call runs it first) or `OnRep_WholeCollapse` (a client that missed the multicast, or a late joiner); `bWholeCollapseRun` makes it run once. Skipped when an end tile already brought the bridge down on that machine. Sets `bEndTileCollapsed` (`MarkCollapsed`), puts the front at the deck point nearest Origin, then `CollapseOrDestroy(IsNearLocalPlayer())`: the same code the end-tile path uses (StartCollapse, or with `CollapseMode` None the server destroys / sets `DestroyDelay`). The server's `FinishCollapse` destroys or sets the lifespan exactly as for an end tile. |
| The front | `StartCollapse` | Piece time = `abs(distance along spline - FrontDistance) / CollapseSpeed + seeded jitter`. FrontDistance is 0 / spline length for the end-tile path (same times as before) or the touch point's distance for a whole collapse, so it spreads both ways from the touch point. Debris only near the local player (DebrisMaxDistance), as before. |
| Late joiner | `OnRep_WholeCollapse` before BeginPlay | Marks the bridge collapsed and returns; BeginPlay then skips the PCG generate (`!bEndTileCollapsed`), as for a late join after an end tile fell. A bridge the server has already destroyed never reaches the client. |
| No rebuild | `UMyHexBridgeSubsystem::NotifyBridgeCollapsing` | `MarkCollapsed` on the server (both triggers, and DebugCollapse) tells the planner; it adds the record's two end edges (tile + missing neighbour) to the platform entry's `CollapsedEdges`, which `FPlanner::LiveEdges` skips, so no later batch builds a bridge on those edges. The next batch prunes the record (`IsCollapsingOrCollapsed` added to the drop rule), like a bridge whose end tile fell; the planner never destroys the collapsing actor. |
| Walkway | `AMyHexPlatform::UnregisterPathBridge` | Now tests `IsCollapsingOrCollapsed()`: the bridge's end tiles stay in `RetainedPathStarts`, so the walkway and props are not rebuilt when the collapsed bridge is destroyed. |

Not changed: `HandleEndTileCollapsed` / `OnEndTileCollapsed` fire only for an end tile, never for a whole collapse.
`Aura.CollapseBridges` / `DebugCollapse` stay local-only from the nearer end. The planner can still link the same two
platforms on OTHER edges in a later batch (near the generation front, ROUTE / RESCUE repairing a split route); only the
collapsed bridge's own edges are blocked.

Testing from Python on the server (PIE) world, after the next stub regeneration: `bridge.collapse_whole_from(unreal.Vector(x, y, z))`,
`bridge.is_collapsing_or_collapsed()`; `bWholeCollapse` / `WholeCollapseOrigin` are VisibleInstanceOnly, so
`bridge.get_editor_property("whole_collapse")` / `("whole_collapse_origin")`. A client world shows the same through
`whole_collapse` once replicated. `log LogTemp Verbose` prints "collapsing N pieces from D cm along the deck (touch
point, both ways, debris 0/1)" on every machine.

## 9. Geometric bridge touch: every piece, not only the colliders (2026-11-29)

Section 8's touch used the engine overlap, so it only saw pieces with collision (the wooden deck cubes, the stone
bridge's invisible walk colliders). This adds the bridge side of a geometric test against ALL pieces: the stone
bridge's visible slabs, edge stones, snow and the rock layers ~18 m under the deck, and the wooden bridge's torch
sticks (NoCollision cylinder ISM). Plain C++ (no UFUNCTION, nothing for UHT); the Burrower side
(`CheckBridgeTouch`, `BridgeCheckLastMs` / `BridgeCheckMaxMs` / `BridgeCheckCount`) is the Burrower agent's.

| What | Where | Notes |
|---|---|---|
| `static void GetLiveBridges(const UWorld* World, TArray<AMyHexBridge*>& Out)` | `AMyHexBridge` | Server and clients. `Out.Reset()`, then every registered bridge that `IsValid`, `!IsActorBeingDestroyed()`, `!IsCollapsingOrCollapsed()`. Keep one array and pass it every check: no allocation once it has grown. |
| Registry | `UMyHexBridgeSubsystem::RegisterBridgeActor / UnregisterBridgeActor / GetBridgeActors` | A `TArray<TWeakObjectPtr<AMyHexBridge>>` kept on EVERY machine (the subsystem exists on clients too; its planner records stay server only). `AMyHexBridge::BeginPlay` registers right after the server's "end platform already gone" early out (before `BindToPlatforms`, which can destroy the bridge); `EndPlay` unregisters and also drops dead entries. Cleared in `Deinitialize`. No actor iterator anywhere. |
| `const FBox& GetPiecesBounds() const` | `AMyHexBridge` | `GetComponentsBoundingBox(true)` (every registered primitive incl. the spline) plus each ISM's instance boxes plus the attached actors' parts (see "Attached actors" below). Cached in `CachePieces` from `OnGraphGenerated`, and again after a late attach (`RefreshPiecesIfAttachChanged`). Invalid (`IsValid` false) before generation, when the generation was cancelled or aborted, and on a late-joining client that skipped the PCG. Not shrunk during a collapse (the bridge is out of `GetLiveBridges` then). It is now defined in the .cpp, not inline. |
| `bool FindGeometricTouch(Starts, Ends, Radii, BoxToWorld, BoxHalfExtent, OutTouchPoint) const` | `AMyHexBridge` | Capsules = world segments `Starts[i]`-`Ends[i]` with radius `Radii[i]`, padding already added by the caller; the shortest array sets the count. Box = `BoxToWorld`'s location and rotation, **scale ignored**, half size `BoxHalfExtent` in world cm (sign ignored): the same convention as `AMyHexPlatform::ActivateTilesInWorldBox`, so `RotorBox->GetComponentTransform()` + `GetScaledBoxExtent() + padding` is right as it is. Zero `BoxHalfExtent` = no box. Returns true on the first touch; `OutTouchPoint` = the point of that piece nearest the capsule's axis (inside the piece where the axis enters it), or for the box the point of the piece nearest the box centre. Pass it to `CollapseWholeFrom`. |
| A piece | `FindGeometricTouch` | One instance of any ISM on the bridge, visible or not, any collision: its static mesh's `GetBounds().GetBox()` through instance matrix x component matrix, as an oriented box (scale in the extents). The mesh bounds box, not the mesh: a rock counts as its box. Or one part of an attached actor (next row). |
| Attached actors (2026-11-29, "any part of the bridge") | `GetPieceActors`, `CachePieces`, `FindGeometricTouch` | `GetPieceActors` = `GetAttachedActors`: the actors attached to any of the bridge's components (the root in practice; not recursive, an attached actor's own attachments are not in it) that are `IsValid` and not replicated. `StartCollapse` now gathers its actor pieces through it too, so the touch and the collapse use one rule. PCG's Spawn Actor attaches its actors while the graph runs (`AttachOptions` Attached, which both bridge graphs keep; `AttachToActor` with KeepWorldTransform), so they are all there when `OnGraphGenerated` fires. Each actor's registered primitives count, and so do those of its child actor components' actors (destroyed with it), when they are a mesh drawn in game (`UMeshComponent`, `IsVisible()`, owner not hidden) or have physics collision (`CollisionEnabledHasPhysics`). Out: triggers (query only), hidden meshes without physics, effects (Niagara and Cascade are not meshes), splines and text. Lights and sounds are not primitives. An instanced part joins the per-instance ISM list, like the graph's own ISMs. Any other part is one oriented box: `CalcBounds(FTransform::Identity)` (for a static mesh, the mesh bounds x `BoundsScale`) through the component's transform at the time of the query. A zero-size box is skipped. The parts are held by weak pointers, so a destroyed actor's parts are skipped. **B_BridgeTorchFire has no part**: it is a scene root, a point light and a flicker timeline (its Niagara fire was removed on 2026-11-01). The torch stick is a cylinder ISM of the graph, which was already a piece. So nothing changes for today's bridges; this covers a future attached actor with a mesh or a collider. |
| Late attach | `RefreshPiecesIfAttachChanged` (from `GetPiecesBounds` and `FindGeometricTouch`) | `CachePieces` stores `PiecesAttachCount` = `BridgeSpline->GetAttachChildren().Num()`, which counts the graph's ISMs and the attached actors' roots. When the number differs at a query, the pieces are cached again (the cache is `mutable`, so the const queries can rebuild it). That covers anything attached to the root after `OnGraphGenerated` (where PCG's Spawn Actor and `AttachToActor` put it): a Blueprint's own On Graph Generated and its post-generate functions run after the native delegate. It also drops an actor that was detached. Only root attachments trigger it: an actor attached late to another bridge component is gathered at the next cache but doesn't cause one (nothing attaches there today). Skipped before the first cache (`INDEX_NONE`), while `PCGComponent->IsGenerating()` (an editor refresh, where `OnGraphGenerated` caches again at the end) and once `IsCollapsingOrCollapsed()`. Otherwise it costs one compare. Not seen: a detach and an attach between two queries, or a component added to an attached actor later. |
| Static parts (assumed) | `CachePieces`, `GetPiecesBounds`, `FindGeometricTouch` | The bridge and the parts attached to it are taken as static. The gating boxes are from cache time: `PiecesBounds` and each ISM's `FPieceISM::Bounds`. The exact tests then read the ISM's and part's transform at the query. So a part that moves after the cache (an attached actor that swings, slides or simulates, or an attached actor's ISM that moves with it) is still tested where it is, but only while the query also meets its cached boxes. Away from its cached place it is rejected by those gates, and the Burrower's near test (`GetPiecesBounds`) doesn't see it either. Nothing re-caches on movement: only an attach-count change on the root does (row above). Nothing attached to today's bridges moves (the torch is a light and a timeline); a moving attachment would need its own re-cache trigger. |
| Reject order | `FindGeometricTouch` | `PiecesBounds` vs the query bounds (union of the capsule and box AABBs) -> each ISM's cached instance box (`FPieceISM::Bounds`) -> per instance the test of `UInstancedStaticMeshComponent::GetInstancesOverlappingBox` (query bounds into component space vs the mesh box through the instance matrix), done inline so there is no result array -> per capsule its AABB, then the piece's bounding sphere vs the segment, then the exact segment-box distance; the box: AABB, then the 15-axis SAT. The attached non-instanced parts (`PieceParts`, a handful) skip the two middle steps and go straight to the per-capsule and box tests (one lambda, `TouchesPiece`, shared with the instances). No heap allocation up to 16 capsules (inline array), except on the one query that caches the pieces again after a late attach. |
| Maths | `Source/Aura/Public/Actors/MyHexGeometry.h` (new, header only, `namespace MyHexGeometry`) | `FObb` (centre, 3 unit axes, half extents), `MakeObb(FMatrix, FBox)` (false for a zero-scaled axis), `MakeObb(FTransform, HalfExtent)`, `GetBounds`, `ClosestPointOnObb`, `PointSegmentDistanceSquared`, `SegmentObbDistanceSquared` (exact: f(t) is convex and one quadratic between the <= 6 slab crossings, so the minimum of each of <= 7 pieces is a clamp, no iteration), `ObbsOverlap` (Ericson RTCD 4.4.1, epsilon 1e-6 on the rotation terms: conservative by ~0.001 cm per m of box for parallel edges). `AMyHexPlatform`'s `HexBoxTest` (box vs hex prism) is unchanged: different shapes. |
| Generation hook | `AMyHexBridge::BeginPlay` | `OnPCGGraphGeneratedDelegate` is now bound whenever there is a PCG component (not only when BeginPlay generates), so a generation started elsewhere also fills the cache; generation itself runs under the same conditions as before. Checked in the 5.8 source (2026-11-29): the delegate is native, not editor-only, and broadcast from `PostProcessGraph` in every build and net mode (server, clients, each PIE world), once per completed generation, a few ticks after BeginPlay, before any Blueprint On Graph Generated or post-generate function. It never fires for a cancelled or aborted generation (`OnPCGGraphCancelledDelegate` does), so the cache then stays invalid, which callers read as "no pieces". No Cleaned / Cancelled binding is needed: the only runtime cleanup is `StartCollapse`'s, on a bridge already out of `GetLiveBridges`. |
| Instance reads | `CachePieces`, `FindGeometricTouch`, `StartCollapse` | Checked in the 5.8 source (2026-11-29): `PerInstanceSMData[i].Transform` is a component-space `FMatrix` (double), and it stays complete on cooked servers. Its index is the instance index that every API uses. `Instance.Transform * ComponentToWorld` is the engine's own order (`CalcBoundsImpl`), and the inverse-matrix pre-test is `GetInstancesOverlappingBox`'s. `Mesh->GetBounds()` works on a dedicated server (saved `ExtendedBounds`). Caveats left as they are: a mesh with Positive/NegativeBoundsExtension makes its box that much bigger (as in the engine's own test); instances from PCG GPU / procedural spawning (`UPCGProceduralISMComponent`, not an ISM) would be invisible to both the touch and the collapse; the cached boxes assume the bridge doesn't move. |

Instance counts (from `Saved/ClaudeTools/bridge_spec.py` and `Bridge2/bridge2_spec.py` in AuraRedo3), so the
cost scale: wooden = 2 ISMs, one cube ISM with about 12.5 pieces per metre + 42 (planks 36 cm, 2 stringers per m, 4
rails per 60 cm, posts / diagonals / cross beams per 3 m, 2 towers of 18, 2 x 3 struts), plus 2 torch sticks: ~290
at 20 m, ~540 at 40 m. Stone = ~13 ISMs, about 4.8 pieces per metre + 4 (span 0.6, edge stones 0.9, rock layers
1.9 (Depth_1..4: 0.73 + 0.57 + 0.36 + 0.20), snow 0.4, walk colliders 1 per m + 2 landing boxes, 2 landings): ~100
at 20 m, ~350 at 72 m. The "dense" rocks are ~1.9 per metre, each a few metres big.

Offline test (no Unreal, scratch, not kept in git): `/tmp/claude-1000/-mnt-new-partition-UnrealProjects-AuraRedo3/785b8892-f4e7-4b7f-a00c-026f03e994a7/scratchpad/bwfx/geomtest/test_geometry.cpp` compiles the real `MyHexGeometry.h` against
a mock `CoreMinimal.h` (`g++ -std=c++20 -O2 -Wall -Wextra -Wshadow -Werror -I mock -I <Source/Aura/Public>`), all
pass: 200k segment-box cases (points, segments in a face plane, an end inside, along an axis) against a ternary
search of the convex distance, max error 1e-12 cm, and the returned point is in the box at the returned distance
from the segment; 100k box pairs against alternating projections with certificates (a common point, or a plane
whose gap is checked on all 16 corners): 37k overlapping, 62k apart by > 1 mm (3352 separated only by a cross
axis), 2 in the 0-1 mm band, 20 undecided, no disagreement; parallel boxes 0.05 cm apart / into each other, and a
hand-made edge-edge case +-0.5 cm; `MakeObb` on 50k instance x component matrices (non-uniform and negative scale):
corners exact to 5e-11 cm and its AABB = `FBox::TransformBy`. Bench of the same loop on a 40 m wooden-bridge-like ISM
(498 cubes, scalar mock maths, this PC): 0.06 us when the ISM bounds reject the query, 12.5 us diagonal past the
bridge corner with nothing touching (22.6 us with the box swept 30 m), 0.75-6.6 us to a touch, 7 ns per instance
for the per-instance pre-test alone. UE's `FBox::TransformBy` and `FMatrix` product are SIMD, so expect no more
than that per bridge per check.

Compile check (no UBT): `MyHexBridge.cpp` and `MyHexBridgeSubsystem.cpp` with the SDK clang 20 and the clone's real
`Module.Aura.1.cpp.o.rsp` (source / -MF / -o swapped to the scratchpad), the clone's UHT output from the last build:
no errors, no warnings (-Wall -Werror -Wshadow). Nothing new for UHT: no UFUNCTION / UPROPERTY added, and every
header line added in `MyHexBridge.h` is below its `GENERATED_BODY()` (line 99), so the generated line macros still
match. `MyHexPlatform.cpp` is untouched.

Compile check 2026-11-29 (attached-actor pieces, late-attach refresh): `MyHexBridge.cpp`, `MyHexBridgeSubsystem.cpp`,
`MyHexMinimapSubsystem.cpp`, `MyHexPlatform.cpp` and `BurrowerCharacter.cpp` (every file that includes `MyHexBridge.h`),
one at a time, the same way. Again nothing for UHT: the header edits (`GetPiecesBounds` out of line, `GetPieceActors`,
`RefreshPiecesIfAttachChanged`, `FPiecePart`, the `mutable` cache) are all below line 99 and none is a UFUNCTION or
UPROPERTY. The attached-actor change needs no edit to `MyHexGeometry.h`, nor to `BurrowerCharacter.cpp`'s pass 1: it
already maps an attached actor's component to the bridge (`FindOwningBridge`: the owner, then up to two attach
parents). `BurrowerCharacter.cpp`'s other changes in the same diff (the pose switch's saved option and yield, the
circling refresh, the orbit hold cap, `bTargetShipBorneDuringMatch` in `IsLivingTarget`) are described in cpp_notes.md.

Third re-review 2026-11-29: `MyHexBridge.h` changed comments only (the static-parts assumption on `GetPiecesBounds`,
`FindGeometricTouch`, `RefreshPiecesIfAttachChanged`, `FPieceISM::Bounds` and the piece cache; the "Static parts" row
above). The same five files compiled again, one at a time, the same way: no errors, no warnings.
