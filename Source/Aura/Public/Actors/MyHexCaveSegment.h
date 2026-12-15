// Fill out your copyright notice in the Description page of Project Settings.

#pragma once

#include "CoreMinimal.h"
#include "Actors/MyHexPathSegment.h"
#include "MyHexCaveSegment.generated.h"

class UInstancedStaticMeshComponent;
class UPointLightComponent;
class USplineComponent;
class UStaticMesh;

/** What every machine needs to build a cave the same way as the server: its piece of path and a seed. Sent once. */
USTRUCT()
struct FMyHexCaveBuildData
{
	GENERATED_BODY()

	/** The piece of the spawner's PathSpline the cave follows, world space. */
	UPROPERTY()
	TArray<FVector> Points;

	/** Tangents of Points on the whole path, so the cave lines up with the segments before and after it. */
	UPROPERTY()
	TArray<FVector> Tangents;

	/** The spawner's HexRadius / 100. Every size of the cave (Shape, Walls, Tracks) is multiplied by it. */
	UPROPERTY()
	float LayoutScale = 1.f;

	/** Picks this cave's noise: its wiggle, twist, bulges, rough tiles and gaps. */
	UPROPERTY()
	int32 Seed = 0;

	bool IsValid() const { return Points.Num() >= 2 && Points.Num() == Tangents.Num(); }
};

/** A cross-section of a cave (AMyHexCaveSegment::GetFrame). World space. */
struct FMyHexCaveFrame
{
	FVector Center = FVector::ZeroVector;

	/** Along the cave. */
	FVector Forward = FVector::ForwardVector;

	/** Level right and up of Forward, not rolled: the tracks orbit in these. */
	FVector Right = FVector::RightVector;
	FVector Up = FVector::UpVector;

	/** Right and Up rolled by the twist: the box's axes. */
	FVector BoxRight = FVector::RightVector;
	FVector BoxUp = FVector::UpVector;

	/** Half the box's size along BoxRight and BoxUp, bulges included. */
	double HalfWidth = 0.0;
	double HalfHeight = 0.0;
};

/**
 * A cave piece of the path. AMyHexPathSpawner spawns one (CaveSegmentClass) in place of a platform segment after a
 * random run of platform segments, much longer than they are (CaveSegmentLength).
 *
 * - CaveSpline: the path piece, wiggled sideways and up and down by noise (the wiggle fades out at both mouths, so they
 *   sit on the path).
 * - Walls (WallISM): a box swept along CaveSpline, rolled slowly round it (TwistTurns, plus noise) and bulging out here
 *   and there (SizeNoiseAmount). Its four inner faces are tiled with hexagon pillars pointing into the cave, pushed in
 *   and out by noise; a few are left out on the sides and ceiling so light gets in.
 * - Tracks (TrackSplineA, TrackSplineB, TrackISM): two splines from mouth to mouth that wind round each other inside the
 *   cave (TrackBraidHalfTurns), each paved with a strip of hexagon tiles to run on. At both mouths they lie side by side
 *   at path height and reach TrackApronLength out of the cave.
 *
 * Unlike a platform segment this actor replicates, once: BuildData (the path piece and a seed), then it goes dormant.
 * Every machine builds the same walls and tracks from it, so no tile is ever sent over the network. Everything else
 * comes from the class defaults, the same on every machine.
 *
 * The PCG component is a different one from the platform segments': set a cave graph (or none) in the Blueprint child.
 * As in AMyHexPathSegment it runs on the server only, on SegmentSpline in layout space. A dressing graph can also read
 * the world-space splines of the cave by tag: HexCave (CaveSpline), HexCaveTrack (both tracks), HexCaveTrackA / B.
 */
UCLASS(Blueprintable)
class AURA_API AMyHexCaveSegment : public AMyHexPathSegment
{
	GENERATED_BODY()

public:

	AMyHexCaveSegment();

	/** Server: keeps the path piece for the clients, builds the cave, then runs the segment's PCG graph (AMyHexPathSegment). */
	virtual void InitSegment(int32 InSegmentIndex, const TArray<FVector>& Points, const TArray<FVector>& Tangents) override;

	virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

	/** Server, before InitSegment: the seed of this cave's noise (the spawner's cave random stream). */
	void SetCaveSeed(int32 InSeed) { CaveSeed = InSeed; }

	/** The wiggled centre line of the cave, world space. Empty until the cave is built. */
	UFUNCTION(BlueprintPure, Category = "Hex Cave")
	USplineComponent* GetCaveSpline() const { return CaveSpline; }

	/** Track 0 (A) or 1 (B), world space. Empty until the cave is built. */
	UFUNCTION(BlueprintPure, Category = "Hex Cave")
	USplineComponent* GetTrackSpline(int32 TrackIndex) const;

