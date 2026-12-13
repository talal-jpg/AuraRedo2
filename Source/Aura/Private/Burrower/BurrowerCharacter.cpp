// Fill out your copyright notice in the Description page of Project Settings.


#include "Burrower/BurrowerCharacter.h"

#include "AIController.h"
#include "AbilitySystem/MyAbilitySystemComponent.h"
#include "AbilitySystem/MyAttributeSet.h"
#include "AbilitySystem/Data/DA_MyEnemyCharacterClassInfo.h"
#include "Actors/MyHexBridge.h"
#include "Actors/MyHexPlatform.h"
#include "Airship/AirshipPawn.h"
#include "Airship/AirshipSubsystem.h"
#include "Burrower/BurrowerSettings.h"
#include "AnimationRuntime.h"
#include "CollisionQueryParams.h"
#include "Components/BoxComponent.h"
#include "Components/CapsuleComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/SplineMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Components/WidgetComponent.h"
#include "DrawDebugHelpers.h"
#include "Engine/OverlapResult.h"
#include "Engine/SkinnedAsset.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/CharacterMovementComponent.h"
#include "GameFramework/GameStateBase.h"
#include "GameFramework/PlayerState.h"
#include "GameplayEffect.h"
#include "HAL/IConsoleManager.h"
#include "HAL/PlatformTime.h"
#include "Interfaces/MyCombatInterface.h"
#include "Match/MyTeamLibrary.h"
#include "MyGameMode.h"
#include "Net/UnrealNetwork.h"
#include "PhysicsEngine/BodyInstance.h"
#include "PhysicsEngine/BodySetup.h"
#include "PhysicsEngine/PhysicsAsset.h"
#include "PhysicsEngine/SkeletalBodySetup.h"
#include "ReferenceSkeleton.h"
#include "UI/UserWidgets/MyUserWidget.h"
#include "WorldCollision.h"

DEFINE_LOG_CATEGORY_STATIC(LogBurrower, Log, All);

// Named, not anonymous: the unity build compiles this file together with others
namespace BurrowerCharacterPrivate
{
	TAutoConsoleVariable<int32> CVarDebugRotorBox(
		TEXT("Aura.Burrower.DebugRotorBox"),
		0,
		TEXT("1: the server draws every Burrower's rotor box at each tile check (green, red when it cut tiles; the box stretched by the sweep and lead in yellow). ")
		TEXT("2: also the bridge check's body capsules and rotor box at each bridge check (magenta, red where they touch a bridge)."),
		ECVF_Default);

	TAutoConsoleVariable<int32> CVarDebugOrbit(
		TEXT("Aura.Burrower.DebugOrbit"),
		0,
		TEXT("1: the server draws every Burrower's orbit circle each update (green round a player, cyan round a ship, grey while it chases), ")
		TEXT("its centre, the enter and leave rings, the goal it steers at (yellow) and the mode."),
		ECVF_Default);

	// OrbitMode values
	constexpr uint8 OrbitModeNone = 0;
	constexpr uint8 OrbitModePlayer = 1;
	constexpr uint8 OrbitModeShip = 2;

	// Slowest the orbit lets it fly (cm/s), so it keeps steering where a moving ship's frame asks for almost no speed
	constexpr double MinOrbitFlySpeed = 300.0;

	// Round a moving ship it aims where the lead point will be when it gets there, at most this far ahead (s)
	constexpr double ShipLeadMaxTime = 3.0;

	// Chasing a ship it aims at least this far ahead (s), so the goal never sits on the head
	constexpr double ShipChaseMinAimTime = 0.1;

	// Round a ship it starts circling this long (s) before it would reach radius + OrbitCaptureMargin at its closing speed
	constexpr double ShipCaptureLookAhead = 1.5;

	// It leaves a circle at no less than this x its radius (with a small OrbitCaptureMargin it would flip in and out)
	constexpr double OrbitExitMinRadiusFraction = 1.15;

	// Chasing a ship, the side it goes round changes only when its relative velocity is more than this (sine of the
	// angle) off the line to the centre, so a head-on approach doesn't flick between the two tangent points
	constexpr double ShipChaseSideMinSin = 0.05;

	// A rotor box move longer than this (cm) between two bridge checks is a jump (spawn, teleport), not a sweep
	constexpr double BridgeSweepMaxMove = 3000.0;

	// The server refreshes the bones while a live bridge is within the body's length + padding + the distance flown in
	// one bridge check and this long (s): the switch then comes at least a check before the body can reach the bridge,
	// so the check that skips the capsules (the pose not refreshed yet) can't be the one that would have touched it
	constexpr double BridgePoseLeadTime = 0.1;

	// ... and for this long (s) after it was last wanted (no flicking on and off at the edge of the reach)
	constexpr float BridgePoseHoldTime = 1.f;

	// A switched-on refresh that hasn't come after this long (s) (bNoSkeletonUpdate, a paused or untickable mesh) is
	// taken as it is, with one warning, so the capsules are never left out for good
	constexpr double BridgePoseMaxWaitTime = 0.5;

	// Circling with the switch off, the server still refreshes the bones once they haven't moved for this long (s), so
	// its physics asset hit bodies stay on the bent body (at most this far behind it) at a fraction of the switch's
	// per-frame cost
	constexpr float CirclePoseRefreshInterval = 0.1f;

	// Fallback body length (cm) when it couldn't be measured (no capsules: never, the PA_Burrower fallback has five)
	constexpr double BridgeBodyLengthFallback = 2500.0;

	/**
	 * Speed (cm/s) round a circle relative to its centre, which moves at CentreSpeed (cm/s, flat; 0 round a player).
	 * The world velocity is the centre's plus this along the circle's tangent: where the tangent points against the
	 * centre's velocity it is only |CentreSpeed - Speed|, and the world heading must turn at Speed^2 / (R x that). So
	 * the largest Speed <= OrbitSpeed with Speed^2 <= TurnSpeed x |Speed - CentreSpeed|, TurnSpeed (K) =
	 * OrbitTurnSpeedFraction x Rad(TurnRate) x R: above the centre's speed (it loops round in the world), possible
	 * while CentreSpeed <= K / 4, between (K - sqrt(K^2 - 4 K CentreSpeed)) / 2 and (K + sqrt(K^2 - 4 K CentreSpeed)) / 2;
	 * else below it, at most (sqrt(K^2 + 4 K CentreSpeed) - K) / 2 (it weaves along with the ship). A still centre:
	 * min(OrbitSpeed, K), as before. Simulated (orbit_sim.py, notes): round a ship at OrbitSpeed it flew out every lap
	 * at 11.5-14 m/s.
	 */
	double OrbitCircleSpeed(double OrbitSpeed, double TurnSpeed, double CentreSpeed)
	{
		const double K = FMath::Max(TurnSpeed, 0.0);
		const double Vs = FMath::Max(CentreSpeed, 0.0);
		double Speed = -1.0;

		if (Vs <= 0.25 * K)
		{
			const double Root = FMath::Sqrt(FMath::Max(K * K - 4.0 * K * Vs, 0.0));

			if (OrbitSpeed >= 0.5 * (K - Root))
			{
				Speed = FMath::Min(OrbitSpeed, 0.5 * (K + Root));
			}
		}

		if (Speed < 0.0)
		{
			Speed = FMath::Min(OrbitSpeed, 0.5 * (FMath::Sqrt(K * K + 4.0 * K * Vs) - K));
		}

		return FMath::Max(Speed, MinOrbitFlySpeed);
	}

	/**
	 * Ship circle (not player circle) for Target: Ship is driven (HasPilot; Target is then the ship itself, or anyone
	 * aboard it; or Target is the ship and has a controller), or Target rides it: attached to it (the seated pilot, a
	 * gunner), or on its deck / jumping on it. FindShipCarrying already returned Ship for one of these, so this mostly
	 * screens out a ship target nobody drives.
	 */
	bool IsShipOrbitTarget(const AAirshipPawn* Ship, const APawn* Target)
	{
		if (Ship->HasPilot())
		{
			return true;
		}

		// The ship itself: driven while possessed (its player at the helm before the pilot is seated, or an AI)
		if (Target == Ship)
		{
			return Ship->GetController() != nullptr;
		}

		const ACharacter* Character = Cast<ACharacter>(Target);

		if (!Character)
		{
			return false;
		}

		for (const AActor* Parent = Character->GetAttachParentActor(); Parent; Parent = Parent->GetAttachParentActor())
		{
			if (Parent == Ship)
			{
				return true;
			}
		}

		return Ship->IsRiding(Character) || Ship->IsPassengerCandidate(Character);
	}

	/** The bridge Actor belongs to: the bridge itself (its PCG pieces) or an actor attached to it (a torch). */
	AMyHexBridge* FindOwningBridge(AActor* Actor)
	{
		for (int32 Depth = 0; Actor && Depth < 3; ++Depth, Actor = Actor->GetAttachParentActor())
		{
			if (AMyHexBridge* Bridge = Cast<AMyHexBridge>(Actor))
			{
				return Bridge;
			}
		}

		return nullptr;
	}

#if !UE_BUILD_SHIPPING
	/**
	 * Aura.Burrower.DebugOrbit: one frame of the circle, its capture (thick) and exit (thin) rings, the goal it steers
	 * at and the mode. Aim (chasing a ship): the tangent point it heads for, in orange.
	 */
	void DrawOrbitDebug(const UWorld* World, const FVector& Location, uint8 Mode, uint8 CircleMode, const FVector& Centre, double Radius,
		double CaptureDistance, double ExitDistance, int32 Direction, const FVector& Goal, double Speed, const FVector* Aim = nullptr)
	{
		if (!World || CircleMode == OrbitModeNone || Radius <= 0.0)
		{
			return;
		}

		const FColor CircleColor = Mode == OrbitModePlayer ? FColor::Green : (Mode == OrbitModeShip ? FColor::Cyan : FColor(150, 150, 150));
		const FColor RingColor(90, 90, 90);
		const FVector AxisA(1.0, 0.0, 0.0);
		const FVector AxisB(0.0, 1.0, 0.0);

		DrawDebugCircle(World, Centre, Radius, 96, CircleColor, false, -1.f, 0, 12.f, AxisA, AxisB, false);
		DrawDebugCircle(World, Centre, CaptureDistance, 96, RingColor, false, -1.f, 0, 3.f, AxisA, AxisB, false);
		DrawDebugCircle(World, Centre, ExitDistance, 96, RingColor, false, -1.f, 0, 1.f, AxisA, AxisB, false);
		DrawDebugSphere(World, Centre, 80.f, 8, CircleColor, false, -1.f, 0, 4.f);
		DrawDebugLine(World, Location, Goal, FColor::Yellow, false, -1.f, 0, 6.f);
		DrawDebugSphere(World, Goal, 100.f, 8, FColor::Yellow, false, -1.f, 0, 4.f);

		if (Aim)
		{
			DrawDebugSphere(World, *Aim, 120.f, 8, FColor::Orange, false, -1.f, 0, 4.f);
		}

		const TCHAR* ModeName = Mode == OrbitModePlayer ? TEXT("ORBIT PLAYER") : (Mode == OrbitModeShip ? TEXT("ORBIT SHIP") : (CircleMode == OrbitModeShip ? TEXT("CHASE SHIP") : TEXT("CHASE")));
		const FString Text = FString::Printf(TEXT("%s dir %+d r %.0f dist %.0f v %.0f"), ModeName, Direction, Radius,
			FVector::Dist2D(Location, Centre), Speed);

		// Duration 0: drawn this frame only (-1 would keep it)
		DrawDebugString(World, Location + FVector(0.0, 0.0, 500.0), Text, nullptr, CircleColor, 0.f, true, 1.2f);
	}
#endif

	// Below this speed (cm/s) the replicated velocity counts as "already stopped"
	constexpr double MinMovingSpeed = 10.0;

