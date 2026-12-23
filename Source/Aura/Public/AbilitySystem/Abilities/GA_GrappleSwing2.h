// Fill out your copyright notice in the Description page of Project Settings.

#pragma once

#include "CoreMinimal.h"
#include "MyGameplayAbility.h"
#include "Abilities/GameplayAbilityTargetTypes.h"
#include "Engine/EngineTypes.h"
#include "GameFramework/RootMotionSource.h"
#include "GA_GrappleSwing2.generated.h"

class AAirshipPawn;
class ACharacter;
class UCharacterMovementComponent;
class UPrimitiveComponent;
struct FHitResult;

// Phase of the swing source: hook flying, swinging on the rope, finished (removed next move)
enum class EGS2Phase : uint8
{
	Travel,
	Swing,
	Done
};

// How a release request should end the swing: Release adds the vault, Forced keeps the velocity as is
enum class EGS2EndKind : uint8
{
	Release,
	Forced
};

enum class EGS2EndReason : uint8
{
	None,
	Released,
	Forced,
	JumpReleased,
	AutoReleased,
	Landed,
	Timeout,
	TooClose,
	Snapped,
	// Reel only: reached the target (ship hook: also landed on the ship or over its deck)
	Arrived
};

// Ability state machine
enum class EGS2AbilityState : uint8
{
	Idle,
	Searching,
	Hooked,
	Releasing,
	Spent,
	Rejected
};

// Per-move context for the swing simulation, only valid inside PrepareRootMotion
struct FGS2MoveCtx
{
	const ACharacter* Character=nullptr;
	const UCharacterMovementComponent* Move=nullptr;
	FVector X0=FVector::ZeroVector;
	FVector Up=FVector::UpVector;
	float G=980.f;
	float HalfHeight=88.f;
	float Dt=0.f;
	float T1=0.f;
	bool bJump=false;
	FVector In=FVector::ZeroVector;
};

struct FGS2AnchorCandidate
{
	FVector Anchor=FVector::ZeroVector;
	FVector Normal=FVector::ZeroVector;
	float FloorHeight=0.f;
	bool bHasFloor=false;
	float Score=-1.e9f;
	bool bValid=false;

	// Ship hook: reel onto this ship's deck instead of swinging (Anchor is then the deck target now)
	bool bShipReel=false;
	TWeakObjectPtr<AAirshipPawn> Ship;
	FVector TargetHullLocal=FVector::ZeroVector;
	FVector AnchorVelocity=FVector::ZeroVector;

	// Pull-in: reel straight down to a surface below the feet instead of swinging (Anchor is the hooked surface point,
	// PullTarget where the capsule stops off it)
	bool bSurfacePull=false;
	FVector PullTarget=FVector::ZeroVector;
};

struct FGS2SearchCtx
{
	FVector ViewLoc=FVector::ZeroVector;
	FVector ViewDir=FVector::ForwardVector;
	FVector Pos=FVector::ZeroVector;
	FVector AttachPos=FVector::ZeroVector;
	FVector MoveDirH=FVector::ForwardVector;
	FVector Up=FVector::UpVector;
	float HalfHeight=88.f;
};

/**
 * Every value the swing simulation reads. The ability hands a shared, read-only copy to each root motion source,
 * so client and server simulate with the same numbers without sending them over the network.
 */
USTRUCT(BlueprintType)
struct AURA_API FGrappleSwing2Tuning
{
	GENERATED_BODY()

	// Integration

	// Largest internal simulation step (s)
	UPROPERTY(EditDefaultsOnly, Category = "Integration")
	float MaxSubstepDt=1.f/120.f;

	UPROPERTY(EditDefaultsOnly, Category = "Integration")
	int32 MaxSubsteps=16;

	// Gravity, drag, speed

	// Gravity multiplier while falling, makes the downswing heavy
	UPROPERTY(EditDefaultsOnly, Category = "Gravity")
	float GravityScaleDescending=2.f;

	// Gravity multiplier while rising, makes the upswing float a little
	UPROPERTY(EditDefaultsOnly, Category = "Gravity")
	float GravityScaleAscending=1.3f;

	// Vertical speed range (cm/s) over which the two gravity scales blend
	UPROPERTY(EditDefaultsOnly, Category = "Gravity")
	float GravityBlendSpeed=100.f;

	// Fraction of speed bled off per second
	UPROPERTY(EditDefaultsOnly, Category = "Gravity")
	float LinearDrag=0.02f;

	// Quadratic drag reaches DragAtSoftMaxSpeed at this speed (soft speed cap)
	UPROPERTY(EditDefaultsOnly, Category = "Gravity")
	float SoftMaxSpeed=3000.f;

	UPROPERTY(EditDefaultsOnly, Category = "Gravity")
	float DragAtSoftMaxSpeed=500.f;

	// Safety clamp only
	UPROPERTY(EditDefaultsOnly, Category = "Gravity")
	float HardMaxSpeed=5000.f;

	// Rope

	UPROPERTY(EditDefaultsOnly, Category = "Rope")
	float MinRopeLength=400.f;

	// The pump reel stops at this fraction of the rope length at attach
	UPROPERTY(EditDefaultsOnly, Category = "Rope")
	float MinRopeFraction=0.65f;

	UPROPERTY(EditDefaultsOnly, Category = "Rope")
	float TautTolerance=0.5f;

	// Rope reel-in through the bottom of the arc (cm/s), the visible "hook pulls you in"
	UPROPERTY(EditDefaultsOnly, Category = "Rope")
	float PumpReelInSpeed=130.f;

	// Rope pay-out near the top of the arc (cm/s)
	UPROPERTY(EditDefaultsOnly, Category = "Rope")
	float PumpPayOutSpeed=100.f;

	// Tangential speed at which the pump reel runs at full rate
	UPROPERTY(EditDefaultsOnly, Category = "Rope")
	float PumpFullSpeed=1500.f;

