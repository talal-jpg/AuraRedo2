// Fill out your copyright notice in the Description page of Project Settings.


#include "Actors/MyHexCaveSegment.h"

#include "Components/InstancedStaticMeshComponent.h"
#include "Components/PointLightComponent.h"
#include "Components/SplineComponent.h"
#include "Engine/CollisionProfile.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "Net/UnrealNetwork.h"
#include "PCGComponent.h"
#include "UObject/ConstructorHelpers.h"

DEFINE_LOG_CATEGORY_STATIC(LogHexCave, Log, All);


// Named, not anonymous: the unity build compiles several files together.
namespace MyHexCave
{
	constexpr double Sqrt3 = 1.7320508075688772;

	/** Faces of the box, as they lie before it rolls. */
	enum EFace : int32
	{
		Floor = 0,
		Ceiling = 1,
		RightWall = 2,
		LeftWall = 3,
		NumFaces = 4
	};

	/** What a tile mesh measures, so any hexagon pillar fits: HexPillar has corner radius 100 and its pivot on its top face. */
	struct FTileMeshFit
	{
		/** Centre to a corner (the mesh's Y half size). */
		double CornerRadius = 100.0;

		double Height = 100.0;

		/** Local Z of the top face. */
		double TopZ = 0.0;
	};

	static FTileMeshFit MeasureTileMesh(const UStaticMesh* Mesh)
	{
		FTileMeshFit Fit;

		if (!Mesh)
		{
			return Fit;
		}

		const FBox Box = Mesh->GetBoundingBox();

		if (!Box.IsValid)
		{
			return Fit;
		}

		Fit.CornerRadius = FMath::Max(FMath::Max(FMath::Abs(Box.Min.Y), FMath::Abs(Box.Max.Y)), 1.0);
		Fit.Height = FMath::Max(Box.Max.Z - Box.Min.Z, 1.0);
		Fit.TopZ = Box.Max.Z;
		return Fit;
	}

	/**
	 * A pillar whose top face is centred on Top and faces Normal, its corners (local Y) along RowDirection, corner radius
	 * Radius (times RowStretch along the row direction), reaching Depth back from the top face.
	 */
	static FTransform MakeTileTransform(const FTileMeshFit& Fit, const FVector& Top, const FVector& Normal, const FVector& RowDirection,
		double Radius, double RowStretch, double Depth)
	{
		const FQuat Rotation = FRotationMatrix::MakeFromZY(Normal, RowDirection).ToQuat();
		const double ScaleXY = Radius / Fit.CornerRadius;
		const double ScaleZ = Depth / Fit.Height;

		return FTransform(Rotation, Top - Normal * (Fit.TopZ * ScaleZ), FVector(ScaleXY, ScaleXY * RowStretch, ScaleZ));
	}

	/** Level right of Forward (Fallback when Forward is vertical). */
	static FVector LevelRightOf(const FVector& Forward, const FVector& Fallback)
	{
		const FVector Right = FVector::CrossProduct(FVector::UpVector, Forward);
		return Right.SizeSquared() > 1.e-6 ? Right.GetSafeNormal() : Fallback;
	}
}


// =============================================================================
// Constructor
// =============================================================================