	// LastMovingVelocity older than this (s) is dropped: a Burrower that braked to a hover and dies later has none.
	// Long enough to cover "the stop replicated just before the death RPC".
	constexpr double MovingVelocityHoldTime = 0.5;

	// A client's rotation only changes when a movement update arrives: a turn-rate sample spans the time since the
	// last change, and after this long (s) without one it counts as not turning
	constexpr double MaxTurnSampleGap = 0.25;

	// Time constant (s) of the turn-rate smoothing
	constexpr double TurnRateSmoothingTime = 0.12;
}

ABurrowerCharacter::ABurrowerCharacter()
{
	PrimaryActorTick.bCanEverTick = true;

	// The kill looks up the XP reward of CharacterClass in DA_CharClassInfo (UMyAttributeSet), so it must have an entry there
	CharacterClass = ECharacterClass::Warrior;
	CharacterLevel = 1;
	LifeSpan = 10.f;

	// A handful exist at a time and they move fast: every client always gets them
	bAlwaysRelevant = true;

	// AddMovementInput needs a controller for the movement component to run on the server
	AutoPossessAI = EAutoPossessAI::PlacedInWorldOrSpawned;
	AIControllerClass = AAIController::StaticClass();

	// The server sets the rotation itself (heading toward the target)
	bUseControllerRotationPitch = false;
	bUseControllerRotationYaw = false;
	bUseControllerRotationRoll = false;

	// Flying, no navmesh: the hex platforms float and collapse
	UCharacterMovementComponent* Move = GetCharacterMovement();
	Move->DefaultLandMovementMode = MOVE_Flying;
	Move->bOrientRotationToMovement = false;
	Move->bUseControllerDesiredRotation = false;
	Move->MaxFlySpeed = FollowSpeed;
	Move->MaxAcceleration = 4000.f;
	Move->BrakingDecelerationFlying = 2000.f;
	Move->GravityScale = 0.f;

	// The capsule covers the head (head body of the physics asset: centre mesh (830, 0, 187), radius 160).
	// It collides with nothing, so it flies through the tiles it cuts and through the level.
	UCapsuleComponent* Capsule = GetCapsuleComponent();
	Capsule->InitCapsuleSize(160.f, 190.f);
	Capsule->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
	Capsule->SetCollisionObjectType(ECC_Pawn);
	Capsule->SetCollisionResponseToAllChannels(ECR_Ignore);
	Capsule->SetGenerateOverlapEvents(false);

	// The mesh faces +X; its origin (ground level under the body centre) sits behind and below the head
	USkeletalMeshComponent* MeshComp = GetMesh();
	MeshComp->SetRelativeLocationAndRotation(FVector(-830.0, 0.0, -187.0), FRotator::ZeroRotator);

	// Hits land on the physics asset bodies: the aim, Electrocute and Shards query ECC_Visibility, projectiles overlap
	MeshComp->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
	MeshComp->SetCollisionObjectType(ECC_Pawn);
	MeshComp->SetCollisionResponseToAllChannels(ECR_Ignore);
	MeshComp->SetCollisionResponseToChannel(ECC_Visibility, ECR_Block);
	MeshComp->SetCollisionResponseToChannel(ECC_WorldDynamic, ECR_Overlap);
	MeshComp->SetCollisionResponseToChannel(ECC_PhysicsBody, ECR_Overlap);
	MeshComp->SetGenerateOverlapEvents(true);

	// The rotor (rig: centre mesh (977.9, 0, 180.5), radius 105.8, 55.8 deep along X), on the mesh, not the bone
	RotorBox = CreateDefaultSubobject<UBoxComponent>(TEXT("RotorBox"));
	RotorBox->SetupAttachment(MeshComp);
	RotorBox->SetRelativeLocation(FVector(977.9, 0.0, 180.5));
	RotorBox->InitBoxExtent(RotorHalfSize + FVector(RotorBoxPadding));
	RotorBox->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	RotorBox->SetGenerateOverlapEvents(false);
	RotorBox->SetCanEverAffectNavigation(false);
	RotorBox->SetHiddenInGame(true);

	// Player-only parts the base class always creates
	JetPackMeshComponent->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	JetPackMeshComponent->SetGenerateOverlapEvents(false);
	JetPackMeshComponent->SetHiddenInGame(true);
	BeamSplineMeshComponent->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	BeamSplineMeshComponent->SetGenerateOverlapEvents(false);
	BeamSplineMeshComponent->SetHiddenInGame(true);
	// USplineMeshComponent is Static by default; attached to the movable capsule that logs "cannot attach ... static"
	BeamSplineMeshComponent->SetMobility(EComponentMobility::Movable);

	// Above the head, on screen (set WBP_HealthBar as its Widget Class in BP_Burrower)
	HealthBarWidgetComponent->SetRelativeLocation(FVector(0.0, 0.0, 400.0));
	HealthBarWidgetComponent->SetWidgetSpace(EWidgetSpace::Screen);
	HealthBarWidgetComponent->SetCollisionEnabled(ECollisionEnabled::NoCollision);
}

void ABurrowerCharacter::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
	Super::GetLifetimeReplicatedProps(OutLifetimeProps);

	DOREPLIFETIME(ABurrowerCharacter, TargetPlayer);
	DOREPLIFETIME(ABurrowerCharacter, bBurrowerDead);
}

void ABurrowerCharacter::OnConstruction(const FTransform& Transform)
{
	Super::OnConstruction(Transform);

	ApplyRotorBoxExtent();
}

void ABurrowerCharacter::BeginPlay()
{
	// AMyEnemyChar::BeginPlay uses the health bar widget without a check: an empty native one if BP_Burrower sets none
	if (HealthBarWidgetComponent && !HealthBarWidgetComponent->GetWidgetClass())
	{
		HealthBarWidgetComponent->SetWidgetClass(UMyUserWidget::StaticClass());
	}

	ApplyRotorBoxExtent();

	// InitAbilityActorInfo(this, this), startup abilities (keep the list empty), health bar delegates
	Super::BeginPlay();

	if (HasAuthority())
	{
		InitializeBurrowerAttributes();

		// The Blueprint's option (ACharacter: AlwaysTickPose), for the switch's log only: the switch itself puts back what
		// the mesh had when it switched on, and leaves a mesh that already refreshes alone
		BridgeBaseAnimTickOption = static_cast<uint8>(GetMesh()->VisibilityBasedAnimTickOption);
		bHasBridgeBaseAnimTickOption = true;

		if (bRefreshBonesOnServer)
		{
			GetMesh()->VisibilityBasedAnimTickOption = EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones;
		}

		// The body capsules the bridge check uses (from the physics asset)
		BuildBridgeTouchShapes();
	}

	// A client that got the actor after its death
	if (bBurrowerDead)
	{
		HandleBurrowerDeath();
		return;
	}

	if (HasAuthority())
	{
		GetCharacterMovement()->SetMovementMode(MOVE_Flying);
	}
}

FVector ABurrowerCharacter::GetRotorBoxExtent() const
{
	return RotorHalfSize.GetAbs() + FVector(FMath::Max(RotorBoxPadding, 0.f));
}

void ABurrowerCharacter::ApplyRotorBoxExtent()
{
	if (RotorBox)
	{
		RotorBox->SetBoxExtent(GetRotorBoxExtent(), /*bUpdateOverlaps=*/false);
	}
}


// =============================================================================
// GAS
// =============================================================================

void ABurrowerCharacter::InitializeBurrowerAttributes()
{
	UWorld* World = GetWorld();

	if (!MyAbilitySystemComponent || !World)
	{
		return;
	}

	TSubclassOf<UGameplayEffect> Primary = PrimaryAttributesEffect;
	TSubclassOf<UGameplayEffect> Secondary = SecondaryAttributesEffect;
	TSubclassOf<UGameplayEffect> Vital = VitalAttributesEffect;

	// Unset ones: the same effects the other enemies get (UMyBPFuncLib::InitializeEnemyAttributes, private in C++)
	const AMyGameMode* GameMode = World->GetAuthGameMode<AMyGameMode>();

	if (UDA_MyEnemyCharacterClassInfo* ClassInfo = GameMode ? GameMode->DA_MyEnemyCharacterClassInfo : nullptr)
	{
		if (!Primary)
		{
			Primary = ClassInfo->GetInfoForClass(CharacterClass).PrimaryAttributesEffect;
		}

		if (!Secondary)
		{
			Secondary = ClassInfo->SecondaryAttributesEffect;
		}

		if (!Vital)
		{
			Vital = ClassInfo->VitalAttributesEffect;
		}
	}
	else
	{
		// The kill reads the same data asset (UMyBPFuncLib::GetXPRewardForCharacterClass, no null check)
		UE_LOG(LogBurrower, Error, TEXT("%s: the GameMode is not an AMyGameMode with DA_MyEnemyCharacterClassInfo set"), *GetName());
	}

	FGameplayEffectContextHandle Context = MyAbilitySystemComponent->MakeEffectContext();
	Context.AddInstigator(this, this);

	// Secondary derives from primary; vital fills up to the max that secondary set (PreAttributeChange clamps Health)
	const TSubclassOf<UGameplayEffect> Effects[] = { Primary, Secondary, Vital };

	for (const TSubclassOf<UGameplayEffect>& Effect : Effects)
	{
		if (!Effect)
		{
			UE_LOG(LogBurrower, Error, TEXT("%s: an attribute effect is missing, so MaxHealth stays 0 (set it on the Blueprint or fill DA_CharClassInfo)"), *GetName());
			continue;
		}

		const FGameplayEffectSpecHandle Spec = MyAbilitySystemComponent->MakeOutgoingSpec(Effect, static_cast<float>(CharacterLevel), Context);

		if (Spec.IsValid())
		{
			MyAbilitySystemComponent->ApplyGameplayEffectSpecToSelf(*Spec.Data.Get());
		}
	}
}


// =============================================================================
// Death
// =============================================================================

void ABurrowerCharacter::Die()
{
	if (!HasAuthority() || bIsDead || bBurrowerDead)
	{
		return;
	}

	// For clients that get the actor later (the multicast only reaches those connected now)
	bBurrowerDead = true;

	// AMyEnemyChar: SetLifeSpan(LifeSpan); AMyCharBase: MulticastHandleDeath
	Super::Die();
}

void ABurrowerCharacter::MulticastHandleDeath_Implementation()
{
	HandleBurrowerDeath();
}

void ABurrowerCharacter::OnRep_BurrowerDead()
{
	// The actor's first bunch arrives before BeginPlay, which runs it then
	if (bBurrowerDead && HasActorBegunPlay())
	{
		HandleBurrowerDeath();
	}
}