	// Exponent on OldLength/NewLength when the rope shortens (1 = exact angular momentum)
	UPROPERTY(EditDefaultsOnly, Category = "Rope")
	float ReelMomentumGain=0.8f;

	// Pull of the hook on a slack rope (cm/s^2), zero while taut
	UPROPERTY(EditDefaultsOnly, Category = "Rope")
	float SlackHookPull=300.f;

	// Horizontal input acceleration while the rope is slack
	UPROPERTY(EditDefaultsOnly, Category = "Rope")
	float SlackAirControlAccel=350.f;

	// Slack allowed before the rope takes it up
	UPROPERTY(EditDefaultsOnly, Category = "Rope")
	float SlackAllowance=120.f;

	UPROPERTY(EditDefaultsOnly, Category = "Rope")
	float SlackTakeUpSpeed=700.f;

	// Fraction of the radial kinetic energy redirected into the swing when a slack rope catches
	UPROPERTY(EditDefaultsOnly, Category = "Rope")
	float CatchEnergyRetention=0.55f;

	// Attach

	UPROPERTY(EditDefaultsOnly, Category = "Attach")
	float AttachOutwardRetention=0.85f;

	UPROPERTY(EditDefaultsOnly, Category = "Attach")
	float AttachInwardRetention=0.7f;

	// Swing speed floor right after the hook attaches
	UPROPERTY(EditDefaultsOnly, Category = "Attach")
	float AttachMinSwingSpeed=900.f;

	// How much the start direction leans towards the aimed direction (0..1)
	UPROPERTY(EditDefaultsOnly, Category = "Attach")
	float AttachAimBias=0.25f;

	// Web shot while looking against the motion: share of the speed heading away from the view that a taut start keeps, turned along the view (0 stops it, 1 keeps all of it)
	UPROPERTY(EditDefaultsOnly, Category = "Attach")
	float AgainstMotionSpeedScale=0.4f;

	// Web shot while looking against the motion: speed away from the view that the web stops completely, a slower drift is stopped in proportion
	UPROPERTY(EditDefaultsOnly, Category = "Attach")
	float AgainstMotionFullStopSpeed=1000.f;

	// Rising towards the anchor faster than this when the hook attaches starts the rope slack
	UPROPERTY(EditDefaultsOnly, Category = "Attach")
	float AttachSlackInwardSpeed=700.f;

	// Speed multiplier per chained swing
	UPROPERTY(EditDefaultsOnly, Category = "Attach")
	float ChainSpeedBonus=0.05f;

	UPROPERTY(EditDefaultsOnly, Category = "Attach")
	int32 MaxChainStacks=3;

	// Input

	// Global multiplier on every input effect
	UPROPERTY(EditDefaultsOnly, Category = "Input")
	float InputAuthority=1.f;

	// Swing plane turn rate at full sideways input (deg/s)
	UPROPERTY(EditDefaultsOnly, Category = "Input")
	float SteerTurnRateDeg=75.f;

	UPROPERTY(EditDefaultsOnly, Category = "Input")
	float MaxSteerLateralAccel=1500.f;

	// Forward input pump in the lower arc (cm/s^2)
	UPROPERTY(EditDefaultsOnly, Category = "Input")
	float PumpAccel=380.f;

	UPROPERTY(EditDefaultsOnly, Category = "Input")
	float PumpMaxSpeed=2600.f;

	// Back input braking (cm/s^2)
	UPROPERTY(EditDefaultsOnly, Category = "Input")
	float BrakeAccel=300.f;

	// Below this tangential speed input is a plain nudge
	UPROPERTY(EditDefaultsOnly, Category = "Input")
	float LowSpeedThreshold=250.f;

	UPROPERTY(EditDefaultsOnly, Category = "Input")
	float LowSpeedInputAccel=550.f;

	// Ground

	// Gap between the capsule bottom and the floor at the bottom of the arc
	UPROPERTY(EditDefaultsOnly, Category = "Ground")
	float GroundClearance=120.f;

	UPROPERTY(EditDefaultsOnly, Category = "Ground")
	float GroundReelSpeed=2400.f;

	UPROPERTY(EditDefaultsOnly, Category = "Ground")
	float GroundReelTime=0.12f;

	// Per-move diagonal floor probe that shortens the rope over rising terrain
	UPROPERTY(EditDefaultsOnly, Category = "Ground")
	bool bGroundProbe=true;

	UPROPERTY(EditDefaultsOnly, Category = "Ground")
	float ProbeLookAheadTime=0.3f;

	UPROPERTY(EditDefaultsOnly, Category = "Ground")
	float ProbeMargin=50.f;

	UPROPERTY(EditDefaultsOnly, Category = "Ground")
	float ProbeMinFloorDot=0.6f;

	// Minimum upward speed when grounded during the swing
	UPROPERTY(EditDefaultsOnly, Category = "Ground")
	float GroundLiftoffSpeed=450.f;

	// Taut and faster than this on the ground skims instead of landing
	UPROPERTY(EditDefaultsOnly, Category = "Ground")
	float SkimMinSpeed=700.f;

	// No landing this soon after the hook attaches
	UPROPERTY(EditDefaultsOnly, Category = "Ground")
	float LandingGraceTime=0.25f;

	// Horizontal speed kept when landing
	UPROPERTY(EditDefaultsOnly, Category = "Ground")
	float LandingMaxCarrySpeed=1100.f;

	// Collision

	UPROPERTY(EditDefaultsOnly, Category = "Collision")
	float BlockTolMin=0.5f;

	UPROPERTY(EditDefaultsOnly, Category = "Collision")
	float BlockTolFull=2.f;

	UPROPERTY(EditDefaultsOnly, Category = "Collision")
	float ContactFriction=0.2f;

	// Release