AMyHexCaveSegment::AMyHexCaveSegment()
{
	// Unlike a platform segment, this one replicates: BuildData once, then it goes dormant (InitSegment). Always relevant
	// like the platforms, since the path grows far ahead of the players.
	bReplicates = true;
	bAlwaysRelevant = true;
	SetReplicatingMovement(false);

	// The cave's graph runs on the server only (InitSegment), like the platform segments'
	PCGComponent->SetIsReplicated(false);

	CaveSpline = CreateDefaultSubobject<USplineComponent>(TEXT("CaveSpline"));
	CaveSpline->SetupAttachment(SegmentSpline);
	CaveSpline->ComponentTags.Add(TEXT("HexCave"));

	TrackSplineA = CreateDefaultSubobject<USplineComponent>(TEXT("TrackSplineA"));
	TrackSplineA->SetupAttachment(SegmentSpline);
	TrackSplineA->ComponentTags.Add(TEXT("HexCaveTrack"));
	TrackSplineA->ComponentTags.Add(TEXT("HexCaveTrackA"));

	TrackSplineB = CreateDefaultSubobject<USplineComponent>(TEXT("TrackSplineB"));
	TrackSplineB->SetupAttachment(SegmentSpline);
	TrackSplineB->ComponentTags.Add(TEXT("HexCaveTrack"));
	TrackSplineB->ComponentTags.Add(TEXT("HexCaveTrackB"));

	// Both blocked like the platforms' tiles. Neither affects navigation: thousands of instances would dirty the nav mesh.
	// Their WPO (HexPillar's material has a static one) never moves, so it writes no velocity (see AMyHexPlatform) and
	// doesn't invalidate the virtual shadow map pages every frame: the pillars only change when they are added.
	WallISM = CreateDefaultSubobject<UInstancedStaticMeshComponent>(TEXT("WallISM"));
	WallISM->SetupAttachment(SegmentSpline);
	WallISM->SetCollisionProfileName(UCollisionProfile::BlockAll_ProfileName);
	WallISM->SetCanEverAffectNavigation(false);
	WallISM->bWorldPositionOffsetWritesVelocity = false;
	WallISM->ShadowCacheInvalidationBehavior = EShadowCacheInvalidationBehavior::Rigid;

	TrackISM = CreateDefaultSubobject<UInstancedStaticMeshComponent>(TEXT("TrackISM"));
	TrackISM->SetupAttachment(SegmentSpline);
	TrackISM->SetCollisionProfileName(UCollisionProfile::BlockAll_ProfileName);
	TrackISM->SetCanEverAffectNavigation(false);
	TrackISM->bWorldPositionOffsetWritesVelocity = false;
	TrackISM->ShadowCacheInvalidationBehavior = EShadowCacheInvalidationBehavior::Rigid;

	// The platforms' pillar for both, until the Blueprint picks others
	static ConstructorHelpers::FObjectFinder<UStaticMesh> PillarMesh(TEXT("/Game/Assets/MyPlatform/geo/SM/HexPillar.HexPillar"));

	if (PillarMesh.Succeeded())
	{
		WallTileMesh = PillarMesh.Object;
		TrackTileMesh = PillarMesh.Object;
	}
}


// =============================================================================
// Replication
// =============================================================================

void AMyHexCaveSegment::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
	Super::GetLifetimeReplicatedProps(OutLifetimeProps);

	DOREPLIFETIME_CONDITION_NOTIFY(AMyHexCaveSegment, BuildData, COND_InitialOnly, REPNOTIFY_Always);
}

void AMyHexCaveSegment::BeginPlay()
{
	Super::BeginPlay();

	// Clients: BuildData comes with the actor, usually before BeginPlay. The server builds in InitSegment.
	if (BuildData.IsValid())
	{
		BuildCave();
	}
}

void AMyHexCaveSegment::OnRep_BuildData()
{
	// Before BeginPlay, BeginPlay builds
	if (HasActorBegunPlay())
	{
		BuildCave();
	}
}

USplineComponent* AMyHexCaveSegment::GetTrackSpline(int32 TrackIndex) const
{
	return TrackIndex == 0 ? TrackSplineA.Get() : (TrackIndex == 1 ? TrackSplineB.Get() : nullptr);
}


// =============================================================================
// Init (server)
// =============================================================================

void AMyHexCaveSegment::InitSegment(int32 InSegmentIndex, const TArray<FVector>& Points, const TArray<FVector>& Tangents)
{
	// SetLayout has run: LayoutScale is the spawner's
	BuildData.Points = Points;
	BuildData.Tangents = Tangents;
	BuildData.LayoutScale = LayoutScale;
	BuildData.Seed = CaveSeed;

	// The cave first, so the graph started below finds the cave splines in place
	BuildCave();

	Super::InitSegment(InSegmentIndex, Points, Tangents);

	// Clients build the same cave from BuildData: it goes out once, with the actor, and nothing changes after that
	SetNetDormancy(DORM_DormantAll);
	FlushNetDormancy();
}


// =============================================================================
// Build
// =============================================================================

void AMyHexCaveSegment::BuildCave()
{
	if (bCaveBuilt || !BuildData.IsValid())
	{
		return;
	}

	bCaveBuilt = true;
	Scale = FMath::Max(static_cast<double>(BuildData.LayoutScale), 0.01);

	BuildCenterLine();
	BuildTrackSplines();
	BuildWalls();
	BuildTracks();
	BuildLights();

	UE_LOG(LogHexCave, Log, TEXT("%s: cave %.0f m long, %d wall tiles, %d track tiles, %d lights%s"),
		*GetName(), CaveSpline->GetSplineLength() / 100.f, WallISM->GetInstanceCount(), TrackISM->GetInstanceCount(), Lights.Num(),
		HasAuthority() ? TEXT(" (server)") : TEXT(""));

	OnCaveBuilt();
}