void ABurrowerCharacter::HandleBurrowerDeath()
{
	// The multicast and bBurrowerDead both lead here
	if (bIsDead)
	{
		return;
	}

	// Before the movement stops: what the ragdoll starts with (the Control Rig reads it through the AnimBP)
	CaptureDeathMotion();

	if (UCharacterMovementComponent* Move = GetCharacterMovement())
	{
		Move->StopMovementImmediately();
		Move->DisableMovement();
	}

	if (RotorBox)
	{
		RotorBox->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	}

	bHasLastRotorBoxCentre = false;
	bHasLastBridgeRotorCentre = false;

	// The bridge check's bone refresh ends with it (server; nothing on a client, which never switched it): the corpse
	// gets back the option the mesh had before the switch, unless someone else changed it meanwhile (theirs stays)
	BridgePoseHoldTimer = 0.f;
	SetBridgePoseRefresh(false);

	if (bHideHealthBarOnDeath && HealthBarWidgetComponent)
	{
		HealthBarWidgetComponent->SetHiddenInGame(true);
	}

	if (bUseMeshRagdollFallback)
	{
		// Physics collision before the bodies start simulating (they are QueryOnly while alive)
		GetMesh()->SetCollisionEnabled(ECollisionEnabled::PhysicsOnly);

		// The hex tiles (AMyHexPlatform::HexPillarsISM, profile BlockAllDynamic) are WorldDynamic. The alive mesh only
		// overlaps WorldDynamic and the base adds a WorldStatic block only, so without this the corpse falls through
		// them (a contact needs both sides to block). PhysicsBody stays Overlap (bridge planks, debris), Pawn Ignore.
		GetMesh()->SetCollisionResponseToChannel(ECC_WorldDynamic, ECR_Block);

		// Base: the physics asset simulates (gravity, blocks WorldStatic, PhysicsOnly so nothing hits the corpse),
		// capsule off, slot 0 dissolve, bIsDead, OnDeathDelegate
		Super::MulticastHandleDeath_Implementation();

		// Before their first simulated step
		ApplyDeathMotionToMeshBodies();
	}
	else
	{
		// Control Rig ragdoll (UBurrowerAnimInstance::bIsDead): the mesh stays kinematic, since a simulating mesh
		// takes the bones from the AnimBP. Nothing may hit the corpse (each fatal hit would pay XP again).
		GetCapsuleComponent()->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		GetMesh()->SetCollisionEnabled(ECollisionEnabled::NoCollision);
		Dissolve();

		// Before the broadcast: listeners call IsDead()
		bIsDead = true;
		OnDeathDelegate.Broadcast(this);
	}

	BP_OnBurrowerDied();
}

void ABurrowerCharacter::SampleDeathMotion()
{
	using namespace BurrowerCharacterPrivate;

	const UWorld* World = GetWorld();

	if (!World)
	{
		return;
	}

	const double Now = World->GetTimeSeconds();
	const FVector CurrentVelocity = GetVelocity();

	if (CurrentVelocity.SizeSquared() > FMath::Square(MinMovingSpeed))
	{
		LastMovingVelocity = CurrentVelocity;
		LastMovingVelocityTime = Now;
	}
	else if (Now - LastMovingVelocityTime > MovingVelocityHoldTime)
	{
		LastMovingVelocity = FVector::ZeroVector;
	}

	const FRotator Rotation = GetActorRotation();

	if (!bHasTurnSample)
	{
		LastTurnSampleRotation = Rotation;
		LastTurnSampleTime = Now;
		bHasTurnSample = true;
		return;
	}

	const double Elapsed = Now - LastTurnSampleTime;

	if (Elapsed <= UE_KINDA_SMALL_NUMBER)
	{
		return;
	}

	// The server turns the actor every tick. A client's actor only turns when a movement update arrives, so it
	// measures from one change to the next (the rate over the gap) instead of every tick (0, 0, then a jump).
	// No change yet: keep the time base on the last real change (moving it here would divide the next change by the
	// time since this check, a sawtooth); after MaxTurnSampleGap without a change it is not turning.
	if (!HasAuthority() && Rotation.Equals(LastTurnSampleRotation, 1.e-3))
	{
		if (Elapsed >= MaxTurnSampleGap)
		{
			TurnYawRateDeg = 0.0;
			TurnPitchRateDeg = 0.0;
		}

		return;
	}

	// A client's first change after a long straight spans at most 2 x MaxTurnSampleGap, not the whole straight
	const double SampleElapsed = HasAuthority() ? Elapsed : FMath::Min(Elapsed, 2.0 * MaxTurnSampleGap);

	// Clamped: a spawn or a teleport is not a turn
	const double MaxRate = 2.0 * FMath::Max(static_cast<double>(TurnRate), 1.0);
	const double YawSample = FMath::Clamp(FMath::FindDeltaAngleDegrees(LastTurnSampleRotation.Yaw, Rotation.Yaw) / SampleElapsed, -MaxRate, MaxRate);
	const double PitchSample = FMath::Clamp(FMath::FindDeltaAngleDegrees(LastTurnSampleRotation.Pitch, Rotation.Pitch) / SampleElapsed, -MaxRate, MaxRate);
	const double Alpha = 1.0 - FMath::Exp(-SampleElapsed / TurnRateSmoothingTime);

	TurnYawRateDeg = FMath::Lerp(TurnYawRateDeg, YawSample, Alpha);
	TurnPitchRateDeg = FMath::Lerp(TurnPitchRateDeg, PitchSample, Alpha);

	LastTurnSampleRotation = Rotation;
	LastTurnSampleTime = Now;
}

void ABurrowerCharacter::CaptureDeathMotion()
{
	using namespace BurrowerCharacterPrivate;

	// A client may get the server's stop (replicated velocity 0) before or with the death multicast
	FVector Inherited = GetVelocity();

	if (!HasAuthority() && Inherited.SizeSquared() <= FMath::Square(MinMovingSpeed))
	{
		Inherited = LastMovingVelocity;
	}

	DeathVelocity = bInheritVelocityOnDeath ? Inherited * static_cast<double>(DeathVelocityScale) : FVector::ZeroVector;

	// Omega such that a point at offset R from the actor moves at Omega x R (radians), as the physics bodies do:
	// * yaw: FRotator yaw grows from +X toward +Y, and UpVector x ForwardVector = +Y, so it is +Z * yaw rate.
	// * pitch: nose up is pitch growing, and RightVector x ForwardVector = -Z (nose down), so it is -Right * pitch rate.
	// Worked example, heading +X (Right = +Y), the tail 1800 cm behind the head (R = (-1800, 0, 0)):
	// * yaw rate +40 deg/s: Omega = (0, 0, 0.698) rad/s, Omega x R = (0, -1257, 0): the nose turns toward +Y and
	//   the tail swings toward -Y about the head, as the rigid body does.
	// * pitch rate +20 deg/s (nose rising): Omega = (0, -0.349, 0), Omega x R = (0, 0, -628): the tail drops.
	// For a body lying on a constant turn of radius r = |V| / |Omega|, V + Omega x R is the rotation about the turn's
	// centre, so every body moves along the curve (the corpse keeps curving).
	DeathAngularVelocity = bInheritTurnOnDeath
		? FVector::UpVector * TurnYawRateDeg - GetActorRightVector() * TurnPitchRateDeg
		: FVector::ZeroVector;
}

void ABurrowerCharacter::ApplyDeathMotionToMeshBodies()
{
	USkeletalMeshComponent* MeshComp = GetMesh();

	// Not simulating: a dedicated server (SetSimulatePhysics does nothing there) or no physics asset
	if (!MeshComp || !MeshComp->IsSimulatingPhysics() || (DeathVelocity.IsNearlyZero() && DeathAngularVelocity.IsNearlyZero()))
	{
		return;
	}

	const FVector OmegaRadians = DeathAngularVelocity * (UE_DOUBLE_PI / 180.0);
	const FVector Pivot = GetActorLocation();

	for (FBodyInstance* Body : MeshComp->Bodies)
	{
		if (!Body || !Body->IsValidBodyInstance())
		{
			continue;
		}

		// Kinematic bodies of the physics asset don't simulate
		const UBodySetup* Setup = Body->GetBodySetup();

		if (Setup && Setup->PhysicsType == EPhysicsType::PhysType_Kinematic)
		{
			continue;
		}

		const FVector Offset = Body->GetCOMPosition() - Pivot;

		Body->SetLinearVelocity(DeathVelocity + FVector::CrossProduct(OmegaRadians, Offset), /*bAddToCurrent=*/false);
		Body->SetAngularVelocityInRadians(OmegaRadians, /*bAddToCurrent=*/false);
	}
}


// =============================================================================
// Target
// =============================================================================

void ABurrowerCharacter::SetTargetPlayer(APawn* NewTarget)
{
	if (!HasAuthority() || TargetPlayer == NewTarget)
	{
		return;
	}

	TargetPlayer = NewTarget;
}

bool ABurrowerCharacter::IsLivingTarget(APawn* Pawn, bool bRequireCombatInterface)
{
	if (!IsValid(Pawn))
	{
		return false;
	}

	// Aboard an airship (the ship he pilots, a pilot or gunner attached to it, a rider on its deck) during a team match,
	// with bTargetShipBorneDuringMatch off (SPEC_B B5.5): a Burrower chasing a ship in the lanes 225 m out carves
	// through the platforms in between, so he counts again only once back on foot. On (the default), or with the match
	// off, the Burrower hunts as in PR A, the piloted ship included, and circles the ship.
	if (!GetDefault<UBurrowerSettings>()->bTargetShipBorneDuringMatch
		&& UMyTeamLibrary::IsMatchActive(Pawn) && UAirshipSubsystem::IsShipBorne(Pawn))
	{
		return false;
	}

	const bool bCombat = Pawn->Implements<UMyCombatInterface>();

	if (!bCombat)
	{
		return !bRequireCombatInterface;
	}

	return !IMyCombatInterface::Execute_IsDead(Pawn);
}

FVector ABurrowerCharacter::GetBehindDirection(const APawn* Pawn, float MinSpeed)
{
	if (!Pawn)
	{
		return -FVector::ForwardVector;
	}

	const FVector Velocity = Pawn->GetVelocity();
	const FVector Velocity2D(Velocity.X, Velocity.Y, 0.0);

	if (Velocity2D.SizeSquared() > FMath::Square(FMath::Max(MinSpeed, 1.f)))
	{
		return -Velocity2D.GetSafeNormal();
	}

	const FVector Forward = Pawn->GetActorForwardVector().GetSafeNormal2D();

	return Forward.IsNearlyZero() ? -FVector::ForwardVector : -Forward;
}

APawn* ABurrowerCharacter::FindNearestLivingPlayer() const
{
	const UWorld* World = GetWorld();
	const AGameStateBase* GameState = World ? World->GetGameState() : nullptr;

	if (!GameState)
	{
		return nullptr;
	}

	APawn* Best = nullptr;
	double BestDistSq = TNumericLimits<double>::Max();
	const FVector Location = GetActorLocation();

	// Not named PlayerState: that is an APawn member (MSVC C4458, an error at this warning level)
	for (const TObjectPtr<APlayerState>& OtherPlayerState : GameState->PlayerArray)
	{
		APawn* Pawn = OtherPlayerState ? OtherPlayerState->GetPawn() : nullptr;

		if (!IsLivingTarget(Pawn, /*bRequireCombatInterface=*/true))
		{
			continue;
		}

		const double DistSq = FVector::DistSquared(Location, Pawn->GetActorLocation());

		if (DistSq < BestDistSq)
		{
			BestDistSq = DistSq;
			Best = Pawn;
		}
	}

	return Best;
}


// =============================================================================
// Tick: follow, rotor (server); death motion samples (every machine)
// =============================================================================

void ABurrowerCharacter::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);

	if (bIsDead)
	{
		return;
	}

	if (HasAuthority())
	{
		// Placed in the level: pick the nearest living player, once a second while it has none
		if (!bTargetManagedBySpawner && bAutoTargetNearestPlayer)
		{
			AutoTargetTimer -= DeltaTime;

			if (AutoTargetTimer <= 0.f)
			{
				AutoTargetTimer = 1.f;

				if (!IsLivingTarget(TargetPlayer, /*bRequireCombatInterface=*/false))
				{
					SetTargetPlayer(FindNearestLivingPlayer());
				}
			}
		}

		UpdateFollow(DeltaTime);

		RotorCheckTimer += DeltaTime;

		if (RotorCheckTimer >= RotorCheckInterval)
		{
			// The remainder carries over, so the checks keep their interval instead of rounding up to whole frames
			RotorCheckTimer = RotorCheckInterval > 0.f ? FMath::Fmod(RotorCheckTimer, RotorCheckInterval) : 0.f;
			CheckRotorTiles(DeltaTime);
		}

		// The bones refreshed every frame while a live bridge is within reach of the body, so the bridge check below has
		// the bent body, not the last rendered (or the reference) pose; and about 10 times a second while it circles
		// (after UpdateFollow: this tick's OrbitMode), for the server's hit tests on the physics asset bodies
		UpdateBridgePoseRefresh(DeltaTime);

		// A bridge any part of the body touches collapses whole
		if (bCollapseBridgesOnTouch)
		{
			BridgeCheckTimer += DeltaTime;

			if (BridgeCheckTimer >= BridgeCheckInterval)
			{
				BridgeCheckTimer = BridgeCheckInterval > 0.f ? FMath::Fmod(BridgeCheckTimer, BridgeCheckInterval) : 0.f;
				CheckBridgeTouch();
			}
		}
		else
		{
			bHasLastBridgeRotorCentre = false;
		}
	}

	// After the server's turn this tick, so its sample is exactly this tick's turn
	SampleDeathMotion();
}