	// An early release or tap is delayed until this long after the hook attaches
	UPROPERTY(EditDefaultsOnly, Category = "Release")
	float MinSwingTimeAfterAttach=0.12f;

	// Hop when releasing at the bottom or while falling
	UPROPERTY(EditDefaultsOnly, Category = "Release")
	float ReleaseUpBoostMin=120.f;

	// Vault when releasing while rising
	UPROPERTY(EditDefaultsOnly, Category = "Release")
	float ReleaseUpBoostMax=500.f;

	UPROPERTY(EditDefaultsOnly, Category = "Release")
	float ReleaseForwardBoost=300.f;

	// Rising factor reaches 1 at this dot with up (0.7 is about 45 degrees)
	UPROPERTY(EditDefaultsOnly, Category = "Release")
	float ReleaseVaultDot=0.7f;

	UPROPERTY(EditDefaultsOnly, Category = "Release")
	float ReleaseMaxSpeed=4000.f;

	// Jump lets go of the rope
	UPROPERTY(EditDefaultsOnly, Category = "Release")
	bool bJumpReleases=true;

	// Auto-chain

	// Hold to cruise: let go near the end of each forward arc and fire the next web at the apex
	UPROPERTY(EditDefaultsOnly, Category = "AutoChain")
	bool bAutoReleaseAtArcEnd=true;

	UPROPERTY(EditDefaultsOnly, Category = "AutoChain")
	float AutoReleaseAngleDeg=50.f;

	UPROPERTY(EditDefaultsOnly, Category = "AutoChain")
	float AutoReleasePeakFraction=0.55f;

	UPROPERTY(EditDefaultsOnly, Category = "AutoChain")
	float AutoReleaseStallSpeed=350.f;

	UPROPERTY(EditDefaultsOnly, Category = "AutoChain")
	float AutoReleaseMinSwingTime=0.35f;

	// Fraction of the manual release vault given on an auto-release
	UPROPERTY(EditDefaultsOnly, Category = "AutoChain")
	float AutoReleaseBonusScale=0.6f;

	// Ending and traces

	// The rope snaps after being blocked this long
	UPROPERTY(EditDefaultsOnly, Category = "Ending")
	float LOSBreakTime=0.12f;

	UPROPERTY(EditDefaultsOnly, Category = "Ending")
	float AnchorLOSInset=20.f;

	// The rope leaves the capsule at this fraction of its half height
	UPROPERTY(EditDefaultsOnly, Category = "Ending")
	float RopeAttachHeightFrac=0.5f;

	UPROPERTY(EditDefaultsOnly, Category = "Ending")
	float MaxSwingDuration=20.f;

	// Object types for anchors and every in-swing trace. WorldDynamic is in because the hex platforms keep the default
	// BlockAllDynamic profile. Keep things that move off these types, or client and server disagree on the rope.
	UPROPERTY(EditDefaultsOnly, Category = "Ending")
	TArray<TEnumAsByte<ECollisionChannel>> RopeObjectTypes={ECC_WorldStatic,ECC_WorldDynamic};
};

/**
 * Hook point and everything else both machines build the swing from. Sent once per swing from the owning client.
 */
USTRUCT()
struct AURA_API FGameplayAbilityTargetData_GrappleSwing2 : public FGameplayAbilityTargetData
{
	GENERATED_BODY()

	UPROPERTY()
	uint16 SwingId=0;

	UPROPERTY()
	FVector Anchor=FVector::ZeroVector;

	UPROPERTY()
	FVector AnchorNormal=FVector::ZeroVector;

	UPROPERTY()
	FVector StartLocation=FVector::ZeroVector;

	UPROPERTY()
	FVector PreferredSwingDir=FVector::ZeroVector;

	// Client move time stamp the source clock starts at, -1 when not an autonomous proxy
	UPROPERTY()
	float ClientStartTime=-1.f;

	UPROPERTY()
	float TravelTime=0.1f;

	UPROPERTY()
	float FloorHeight=0.f;

	UPROPERTY()
	uint8 bHasFloor=0;

	UPROPERTY()
	uint8 ChainCount=0;

	// Horizontal view direction when fired while looking against the horizontal motion, zero otherwise
	UPROPERTY()
	FVector AgainstMotionDir=FVector::ZeroVector;

	// Ship hook (SPEC_B B7): reel onto AnchorActor's deck. Anchor is the deck target at ClientStartTime and moves on at
	// AnchorVelocity, so both machines compute the same moving anchor without seeing the ship at the same time.
	// The fields below are only sent when this is set.
	UPROPERTY()
	uint8 bShipReel=0;

	// The AAirshipPawn, through the package map
	UPROPERTY()
	TWeakObjectPtr<AActor> AnchorActor;

	// The deck target in the hull's space: the server checks it against its own view of the ship
	UPROPERTY()
	FVector TargetHullLocal=FVector::ZeroVector;

	// The ship's velocity at the target on the client (linear plus angular x r)
	UPROPERTY()
	FVector AnchorVelocity=FVector::ZeroVector;

	// Pull-in to a surface below the feet: reel to PullTarget instead of swinging. Anchor stays the hooked surface point
	// (the rope cue's end). PullTarget is the capsule's stop point off that surface, only sent when this is set.
	UPROPERTY()
	uint8 bSurfacePull=0;

	UPROPERTY()
	FVector PullTarget=FVector::ZeroVector;

	virtual UScriptStruct* GetScriptStruct() const override { return FGameplayAbilityTargetData_GrappleSwing2::StaticStruct(); }
	virtual bool HasOrigin() const override { return true; }
	virtual FTransform GetOrigin() const override { return FTransform(StartLocation); }
	virtual bool HasEndPoint() const override { return true; }
	virtual FVector GetEndPoint() const override { return Anchor; }

	bool NetSerialize(FArchive& Ar, UPackageMap* Map, bool& bOutSuccess);
};