float AMyHexCaveSegment::CaveNoise(double X, int32 Channel) const
{
	// Every channel reads its own stretch of the noise; the seed moves them all
	const double Offset = static_cast<double>(BuildData.Seed % 9973) * 0.7548776662 + Channel * 173.31;

	return FMath::Clamp(FMath::PerlinNoise1D(static_cast<float>(X + Offset)) * 2.f, -1.f, 1.f);
}

float AMyHexCaveSegment::Hash01(int32 A, int32 B, int32 C) const
{
	uint32 H = static_cast<uint32>(BuildData.Seed) * 0x9E3779B1u;
	H ^= static_cast<uint32>(A) * 0x85EBCA6Bu;
	H = (H << 13) | (H >> 19);
	H ^= static_cast<uint32>(B) * 0xC2B2AE35u;
	H = (H << 17) | (H >> 15);
	H ^= static_cast<uint32>(C) * 0x27D4EB2Fu;

	// Murmur3 finaliser
	H ^= H >> 16;
	H *= 0x85EBCA6Bu;
	H ^= H >> 13;
	H *= 0xC2B2AE35u;
	H ^= H >> 16;

	return static_cast<float>(H & 0xFFFFFFu) / static_cast<float>(0x1000000u);
}

double AMyHexCaveSegment::GetEndBlend(double Distance, double Length) const
{
	const double BlendLength = static_cast<double>(EndBlendLength) * Scale;

	if (BlendLength <= 1.0)
	{
		return 1.0;
	}

	const double FromMouth = FMath::Min(Distance, Length - Distance);
	return FMath::SmoothStep(0.0, 1.0, FMath::Clamp(FromMouth / BlendLength, 0.0, 1.0));
}


// =============================================================================
// Centre line
// =============================================================================

void AMyHexCaveSegment::BuildCenterLine()
{
	// The path piece itself first: the wander is laid out along its distances
	CaveSpline->SetSplinePoints(BuildData.Points, ESplineCoordinateSpace::World, /*bUpdateSpline=*/false);

	for (int32 Index = 0; Index < BuildData.Points.Num(); ++Index)
	{
		CaveSpline->SetTangentAtSplinePoint(Index, BuildData.Tangents[Index], ESplineCoordinateSpace::World, /*bUpdateSpline=*/false);
	}

	CaveSpline->UpdateSpline();

	const double PathLength = CaveSpline->GetSplineLength();
	const double Spacing = FMath::Max(static_cast<double>(CenterPointSpacing), 200.0) * Scale;
	const int32 NumSteps = FMath::Clamp(FMath::CeilToInt32(PathLength / Spacing), 2, 2048);

	// Noise frequencies are per layout cm, like the spawner's
	const double Amplitude = static_cast<double>(CenterNoiseAmplitude) * Scale;
	const double Frequency = static_cast<double>(CenterNoiseFrequency) / Scale;

	TArray<FVector> Centers;
	Centers.Reserve(NumSteps + 1);

	FVector Right = FVector::RightVector;

	for (int32 Index = 0; Index <= NumSteps; ++Index)
	{
		const double Distance = PathLength * Index / NumSteps;
		const FVector Location = CaveSpline->GetLocationAtDistanceAlongSpline(static_cast<float>(Distance), ESplineCoordinateSpace::World);
		const FVector Forward = CaveSpline->GetDirectionAtDistanceAlongSpline(static_cast<float>(Distance), ESplineCoordinateSpace::World);

		Right = MyHexCave::LevelRightOf(Forward, Right);
		const FVector Up = FVector::CrossProduct(Forward, Right).GetSafeNormal();

		// Gone at the mouths, so they sit on the path and line up with the segments either side
		const double Blend = GetEndBlend(Distance, PathLength);
		const double Side = CaveNoise(Distance * Frequency, 0) * Amplitude * Blend;
		const double Lift = CaveNoise(Distance * Frequency, 1) * Amplitude * 0.4 * Blend;

		Centers.Add(Location + Right * Side + Up * Lift);
	}

	CaveSpline->SetSplinePoints(Centers, ESplineCoordinateSpace::World, /*bUpdateSpline=*/false);

	// The mouths keep the path's heading, so the tracks leave the cave straight along it
	const double Chord = PathLength / NumSteps;
	const FVector StartDirection = BuildData.Tangents[0].GetSafeNormal();
	const FVector EndDirection = BuildData.Tangents.Last().GetSafeNormal();

	if (!StartDirection.IsNearlyZero())
	{
		CaveSpline->SetTangentAtSplinePoint(0, StartDirection * Chord, ESplineCoordinateSpace::World, /*bUpdateSpline=*/false);
	}

	if (!EndDirection.IsNearlyZero())
	{
		CaveSpline->SetTangentAtSplinePoint(NumSteps, EndDirection * Chord, ESplineCoordinateSpace::World, /*bUpdateSpline=*/false);
	}

	CaveSpline->UpdateSpline();
}