void ABurrowerCharacter::UpdateFollow(float DeltaTime)
{
	using namespace BurrowerCharacterPrivate;

	UCharacterMovementComponent* Move = GetCharacterMovement();

	if (!Move || DeltaTime <= 0.f)
	{
		return;
	}

	// As the Blueprint set it, before ship mode first raises it
	if (!bHasBaseMaxAcceleration)
	{
		BaseMaxAcceleration = Move->MaxAcceleration;
		bHasBaseMaxAcceleration = true;
	}

	APawn* Target = TargetPlayer;

	// Nothing to follow: no input, so the flying braking slows it down
	if (!IsLivingTarget(Target, /*bRequireCombatInterface=*/false))
	{
		// Logged like the other exits, so a lost target (dead, gone, left the match) shows in the log
		if (OrbitMode != OrbitModeNone)
		{
			UE_LOG(LogBurrower, Log, TEXT("%s: stops circling (target lost: %s)"), *GetName(),
				Target ? *Target->GetName() : TEXT("none"));
		}

		ResetOrbit();
		Move->MaxFlySpeed = FollowSpeed;
		Move->MaxAcceleration = BaseMaxAcceleration;
		return;
	}

	const FVector Location = GetActorLocation();

	// The circle for this target now: round the ship he drives or rides, else round him. Off, or a ship nobody drives:
	// none, the plain chase.
	uint8 CircleMode = OrbitModeNone;
	FVector Centre = FVector::ZeroVector;
	double Radius = 0.0;
	FVector CentreVelocity = FVector::ZeroVector;
	const double Margin = FMath::Max(static_cast<double>(OrbitCaptureMargin), 0.0);

	// Flat, from the head: to the centre, and its velocity relative to the centre (round a moving ship the world
	// velocity is mostly the ship's own)
	FVector ToCentre = FVector::ZeroVector;
	double CentreDistance = 0.0;
	FVector Relative = FVector::ZeroVector;
	double CaptureDistance = 0.0;
	double ExitDistance = 0.0;

	// The way it goes round the centre now: the sign of (Along x to the centre).Z is the sign of the rate of its angle
	// round the centre (heading +X with the centre at +Y: the angle grows). Along: Relative, below 1 m/s the heading.
	const auto GetAlong = [this, &Relative]()
	{
		return Relative.SizeSquared() < FMath::Square(100.0) ? GetActorForwardVector().GetSafeNormal2D() : Relative;
	};

	if (bOrbitEnabled)
	{
		ResolveOrbitCircle(Target, CircleMode, Centre, Radius, CentreVelocity);

		ToCentre = FVector(Centre.X - Location.X, Centre.Y - Location.Y, 0.0);
		CentreDistance = ToCentre.Size();
		Relative = GetVelocity() - CentreVelocity;
		Relative.Z = 0.0;

		// In: under radius + margin. Round a ship also by time to contact: radius + its closing speed x
		// ShipCaptureLookAhead when that is more, so it starts turning onto the circle (and slowing to the ship-frame
		// speed) before it gets there instead of flying through it.
		CaptureDistance = Radius + Margin;

		if (CircleMode == OrbitModeShip && CentreDistance > 1.0)
		{
			const double ClosingSpeed = FVector::DotProduct(Relative, ToCentre / CentreDistance);
			CaptureDistance = Radius + FMath::Max(Margin, ClosingSpeed * ShipCaptureLookAhead);
		}

		// Out: beyond radius + 2 x margin, at least OrbitExitMinRadiusFraction x radius and margin beyond the capture
		// distance (so it can't leave the update after it entered); and not while it is still within margin of the
		// closest it came since it entered: after a far capture it slows to the ship-frame speed, the capture distance
		// shrinks with its closing speed, and it would leave and enter again every few updates (simulated). While it
		// falls away from the centre (losing ground) that hold reaches at most radius + 3 x margin: a capture far out
		// that never got closer (a ship turning away or boosting to 74-92 m/s) would otherwise keep it circling, at the
		// circle's FollowSpeed + ShipChaseSpeed cap, out to the capture distance + margin, instead of chasing at
		// CatchUpSpeed + ShipChaseSpeed. Not while it still closes in: capped always, a capture beyond radius + 3 x
		// margin left and entered again ~0.1 s later in 14 of 44 simulated straight runs at 0-70 m/s; capped only
		// while falling away, none, and the same 0.13-0.52 s at most circling beyond 67.5 m when the ship gets away.
		ExitDistance = FMath::Max3(Radius + 2.0 * Margin, OrbitExitMinRadiusFraction * Radius, CaptureDistance + Margin);

		if (OrbitMode != OrbitModeNone && OrbitMode == CircleMode)
		{
			OrbitHoldDistance = FMath::Min(OrbitHoldDistance, FMath::Max(CentreDistance, Radius + Margin));

			const double RadialClosingSpeed = CentreDistance > 1.0 ? FVector::DotProduct(Relative, ToCentre / CentreDistance) : 0.0;
			double HoldExitDistance = OrbitHoldDistance + Margin;

			if (RadialClosingSpeed < 0.0)
			{
				HoldExitDistance = FMath::Min(HoldExitDistance, Radius + 3.0 * Margin);
			}

			ExitDistance = FMath::Max(ExitDistance, HoldExitDistance);
		}

		bool bLeftThisUpdate = false;

		// Out: too far, or a new target or mode (a player stepping onto a ship), which is looked at again next update
		if (OrbitMode != OrbitModeNone
			&& (OrbitTarget.Get() != Target || OrbitMode != CircleMode || CentreDistance > ExitDistance))
		{
			UE_LOG(LogBurrower, Log, TEXT("%s: stops circling (%s, %.0f cm from the centre, leaves beyond %.0f)"), *GetName(),
				OrbitTarget.Get() != Target ? TEXT("new target") : (OrbitMode != CircleMode ? TEXT("new mode") : TEXT("out of reach")),
				CentreDistance, ExitDistance);

			// Chasing the ship again, it comes back round the same way
			ShipChaseSide = OrbitDirection;
			OrbitMode = OrbitModeNone;
			OrbitDirection = 0;
			OrbitTarget.Reset();
			bLeftThisUpdate = true;
		}

		// In: close enough. It keeps turning the way it already goes round the centre.
		if (OrbitMode == OrbitModeNone && !bLeftThisUpdate && CircleMode != OrbitModeNone && CentreDistance < CaptureDistance)
		{
			const FVector Along = GetAlong();
			const double Turn = Along.X * ToCentre.Y - Along.Y * ToCentre.X;

			OrbitMode = CircleMode;
			OrbitTarget = Target;
			OrbitDirection = Turn < 0.0 ? -1 : 1;
			OrbitHoldDistance = FMath::Max(CentreDistance, Radius + Margin);

			UE_LOG(LogBurrower, Log, TEXT("%s: circles the %s (radius %.0f cm, direction %+d, %.0f cm from the centre, capture at %.0f)"), *GetName(),
				CircleMode == OrbitModeShip ? TEXT("ship") : TEXT("player"), Radius, OrbitDirection, CentreDistance, CaptureDistance);
		}

		OrbitCentre = Centre;
		OrbitRadius = static_cast<float>(Radius);
	}
	else
	{
		if (OrbitMode != OrbitModeNone)
		{
			UE_LOG(LogBurrower, Log, TEXT("%s: stops circling (orbit turned off)"), *GetName());
		}

		ResetOrbit();
	}

	// A ship target needs the push to turn and change speed at 50-100 m/s
	Move->MaxAcceleration = CircleMode == OrbitModeShip ? FMath::Max(BaseMaxAcceleration, ShipChaseAcceleration) : BaseMaxAcceleration;

#if !UE_BUILD_SHIPPING
	const bool bDebugOrbit = CVarDebugOrbit.GetValueOnGameThread() > 0;
#endif

	if (OrbitMode != OrbitModeNone)
	{
		// The goal: the point OrbitLeadAngleDeg ahead of it round the centre, in the kept direction. Pure pursuit of a
		// point Lead ahead on a circle of radius Rg settles on the radius Rg x cos(Lead) (there the line to the point is
		// the tangent), so the point sits on Radius / cos(Lead) and the head flies round Radius itself. In the turn the
		// velocity lags the heading (the movement component bends it by its acceleration), which alone flies about
		// 10 % wide at 4000 cm/s2, so the point's radius also takes the error back once: Radius - (distance - Radius).
		// Simulated (orbit_sim.py, notes): about 5 % wide round a still player, stable down to 1000 cm/s2 and a 15 deg
		// lead; a gain of 2 oscillates there.
		const FVector FromCentre(Location.X - Centre.X, Location.Y - Centre.Y, 0.0);
		const double LeadRad = FMath::DegreesToRadians(FMath::Clamp(static_cast<double>(OrbitLeadAngleDeg), 1.0, 80.0));
		const double CorrectedRadius = FMath::Clamp(2.0 * Radius - FromCentre.Size(), 0.5 * Radius, 1.5 * Radius);
		const double GoalRadius = CorrectedRadius / FMath::Cos(LeadRad);
		const double Angle = FromCentre.SizeSquared() > 1.0
			? FMath::Atan2(FromCentre.Y, FromCentre.X)
			: FMath::DegreesToRadians(GetActorRotation().Yaw);
		const double GoalAngle = Angle + static_cast<double>(OrbitDirection) * LeadRad;
		const FVector LeadPoint = Centre + FVector(FMath::Cos(GoalAngle), FMath::Sin(GoalAngle), 0.0) * GoalRadius;

		// Along the circle (relative to the ship round a ship): OrbitSpeed, at most what keeps the world heading's turn
		// within OrbitTurnSpeedFraction of TurnRate (OrbitCircleSpeed; round a still centre that is v / R)
		const double TurnRateRad = FMath::DegreesToRadians(static_cast<double>(TurnRate));
		const double TurnSpeed = static_cast<double>(OrbitTurnSpeedFraction) * TurnRateRad * Radius;
		const double CircleSpeed = OrbitCircleSpeed(static_cast<double>(OrbitSpeed), TurnSpeed,
			OrbitMode == OrbitModeShip ? CentreVelocity.Size2D() : 0.0);

		FVector Goal = LeadPoint;
		double Speed = CircleSpeed;
		FVector WantedDir = FVector::ZeroVector;

		if (OrbitMode == OrbitModeShip)
		{
			// Round a moving ship: the same pursuit at CircleSpeed in the ship's frame, so the world velocity it needs is
			// the ship's plus CircleSpeed toward the lead point. It steers along that (flat: Goal - Location = LeadTime x
			// Wanted, which is where the lead point will be when it gets there) and toward the circle's height LeadTime
			// ahead, and the speed is its size: slower on the side where it must fall back along the ship, faster where
			// it overtakes. A ship faster than the cap (FollowSpeed + ShipChaseSpeed) leaves it behind: it drops out and
			// chases.
			const FVector ToLead(LeadPoint.X - Location.X, LeadPoint.Y - Location.Y, 0.0);
			const double LeadTime = FMath::Min(ToLead.Size() / CircleSpeed, ShipLeadMaxTime);
			const FVector Wanted = CentreVelocity + ToLead.GetSafeNormal() * CircleSpeed;
			const double MaxSpeed = FMath::Max(static_cast<double>(FollowSpeed) + static_cast<double>(ShipChaseSpeed), MinOrbitFlySpeed);

			Goal = FVector(Location.X + Wanted.X * LeadTime, Location.Y + Wanted.Y * LeadTime, LeadPoint.Z + CentreVelocity.Z * LeadTime);
			Speed = FMath::Clamp(Wanted.Size(), MinOrbitFlySpeed, MaxSpeed);
			WantedDir = Wanted.GetSafeNormal2D();
		}

		Move->MaxFlySpeed = static_cast<float>(Speed);

		const FRotator Heading = SteerToward(Goal, DeltaTime);

		// Full throttle: StopDistance / SlowdownDistance are for the chase goal. Round a ship: Wanted's share along the
		// heading (the cosine of the flat angle between them, 0 from 90 deg), so while it still turns toward Wanted it
		// doesn't speed up along a heading that points elsewhere (the analog input scales the speed cap with it).
		float Throttle = 1.f;

		if (OrbitMode == OrbitModeShip)
		{
			Throttle = static_cast<float>(FMath::Max(FVector::DotProduct(Heading.Vector().GetSafeNormal2D(), WantedDir), 0.0));
		}

		AddMovementInput(Heading.Vector(), Throttle);

#if !UE_BUILD_SHIPPING
		if (bDebugOrbit)
		{
			DrawOrbitDebug(GetWorld(), Location, OrbitMode, CircleMode, Centre, Radius, CaptureDistance, ExitDistance, OrbitDirection, Goal, Speed);
		}
#endif

		return;
	}

	const float TopCatchUpSpeed = FMath::Max(CatchUpSpeed, FollowSpeed);

	// Faster when far behind: FollowSpeed, rising to CatchUpSpeed from CatchUpStartDistance to CatchUpFullDistance
	const auto GetCatchUpSpeed = [this, TopCatchUpSpeed](double GoalDistance)
	{
		float CatchUpAlpha = 0.f;

		if (CatchUpFullDistance > CatchUpStartDistance)
		{
			CatchUpAlpha = FMath::Clamp(static_cast<float>((GoalDistance - CatchUpStartDistance) / (CatchUpFullDistance - CatchUpStartDistance)), 0.f, 1.f);
		}
		else if (GoalDistance > CatchUpStartDistance)
		{
			CatchUpAlpha = 1.f;
		}

		return FMath::Lerp(FollowSpeed, TopCatchUpSpeed, CatchUpAlpha);
	};

	if (CircleMode == OrbitModeShip)
	{
		// Chase a ship in its frame: the ship's velocity plus the catch-up speed toward the near tangent point of the
		// circle, on the side it already goes round, so it arrives along the circle. Aiming at the hull's centre with
		// the catch-up speed plus |ship velocity| (the ea04681 code) it flew through the hull: head-on at 50 m/s 1 m from
		// its centre, then 365 m past it (simulated). The side is kept while it flies nearly straight at the centre or
		// away from it, so a head-on approach doesn't flick between the two tangent points.
		const FVector Along = GetAlong();
		const double Turn = Along.X * ToCentre.Y - Along.Y * ToCentre.X;

		if (ShipChaseSide == 0 || FMath::Abs(Turn) > ShipChaseSideMinSin * Along.Size() * CentreDistance)
		{
			ShipChaseSide = Turn < 0.0 ? -1 : 1;
		}

		// The tangent point from here: acos(R / distance) round from the line centre -> head, the way it goes round
		const double FromAngle = CentreDistance > 1.0 ? FMath::Atan2(-ToCentre.Y, -ToCentre.X) : FMath::DegreesToRadians(GetActorRotation().Yaw);
		const double TangentAngle = CentreDistance > Radius ? FMath::Acos(Radius / CentreDistance) : 0.0;
		const double AimAngle = FromAngle + static_cast<double>(ShipChaseSide) * TangentAngle;
		const FVector Aim = Centre + FVector(FMath::Cos(AimAngle), FMath::Sin(AimAngle), 0.0) * Radius;
		const FVector ToAim(Aim.X - Location.X, Aim.Y - Location.Y, 0.0);

		// The velocity it wants, steered along (flat) as round the ship, toward the circle's height AimTime ahead
		const double RelativeSpeed = static_cast<double>(GetCatchUpSpeed(FVector::Dist(Aim, Location)));
		const FVector Desired = CentreVelocity + ToAim.GetSafeNormal() * RelativeSpeed;
		const double AimTime = FMath::Clamp(ToAim.Size() / FMath::Max(RelativeSpeed, 1.0), ShipChaseMinAimTime, ShipLeadMaxTime);
		const FVector ShipGoal(Location.X + Desired.X * AimTime, Location.Y + Desired.Y * AimTime, Aim.Z + CentreVelocity.Z * AimTime);
		const double ShipChaseMaxSpeed = FMath::Max(static_cast<double>(TopCatchUpSpeed) + FMath::Max(static_cast<double>(ShipChaseSpeed), 0.0), MinOrbitFlySpeed);
		const double ShipChaseFlySpeed = FMath::Clamp(Desired.Size(), MinOrbitFlySpeed, ShipChaseMaxSpeed);

		Move->MaxFlySpeed = static_cast<float>(ShipChaseFlySpeed);

		const FRotator ShipHeading = SteerToward(ShipGoal, DeltaTime);

		// As round the ship: Desired's share along the heading. Head-on it brakes while it turns round, instead of
		// speeding toward the hull.
		const float ShipThrottle = static_cast<float>(FMath::Max(FVector::DotProduct(ShipHeading.Vector().GetSafeNormal2D(), Desired.GetSafeNormal2D()), 0.0));

		AddMovementInput(ShipHeading.Vector(), ShipThrottle);

#if !UE_BUILD_SHIPPING
		if (bDebugOrbit)
		{
			DrawOrbitDebug(GetWorld(), Location, OrbitModeNone, CircleMode, Centre, Radius, CaptureDistance, ExitDistance, 0, ShipGoal, ShipChaseFlySpeed, &Aim);
		}
#endif

		return;
	}

	// Chase the player (or a ship nobody drives): toward him at FollowHeightOffset
	FVector Goal = Target->GetActorLocation() + FVector(0.0, 0.0, FollowHeightOffset);

	if (KeepBehindDistance > 0.f)
	{
		Goal += GetBehindDirection(Target, 150.f) * KeepBehindDistance;
	}

	const double Distance = FVector::Dist(Goal, Location);
	const float ChaseSpeed = GetCatchUpSpeed(Distance);

	Move->MaxFlySpeed = ChaseSpeed;

	const FRotator HeadingRotation = SteerToward(Goal, DeltaTime);

	// Throttle, from the front of the blades (the rotor box without its padding, about 1.8 m ahead of the actor
	// location): full beyond SlowdownDistance, none inside StopDistance
	const double BladeReach = RotorBox ? FVector::Dist(RotorBox->GetComponentLocation(), Location) + FMath::Abs(RotorHalfSize.X) : 0.0;
	const double ThrottleDistance = FMath::Max(Distance - BladeReach, 0.0);
	float Throttle = 1.f;

	if (ThrottleDistance <= StopDistance)
	{
		Throttle = 0.f;
	}
	else if (SlowdownDistance > StopDistance)
	{
		Throttle = FMath::Clamp(static_cast<float>((ThrottleDistance - StopDistance) / (SlowdownDistance - StopDistance)), 0.f, 1.f);
	}

	// Moves along its heading (the movement component's acceleration is limited by MaxAcceleration)
	AddMovementInput(HeadingRotation.Vector(), Throttle);

#if !UE_BUILD_SHIPPING
	if (bDebugOrbit)
	{
		DrawOrbitDebug(GetWorld(), Location, OrbitModeNone, CircleMode, Centre, Radius, CaptureDistance, ExitDistance, 0, Goal, ChaseSpeed);
	}
#endif
}