template<>
struct TStructOpsTypeTraits<FGameplayAbilityTargetData_GrappleSwing2> : public TStructOpsTypeTraitsBase2<FGameplayAbilityTargetData_GrappleSwing2>
{
	enum
	{
		WithNetSerializer = true
	};
};

/**
 * Swing simulation, run by the CharacterMovementComponent each move so it is predicted, replayed and corrected.
 *
 * Travel: the hook is flying, the source adds nothing and normal walking/falling runs.
 * Swing: the source owns the velocity. Gravity, drag and input act on its own stored velocity, then the rope can
 * only pull: velocity stretching the rope is turned (not removed), which is the tension balancing the centrifugal force.
 * Several substeps per move keep the arc the same at any frame rate.
 * Done: the last move outputs the release/landing velocity and the source is removed with it maintained.
 */
USTRUCT()
struct AURA_API FRootMotionSource_GrappleSwing2 : public FRootMotionSource
{
	GENERATED_BODY()

	FRootMotionSource_GrappleSwing2();

	virtual ~FRootMotionSource_GrappleSwing2() override = default;

	// Identity, immutable

	uint16 SwingId=0;

	FVector Anchor=FVector::ZeroVector;

	// Config, built from the target data and the tuning on each machine, never serialized

	TSharedPtr<const FGrappleSwing2Tuning> Tuning;

	float TravelTime=0.1f;

	float FloorHeight=0.f;

	bool bHasFloorBelowAnchor=false;

	FVector PreferredSwingDir=FVector::ZeroVector;

	uint8 ChainCount=0;

	FVector AgainstMotionDir=FVector::ZeroVector;

	// State, serialized and copied in UpdateStateFrom

	EGS2Phase Phase=EGS2Phase::Travel;

	bool bTaut=true;

	bool bPrevJump=false;

	EGS2EndKind EndKind=EGS2EndKind::Release;

	EGS2EndReason EndReason=EGS2EndReason::None;

	// Source clock time the swing ends at, -1 = no release requested
	float EndTime=-1.f;

	float RopeLength=1000.f;

	float InitialRopeLength=1000.f;

	float AttachTime=0.f;

	// Arc angle in degrees at the end of the attach move, where GetGrappleSwing2Phase reads -1 (negative when hooked from behind)
	float AttachArcAngle=0.f;

	float LastDt=0.f;

	float LOSBlockedTime=0.f;

	float PeakTangentSpeed=0.f;

	FVector SwingVelocity=FVector::ZeroVector;

	FVector LastStartLocation=FVector::ZeroVector;

	FVector ExpectedLocation=FVector::ZeroVector;

	virtual FRootMotionSource* Clone() const override;
	virtual bool Matches(const FRootMotionSource* Other) const override;
	virtual bool MatchesAndHasSameState(const FRootMotionSource* Other) const override;
	virtual bool UpdateStateFrom(const FRootMotionSource* SourceToTakeStateFrom, bool bMarkForSimulatedCatchup = false) override;
	virtual void PrepareRootMotion(float SimulationTime, float MovementTickTime, const ACharacter& Character, const UCharacterMovementComponent& MoveComponent) override;
	virtual bool NetSerialize(FArchive& Ar, UPackageMap* Map, bool& bOutSuccess) override;
	virtual UScriptStruct* GetScriptStruct() const override;
	virtual FString ToSimpleString() const override;

private:
	FVector AttachRedirect(const FVector& InVelocity, const FGS2MoveCtx& Ctx);
	void ApplyShortfall(FVector& V, const FGS2MoveCtx& Ctx) const;
	bool EvaluateEnds(FVector& V, float Elapsed, const FGS2MoveCtx& Ctx);
	float GroundRopeLimit(const FVector& V, const FGS2MoveCtx& Ctx) const;
	bool Substep(FVector& X, FVector& V, float& L, float H, float LGround, const FGS2MoveCtx& Ctx);
	FVector InputAccel(const FVector& In, const FVector& N, const FVector& V, const FVector& Up) const;
	FVector SteerRotate(const FVector& V, const FVector& N, const FVector& In, float H) const;
	FVector ReleaseVelocity(const FVector& V, const FVector& Up, float Scale) const;
	FVector FallbackTangent(const FVector& N, const FVector& Up) const;
	bool Finish(const FVector& VOut, EGS2EndReason Reason, const FGS2MoveCtx& Ctx);
	bool TraceStatic(const ACharacter& Character, const FVector& Start, const FVector& End, FHitResult& OutHit) const;
	static FVector DecayComp(const UCharacterMovementComponent& MoveComponent);
};

template<>
struct TStructOpsTypeTraits<FRootMotionSource_GrappleSwing2> : public TStructOpsTypeTraitsBase2<FRootMotionSource_GrappleSwing2>
{
	enum
	{
		WithNetSerializer = true,
		WithCopy = true
	};
};

/**
 * Ship hook reel (SPEC_B B7.3), run by the CharacterMovementComponent each move like the swing, so it is predicted,
 * replayed and corrected the same way. The pull-in to a surface below the feet uses it too (bSurfacePull): a fixed
 * target off the surface (AnchorVelocity zero), no lift, braking from ReelSpeed down to LeaveSpeed at ArriveDistance,
 * and it lets go there with that speed so the player drops or lands normally.
 *
 * The anchor moves at a constant velocity, A(t) = AnchorStart + AnchorVelocity * t on the source clock, so the owning
 * client and the server compute the same point at every move without seeing the ship at the same time. The velocity is
 * a function of the position and the time only: V = AnchorVelocity + ReelSpeed * dir(A(t) + lift - X), with the lift
 * bringing the player over the gunwale instead of into the side. It leaves with AnchorVelocity plus a small hop when it
 * gets to the deck target, lands on the ship or is over its deck on this machine's view, or after MaxReelTime.
 *
 * Travel: the hook is flying, the source adds nothing (also the network buffer for the hook data, like the swing's).
 * Swing: reeling (Override). Done: the last move outputs the leave velocity and the source is removed with it maintained.
 */