FMyHexCaveFrame AMyHexCaveSegment::GetFrame(double Distance) const
{
	FMyHexCaveFrame Frame;

	const double Length = CaveSpline->GetSplineLength();
	const double Clamped = FMath::Clamp(Distance, 0.0, Length);
	const float D = static_cast<float>(Clamped);

	Frame.Center = CaveSpline->GetLocationAtDistanceAlongSpline(D, ESplineCoordinateSpace::World);
	Frame.Forward = CaveSpline->GetDirectionAtDistanceAlongSpline(D, ESplineCoordinateSpace::World);
	Frame.Right = MyHexCave::LevelRightOf(Frame.Forward, FVector::RightVector);
	Frame.Up = FVector::CrossProduct(Frame.Forward, Frame.Right).GetSafeNormal();

	// Layout cm, for the noise frequencies
	const double NoiseX = Clamped / Scale;
	const double Along = Length > 0.0 ? Clamped / Length : 0.0;

	// Roll: a steady twist from mouth to mouth, plus noise
	const double RollDegrees = static_cast<double>(TwistTurns) * 360.0 * Along
		+ CaveNoise(NoiseX * TwistNoiseFrequency, 2) * TwistNoiseDegrees;
	const double Roll = FMath::DegreesToRadians(RollDegrees);
	const double Cos = FMath::Cos(Roll);
	const double Sin = FMath::Sin(Roll);

	Frame.BoxRight = Frame.Right * Cos + Frame.Up * Sin;
	Frame.BoxUp = Frame.Up * Cos - Frame.Right * Sin;

	// Bulges only push the faces out, so the tracks (fitted to the plain box) never meet them
	const double Bulge = SizeNoiseAmount;
	Frame.HalfWidth = CaveHalfWidth * Scale * (1.0 + Bulge * (0.5 + 0.5 * CaveNoise(NoiseX * SizeNoiseFrequency, 3)));
	Frame.HalfHeight = CaveHalfHeight * Scale * (1.0 + Bulge * (0.5 + 0.5 * CaveNoise(NoiseX * SizeNoiseFrequency, 4)));

	return Frame;
}


// =============================================================================
// Track splines
// =============================================================================