FRotator ABurrowerCharacter::SteerToward(const FVector& Goal, float DeltaTime)
{
	const FVector ToGoal = Goal - GetActorLocation();

	// Heading: yaw and pitch each turn toward the goal at TurnRate at most, so the body sweeps in curves. Apart, not
	// along one arc: with the goal behind and a little above or below, that arc is nearly all pitch, which the
	// pitch clamp throws away, and the yaw would hardly turn.
	const FRotator Current = GetActorRotation();
	const FRotator Wanted = ToGoal.Rotation();
	const double MaxStep = static_cast<double>(TurnRate) * DeltaTime;
	const double MaxPitchDeg = static_cast<double>(MaxPitch);

	FRotator HeadingRotation(Current.Pitch, Current.Yaw, 0.0);

	// Straight above or below: no yaw to turn to
	if (ToGoal.SizeSquared2D() > 1.0)
	{
		HeadingRotation.Yaw = Current.Yaw + FMath::Clamp(FMath::FindDeltaAngleDegrees(Current.Yaw, Wanted.Yaw), -MaxStep, MaxStep);
	}

	const double CurrentPitch = FRotator::NormalizeAxis(Current.Pitch);
	const double WantedPitch = FMath::Clamp(FRotator::NormalizeAxis(Wanted.Pitch), -MaxPitchDeg, MaxPitchDeg);
	HeadingRotation.Pitch = CurrentPitch + FMath::Clamp(WantedPitch - CurrentPitch, -MaxStep, MaxStep);

	SetActorRotation(HeadingRotation);

	return HeadingRotation;
}

bool ABurrowerCharacter::GetShipHullCircle(const AAirshipPawn* Ship, FVector& OutCentre, double& OutHalfDiagonal)
{
	OutCentre = FVector::ZeroVector;
	OutHalfDiagonal = 0.0;

	const UStaticMeshComponent* Hull = IsValid(Ship) ? Ship->GetHull() : nullptr;

	if (!Hull)
	{
		return false;
	}

	// The hull's local bounds turned with it: its world box grows as it yaws (about 51.6 x 24 m flat), so the circle
	// would breathe with the heading
	const FBoxSphereBounds LocalBounds = Hull->CalcBounds(FTransform::Identity);
	const FTransform HullToWorld = Hull->GetComponentTransform();
	const FVector Extent = LocalBounds.BoxExtent * HullToWorld.GetScale3D().GetAbs();

	OutCentre = HullToWorld.TransformPosition(LocalBounds.Origin);
	OutHalfDiagonal = FMath::Sqrt(FMath::Square(Extent.X) + FMath::Square(Extent.Y));
	return true;
}

double ABurrowerCharacter::GetShipCaptureRadius(double HullHalfDiagonal) const
{
	// The circle as ResolveOrbitCircle makes it, plus the margin the orbit update captures within
	return HullHalfDiagonal + FMath::Max(static_cast<double>(ShipOrbitMargin), 0.0) + FMath::Max(static_cast<double>(OrbitCaptureMargin), 0.0);
}

void ABurrowerCharacter::ResolveOrbitCircle(const APawn* Target, uint8& OutMode, FVector& OutCentre, double& OutRadius, FVector& OutCentreVelocity) const
{
	using namespace BurrowerCharacterPrivate;

	OutMode = OrbitModeNone;
	OutCentre = FVector::ZeroVector;
	OutRadius = 0.0;
	OutCentreVelocity = FVector::ZeroVector;

	if (!IsValid(Target))
	{
		return;
	}

	// Ship: the one he drives (the target is then the ship itself), or the one he rides (pilot, gunner, deck)
	AAirshipPawn* Ship = UAirshipSubsystem::FindShipCarrying(Target);
	const UStaticMeshComponent* Hull = IsValid(Ship) ? Ship->GetHull() : nullptr;
	FVector HullCentre = FVector::ZeroVector;
	double HullHalfDiagonal = 0.0;

	// The hull's bounds last: they are only worked out for a ship it will circle
	if (Hull && !Ship->IsAirshipDead() && IsShipOrbitTarget(Ship, Target) && GetShipHullCircle(Ship, HullCentre, HullHalfDiagonal))
	{
		OutMode = OrbitModeShip;
		OutCentre = HullCentre + FVector(0.0, 0.0, ShipOrbitHeightOffset);
		OutRadius = HullHalfDiagonal + FMath::Max(static_cast<double>(ShipOrbitMargin), 0.0);
		OutCentreVelocity = Hull->GetComponentVelocity();
		return;
	}

	// A ship target nobody drives (no pilot or controller), dead or without a hull: no circle, the plain chase. The
	// 25 m player circle round its actor location would be inside the 51.6 x 24 m hull.
	if (Target->IsA<AAirshipPawn>())
	{
		return;
	}

	// Player: level with the chase goal, so the rotor cuts a ring of tiles round him
	OutMode = OrbitModePlayer;
	OutCentre = Target->GetActorLocation() + FVector(0.0, 0.0, FollowHeightOffset);
	OutRadius = FMath::Max(static_cast<double>(OrbitRadiusPlayer), 100.0);
}