USTRUCT()
struct AURA_API FRootMotionSource_GrappleReel2 : public FRootMotionSource
{
	GENERATED_BODY()

	FRootMotionSource_GrappleReel2();

	virtual ~FRootMotionSource_GrappleReel2() override = default;

	// Identity, immutable, serialized (simulated copies can still draw the rope from it)

	uint16 SwingId=0;

	// Deck target at source time 0 (the client's ClientStartTime) and the constant velocity it moves at
	FVector AnchorStart=FVector::ZeroVector;

	FVector AnchorVelocity=FVector::ZeroVector;

	// Pull-in to a surface below the feet instead of a ship deck (one flag bit)
	bool bSurfacePull=false;

	// Config, built from the target data and the ability on each machine, never serialized

	TSharedPtr<const FGrappleSwing2Tuning> Tuning;

	float TravelTime=0.1f;

	float ReelSpeed=3000.f;

	// Pull-in: the speed it brakes down to by ArriveDistance and lets go with (cm/s)
	float LeaveSpeed=0.f;

	// Pull-in: braking on the way in (cm/s^2), 0 = none
	float BrakeDecel=0.f;

	// Pull-in: the hooked surface point, where the rope ends (the target is the capsule's stop point off it)
	FVector RopeEnd=FVector::ZeroVector;

	float ArriveDistance=250.f;

	float MaxReelTime=5.f;

	float LiftFraction=0.25f;

	float LiftMax=800.f;

	float LeaveUpSpeed=200.f;

	// This machine's view of the ship, read by the deck finish only (the motion itself never reads it)
	TWeakObjectPtr<UPrimitiveComponent> Hull;

	// Hull space: over the deck target's part of the deck, around the target's height
	FBox DeckBoxLocal=FBox(ForceInit);

	float DeckDropTolerance=200.f;

	// State, serialized and copied in UpdateStateFrom

	EGS2Phase Phase=EGS2Phase::Travel;

	bool bPrevJump=false;

	EGS2EndKind EndKind=EGS2EndKind::Release;

	EGS2EndReason EndReason=EGS2EndReason::None;

	// Source clock time the reel ends at, -1 = no end requested
	float EndTime=-1.f;

	float AttachTime=0.f;

	FVector ReelVelocity=FVector::ZeroVector;

	FVector GetAnchorAt(float Time) const { return AnchorStart+AnchorVelocity*Time; }

	virtual FRootMotionSource* Clone() const override;
	virtual bool Matches(const FRootMotionSource* Other) const override;
	virtual bool MatchesAndHasSameState(const FRootMotionSource* Other) const override;
	virtual bool UpdateStateFrom(const FRootMotionSource* SourceToTakeStateFrom, bool bMarkForSimulatedCatchup = false) override;
	virtual void PrepareRootMotion(float SimulationTime, float MovementTickTime, const ACharacter& Character, const UCharacterMovementComponent& MoveComponent) override;
	virtual bool NetSerialize(FArchive& Ar, UPackageMap* Map, bool& bOutSuccess) override;
	virtual UScriptStruct* GetScriptStruct() const override;
	virtual FString ToSimpleString() const override;

private:
	FVector VelocityAt(const FVector& X, float Time, const FVector& Up) const;
	bool IsOnShip(const ACharacter& Character, const UCharacterMovementComponent& MoveComponent, const FVector& X, float HalfHeight) const;
	void Finish(const FVector& VOut, EGS2EndReason Reason, const UCharacterMovementComponent& MoveComponent, float T1, bool bJump);
};

template<>
struct TStructOpsTypeTraits<FRootMotionSource_GrappleReel2> : public TStructOpsTypeTraitsBase2<FRootMotionSource_GrappleReel2>
{
	enum
	{
		WithNetSerializer = true,
		WithCopy = true
	};
};

/**
 * Spider-Man style grapple swing, second version. GA_GrappleSwing (v1) is left as it was.
 *
 * Press: aim-assisted search for an anchor above and ahead, then a short hook flight. Hold: a real pendulum that keeps
 * the momentum you had, reels in through the bottom of the arc, steers with sideways input and pumps with forward input.
 * Let go: a vault that depends on where in the arc you release. Keep holding: it auto-releases at the end of each arc
 * and fires the next web near the apex.
 *
 * Multiplayer: Local Predicted. The owning client sends the anchor once as target data, both machines simulate the swing
 * in a root motion source on the same moves, and the release is sent as a time on the source clock so it lands on the
 * same move on both. Simulated proxies follow the replicated movement; the rope is the looping GameplayCue.
 *
 * Ship hook (SPEC_B B7): the crosshair on an airship's hull (or a turret on it) within MaxShipHookDistance reels the
 * player onto its deck instead (FRootMotionSource_GrappleReel2), no swing. Behind the match rule bGrappleShips (the
 * settings' DefaultRules with no match running) and, by default, only the own team's ships and free ships. The server
 * checks the reel against its own view of the ship and tells the ship while it runs (AAirshipPawn::NotifyIncomingReel),
 * so a lane ship holds its speed and heading until the player is aboard.
 *
 * Pull-in (bPullInLowerTargets): the crosshair on a surface at least PullInMinDepth below the feet, within
 * MaxGrappleDistance, reels the player straight to it instead (the reel source with bSurfacePull), stopping just short of
 * the surface and letting go there. Letting go of the button or jumping ends it early and keeps the momentum. A target
 * level with the character or above swings as before. Off: the grapple exactly as before.
 *
 * Blueprint setup: InputTag, add to StartupAbilities, a looping GameplayCue notify for RopeCueTag (Location = anchor,
 * EffectCauser = character, RawMagnitude = hook flight time). Add a "grappling" tag to ActivationOwnedTags and
 * block/cancel GA_JumpHover while swinging, since it changes the movement mode without prediction.
 */