void AMyHexCaveSegment::BuildTrackSplines()
{
	const double Length = CaveSpline->GetSplineLength();

	// Fit the orbit in the plain box, whatever its roll: its inscribed circle, less the rough tiles, less room round a
	// track (half its width, its tiles' depth, and headroom for a player standing on it). The walls only bulge out.
	const double TrackHalfWidth = TrackWidthTiles * MyHexCave::Sqrt3 * 0.5 * TrackHexRadius * Scale;
	const double Room = FMath::Max3(TrackHalfWidth, static_cast<double>(TrackTileDepth) * Scale, static_cast<double>(TrackHeadroom));
	const double Inscribed = FMath::Min(CaveHalfWidth, CaveHalfHeight) * Scale - static_cast<double>(WallJitter) * Scale;
	const double MaxOrbit = FMath::Max(Inscribed - Room, 0.0);

	OrbitRadiusRight = TrackOrbitWidth * CaveHalfWidth * Scale;
	OrbitRadiusUp = TrackOrbitHeight * CaveHalfHeight * Scale;

	const double Largest = FMath::Max(OrbitRadiusRight, OrbitRadiusUp);

	if (Largest > MaxOrbit && Largest > 0.0)
	{
		const double Shrink = MaxOrbit / Largest;

		UE_LOG(LogHexCave, Warning, TEXT("%s: the tracks' orbit doesn't fit the cave, shrunk to %.0f%% (raise CaveHalfWidth/Height or lower TrackOrbitWidth/Height)"),
			*GetName(), Shrink * 100.0);

		OrbitRadiusRight *= Shrink;
		OrbitRadiusUp *= Shrink;
	}

	const double Apron = static_cast<double>(TrackApronLength) * Scale;
	const double Spacing = FMath::Max(static_cast<double>(TrackPointSpacing), 100.0) * Scale;
	const int32 NumSteps = FMath::Clamp(FMath::CeilToInt32((Length + 2.0 * Apron) / Spacing), 2, 4096);
	const double HeightOffset = static_cast<double>(TrackHeightOffset) * Scale;

	// Eased, so the tracks come out of the mouths level and turn fastest half way
	const double BraidSpan = UE_DOUBLE_PI * TrackBraidHalfTurns;

	const FMyHexCaveFrame StartFrame = GetFrame(0.0);
	const FMyHexCaveFrame EndFrame = GetFrame(Length);

	TArray<FVector> Points[2];

	for (int32 Track = 0; Track < 2; ++Track)
	{
		Points[Track].Reserve(NumSteps + 1);
	}

	for (int32 Index = 0; Index <= NumSteps; ++Index)
	{
		const double Distance = -Apron + (Length + 2.0 * Apron) * Index / NumSteps;

		// Out of the mouths: straight on along the mouth's heading
		FMyHexCaveFrame Frame;
		double Braid = 0.0;

		if (Distance < 0.0)
		{
			Frame = StartFrame;
			Frame.Center += Frame.Forward * Distance;
		}
		else if (Distance > Length)
		{
			Frame = EndFrame;
			Frame.Center += Frame.Forward * (Distance - Length);
			Braid = BraidSpan;
		}
		else
		{
			Frame = GetFrame(Distance);
			Braid = BraidSpan * FMath::SmoothStep(0.0, 1.0, Length > 0.0 ? Distance / Length : 0.0);
		}

		for (int32 Track = 0; Track < 2; ++Track)
		{
			// Opposite sides of the orbit: A starts on the right going up, B on the left going down
			const double Angle = Braid + UE_DOUBLE_PI * Track;

			Points[Track].Add(Frame.Center
				+ Frame.Right * (OrbitRadiusRight * FMath::Cos(Angle))
				+ Frame.Up * (OrbitRadiusUp * FMath::Sin(Angle) + HeightOffset));
		}
	}

	TrackSplineA->SetSplinePoints(Points[0], ESplineCoordinateSpace::World, /*bUpdateSpline=*/true);
	TrackSplineB->SetSplinePoints(Points[1], ESplineCoordinateSpace::World, /*bUpdateSpline=*/true);
}


// =============================================================================
// Walls
// =============================================================================