void ABurrowerCharacter::ResetOrbit()
{
	OrbitMode = BurrowerCharacterPrivate::OrbitModeNone;
	OrbitDirection = 0;
	OrbitCentre = FVector::ZeroVector;
	OrbitRadius = 0.f;
	OrbitTarget.Reset();
	OrbitHoldDistance = 0.0;
	ShipChaseSide = 0;
}

void ABurrowerCharacter::CheckRotorTiles(float DeltaTime)
{
	UWorld* World = GetWorld();

	if (!World || !RotorBox || (!bCutTopPlatforms && !bCutBottomPlatforms))
	{
		return;
	}

	FTransform BoxToWorld = RotorBox->GetComponentTransform();
	FVector Extent = RotorBox->GetScaledBoxExtent();
	const FVector Centre = BoxToWorld.GetLocation();
	const FVector AxisX = BoxToWorld.GetUnitAxis(EAxis::X);
	bool bStretched = false;

	if (bSweepRotorBox)
	{
		// Back along its X over the distance moved since the last check, so it can't skip a tile.
		// A jump of more than 20 m (spawn, teleport) isn't a sweep.
		if (bHasLastRotorBoxCentre)
		{
			const double Moved = FVector::DotProduct(Centre - LastRotorBoxCentre, AxisX);
			const double MovedAbs = FMath::Abs(Moved);

			if (MovedAbs > 1.0 && MovedAbs < 2000.0)
			{
				BoxToWorld.SetLocation(BoxToWorld.GetLocation() - AxisX * (Moved * 0.5));
				Extent.X += MovedAbs * 0.5;
				bStretched = true;
			}
		}

		// Forward over the distance it moves before the next check, so a tile goes when the padded box reaches it,
		// not up to a check later (at 3200 cm/s a check is 1.6 m)
		const double Lead = FMath::Max(FVector::DotProduct(GetVelocity(), AxisX), 0.0) * FMath::Max(RotorCheckInterval, DeltaTime);

		if (Lead > 1.0)
		{
			BoxToWorld.SetLocation(BoxToWorld.GetLocation() + AxisX * (Lead * 0.5));
			Extent.X += Lead * 0.5;
			bStretched = true;
		}
	}

	LastRotorBoxCentre = Centre;
	bHasLastRotorBoxCentre = true;

	// Every platform, not a physics query, so the tiles' collision settings don't matter: each one first tests the
	// box against the bounds of its grid (one inverse transform), then against the same tiles it collapses
	int32 NumCut = 0;

	for (TActorIterator<AMyHexPlatform> It(World); It; ++It)
	{
		AMyHexPlatform* Platform = *It;

		if (Platform->IsBottomPlatform() ? bCutBottomPlatforms : bCutTopPlatforms)
		{
			NumCut += Platform->ActivateTilesInWorldBox(BoxToWorld, Extent);
		}
	}

#if !UE_BUILD_SHIPPING
	if (BurrowerCharacterPrivate::CVarDebugRotorBox.GetValueOnGameThread() > 0)
	{
		const float LifeTime = FMath::Max(RotorCheckInterval, 0.f);
		DrawDebugBox(World, Centre, RotorBox->GetScaledBoxExtent(), BoxToWorld.GetRotation(), NumCut > 0 ? FColor::Red : FColor::Green, false, LifeTime, 0, 4.f);

		if (bStretched)
		{
			DrawDebugBox(World, BoxToWorld.GetLocation(), Extent, BoxToWorld.GetRotation(), FColor::Yellow, false, LifeTime, 0, 2.f);
		}
	}
#endif
}


// =============================================================================
// Bridge touch (server)
// =============================================================================

void ABurrowerCharacter::BuildBridgeTouchShapes()
{
	bBridgeTouchShapesBuilt = true;
	BridgeTouchCapsules.Reset();

	const USkeletalMeshComponent* MeshComp = GetMesh();
	const USkinnedAsset* Asset = MeshComp ? MeshComp->GetSkinnedAsset() : nullptr;
	const FReferenceSkeleton* RefSkeleton = Asset ? &Asset->GetRefSkeleton() : nullptr;

	// At both exits: BridgeBodyLength, the diagonal of the box round every capsule (in its reference pose) and the
	// rotor box, in mesh space. The head (actor location) is inside it and a bent chain only gets shorter, so no part
	// of the body is ever farther than this from the head (PA_Burrower: 2071 x 370 x 370 cm, 2136 cm).
	auto MeasureBody = [this]()
	{
		FBox Body(ForceInit);

		for (const FBridgeTouchCapsule& Capsule : BridgeTouchCapsules)
		{
			const FTransform InComponent = Capsule.BoneIndex != INDEX_NONE ? Capsule.Local * Capsule.RefPoseBone : Capsule.Local;
			const double Scale = InComponent.GetMaximumAxisScale();
			const FVector HalfAxis = InComponent.GetUnitAxis(EAxis::Z) * (Capsule.HalfCore * Scale);

			Body += FBox::BuildAABB(InComponent.GetLocation(), HalfAxis.GetAbs() + FVector(Capsule.Radius * Scale));
		}

		if (RotorBox)
		{
			const FVector Extent = GetRotorBoxExtent();
			Body += FBox(-Extent, Extent).TransformBy(RotorBox->GetRelativeTransform());
		}

		BridgeBodyLength = Body.IsValid ? Body.GetSize().Size() : BurrowerCharacterPrivate::BridgeBodyLengthFallback;
	};

	// Every capsule of every colliding body of the physics asset, in its bone's space (as the hit bodies sit).
	// Bodies with Collision Response Disabled never touch anything: PA_Burrower's 14 hose bodies, which only the
	// Control Rig simulates (bw_03_physics_asset.py, 2026-12-13); they lie inside the five body capsules anyway.
	const UPhysicsAsset* PhysicsAsset = MeshComp ? MeshComp->GetPhysicsAsset() : nullptr;

	if (PhysicsAsset && RefSkeleton)
	{
		for (const TObjectPtr<USkeletalBodySetup>& Setup : PhysicsAsset->SkeletalBodySetups)
		{
			const int32 BoneIndex = Setup ? RefSkeleton->FindBoneIndex(Setup->BoneName) : INDEX_NONE;

			if (BoneIndex == INDEX_NONE || Setup->CollisionReponse == EBodyCollisionResponse::BodyCollision_Disabled)
			{
				continue;
			}

			const FTransform RefPoseBone = FAnimationRuntime::GetComponentSpaceTransformRefPose(*RefSkeleton, BoneIndex);

			for (const FKSphylElem& Sphyl : Setup->AggGeom.SphylElems)
			{
				FBridgeTouchCapsule& Capsule = BridgeTouchCapsules.AddDefaulted_GetRef();
				Capsule.BoneIndex = BoneIndex;
				Capsule.Local = Sphyl.GetTransform();
				Capsule.RefPoseBone = RefPoseBone;
				Capsule.Radius = Sphyl.Radius;
				Capsule.HalfCore = 0.5f * Sphyl.Length;
			}
		}
	}

	if (BridgeTouchCapsules.Num() > 0)
	{
		MeasureBody();
		UE_LOG(LogBurrower, Log, TEXT("%s: bridge check uses %d capsules of %s (body length %.0f cm)"), *GetName(), BridgeTouchCapsules.Num(),
			*GetNameSafe(PhysicsAsset), BridgeBodyLength);
		return;
	}

	// No physics asset capsules: PA_Burrower's, at rest in component space (axis along +X), moved with their bones when
	// the skeleton has them
	struct FRestCapsule
	{
		const TCHAR* Bone;
		FVector Centre;
		float Radius;
		float Core;
	};

	const FRestCapsule RestCapsules[] = {
		{ TEXT("J0_Head"), FVector(830.0, 0.0, 187.0), 160.f, 40.f },
		{ TEXT("J1_Forequarters"), FVector(460.0, 0.0, 195.0), 185.f, 30.f },
		{ TEXT("J2_Midbody"), FVector(0.0, 0.0, 200.0), 175.f, 170.f },
		{ TEXT("J3_Hindbody"), FVector(-410.0, 0.0, 210.0), 125.f, 50.f },
		{ TEXT("J4_Tail"), FVector(-785.0, 0.0, 205.0), 85.f, 290.f },
	};

	const FQuat ZAlongX = FRotationMatrix::MakeFromZ(FVector::XAxisVector).ToQuat();

	for (const FRestCapsule& Rest : RestCapsules)
	{
		const FTransform InComponent(ZAlongX, Rest.Centre);
		FBridgeTouchCapsule& Capsule = BridgeTouchCapsules.AddDefaulted_GetRef();

		Capsule.BoneIndex = RefSkeleton ? RefSkeleton->FindBoneIndex(FName(Rest.Bone)) : INDEX_NONE;
		Capsule.Radius = Rest.Radius;
		Capsule.HalfCore = 0.5f * Rest.Core;

		if (Capsule.BoneIndex != INDEX_NONE)
		{
			Capsule.RefPoseBone = FAnimationRuntime::GetComponentSpaceTransformRefPose(*RefSkeleton, Capsule.BoneIndex);
			Capsule.Local = InComponent.GetRelativeTransform(Capsule.RefPoseBone);
		}
		else
		{
			Capsule.Local = InComponent;
		}
	}

	MeasureBody();
	UE_LOG(LogBurrower, Warning, TEXT("%s: the physics asset (%s) has no capsules: the bridge check uses PA_Burrower's numbers (body length %.0f cm)"),
		*GetName(), *GetNameSafe(PhysicsAsset), BridgeBodyLength);
}

