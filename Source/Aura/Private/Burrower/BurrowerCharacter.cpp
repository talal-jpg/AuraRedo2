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

	// A rotor box move longer than this (cm) between two bridge checks is a jump (spawn, teleport), not a sweep
	constexpr double BridgeSweepMaxMove = 3000.0;

	/**
	 * Ship circle (not player circle) for Target: Ship is driven (HasPilot; Target is then the ship itself, or anyone
	 * aboard it), or Target rides it: attached to it (the seated pilot, a gunner), or on its deck / jumping on it.
	 * FindShipCarrying already returned Ship for one of these, so this mostly screens out a ship target without a pilot.
	 */
	bool IsShipOrbitTarget(const AAirshipPawn* Ship, const APawn* Target)
	{
		if (Ship->HasPilot())
		{
			return true;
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
	/** Aura.Burrower.DebugOrbit: one frame of the circle, its rings, the goal and the mode. */
	void DrawOrbitDebug(const UWorld* World, const FVector& Location, uint8 Mode, uint8 CircleMode, const FVector& Centre, double Radius,
		double Margin, int32 Direction, const FVector& Goal, double Speed)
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
		DrawDebugCircle(World, Centre, Radius + Margin, 96, RingColor, false, -1.f, 0, 3.f, AxisA, AxisB, false);
		DrawDebugCircle(World, Centre, Radius + 2.0 * Margin, 96, RingColor, false, -1.f, 0, 1.f, AxisA, AxisB, false);
		DrawDebugSphere(World, Centre, 80.f, 8, CircleColor, false, -1.f, 0, 4.f);
		DrawDebugLine(World, Location, Goal, FColor::Yellow, false, -1.f, 0, 6.f);
		DrawDebugSphere(World, Goal, 100.f, 8, FColor::Yellow, false, -1.f, 0, 4.f);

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

	// Aboard an airship (the ship he pilots, a pilot or gunner attached to it, a rider on its deck): a Burrower chasing a
	// ship hundreds of metres out would carve through every platform in between. He counts again once back on foot.
	// Only while a team match runs (its ships fly in lanes 225 m out); with the match off the Burrower hunts as in PR A,
	// the piloted ship included (SPEC_B B5.5)
	if (UMyTeamLibrary::IsMatchActive(Pawn) && UAirshipSubsystem::IsShipBorne(Pawn))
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
		ResetOrbit();
		Move->MaxFlySpeed = FollowSpeed;
		Move->MaxAcceleration = BaseMaxAcceleration;
		return;
	}

	const FVector Location = GetActorLocation();

	// The circle for this target now: round the ship he drives or rides, else round him. Off: none, the old chase.
	uint8 CircleMode = OrbitModeNone;
	FVector Centre = FVector::ZeroVector;
	double Radius = 0.0;
	FVector CentreVelocity = FVector::ZeroVector;
	const double Margin = FMath::Max(static_cast<double>(OrbitCaptureMargin), 0.0);

	if (bOrbitEnabled)
	{
		ResolveOrbitCircle(Target, CircleMode, Centre, Radius, CentreVelocity);

		const FVector ToCentre(Centre.X - Location.X, Centre.Y - Location.Y, 0.0);
		const double CentreDistance = ToCentre.Size();
		bool bLeftThisUpdate = false;

		// Out: too far (hysteresis: twice the margin), or a new target or mode (a player stepping onto a ship), which
		// is looked at again next update
		if (OrbitMode != OrbitModeNone
			&& (OrbitTarget.Get() != Target || OrbitMode != CircleMode || CentreDistance > Radius + 2.0 * Margin))
		{
			UE_LOG(LogBurrower, Log, TEXT("%s: stops circling (%s, %.0f cm from the centre)"), *GetName(),
				OrbitTarget.Get() != Target ? TEXT("new target") : (OrbitMode != CircleMode ? TEXT("new mode") : TEXT("out of reach")), CentreDistance);

			OrbitMode = OrbitModeNone;
			OrbitDirection = 0;
			OrbitTarget.Reset();
			bLeftThisUpdate = true;
		}

		// In: close enough. It keeps turning the way it already goes: the sign of (velocity x to the centre).Z is the
		// sign of the rate of its angle round the centre (heading +X with the centre at +Y: the angle grows).
		if (OrbitMode == OrbitModeNone && !bLeftThisUpdate && CentreDistance < Radius + Margin)
		{
			// Relative to the centre: round a moving ship the world velocity is mostly the ship's own
			FVector Along = GetVelocity() - CentreVelocity;
			Along.Z = 0.0;

			if (Along.SizeSquared() < FMath::Square(100.0))
			{
				Along = GetActorForwardVector().GetSafeNormal2D();
			}

			const double Turn = Along.X * ToCentre.Y - Along.Y * ToCentre.X;

			OrbitMode = CircleMode;
			OrbitTarget = Target;
			OrbitDirection = Turn < 0.0 ? -1 : 1;

			UE_LOG(LogBurrower, Log, TEXT("%s: circles the %s (radius %.0f cm, direction %+d, %.0f cm from the centre)"), *GetName(),
				CircleMode == OrbitModeShip ? TEXT("ship") : TEXT("player"), Radius, OrbitDirection, CentreDistance);
		}

		OrbitCentre = Centre;
		OrbitRadius = static_cast<float>(Radius);
	}
	else
	{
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

		// Along the circle: OrbitSpeed, at most OrbitTurnSpeedFraction of what TurnRate can bend round this radius
		const double TurnRateRad = FMath::DegreesToRadians(static_cast<double>(TurnRate));
		const double CircleSpeed = FMath::Max(
			FMath::Min(static_cast<double>(OrbitSpeed), static_cast<double>(OrbitTurnSpeedFraction) * TurnRateRad * Radius),
			MinOrbitFlySpeed);

		FVector Goal = LeadPoint;
		double Speed = CircleSpeed;

		if (OrbitMode == OrbitModeShip)
		{
			// Round a moving ship: the same pursuit at CircleSpeed in the ship's frame, so the world velocity it needs is
			// the ship's plus CircleSpeed toward the lead point. Aiming at where the lead point will be when it gets
			// there (Goal - Location = T x that velocity) gives its direction, and the speed is its size: slower on the
			// side where it must fall back along the ship, faster where it overtakes. A ship faster than the cap
			// (FollowSpeed + ShipChaseSpeed) leaves it behind: it drops out past radius + 2 x margin and chases.
			const FVector ToLead(LeadPoint.X - Location.X, LeadPoint.Y - Location.Y, 0.0);
			const double LeadTime = FMath::Min(ToLead.Size() / CircleSpeed, ShipLeadMaxTime);
			const FVector Wanted = CentreVelocity + ToLead.GetSafeNormal() * CircleSpeed;
			const double MaxSpeed = FMath::Max(static_cast<double>(FollowSpeed) + static_cast<double>(ShipChaseSpeed), MinOrbitFlySpeed);

			Goal += CentreVelocity * LeadTime;
			Speed = FMath::Clamp(Wanted.Size(), MinOrbitFlySpeed, MaxSpeed);
		}

		Move->MaxFlySpeed = static_cast<float>(Speed);

		const FRotator Heading = SteerToward(Goal, DeltaTime);

		// Full throttle: StopDistance / SlowdownDistance are for the chase goal
		AddMovementInput(Heading.Vector(), 1.f);

#if !UE_BUILD_SHIPPING
		if (bDebugOrbit)
		{
			DrawOrbitDebug(GetWorld(), Location, OrbitMode, CircleMode, Centre, Radius, Margin, OrbitDirection, Goal, Speed);
		}
#endif

		return;
	}

	// Chase. A ship: toward the hull's centre, at the circle's height (it circles from radius + OrbitCaptureMargin)
	FVector Goal = Centre;

	if (CircleMode != OrbitModeShip)
	{
		Goal = Target->GetActorLocation() + FVector(0.0, 0.0, FollowHeightOffset);

		if (KeepBehindDistance > 0.f)
		{
			Goal += GetBehindDirection(Target, 150.f) * KeepBehindDistance;
		}
	}

	const double Distance = FVector::Dist(Goal, Location);

	// Faster when far behind
	float CatchUpAlpha = 0.f;

	if (CatchUpFullDistance > CatchUpStartDistance)
	{
		CatchUpAlpha = FMath::Clamp(static_cast<float>((Distance - CatchUpStartDistance) / (CatchUpFullDistance - CatchUpStartDistance)), 0.f, 1.f);
	}
	else if (Distance > CatchUpStartDistance)
	{
		CatchUpAlpha = 1.f;
	}

	const float TopCatchUpSpeed = FMath::Max(CatchUpSpeed, FollowSpeed);
	float ChaseSpeed = FMath::Lerp(FollowSpeed, TopCatchUpSpeed, CatchUpAlpha);

	// Chasing a ship: plus the ship's own speed, at most CatchUpSpeed + ShipChaseSpeed
	if (CircleMode == OrbitModeShip)
	{
		ChaseSpeed = FMath::Min(ChaseSpeed + static_cast<float>(CentreVelocity.Size()), TopCatchUpSpeed + FMath::Max(ShipChaseSpeed, 0.f));
	}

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
		DrawOrbitDebug(GetWorld(), Location, OrbitModeNone, CircleMode, Centre, Radius, Margin, 0, Goal, ChaseSpeed);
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

	if (Hull && !Ship->IsAirshipDead() && IsShipOrbitTarget(Ship, Target))
	{
		// The hull's local bounds turned with it: its world box grows as it yaws (about 51.6 x 24 m flat)
		const FBoxSphereBounds LocalBounds = Hull->CalcBounds(FTransform::Identity);
		const FTransform HullToWorld = Hull->GetComponentTransform();
		const FVector Extent = LocalBounds.BoxExtent * HullToWorld.GetScale3D().GetAbs();

		OutMode = OrbitModeShip;
		OutCentre = HullToWorld.TransformPosition(LocalBounds.Origin) + FVector(0.0, 0.0, ShipOrbitHeightOffset);
		OutRadius = FMath::Sqrt(FMath::Square(Extent.X) + FMath::Square(Extent.Y)) + FMath::Max(static_cast<double>(ShipOrbitMargin), 0.0);
		OutCentreVelocity = Hull->GetComponentVelocity();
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

	// Every capsule of every body of the physics asset, in its bone's space (as the hit bodies sit)
	const UPhysicsAsset* PhysicsAsset = MeshComp ? MeshComp->GetPhysicsAsset() : nullptr;

	if (PhysicsAsset && RefSkeleton)
	{
		for (const TObjectPtr<USkeletalBodySetup>& Setup : PhysicsAsset->SkeletalBodySetups)
		{
			const int32 BoneIndex = Setup ? RefSkeleton->FindBoneIndex(Setup->BoneName) : INDEX_NONE;

			if (BoneIndex == INDEX_NONE)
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
		UE_LOG(LogBurrower, Log, TEXT("%s: bridge check uses %d capsules of %s"), *GetName(), BridgeTouchCapsules.Num(), *GetNameSafe(PhysicsAsset));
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

	UE_LOG(LogBurrower, Warning, TEXT("%s: the physics asset (%s) has no capsules: the bridge check uses PA_Burrower's numbers"), *GetName(), *GetNameSafe(PhysicsAsset));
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

	if (!bBridgeTouchShapesBuilt)
	{
		BuildBridgeTouchShapes();
	}

	const float Padding = FMath::Max(BridgeTouchPadding, 0.f);

	// The bridges' own collision, by the engine: the wooden deck cubes and the stone bridge's walk colliders are PCG ISMs
	// with the BlockAll profile, object type WorldStatic. The hex tiles are WorldDynamic (hundreds of instance bodies
	// round the rotor), so they stay out; the tile props (also WorldStatic) come back and are skipped by owner.
	const FCollisionObjectQueryParams ObjectParams(ECC_WorldStatic);
	const FCollisionQueryParams QueryParams(SCENE_QUERY_STAT(BurrowerBridgeTouch), /*bTraceComplex=*/false, this);

	TArray<FOverlapResult> Overlaps;
	TArray<TPair<AMyHexBridge*, FVector>, TInlineAllocator<4>> Touched;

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

			if (Bridge->IsCollapsingOrCollapsed() || Touched.ContainsByPredicate([Bridge](const TPair<AMyHexBridge*, FVector>& Entry) { return Entry.Key == Bridge; }))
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

			Touched.Emplace(Bridge, TouchPoint);
		}

		return bOnBridge;
	};

	// The physics asset's capsules where the bones are now. A server that doesn't render the Burrower doesn't refresh
	// its bones (bRefreshBonesOnServer off): then it is the last pose it evaluated (the reference pose at least), at
	// the mesh's current transform, so the body wave and path bend are missing there (a few tens of cm at the tail).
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

#if !UE_BUILD_SHIPPING
		if (bDebugDraw)
		{
			DrawDebugCapsule(World, ShapeCentre, HalfHeight, Radius, ShapeRotation, bOnBridge ? FColor::Red : FColor::Magenta, false, DebugLifeTime, 0, 2.f);
		}
#else
		(void)bOnBridge;
#endif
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

#if !UE_BUILD_SHIPPING
		if (bDebugDraw)
		{
			DrawDebugBox(World, BoxToWorld.GetLocation(), Extent, BoxToWorld.GetRotation(), bOnBridge ? FColor::Red : FColor::Magenta, false, DebugLifeTime, 0, 2.f);
		}
#else
		(void)bOnBridge;
#endif
	}

	// After the queries: each bridge once, even if several shapes touch it
	for (const TPair<AMyHexBridge*, FVector>& Touch : Touched)
	{
		UE_LOG(LogBurrower, Log, TEXT("%s touched %s at %s: the whole bridge collapses"), *GetName(), *Touch.Key->GetName(), *Touch.Value.ToCompactString());

		Touch.Key->CollapseWholeFrom(Touch.Value);
	}
}