UCLASS()
class AURA_API UGA_GrappleSwing2 : public UMyGameplayAbility
{
	GENERATED_BODY()

public:
	UGA_GrappleSwing2();

	// Hook search and aim assist

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float MaxGrappleDistance=4000.f;

	// Occlusion channel for the search rays
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	TEnumAsByte<ECollisionChannel> GrappleTraceChannel=ECC_Visibility;

	// The anchor must be at least this far above the predicted attach point
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float MinAnchorHeight=250.f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float IdealAnchorHeight=900.f;

	// Above this the height score fades out over 1.6x
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float MaxIdealAnchorHeight=2200.f;

	// Preferred angle above the horizon from the character to the anchor
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float IdealElevationDeg=50.f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float IdealRopeLength=1300.f;

	// Anchor is pushed this far off the surface along its normal
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float AnchorSurfaceOffset=8.f;

	// Half angle of the aim assist cone
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float AimAssistConeDeg=14.f;

	// The cone is pitched up by this so anchors above win
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float AimAssistUpBiasDeg=6.f;

	// Rays per ring, two rings
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	int32 AssistRaysPerRing=6;

	// Yaw spread of the fan of rays along the travel direction
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float SwingFanYawDeg=25.f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	TArray<float> SwingFanElevationsDeg;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float ScoreWeightAim=1.f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float ScoreWeightHeight=0.6f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float ScoreWeightAhead=0.8f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float ScoreWeightElevation=0.6f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float ScoreWeightLength=0.4f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float ScoreWeightUnderside=0.3f;

	// Score bonus for the exact crosshair hit
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float CrosshairBonus=0.5f;

	// The crosshair anchor wins if it scores within this of the best one
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float CrosshairStickiness=0.15f;

	// Re-search period while held with no anchor
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float SearchInterval=0.05f;

	// Keep searching while held, false ends the ability when nothing is found
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	bool bSearchWhileHeld=true;

	// An auto-chained web waits until the rising speed drops below this (the apex)
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float ChainAttachMaxRiseSpeed=250.f;

	// Pressing again within this long after a release counts as a chain
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Hook")
	float ChainWindow=0.6f;

	// Hook travel

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Travel")
	float HookSpeed=15000.f;

	// Shortest hook flight, also the network buffer for the hook data
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Travel")
	float MinHookTravelTime=0.06f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Travel")
	float MaxHookTravelTime=0.16f;

	// Flow

	// After landing with the button held, fire a new web once airborne again (walking off a ledge)
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Flow")
	bool bRefireWhenAirborne=true;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Flow")
	float RefireAirborneDelay=0.15f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Flow")
	float GatePollInterval=0.05f;

	// Network validation

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Network")
	float ServerStartTolBase=200.f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Network")
	float ServerStartTolSpeedTime=0.25f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Network")
	float ServerRangeTolerance=300.f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Network")
	float ServerFloorTolerance=25.f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Network")
	float ServerLOSAnchorSlack=30.f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Network")
	float MaxStartLead=1.f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Network")
	float MaxReleaseLead=1.f;

	// Must beat other override root motion sources
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Network")
	int32 RootMotionPriority=500;

	// Ship hook (SPEC_B B7): reel onto an airship's deck. Only the crosshair ray picks ships (a deliberate aim), traced
	// this far; the aim assist cone and the fan never do. 0 turns the ship hook off.
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float MaxShipHookDistance=12000.f;

	// Only the own team's ships and free ships (team 255). Off: any ship, the enemy's deck included (open question Q1)
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	bool bShipHookOwnTeamOnly=true;

	// Reel speed relative to the ship (cm/s): 120 m in 4 s
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipReelSpeed=3000.f;

	// The reel ends this close to the deck target
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipReelArriveDistance=250.f;

	// Reel time limit (s) after the hook arrives; it then leaves like an arrival, wherever it is
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipReelMaxTime=5.f;

	// The reel aims this fraction of the distance above the target, so it comes over the gunwale instead of into the side
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipReelLiftFraction=0.25f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipReelLiftMax=800.f;

	// The deck target sits this far above the hull's top surface (the walkable lid)
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipReelTargetHeight=150.f;

	// The target stays within this of the hull's centre line (hull space Y), so an arrival short of it is still on deck
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipReelDeckHalfWidth=300.f;

	// The target stays this far inside the hull's bounds at the bow and the stern
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipReelDeckInset=300.f;

	// The reel also ends when the capsule is over the deck within this of the target's height (this machine's view)
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipReelDeckBoxMargin=200.f;

	// Upward speed added to the ship's velocity when the reel ends, so the player drops onto the deck
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipReelLeaveUpSpeed=200.f;

	// A ship faster than this (cm/s) can't be hooked; above the lane's top speed of 2800
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipHookMaxShipSpeed=3000.f;

	// Server: how far its own hull point may be from the client's moving anchor, plus the ship's speed times
	// ShipHookLatencyAllowance (client and server see the ship at different times). Checked at the start and during the reel
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipHookMaxDrift=600.f;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipHookLatencyAllowance=0.3f;

	// Server: the client's anchor velocity may differ this much (cm/s) from the ship's velocity at the target
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|ShipHook")
	float ShipHookMaxVelocityError=500.f;

	// Pull-in (lower targets): with the crosshair on a surface at least PullInMinDepth below the feet, a press reels the
	// character straight to it instead of swinging. Off: the grapple as before. The owning client's value decides the
	// search and the server's value its check, so a change at runtime has to happen on both: in this ability's own graph
	// (it runs on both), or with SetGrapplePullInEnabled called on the server and on the owning client.
	// Never for the web the hold-to-cruise chain fires at the end of an arc: holding the button keeps swinging.
	UPROPERTY(EditDefaultsOnly, BlueprintReadWrite, Category = "Grapple|PullIn")
	bool bPullInLowerTargets=true;