void AMyHexCaveSegment::BuildWalls()
{
	UStaticMesh* Mesh = WallTileMesh;

	if (!Mesh || !WallISM)
	{
		UE_LOG(LogHexCave, Warning, TEXT("%s: no WallTileMesh, the cave has no walls"), *GetName());
		return;
	}

	WallISM->SetStaticMesh(Mesh);
	WallISM->SetCastShadow(bWallsCastShadow);

	if (!bWallCollision)
	{
		WallISM->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	}

	const MyHexCave::FTileMeshFit Fit = MyHexCave::MeasureTileMesh(Mesh);

	const double Radius = WallHexRadius * Scale;
	const double RowStep = 1.5 * Radius;
	const double ColumnStep = MyHexCave::Sqrt3 * Radius;
	const double Depth = WallTileDepth * Scale;
	const double Jitter = WallJitter * Scale;
	const double Length = CaveSpline->GetSplineLength();
	const double Inset = FMath::Min(static_cast<double>(MouthInset) * Scale, Length * 0.25);
	const int32 NumRows = FMath::Max(FMath::FloorToInt32((Length - 2.0 * Inset) / RowStep) + 1, 1);

	// A tile's spot is followed this far either way along the cave, for its row direction and how far rows are apart there
	const double Probe = FMath::Max(RowStep * 0.25, 10.0);

	// The lumps' noise: broad, a few tiles across (per layout cm)
	const double LumpFrequency = 0.0006 / Scale;
	const double SeedOffset = static_cast<double>(BuildData.Seed % 7919) * 0.618034;

	// Where a face lies in a frame: a point on it at the middle, its inward normal, the axis across it and its half size
	struct FFace
	{
		FVector Base;
		FVector Inward;
		FVector Across;
		double HalfAcross = 0.0;
	};

	const auto GetFace = [](const FMyHexCaveFrame& Frame, int32 Face)
	{
		FFace Out;

		switch (Face)
		{
		case MyHexCave::Floor:
			Out = { Frame.Center - Frame.BoxUp * Frame.HalfHeight, Frame.BoxUp, Frame.BoxRight, Frame.HalfWidth };
			break;
		case MyHexCave::Ceiling:
			Out = { Frame.Center + Frame.BoxUp * Frame.HalfHeight, -Frame.BoxUp, Frame.BoxRight, Frame.HalfWidth };
			break;
		case MyHexCave::RightWall:
			Out = { Frame.Center + Frame.BoxRight * Frame.HalfWidth, -Frame.BoxRight, Frame.BoxUp, Frame.HalfHeight };
			break;
		default:
			Out = { Frame.Center - Frame.BoxRight * Frame.HalfWidth, Frame.BoxRight, Frame.BoxUp, Frame.HalfHeight };
			break;
		}

		return Out;
	};

	TArray<FTransform> Transforms;
	Transforms.Reserve(NumRows * 48);

	for (int32 Row = 0; Row < NumRows; ++Row)
	{
		const double Distance = Inset + Row * RowStep;
		const FMyHexCaveFrame Frame = GetFrame(Distance);
		const FMyHexCaveFrame Behind = GetFrame(Distance - Probe);
		const FMyHexCaveFrame Ahead = GetFrame(Distance + Probe);

		// Pointy hexagons: odd rows sit half a column over, in the even rows' notches
		const double RowOffset = (Row % 2) * 0.5;

		for (int32 Face = 0; Face < MyHexCave::NumFaces; ++Face)
		{
			const FFace Here = GetFace(Frame, Face);
			const FFace Back = GetFace(Behind, Face);
			const FFace Front = GetFace(Ahead, Face);

			// Columns on a fixed lattice across the face (so the rows keep packing when the face bulges), half a tile past
			// its edges so neighbouring faces overlap at the corners
			const double Reach = Here.HalfAcross + Radius * 0.5;
			const int32 FirstColumn = FMath::CeilToInt32(-Reach / ColumnStep - RowOffset);
			const int32 LastColumn = FMath::FloorToInt32(Reach / ColumnStep - RowOffset);

			for (int32 Column = FirstColumn; Column <= LastColumn; ++Column)
			{
				const double Across = (Column + RowOffset) * ColumnStep;
				const FVector Spot = Here.Base + Here.Across * Across;

				// Facing up, wherever the box has rolled to: the floor. It gets no gaps and smaller lumps
				const bool bFloor = FVector::DotProduct(Here.Inward, FVector::UpVector) > 0.7;

				if (!bFloor && WallGapChance > 0.f && Hash01(Row, Column, Face * 2 + 1) < WallGapChance)
				{
					continue;
				}

				// Where this spot runs along the cave: the row direction, and the stretch that closes the gaps on the outside
				// of a bend and where the box rolls
				const FVector Run = (Front.Base + Front.Across * Across) - (Back.Base + Back.Across * Across);
				FVector RowDirection = Run - Here.Inward * FVector::DotProduct(Run, Here.Inward);
				const double Stretch = FMath::Clamp(RowDirection.Size() / (2.0 * Probe), 1.0, 2.0);
				RowDirection = RowDirection.GetSafeNormal();

				if (RowDirection.IsNearlyZero())
				{
					RowDirection = Frame.Forward;
				}

				// Sticks out into the cave: broad lumps from noise, plus a little per tile
				const float Lump = 0.5f + 0.5f * FMath::Clamp(2.f * FMath::PerlinNoise2D(FVector2D(
					Distance * LumpFrequency + SeedOffset,
					Across * LumpFrequency + Face * 31.7 + SeedOffset)), -1.f, 1.f);
				const float Rough = Hash01(Row, Column, Face * 2);
				const double Out = Jitter * (bFloor ? FloorJitterScale : 1.f) * FMath::Clamp(0.65f * Lump + 0.35f * Rough, 0.f, 1.f);

				// The back of the pillar stays Depth behind the face, so a tile that sticks out leaves no hole behind it
				Transforms.Add(MyHexCave::MakeTileTransform(Fit, Spot + Here.Inward * Out, Here.Inward, RowDirection, Radius, Stretch, Depth + Out));
			}
		}
	}

	WallISM->AddInstances(Transforms, /*bShouldReturnIndices=*/false, /*bWorldSpace=*/true);
}