void ABurrowerCharacter::UpdateBridgePoseRefresh(float DeltaTime)
{
	using namespace BurrowerCharacterPrivate;

	// bRefreshBonesOnServer (BeginPlay set the option): nothing to switch. A Blueprint option that refreshes anyway needs
	// no test here: the mesh then already refreshes while the switch is off (below), and if it is lowered later the
	// switch works as for any other option
	if (!bHasBridgeBaseAnimTickOption || bRefreshBonesOnServer)
	{
		return;
	}

	USkeletalMeshComponent* MeshComp = GetMesh();

	if (!MeshComp)
	{
		return;
	}

	const bool bMeshRefreshes = MeshComp->VisibilityBasedAnimTickOption == EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones;

	// On, but the mesh no longer has the switch's option: someone else (a Blueprint, the PIE harness) changed it
	// meanwhile. Theirs: the switch lets go without putting anything back, and doesn't take the mesh again until the
	// hold would have run out (the timer keeps counting below); else the next update would switch it straight back
	// over their option while the bridge is still near.
	if (bBridgePoseRefreshOn && !bMeshRefreshes)
	{
		bBridgePoseRefreshOn = false;
		bBridgePoseYielded = true;
		BridgePoseYieldRevision = MeshComp->GetBoneTransformRevisionNumber();

		UE_LOG(LogBurrower, Log, TEXT("%s: the mesh's VisibilityBasedAnimTickOption was changed to %d while the bridge check refreshed its bones: left as it is, and not switched again until no live bridge has been within reach for %.1f s"),
			*GetName(), static_cast<int32>(MeshComp->VisibilityBasedAnimTickOption), BridgePoseHoldTime);
	}

	// Someone else (a Blueprint, the PIE harness's force_refresh_bones) switched the mesh to refreshing while the switch
	// was off: theirs, so never switched back from here
	if (!bBridgePoseRefreshOn && bMeshRefreshes)
	{
		BridgePoseHoldTimer = 0.f;
		return;
	}

	// Near a live bridge the capsules must sit where the body is (circling R 26 m bends it J2 1.9 m, J3 3.7 m, J4 5.8 m
	// off the straight pose). The near test's reach (BridgeBodyLength x scale + padding + the flight to the next check
	// and the lead) holds every part of the body for any pose, so a bent body with no bridge within reach can't touch
	// one: circling alone doesn't switch it on, which would keep the full rig evaluating on the server every frame for
	// as long as it circles (most of the time near a player). The hit bodies get the slower refresh below instead.
	const bool bWanted = bCollapseBridgesOnTouch && IsLiveBridgeNear(DeltaTime);

	BridgePoseHoldTimer = bWanted ? BridgePoseHoldTime : FMath::Max(BridgePoseHoldTimer - DeltaTime, 0.f);

	// Yielded: over where the switch would have gone off
	if (bBridgePoseYielded)
	{
		if (BridgePoseHoldTimer > 0.f)
		{
			return;
		}

		bBridgePoseYielded = false;
	}

	SetBridgePoseRefresh(BridgePoseHoldTimer > 0.f);

	// Circling, the body bends round the ring, and the server's own hit tests read its physics asset bodies: the
	// projectiles' and cannonballs' overlaps, the turrets' Visibility traces, the splash distances
	// (UMySplashDamageLibrary), the Shards and Electrocute overlaps. With the switch off those bodies would keep the last
	// refreshed pose, metres off the tail the players see and shoot at. So while it circles the bones are refreshed
	// here once they haven't moved for CirclePoseRefreshInterval: about 10 a second instead of every frame, and none
	// while something else refreshes them (a listen host rendering it moves them every frame). The tick option stays.
	const uint32 Revision = MeshComp->GetBoneTransformRevisionNumber();

	if (Revision != CirclePoseRevision)
	{
		CirclePoseRevision = Revision;
		CirclePoseIdleTime = 0.f;
	}
	else
	{
		CirclePoseIdleTime += DeltaTime;
	}

	if (!bBridgePoseRefreshOn && OrbitMode != OrbitModeNone && !MeshComp->bNoSkeletonUpdate
		&& CirclePoseIdleTime >= CirclePoseRefreshInterval)
	{
		// Only AlwaysTickPose keeps updating the anim graph while unrendered (AlwaysTickPoseAndRefreshBones refreshes by
		// itself and never gets here). OnlyTickPoseWhenRendered updates nothing then, OnlyTickMontagesWhenNotRendered only
		// the montages, and OnlyTickMontagesAndRefreshBonesWhenPlayingMontages refreshes by itself while one plays and
		// updates nothing otherwise. A refresh under those would evaluate a graph that hasn't moved: the same pose.
		if (MeshComp->VisibilityBasedAnimTickOption != EVisibilityBasedAnimTickOption::AlwaysTickPose)
		{
			if (!bLoggedCirclePoseSkip)
			{
				bLoggedCirclePoseSkip = true;
				UE_LOG(LogBurrower, Log, TEXT("%s: circling with the mesh's VisibilityBasedAnimTickOption at %d, which doesn't update the anim graph while unrendered: the server doesn't refresh the bones while it circles (its hit bodies keep the last refreshed pose unless something renders it)"),
					*GetName(), static_cast<int32>(MeshComp->VisibilityBasedAnimTickOption));
			}
		}
		else
		{
			// Without a tick function the refresh evaluates on the game thread at once, unless the mesh's own anim task
			// is still pending: unrendered, an AlwaysTickPose mesh's tick dispatches a parallel update that doesn't
			// evaluate (DispatchParallelTickPose), and the mesh isn't ordered against this Tick. Then the call only
			// waits for that task, finishes it (anim update, notifies; no buffer flip, so the revision stays) and
			// returns. The second call, with no task left, evaluates: new bone transforms, the kinematic bodies moved
			// onto them, the bounds, the revision.
			const uint32 RevisionBefore = MeshComp->GetBoneTransformRevisionNumber();

			// For the stale warning, read before the first call: that call waits for any pending task and releases it,
			// and one without a tick function dispatches none, so after it no task is ever pending
			const bool bTaskPendingAtFirstCall = MeshComp->IsRunningParallelEvaluation();

			MeshComp->RefreshBoneTransforms();

			const bool bRetried = MeshComp->GetBoneTransformRevisionNumber() == RevisionBefore;

			if (bRetried)
			{
				MeshComp->RefreshBoneTransforms();
			}

			const uint32 RevisionAfter = MeshComp->GetBoneTransformRevisionNumber();

			if (RevisionAfter != RevisionBefore)
			{
				++CirclePoseRefreshCount;

				if (bRetried)
				{
					++CirclePoseRefreshRetryCount;
				}
			}
			else
			{
				// Neither call evaluated (update rate optimizations skipping this frame, animation off, no bones, a
				// leader pose): counted, and tried again after the interval
				++CirclePoseRefreshStaleCount;

				if (!bWarnedCirclePoseStale)
				{
					bWarnedCirclePoseStale = true;
					const UAnimInstance* AnimInstance = MeshComp->GetAnimInstance();
					UE_LOG(LogBurrower, Warning, TEXT("%s: the circling refresh left the bone revision at %u after two RefreshBoneTransforms (VisibilityBasedAnimTickOption %d, bEnableAnimation %d, update rate optimizations %d, anim instance %s, leader pose %d, anim task pending at the first call %d, %d bone transforms): the server's hit bodies keep the last refreshed pose"),
						*GetName(), RevisionAfter, static_cast<int32>(MeshComp->VisibilityBasedAnimTickOption), MeshComp->bEnableAnimation ? 1 : 0,
						MeshComp->ShouldUseUpdateRateOptimizations() ? 1 : 0, *GetNameSafe(AnimInstance), MeshComp->LeaderPoseComponent.IsValid() ? 1 : 0,
						bTaskPendingAtFirstCall ? 1 : 0, MeshComp->GetNumComponentSpaceTransforms());
				}
			}

			CirclePoseRevision = RevisionAfter;
			CirclePoseIdleTime = 0.f;
		}
	}
}

void ABurrowerCharacter::SetBridgePoseRefresh(bool bOn)
{
	USkeletalMeshComponent* MeshComp = GetMesh();

	if (!MeshComp || !bHasBridgeBaseAnimTickOption || bOn == bBridgePoseRefreshOn)
	{
		return;
	}

	bBridgePoseRefreshOn = bOn;

	const uint8 OldOption = static_cast<uint8>(MeshComp->VisibilityBasedAnimTickOption);

	if (bOn)
	{
		// What the mesh has now, the Blueprint's option or one set on it since BeginPlay (UpdateBridgePoseRefresh never
		// switches on over a mesh that already refreshes), which the switch off puts back
		BridgePoseSavedTickOption = OldOption;
		MeshComp->VisibilityBasedAnimTickOption = EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones;
	}
	else if (MeshComp->VisibilityBasedAnimTickOption == EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones)
	{
		// Back to the option it had at the switch on, unless someone else changed it meanwhile (theirs stays: the
		// death's switch off; UpdateBridgePoseRefresh lets go before it gets here)
		MeshComp->VisibilityBasedAnimTickOption = static_cast<EVisibilityBasedAnimTickOption>(BridgePoseSavedTickOption);
	}

	if (bOn)
	{
		// The mesh refreshes the bones on its next tick (TG_PrePhysics after the movement, not ordered against this
		// actor's Tick: later this frame or in the next one). The anim instance kept updating meanwhile
		// (AlwaysTickPose), so that first refresh already has the wave and the path bend. Until the bone revision
		// moves, the bridge check skips the capsules (IsBridgePoseUsable).
		BridgePoseRevisionAtSwitch = MeshComp->GetBoneTransformRevisionNumber();
		BridgePoseSwitchTime = GetWorld() ? GetWorld()->GetTimeSeconds() : 0.0;
		bBridgePoseFresh = false;
	}

	UE_LOG(LogBurrower, Verbose, TEXT("%s: bridge check bone refresh %s (VisibilityBasedAnimTickOption %d -> %d, the Blueprint's %d)"), *GetName(), bOn ? TEXT("on") : TEXT("off"),
		static_cast<int32>(OldOption), static_cast<int32>(MeshComp->VisibilityBasedAnimTickOption), static_cast<int32>(BridgeBaseAnimTickOption));
}

bool ABurrowerCharacter::IsLiveBridgeNear(float DeltaTime)
{
	using namespace BurrowerCharacterPrivate;

	const UWorld* World = GetWorld();
	const USkeletalMeshComponent* MeshComp = GetMesh();

	if (!World || !MeshComp)
	{
		return false;
	}

	if (!bBridgeTouchShapesBuilt)
	{
		BuildBridgeTouchShapes();
	}

	// The body's length from the head + padding, plus what it flies before the next check and the lead (the bridges
	// don't move, so the world speed)
	const double Reach = BridgeBodyLength * MeshComp->GetComponentTransform().GetMaximumAxisScale()
		+ FMath::Max(BridgeTouchPadding, 0.f)
		+ GetVelocity().Size() * (FMath::Max(static_cast<double>(BridgeCheckInterval), static_cast<double>(DeltaTime)) + BridgePoseLeadTime);
	const double ReachSquared = FMath::Square(Reach);
	const FVector Head = GetActorLocation();

	bool bNear = false;

	// A bridge whose graph hasn't generated yet (bounds invalid) has no pieces to touch
	AMyHexBridge::GetLiveBridges(World, LiveBridgesScratch);

	for (const AMyHexBridge* Bridge : LiveBridgesScratch)
	{
		const FBox& Pieces = Bridge->GetPiecesBounds();

		if (Pieces.IsValid && Pieces.ComputeSquaredDistanceToPoint(Head) <= ReachSquared)
		{
			bNear = true;
			break;
		}
	}

	LiveBridgesScratch.Reset();

	return bNear;
}

bool ABurrowerCharacter::IsBridgePoseUsable()
{
	using namespace BurrowerCharacterPrivate;

	const USkeletalMeshComponent* MeshComp = GetMesh();

	// Yielded (someone else's option, set while the switch was on): a live bridge may be within reach and the mesh
	// refreshes only while something renders it (a listen host). The pose counts when the bones moved on since the last
	// test, else the capsules are left out (the rotor box still counts) until the yield is over.
	if (bBridgePoseYielded)
	{
		const uint32 Revision = MeshComp ? MeshComp->GetBoneTransformRevisionNumber() : BridgePoseYieldRevision;
		const bool bRefreshed = Revision != BridgePoseYieldRevision;

		BridgePoseYieldRevision = Revision;
		return bRefreshed;
	}

	// Off: refreshed anyway (bRefreshBonesOnServer, the Blueprint's option, someone else's refresh, a listen host
	// rendering it), or no live bridge within reach for BridgePoseHoldTime, where the pose as it is can't touch one
	if (!bBridgePoseRefreshOn || bBridgePoseFresh)
	{
		return true;
	}

	// The revision moves with every refresh (FlipEditableSpaceBases), once per frame
	if (MeshComp && MeshComp->GetBoneTransformRevisionNumber() != BridgePoseRevisionAtSwitch)
	{
		bBridgePoseFresh = true;
		return true;
	}

	const UWorld* World = GetWorld();

	if (World && World->GetTimeSeconds() - BridgePoseSwitchTime >= BridgePoseMaxWaitTime)
	{
		if (!bWarnedBridgePoseStale)
		{
			bWarnedBridgePoseStale = true;
			UE_LOG(LogBurrower, Warning, TEXT("%s: the mesh did not refresh its bones %.1f s after the bridge check switched it to AlwaysTickPoseAndRefreshBones: the check uses the pose as it is"),
				*GetName(), BridgePoseMaxWaitTime);
		}

		bBridgePoseFresh = true;
		return true;
	}

	return false;
}