	UFUNCTION(BlueprintPure, Category = "Hex Cave")
	bool IsCaveBuilt() const { return bCaveBuilt; }

protected:

	/** Clients: builds the cave if BuildData came before BeginPlay. */
	virtual void BeginPlay() override;

	/** Every machine, once its cave is built (walls, tracks and lights in place). */
	UFUNCTION(BlueprintImplementableEvent, Category = "Hex Cave")
	void OnCaveBuilt();

	// -------------------------------------------------------------------------
	// Components
	// -------------------------------------------------------------------------

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Hex Cave")
	TObjectPtr<USplineComponent> CaveSpline;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Hex Cave")
	TObjectPtr<USplineComponent> TrackSplineA;

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Hex Cave")
	TObjectPtr<USplineComponent> TrackSplineB;

	/** The wall pillars. Set their material here in the Blueprint (the mesh comes from WallTileMesh). */
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Hex Cave")
	TObjectPtr<UInstancedStaticMeshComponent> WallISM;

	/** The track tiles. Set their material here in the Blueprint (the mesh comes from TrackTileMesh). */
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Hex Cave")
	TObjectPtr<UInstancedStaticMeshComponent> TrackISM;

	// -------------------------------------------------------------------------
	// Shape. Every length in Shape, Walls, Tracks and Lights is in cm for HexRadius 100 and grows with the spawner's
	// HexRadius (BuildData.LayoutScale), except TrackHeadroom: the players don't grow with the hexes.
	// -------------------------------------------------------------------------