	// How far below the feet (cm) the aimed surface has to be for a pull-in; anything higher swings
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|PullIn", meta = (ClampMin = "0"))
	float PullInMinDepth=100.f;

	// Reel speed (cm/s)
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|PullIn", meta = (ClampMin = "1"))
	float PullInSpeed=3000.f;

	// Braking on the way in (cm/s^2), down to PullInLeaveSpeed by PullInArriveDistance. 0 = full speed to the end
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|PullIn", meta = (ClampMin = "0"))
	float PullInBrakeDecel=12000.f;

	// Speed it lets go with at the stop point (cm/s); gravity takes over from there
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|PullIn", meta = (ClampMin = "0"))
	float PullInLeaveSpeed=500.f;

	// The capsule stops this far (cm) off the surface: its radius off a wall, its half height off a floor, plus this
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|PullIn", meta = (ClampMin = "0"))
	float PullInStopGap=30.f;

	// The pull lets go this close (cm) to the stop point
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|PullIn", meta = (ClampMin = "0"))
	float PullInArriveDistance=60.f;

	// Time (s) on top of what the pull should take before it lets go anyway, when something blocks the way
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|PullIn", meta = (ClampMin = "0"))
	float PullInTimeSlack=0.5f;

	// Server: how far (cm) the client's stop point may be from the one the server works out from the surface
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|PullIn", meta = (ClampMin = "0"))
	float ServerPullTargetTolerance=50.f;

	// Visuals

	// Looping cue while hooked. Location = anchor, Normal = anchor surface normal, RawMagnitude = hook flight time,
	// EffectCauser/Instigator = swinging character.
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Visuals")
	FGameplayTag RopeCueTag;

	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Visuals")
	bool bDrawDebug=false;

	// Everything the swing simulation reads
	UPROPERTY(EditDefaultsOnly, Category = "Grapple|Swing")
	FGrappleSwing2Tuning Swing;

	// Read-only swing state for animation or UI, works on the owner and the server. During a ship reel: the moving deck
	// anchor (the rope end follows the ship), the distance to it, taut. During a pull-in: the hooked surface point, the
	// distance to it, taut
	UFUNCTION(BlueprintPure, Category = "Grapple")
	static bool GetGrappleSwing2State(const ACharacter* Character, FVector& OutAnchor, float& OutRopeLength, bool& bOutTaut);

	// Where the character is in the swing, from the angle to the anchor along its direction of motion:
	// -1 where the rope caught (and while the hook is still flying), 0 straight below the anchor, 1 where the auto release
	// lets go (the arc end angle, or earlier when the swing runs out of speed). Negative while heading toward the bottom
	// and positive once past it, so steering keeps it right. False when there is no swing. A ship reel or a pull-in has
	// no arc: -1 (the pose where the rope pulls) for its whole length.
	// Works on the owner and the server, like GetGrappleSwing2State
	UFUNCTION(BlueprintPure, Category = "Grapple")
	static bool GetGrappleSwing2Phase(const ACharacter* Character, float& OutPhase);

	// True while the character is being pulled in to a lower surface (after the hook arrives, until it lets go), for a
	// pull-in or landing roll animation. Works on the owner and the server, like GetGrappleSwing2State
	UFUNCTION(BlueprintPure, Category = "Grapple")
	static bool IsGrapplePullingIn(const ACharacter* Character);

	// Turns the pull-in (bPullInLowerTargets) on or off for every GA_GrappleSwing2 the actor's ability system has, on this
	// machine. Call it on the server and on the owning client: the client's value decides the search, the server's value
	// its check. False when the actor has no GA_GrappleSwing2 yet (the ability not given).
	UFUNCTION(BlueprintCallable, Category = "Grapple", meta = (DefaultToSelf = "Actor"))
	static bool SetGrapplePullInEnabled(AActor* Actor, bool bEnabled);

	virtual bool CanActivateAbility(const FGameplayAbilitySpecHandle Handle, const FGameplayAbilityActorInfo* ActorInfo, const FGameplayTagContainer* SourceTags = nullptr, const FGameplayTagContainer* TargetTags = nullptr, FGameplayTagContainer* OptionalRelevantTags = nullptr) const override;

	virtual void InputReleased(const FGameplayAbilitySpecHandle Handle, const FGameplayAbilityActorInfo* ActorInfo, const FGameplayAbilityActivationInfo ActivationInfo) override;

protected:
	virtual void ActivateAbility(const FGameplayAbilitySpecHandle Handle, const FGameplayAbilityActorInfo* ActorInfo, const FGameplayAbilityActivationInfo ActivationInfo, const FGameplayEventData* TriggerEventData) override;

	virtual void EndAbility(const FGameplayAbilitySpecHandle Handle, const FGameplayAbilityActorInfo* ActorInfo, const FGameplayAbilityActivationInfo ActivationInfo, bool bReplicateEndAbility, bool bWasCancelled) override;

private:
	// Search and attach (locally controlled)
	bool FindAnchor(FGS2AnchorCandidate& OutBest) const;
	bool EvaluateHit(const FHitResult& Hit, bool bCrosshair, bool bFanRay, const FGS2SearchCtx& Ctx, FGS2AnchorCandidate& Out) const;
	void TrySearchAndAttach();
	void StartSwing(const FGameplayAbilityTargetData_GrappleSwing2& Data, bool bServerForRemote);

	// Server for a remote client
	void OnServerHookData(const FGameplayAbilityTargetDataHandle& DataHandle, FGameplayTag ApplicationTag);
	bool ServerValidate(const FGameplayAbilityTargetData_GrappleSwing2& Data) const;
	void ServerReject();
	void OnServerReleasePayload();