// =============================================================================
// Tracks
// =============================================================================

void AMyHexCaveSegment::BuildTracks()
{
	UStaticMesh* Mesh = TrackTileMesh;

	if (!Mesh || !TrackISM)
	{
		UE_LOG(LogHexCave, Warning, TEXT("%s: no TrackTileMesh, the cave has no tracks"), *GetName());
		return;
	}

	TrackISM->SetStaticMesh(Mesh);

	const MyHexCave::FTileMeshFit Fit = MyHexCave::MeasureTileMesh(Mesh);

	const double Radius = TrackHexRadius * Scale;
	const double RowStep = 1.5 * Radius;
	const double ColumnStep = MyHexCave::Sqrt3 * Radius;
	const double Depth = TrackTileDepth * Scale;
	const int32 Wide = FMath::Max(TrackWidthTiles, 1);

	TArray<FTransform> Transforms;

	for (const USplineComponent* Track : { TrackSplineA.Get(), TrackSplineB.Get() })
	{
		const double Length = Track->GetSplineLength();
		const int32 NumRows = FMath::FloorToInt32(Length / RowStep) + 1;

		Transforms.Reserve(Transforms.Num() + NumRows * Wide);

		FVector Right = FVector::RightVector;

		for (int32 Row = 0; Row < NumRows; ++Row)
		{
			const float Distance = static_cast<float>(FMath::Min(Row * RowStep, Length));
			const FVector Center = Track->GetLocationAtDistanceAlongSpline(Distance, ESplineCoordinateSpace::World);
			const FVector Forward = Track->GetDirectionAtDistanceAlongSpline(Distance, ESplineCoordinateSpace::World);

			// Level across, tilted only along the track, so a slope is a ramp to run up, never a camber
			Right = MyHexCave::LevelRightOf(Forward, Right);
			const FVector Up = FVector::CrossProduct(Forward, Right).GetSafeNormal();

			// Rows alternate Wide and Wide - 1 tiles, each centred: the short rows sit in the long rows' notches
			const int32 Count = (Row % 2 == 1 && Wide > 1) ? Wide - 1 : Wide;

			for (int32 Column = 0; Column < Count; ++Column)
			{
				const double Across = (Column - (Count - 1) * 0.5) * ColumnStep;

				Transforms.Add(MyHexCave::MakeTileTransform(Fit, Center + Right * Across, Up, Forward, Radius, 1.0, Depth));
			}
		}
	}

	TrackISM->AddInstances(Transforms, /*bShouldReturnIndices=*/false, /*bWorldSpace=*/true);
}


// =============================================================================
// Lights
// =============================================================================

void AMyHexCaveSegment::BuildLights()
{
	if (LightSpacing <= 0.f || LightIntensity <= 0.f || GetNetMode() == NM_DedicatedServer)
	{
		return;
	}

	const double Length = CaveSpline->GetSplineLength();
	const double Inset = FMath::Min(static_cast<double>(MouthInset) * Scale, Length * 0.25);
	const double Span = Length - 2.0 * Inset;
	const int32 Count = FMath::Max(FMath::FloorToInt32(Span / (LightSpacing * Scale)), 1);

	for (int32 Index = 0; Index < Count; ++Index)
	{
		const double Distance = Inset + Span * (Index + 0.5) / Count;

		UPointLightComponent* Light = NewObject<UPointLightComponent>(this);
		Light->SetupAttachment(GetRootComponent());
		Light->SetCastShadows(false);
		Light->SetIntensityUnits(ELightUnits::Candelas);
		Light->SetIntensity(LightIntensity);
		Light->SetAttenuationRadius(static_cast<float>(LightAttenuationRadius * Scale));
		Light->SetLightColor(LightColor);
		Light->SetWorldLocation(CaveSpline->GetLocationAtDistanceAlongSpline(static_cast<float>(Distance), ESplineCoordinateSpace::World));
		Light->RegisterComponent();

		Lights.Add(Light);
	}
}