	/** Half the inside width of the box (its right and left faces from the centre line), before bulges. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Shape", meta = (ClampMin = "500.0"))
	float CaveHalfWidth = 3000.f;

	/** Half the inside height of the box (floor and ceiling from the centre line), before bulges. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Shape", meta = (ClampMin = "500.0"))
	float CaveHalfHeight = 2000.f;

	/** How far the faces bulge out with noise, as a fraction of the half size (0.25 = up to 25% wider). Never inwards. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Shape", meta = (ClampMin = "0.0", ClampMax = "2.0"))
	float SizeNoiseAmount = 0.25f;

	/** Noise cycles per cm along the cave for the bulges. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Shape", meta = (ClampMin = "0.0"))
	float SizeNoiseFrequency = 0.00025f;

	/** Most the centre line wanders off the path sideways (up and down: 40% of it, so the tracks stay runnable). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Shape", meta = (ClampMin = "0.0"))
	float CenterNoiseAmplitude = 1200.f;

	/** Noise cycles per cm along the cave for the centre line's wander. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Shape", meta = (ClampMin = "0.0"))
	float CenterNoiseFrequency = 0.00015f;

	/** Whole turns the box rolls round its centre line from mouth to mouth. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Shape")
	float TwistTurns = 0.25f;

	/** Extra roll from noise, degrees either way. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Shape", meta = (ClampMin = "0.0", ClampMax = "90.0"))
	float TwistNoiseDegrees = 12.f;

	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Shape", meta = (ClampMin = "0.0"))
	float TwistNoiseFrequency = 0.0002f;

	/** The centre line's wander fades in and out over this length at each mouth, so the mouths sit on the path. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Shape", meta = (ClampMin = "0.0"))
	float EndBlendLength = 4000.f;

	/**
	 * The walls start and end this far inside the segment, so the platforms of the segments on either side (which reach
	 * a little past their own segment) don't poke through them. The tracks still run the whole length.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Shape", meta = (ClampMin = "0.0"))
	float MouthInset = 1500.f;

	/** CaveSpline gets a point this often along the path. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Shape", meta = (ClampMin = "200.0"))
	float CenterPointSpacing = 1000.f;

	// -------------------------------------------------------------------------
	// Walls
	// -------------------------------------------------------------------------

	/** The wall pillar: a hexagon prism with flat sides on +-X, corners on +-Y and its top face up (+Z), as HexPillar. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Walls")
	TObjectPtr<UStaticMesh> WallTileMesh;

	/** Corner radius of a wall hexagon. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Walls", meta = (ClampMin = "20.0"))
	float WallHexRadius = 300.f;

	/** How far each wall pillar reaches back into the rock from its top face. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Walls", meta = (ClampMin = "10.0"))
	float WallTileDepth = 600.f;

	/** Most a wall pillar sticks out of its face into the cave (noise and a per-tile random part). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Walls", meta = (ClampMin = "0.0"))
	float WallJitter = 150.f;

	/** WallJitter on tiles facing up (the floor, wherever the box has rolled to), so a player who falls off a track can walk on it. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Walls", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float FloorJitterScale = 0.3f;

	/** Chance a pillar is left out, letting light in. Never on the floor (tiles facing up). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Walls", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float WallGapChance = 0.04f;

	/** Pawns and traces hit the walls. Off: they are only seen (cheaper, but a fall off a track goes through the floor). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Walls")
	bool bWallCollision = true;

	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Walls")
	bool bWallsCastShadow = true;

	// -------------------------------------------------------------------------
	// Tracks
	// -------------------------------------------------------------------------

	/** The track tile, a pillar like WallTileMesh. Its top face is the running surface. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Tracks")
	TObjectPtr<UStaticMesh> TrackTileMesh;

	/** Corner radius of a track hexagon (the platforms' tiles have HexRadius). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Tracks", meta = (ClampMin = "20.0"))
	float TrackHexRadius = 100.f;

	/** Tiles across a track: rows alternate this many and one fewer. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Tracks", meta = (ClampMin = "1", ClampMax = "32"))
	int32 TrackWidthTiles = 5;

	/** How far the track tiles reach down from the running surface. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Tracks", meta = (ClampMin = "10.0"))
	float TrackTileDepth = 250.f;

	/**
	 * Half turns each track makes round the other from mouth to mouth. Whole half turns, so both tracks leave the cave
	 * side by side at path height: odd = they come out swapped. 0 = two straight tracks side by side.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Tracks", meta = (ClampMin = "0", ClampMax = "16"))
	int32 TrackBraidHalfTurns = 3;

	/** Sideways radius of the tracks' orbit round the centre line, as a fraction of CaveHalfWidth. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Tracks", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float TrackOrbitWidth = 0.4f;

	/**
	 * Up and down radius of the tracks' orbit, as a fraction of CaveHalfHeight. With the defaults the steepest stretch of
	 * track is about 21 degrees, plus up to about 8 from the centre line's wander (walkable up to 44).
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Tracks", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float TrackOrbitHeight = 0.4f;

	/**
	 * Room (cm, not scaled: the players don't grow with the hexes) kept between a track and the walls round it, so a
	 * player on a track at the top of its orbit can stand and jump. The orbit shrinks when the cave is too small for it.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Tracks", meta = (ClampMin = "0.0"))
	float TrackHeadroom = 600.f;

	/** Height of the tracks' running surface above the path at the mouths. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Tracks")
	float TrackHeightOffset = 0.f;

	/** The tracks reach this far straight out of each mouth, towards the platforms before and after the cave. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Tracks", meta = (ClampMin = "0.0"))
	float TrackApronLength = 2500.f;

	/** The track splines get a point this often along the cave. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Tracks", meta = (ClampMin = "100.0"))
	float TrackPointSpacing = 400.f;

	// -------------------------------------------------------------------------
	// Lights (not on a dedicated server)
	// -------------------------------------------------------------------------

	/** A point light on the centre line this often (cm along the cave, scaled). 0 = no lights. They cast no shadows. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Lights", meta = (ClampMin = "0.0"))
	float LightSpacing = 5000.f;

	/** Candelas. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Lights", meta = (ClampMin = "0.0"))
	float LightIntensity = 800.f;

	/** Reach of each light (cm, scaled). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Lights", meta = (ClampMin = "100.0"))
	float LightAttenuationRadius = 4000.f;

	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Cave|Lights")
	FLinearColor LightColor = FLinearColor(0.55f, 0.8f, 1.f);

private:

	UFUNCTION()
	void OnRep_BuildData();

	/** Builds CaveSpline, the track splines, the walls, the tracks and the lights from BuildData. Once. */
	void BuildCave();

	/** The cross-section at a distance along CaveSpline (clamped to it). */
	FMyHexCaveFrame GetFrame(double Distance) const;

	/** 0 at the mouths, 1 from EndBlendLength in. */
	double GetEndBlend(double Distance, double Length) const;

	void BuildCenterLine();

	void BuildTrackSplines();

	void BuildWalls();

	void BuildTracks();

	void BuildLights();

	/** Noise in about -1..1 (Perlin stretched), with Channel picking an independent stream of this cave's seed. */
	float CaveNoise(double X, int32 Channel) const;

	/** 0..1, the same on every machine for the same inputs. */
	float Hash01(int32 A, int32 B, int32 C) const;

	UPROPERTY(ReplicatedUsing = OnRep_BuildData)
	FMyHexCaveBuildData BuildData;

	/** Server: set by the spawner, copied into BuildData. */
	int32 CaveSeed = 0;

	bool bCaveBuilt = false;

	/** BuildData.LayoutScale, at least a small positive number. */
	double Scale = 1.0;

	/** Track orbit radii after the fit to the cave (cm, world). */
	double OrbitRadiusRight = 0.0;
	double OrbitRadiusUp = 0.0;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UPointLightComponent>> Lights;
};