void ABurrowerCharacter::CheckBridgeTouch()
{
	using namespace BurrowerCharacterPrivate;

	UWorld* World = GetWorld();
	const USkeletalMeshComponent* MeshComp = GetMesh();

	if (!World || !MeshComp)
	{
		return;
	}

	// BridgeCheckLastMs: everything up to the collapses it starts
	const double StartSeconds = FPlatformTime::Seconds();

	if (!bBridgeTouchShapesBuilt)
	{
		BuildBridgeTouchShapes();
	}

	const float Padding = FMath::Max(BridgeTouchPadding, 0.f);

	// Pass 1, the bridges' own collision, by the engine: the wooden deck cubes and the stone bridge's walk colliders are
	// PCG ISMs with the BlockAll profile, object type WorldStatic. The hex tiles are WorldDynamic (hundreds of instance
	// bodies round the rotor), so they stay out; the tile props (also WorldStatic) come back and are skipped by owner.
	const FCollisionObjectQueryParams ObjectParams(ECC_WorldStatic);
	const FCollisionQueryParams QueryParams(SCENE_QUERY_STAT(BurrowerBridgeTouch), /*bTraceComplex=*/false, this);

	// One bridge touched this check: where, and by which pass
	struct FBridgeTouch
	{
		AMyHexBridge* Bridge = nullptr;
		FVector Point = FVector::ZeroVector;
		bool bByCollision = false;
	};

	TArray<FOverlapResult> Overlaps;
	TArray<FBridgeTouch, TInlineAllocator<4>> Touched;

	auto IsTouched = [&Touched](const AMyHexBridge* Bridge)
	{
		return Touched.ContainsByPredicate([Bridge](const FBridgeTouch& Entry) { return Entry.Bridge == Bridge; });
	};

	// Pass 2, every piece, colliding or not: the same shapes in world space (capsule axes with their padded radii, the
	// swept rotor box) and the box round them all
	TArray<FVector, TInlineAllocator<16>> CapsuleStarts;
	TArray<FVector, TInlineAllocator<16>> CapsuleEnds;
	TArray<float, TInlineAllocator<16>> CapsuleRadii;
	FTransform SweptBoxToWorld = FTransform::Identity;
	FVector SweptBoxExtent = FVector::ZeroVector;
	FBox BodyBounds(ForceInit);

#if !UE_BUILD_SHIPPING
	const bool bDebugDraw = CVarDebugRotorBox.GetValueOnGameThread() >= 2;
	const float DebugLifeTime = FMath::Max(BridgeCheckInterval, 0.f);
#endif

	// One shape: every bridge it overlaps (not collapsing yet) is touched once, at the point of the piece nearest the
	// shape's centre. True if it overlaps any bridge piece.
	auto QueryShape = [&](const FVector& ShapeCentre, const FQuat& ShapeRotation, const FCollisionShape& Shape)
	{
		bool bOnBridge = false;

		Overlaps.Reset();
		World->OverlapMultiByObjectType(Overlaps, ShapeCentre, ShapeRotation, ObjectParams, Shape, QueryParams);

		for (const FOverlapResult& Overlap : Overlaps)
		{
			UPrimitiveComponent* Component = Overlap.GetComponent();
			AMyHexBridge* Bridge = FindOwningBridge(Component ? Component->GetOwner() : nullptr);

			if (!Bridge)
			{
				continue;
			}

			bOnBridge = true;

			if (Bridge->IsCollapsingOrCollapsed() || IsTouched(Bridge))
			{
				continue;
			}

			// The instance's own body (ISM item), else the shape's centre
			FVector TouchPoint = ShapeCentre;

			if (const FBodyInstance* Body = Component->GetBodyInstance(NAME_None, /*bGetWelded=*/true, Overlap.GetItemIndex()))
			{
				float DistanceSquared = 0.f;
				FVector PointOnBody = ShapeCentre;

				if (Body->GetSquaredDistanceToBody(ShapeCentre, DistanceSquared, PointOnBody))
				{
					TouchPoint = PointOnBody;
				}
			}

			Touched.Add({ Bridge, TouchPoint, /*bByCollision=*/true });
		}

		return bOnBridge;
	};

	// The physics asset's capsules where the bones are now. A server that doesn't render the Burrower (a dedicated one,
	// or a listen host whose camera isn't on it, the usual case for a client's Burrower) doesn't refresh its bones
	// (AlwaysTickPose, bRefreshBonesOnServer off): the pose is then the last one rendered, or the reference pose, at the
	// mesh's current transform. Circling, the body bends round the ring, so that straight pose is off by metres
	// (R 26 m: about 1.9 m at J2, 3.7 m at J3, 5.8 m at J4): false touches just outside the ring, misses inside it.
	// So the server refreshes the bones while a live bridge is within reach of the body (UpdateBridgePoseRefresh; with
	// none in reach no part of the body, bent or not, can touch one); just after the switch, until the mesh has
	// refreshed them, the capsules are left out (the rotor box doesn't need the bones: it is on the mesh, not on a
	// bone). The switch comes a check early (BridgePoseLeadTime), so that costs no touch. Also left out while someone
	// else's option stops the refresh (the switch yielded) and the bones haven't moved since the last check.
	if (IsBridgePoseUsable())
	{
		const TArray<FTransform>& Pose = MeshComp->GetComponentSpaceTransforms();
		const FTransform ComponentToWorld = MeshComp->GetComponentTransform();

		for (const FBridgeTouchCapsule& Capsule : BridgeTouchCapsules)
		{
			FTransform ShapeToWorld = Capsule.Local;

			if (Capsule.BoneIndex != INDEX_NONE)
			{
				ShapeToWorld = ShapeToWorld * (Pose.IsValidIndex(Capsule.BoneIndex) ? Pose[Capsule.BoneIndex] : Capsule.RefPoseBone);
			}

			ShapeToWorld = ShapeToWorld * ComponentToWorld;

			const double Scale = ShapeToWorld.GetMaximumAxisScale();
			const float Radius = static_cast<float>(Capsule.Radius * Scale) + Padding;
			const float HalfHeight = static_cast<float>((Capsule.Radius + Capsule.HalfCore) * Scale) + Padding;
			const FVector ShapeCentre = ShapeToWorld.GetLocation();
			const FQuat ShapeRotation = ShapeToWorld.GetRotation();

			const bool bOnBridge = QueryShape(ShapeCentre, ShapeRotation, FCollisionShape::MakeCapsule(Radius, HalfHeight));

			// The same capsule as a segment (its axis is its Z; HalfHeight - Radius = the scaled half core)
			const FVector HalfAxis = ShapeRotation.GetAxisZ() * (static_cast<double>(HalfHeight) - Radius);
			CapsuleStarts.Add(ShapeCentre - HalfAxis);
			CapsuleEnds.Add(ShapeCentre + HalfAxis);
			CapsuleRadii.Add(Radius);
			BodyBounds += FBox::BuildAABB(ShapeCentre, HalfAxis.GetAbs() + FVector(Radius));

#if !UE_BUILD_SHIPPING
			if (bDebugDraw)
			{
				DrawDebugCapsule(World, ShapeCentre, HalfHeight, Radius, ShapeRotation, bOnBridge ? FColor::Red : FColor::Magenta, false, DebugLifeTime, 0, 2.f);
			}
#else
			(void)bOnBridge;
#endif
		}
	}

	// The rotor box, stretched back along its X over the distance moved since the last check: chasing a ship it moves
	// up to about 9 m per check, more than the head is wide, so a thin deck could fall between two checks
	if (RotorBox)
	{
		FTransform BoxToWorld = RotorBox->GetComponentTransform();
		FVector Extent = RotorBox->GetScaledBoxExtent() + FVector(Padding);
		const FVector BoxCentre = BoxToWorld.GetLocation();
		const FVector AxisX = BoxToWorld.GetUnitAxis(EAxis::X);

		if (bHasLastBridgeRotorCentre)
		{
			const double Moved = FVector::DotProduct(BoxCentre - LastBridgeRotorCentre, AxisX);
			const double MovedAbs = FMath::Abs(Moved);

			if (MovedAbs > 1.0 && MovedAbs < BridgeSweepMaxMove)
			{
				BoxToWorld.SetLocation(BoxCentre - AxisX * (Moved * 0.5));
				Extent.X += MovedAbs * 0.5;
			}
		}

		LastBridgeRotorCentre = BoxCentre;
		bHasLastBridgeRotorCentre = true;

		const bool bOnBridge = QueryShape(BoxToWorld.GetLocation(), BoxToWorld.GetRotation(), FCollisionShape::MakeBox(Extent));

		// The same box for pass 2 (FindGeometricTouch ignores the transform's scale; Extent is already world size)
		SweptBoxToWorld = BoxToWorld;
		SweptBoxExtent = Extent;
		BodyBounds += FBox(-Extent, Extent).TransformBy(FTransform(BoxToWorld.GetRotation(), BoxToWorld.GetLocation()));

#if !UE_BUILD_SHIPPING
		if (bDebugDraw)
		{
			DrawDebugBox(World, BoxToWorld.GetLocation(), Extent, BoxToWorld.GetRotation(), bOnBridge ? FColor::Red : FColor::Magenta, false, DebugLifeTime, 0, 2.f);
		}
#else
		(void)bOnBridge;
#endif
	}

	// Pass 2: every PCG piece of the live bridges whose pieces' box meets the body's, colliding or not (the stone
	// bridge's visible spans, edge stones, snow and ~17 m of rock layers have no collision, so pass 1 can't see them),
	// by the bridge's exact test (oriented piece boxes against the segments and the box). Bridges pass 1 already
	// touched are skipped.
	if (BodyBounds.IsValid)
	{
		AMyHexBridge::GetLiveBridges(World, LiveBridgesScratch);

		for (AMyHexBridge* Bridge : LiveBridgesScratch)
		{
			const FBox& Pieces = Bridge->GetPiecesBounds();

			if (!Pieces.IsValid || !Pieces.Intersect(BodyBounds) || IsTouched(Bridge))
			{
				continue;
			}

			FVector TouchPoint = FVector::ZeroVector;

			if (Bridge->FindGeometricTouch(CapsuleStarts, CapsuleEnds, CapsuleRadii, SweptBoxToWorld, SweptBoxExtent, TouchPoint))
			{
				Touched.Add({ Bridge, TouchPoint, /*bByCollision=*/false });

#if !UE_BUILD_SHIPPING
				if (bDebugDraw)
				{
					DrawDebugSphere(World, TouchPoint, 60.f, 8, FColor::Orange, false, DebugLifeTime, 0, 3.f);
				}
#endif
			}
		}

		LiveBridgesScratch.Reset();
	}

	BridgeCheckLastMs = static_cast<float>((FPlatformTime::Seconds() - StartSeconds) * 1000.0);
	BridgeCheckMaxMs = FMath::Max(BridgeCheckMaxMs, BridgeCheckLastMs);
	++BridgeCheckCount;

	// After both passes: each bridge once, even if several shapes touch it
	for (const FBridgeTouch& Touch : Touched)
	{
		UE_LOG(LogBurrower, Log, TEXT("%s touched %s at %s (%s): the whole bridge collapses"), *GetName(), *Touch.Bridge->GetName(),
			*Touch.Point.ToCompactString(), Touch.bByCollision ? TEXT("its collision") : TEXT("a piece"));

		Touch.Bridge->CollapseWholeFrom(Touch.Point);
	}
}