	// Owning client
	void OnServerRejected();

	// Every frame while active
	void Poll();
	void GatePoll();

	void RequestEnd(FRootMotionSource_GrappleSwing2& Src, float EndTime, EGS2EndKind Kind);
	void RequestEnd(FRootMotionSource_GrappleReel2& Src, float EndTime, EGS2EndKind Kind);
	void SendEndTime(float EndTime, uint16 SwingId, EGS2EndKind Kind);
	void EndLocal();
	void RemoveCuePredicted();

	// Never stores the pointer, the movement component deep-clones sources during replays
	FRootMotionSource_GrappleSwing2* FindSource(TSharedPtr<FRootMotionSource>& OutHolder) const;
	FRootMotionSource_GrappleReel2* FindReelSource(TSharedPtr<FRootMotionSource>& OutHolder) const;

	bool TraceStatic(const FVector& Start, const FVector& End, FHitResult& OutHit) const;
	bool TraceFloor(const FVector& Anchor, float& OutFloorHeight) const;
	bool IsRopeObjectType(ECollisionChannel Channel) const;

	// Ship hook (SPEC_B B7)
	// The match rule (or the settings' default with no match) and MaxShipHookDistance > 0
	bool IsShipHookOn() const;
	// Crosshair hit on a ship: alive, allowed, slow enough, in range, a deck under the aimed point, the rope clear
	bool EvaluateShipHit(const FHitResult& Hit, AAirshipPawn* Ship, const FGS2SearchCtx& Ctx, FGS2AnchorCandidate& Out) const;
	// The deck target in hull space under AimPoint (X/Y clamped onto the deck, traced down onto the hull's top)
	bool FindShipDeckTarget(UPrimitiveComponent& HullComp, const FVector& AimPoint, FVector& OutTargetLocal) const;
	// The static rope traces, past the ship and every actor attached to it (its turrets' hit boxes are WorldDynamic)
	bool TraceStaticPastShip(const FVector& Start, const FVector& End, const AActor* Ship, FHitResult& OutHit) const;
	bool ServerValidateReel(const FGameplayAbilityTargetData_GrappleSwing2& Data) const;

	// Pull-in (lower targets)
	// Crosshair hit on a surface at least PullInMinDepth below the feet: geometry the rope sees, in range, the rope clear
	bool EvaluatePullInHit(const FHitResult& Hit, const FGS2SearchCtx& Ctx, FGS2AnchorCandidate& Out) const;
	// Where the capsule stops: off the hooked point along the surface normal by the capsule's extent that way plus PullInStopGap
	FVector GetPullTarget(const FVector& Anchor, const FVector& Normal, const FVector& Up) const;
	bool ServerValidatePull(const FGameplayAbilityTargetData_GrappleSwing2& Data) const;
	// Server: the client's source time now for a reel that starts at ClientStartTime
	float GetServerReelTime(float ClientStartTime) const;
	TSharedPtr<FRootMotionSource> MakeReelSource(const FGameplayAbilityTargetData_GrappleSwing2& Data) const;
	// Server, every Poll while the reel runs: false (and the reel dropped) when the ship left the anchor line or died
	bool CheckReelOnServer(FRootMotionSource_GrappleReel2& Reel);
	void DropReel(FRootMotionSource_GrappleReel2& Reel, const FString& Why);
	// Server: tells the ship a reel toward it starts or ends (it holds its lane speed meanwhile)
	void SetReelRegistered(bool bRegister);
	void OnReelSafetyTimeout();

	ACharacter* GetSwingCharacter() const;
	UCharacterMovementComponent* GetSwingMovement() const;

	EGS2AbilityState State=EGS2AbilityState::Idle;

	uint16 RootMotionSourceID=0;

	uint16 NextSwingId=0;

	uint16 LastAcceptedSwingId=0;

	EGS2EndReason LastSeenEndReason=EGS2EndReason::None;

	float AirborneTime=0.f;

	bool bIntentionalEnd=false;

	bool bBlockUntilRelease=false;

	bool bIsAutoChainActivation=false;

	bool bServerSawAttach=false;

	// The source has shown up in the movement component at least once since StartSwing
	bool bSourceSeen=false;

	// bDrawDebug: log why the first search of each activation found no anchor
	mutable bool bDebugLogSearch=false;

	double SwingStartWorldTime=0.0;

	double LastDetachWorldTime=-1000.0;

	EGS2EndReason LastDetachReason=EGS2EndReason::None;

	uint8 LastChainCount=0;

	bool bLastDetachWasRelease=false;

	// Chain count decided at activation for the swing this activation fires
	uint8 PendingChainCount=0;

	uint8 ActiveChainCount=0;

	FVector ActiveAnchor=FVector::ZeroVector;

	TSharedPtr<const FGrappleSwing2Tuning> SharedTuning;

	FPredictionKey ActiveActivationKey;

	FDelegateHandle TargetDataDelegateHandle;

	FDelegateHandle ReleasePayloadDelegateHandle;

	FDelegateHandle ServerRejectedDelegateHandle;

	FGameplayAbilitySpecHandle GateSpecHandle;

	FTimerHandle PollTimerHandle;

	FTimerHandle SearchTimerHandle;

	FTimerHandle GateTimerHandle;

	// Ship reel of this activation (both machines), from the target data
	TWeakObjectPtr<AAirshipPawn> ReelShip;

	FVector ReelTargetHullLocal=FVector::ZeroVector;

	// Server: the ship was told about the reel (NotifyIncomingReel true) and not yet told it ended
	bool bReelRegistered=false;

	// The reeler the ship was told about, so the end names the same actor even while it is being destroyed
	TWeakObjectPtr<AActor> ReelReeler;

	// Listen server's own reel dropped by the server check: no re-fire while the button stays held
	bool bReelDropped=false;

	FTimerHandle ReelSafetyTimerHandle;
};
