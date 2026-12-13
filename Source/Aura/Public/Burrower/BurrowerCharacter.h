// Fill out your copyright notice in the Description page of Project Settings.

#pragma once

#include "CoreMinimal.h"
#include "Character/MyEnemyChar.h"
#include "BurrowerCharacter.generated.h"

class APawn;
class UBoxComponent;
class UGameplayEffect;

/**
 * The Burrower: a 20 m burrowing machine with a spinning cutter rotor at the front (mesh +X).
 *
 * Gameplay runs on the server: UBurrowerSpawnSubsystem spawns one behind every player and sets its TargetPlayer; it
 * flies after that player (no navmesh: flying movement, smooth turns, pitch clamped) and circles him once near (or,
 * wider, the ship he drives or rides). Every RotorCheckInterval the RotorBox collapses the AMyHexPlatform tiles it
 * touches (AMyHexPlatform::ActivateTilesInWorldBox), and a bridge any part of its body touches collapses whole.
 *
 * GAS like the other enemies (AMyEnemyChar: UMyAbilitySystemComponent + UMyAttributeSet), so every
 * player ability damages it through UExecCalc_Damage / UMyAttributeSet. The attribute effects are
 * applied here in C++ (BP_Burrower must not call InitializeEnemyAttributes as well).
 *
 * Death: server Die -> MulticastHandleDeath (and bBurrowerDead for late joiners) -> movement stops,
 * rotor off, then the Control Rig ragdolls (UBurrowerAnimInstance::bIsDead), or with
 * bUseMeshRagdollFallback the physics asset simulates as in AMyCharBase. LifeSpan after death.
 *
 * Everything the Control Rig needs (rotor spin, body wave) is cosmetic and worked out on every machine
 * by UBurrowerAnimInstance from the Body Wave / Rotor values below.
 *
 * The capsule covers the head (its centre is the actor location, at mesh (830, 0, 187)); the mesh
 * sits behind it at (-830, 0, -187), facing +X. The capsule collides with nothing, so it flies through
 * the tiles and the level; the mesh's physics asset bodies take the hits (Visibility, projectiles).
 */
UCLASS()
class AURA_API ABurrowerCharacter : public AMyEnemyChar
{
	GENERATED_BODY()

public:

	ABurrowerCharacter();

	virtual void Tick(float DeltaTime) override;

	virtual void OnConstruction(const FTransform& Transform) override;

	virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

	/** Server. Every fatal hit calls Die (Health stays at 0): only the first one counts. */
	virtual void Die() override;


	// -------------------------------------------------------------------------
	// Target
	// -------------------------------------------------------------------------

	/** Server. The player to follow; null = slow down and wait. UBurrowerSpawnSubsystem keeps it up to date. */
	void SetTargetPlayer(APawn* NewTarget);

	/** Server, before FinishSpawning: the spawner owns the target from now on, so the Burrower never picks one itself. */
	void MarkSpawnedBySubsystem() { bTargetManagedBySpawner = true; }

	UFUNCTION(BlueprintPure, Category = "Burrower")
	APawn* GetTargetPlayer() const { return TargetPlayer; }

	/** True on every machine once the death has run here (AMyCharBase::bIsDead). */
	UFUNCTION(BlueprintPure, Category = "Burrower")
	bool IsBurrowerDead() const { return bIsDead; }

	/**
	 * World velocity (cm/s) the corpse inherits, captured on this machine just before the death stops the movement
	 * (on a client whose replicated velocity is already 0: the last one seen while it moved). Times DeathVelocityScale;
	 * 0 with bInheritVelocityOnDeath off or before death.
	 */
	FVector GetDeathVelocity() const { return DeathVelocity; }

	/**
	 * World angular velocity (degrees per second) at death: the yaw rate about world +Z plus the pitch rate about
	 * the actor's right axis, measured from the actor's rotation. Physics convention: a point at offset R from the
	 * pivot moves at Omega x R (Omega in radians). 0 with bInheritTurnOnDeath off or before death.
	 */
	FVector GetDeathAngularVelocity() const { return DeathAngularVelocity; }

	UBoxComponent* GetRotorBox() const { return RotorBox; }

	/** RotorHalfSize + RotorBoxPadding, unscaled (the box's own extent). */
	FVector GetRotorBoxExtent() const;

	/**
	 * Valid, not ship-borne while a team match runs when UBurrowerSettings::bTargetShipBorneDuringMatch is off
	 * (UAirshipSubsystem::IsShipBorne: a piloted ship, its pilot or gunners, a deck rider; on, the default, or with the
	 * match off, a piloted ship and its crew are targets), and not dead when it has the combat interface. bRequireCombatInterface: pawns without it (menu or spectator pawns) don't count.
	 */
	static bool IsLivingTarget(APawn* Pawn, bool bRequireCombatInterface);

	/**
	 * Unit vector (horizontal) pointing behind the pawn: against its velocity above MinSpeed (cm/s),
	 * otherwise against its facing.
	 */
	static FVector GetBehindDirection(const APawn* Pawn, float MinSpeed);

	/**
	 * The hull maths of the ship circle, in one place for ResolveOrbitCircle and UBurrowerSpawnSubsystem: the hull's
	 * (AAirshipPawn::GetHull) local bounds turned with it. OutCentre = their centre in world space (without
	 * ShipOrbitHeightOffset); OutHalfDiagonal = their flat (X, Y) half diagonal in cm, scaled, which unlike the world box
	 * doesn't grow as the ship yaws (about 28.5 m for the 51.6 x 24 m hull). The Burrower's circle round the ship is
	 * OutCentre + ShipOrbitHeightOffset, radius OutHalfDiagonal + ShipOrbitMargin. False (both zero) with no ship or no
	 * hull; it doesn't ask whether the ship is alive or driven.
	 */
	static bool GetShipHullCircle(const class AAirshipPawn* Ship, FVector& OutCentre, double& OutHalfDiagonal);

	/**
	 * Flat radius (cm) round the hull centre inside which it starts circling a ship whose hull has HullHalfDiagonal
	 * (GetShipHullCircle): the ship circle's radius (HullHalfDiagonal + ShipOrbitMargin, as ResolveOrbitCircle) +
	 * OrbitCaptureMargin, the earlier capture at a closing speed left out; about 51.5 m with the defaults. Public for
	 * UBurrowerSpawnSubsystem, which reads it on the class defaults (the orbit values are protected) to spawn a
	 * ship-borne player's Burrower just outside it.
	 */
	double GetShipCaptureRadius(double HullHalfDiagonal) const;

	/** ShipOrbitHeightOffset: the ship circle's height (cm) above the hull centre. */
	float GetShipOrbitHeightOffset() const { return ShipOrbitHeightOffset; }

	/** FollowHeightOffset: the chase goal's and the player circle's height (cm) above the player. */
	float GetFollowHeightOffset() const { return FollowHeightOffset; }


	// -------------------------------------------------------------------------
	// Rotor (cosmetic spin read by UBurrowerAnimInstance; the tile cutting is the server's RotorBox check)
	// -------------------------------------------------------------------------

	/** Rotor spin (degrees per second) while alive. It spins down after death. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Rotor")
	float RotorSpinSpeed = 720.f;

	/** How fast the rotor spins up and down (degrees per second, per second). 0 = at once. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Rotor", meta = (ClampMin = "0.0"))
	float RotorSpinAcceleration = 720.f;


	// -------------------------------------------------------------------------
	// Body wave (cosmetic, read by UBurrowerAnimInstance and passed to the Control Rig)
	// -------------------------------------------------------------------------

	/** Peak sideways swing (degrees) at the tail joint at full speed. The rig ramps it down toward the head. Keep <= 14. The path-follow bend adds to it. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Body Wave", meta = (ClampMin = "0.0", ClampMax = "30.0"))
	float BodyWaveAmplitudeDeg = 12.f;

	/** Peak up/down swing (degrees) at the tail at full speed (a slight corkscrew). Keep <= 6. The path-follow bend adds to it. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Body Wave", meta = (ClampMin = "0.0", ClampMax = "15.0"))
	float BodyWavePitchAmplitudeDeg = 5.f;

	/** Fraction of the amplitudes used when standing still. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Body Wave", meta = (ClampMin = "0.0", ClampMax = "1.0"))
	float BodyWaveIdleAmplitudeFraction = 0.35f;

	/** Speed (cm/s) at which the amplitudes reach their full value. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Body Wave", meta = (ClampMin = "0.0"))
	float BodyWaveFullAmplitudeSpeed = 800.f;

	/** Phase lag (degrees) from one joint to the next, so the wave travels head to tail. 45 = long wave, 90 = about one wave over the body. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Body Wave", meta = (ClampMin = "0.0", ClampMax = "180.0"))
	float BodyWavePhasePerJointDeg = 65.f;

	/** Waves per second when standing still. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Body Wave", meta = (ClampMin = "0.0"))
	float BodyWaveIdleFrequency = 0.3f;

	/** Extra waves per metre travelled (speed-linked part). About 1 / the body's wavelength in metres. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Body Wave", meta = (ClampMin = "0.0"))
	float BodyWaveCyclesPerMeter = 0.045f;

	/** Highest waves per second, whatever the speed. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Body Wave", meta = (ClampMin = "0.0"))
	float BodyWaveMaxFrequency = 1.5f;

	/** How quickly the amplitudes follow speed changes (higher = faster). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Body Wave", meta = (ClampMin = "0.0"))
	float BodyWaveAmplitudeInterpSpeed = 2.f;


	// -------------------------------------------------------------------------
	// Path follow (cosmetic bend, worked out by UBurrowerAnimInstance and passed to the Control Rig)
	// -------------------------------------------------------------------------

	/**
	 * 0: the body turns rigidly with the head. 1: J1..J4 trace the path the head flew (yaw and pitch), measured
	 * along that path, so the bend doesn't depend on speed. The body wave stays on top.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Path Follow", meta = (ClampMin = "0.0", ClampMax = "2.0", UIMax = "1.0"))
	float PathFollowStrength = 1.f;

	/** Largest sideways bend (degrees) of each joint against the one in front of it, before the wave is added. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Path Follow", meta = (ClampMin = "0.0", ClampMax = "45.0"))
	float PathFollowMaxYawDeg = 14.f;

	/** Largest up/down bend (degrees) of each joint against the one in front of it, before the wave is added. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Path Follow", meta = (ClampMin = "0.0", ClampMax = "45.0"))
	float PathFollowMaxPitchDeg = 10.f;

	/** Distance (cm) between the points of the head's trail. Smaller = finer path, more points (about 22 m of trail / spacing). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Path Follow", meta = (ClampMin = "10.0"))
	float PathFollowSampleSpacing = 40.f;

	/** Length (cm) of the last segment, J4_Tail to the tail tip (no bone there). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Path Follow", meta = (ClampMin = "0.0"))
	float PathFollowTailLength = 457.f;

	/** How quickly the bend angles follow the path (higher = faster). 0 = at once. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Path Follow", meta = (ClampMin = "0.0"))
	float PathFollowInterpSpeed = 12.f;

protected:

	virtual void BeginPlay() override;

	/**
	 * Replaces the base death (AMyCharBase: whole-mesh physics at once): stops the movement and the rotor,
	 * then the Control Rig ragdoll or, with bUseMeshRagdollFallback, the base's physics asset ragdoll.
	 */
	virtual void MulticastHandleDeath_Implementation() override;

	/** Blueprint hook on every machine when the death runs (sounds, FX). */
	UFUNCTION(BlueprintImplementableEvent, Category = "Burrower", meta = (DisplayName = "On Burrower Died"))
	void BP_OnBurrowerDied();


	// -------------------------------------------------------------------------
	// Components
	// -------------------------------------------------------------------------

	/**
	 * The rotor's cutting volume. Attached to the mesh (no bone) at the rotor's centre, mesh (977.9, 0, 180.5):
	 * the server doesn't refresh bones it doesn't render, and the Rotor bone's axes come from Blender. Alive,
	 * the rig keeps the rotor at that spot (J0_Head doesn't wave), so only its spin differs, and the disc is
	 * round. Its extent is RotorHalfSize + RotorBoxPadding (set in OnConstruction); move it in the Blueprint
	 * viewport if the rotor moves. No collision of its own: the server queries the tiles with its transform.
	 */
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Burrower|Rotor")
	TObjectPtr<UBoxComponent> RotorBox;


	// -------------------------------------------------------------------------
	// Follow (server)
	// -------------------------------------------------------------------------

	/** The player followed. Set by the server (UBurrowerSpawnSubsystem), replicated for Blueprints and UI. */
	UPROPERTY(Replicated, VisibleInstanceOnly, BlueprintReadOnly, Category = "Burrower|Follow")
	TObjectPtr<APawn> TargetPlayer;

	/** Cruising speed (cm/s) near the target. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Follow", meta = (ClampMin = "0.0"))
	float FollowSpeed = 1400.f;

	/** Speed (cm/s) once the target is CatchUpFullDistance or more away. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Follow", meta = (ClampMin = "0.0"))
	float CatchUpSpeed = 3200.f;

	/** Beyond this distance (cm) from the goal the speed starts rising toward CatchUpSpeed. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Follow", meta = (ClampMin = "0.0"))
	float CatchUpStartDistance = 3000.f;

	/** At this distance (cm) and beyond it flies at CatchUpSpeed. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Follow", meta = (ClampMin = "0.0"))
	float CatchUpFullDistance = 8000.f;

	/** Fastest turn (degrees per second), yaw and pitch each. Lower = wider, smoother curves. The body turns about the head, so the tail swings fast. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Follow", meta = (ClampMin = "1.0"))
	float TurnRate = 40.f;

	/** Steepest climb or dive (degrees). The whole 20 m body tilts with it. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Follow", meta = (ClampMin = "0.0", ClampMax = "80.0"))
	float MaxPitch = 25.f;

	/**
	 * It stops pushing forward when the front of the blades (RotorHalfSize, without the padding) is this close (cm)
	 * to the goal. 0: the padded box reaches past the goal, so a player who stands still loses their tile.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Follow", meta = (ClampMin = "0.0"))
	float StopDistance = 0.f;

	/** It starts slowing down when the front of the blades is this far (cm) from the goal (full speed beyond). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Follow", meta = (ClampMin = "0.0"))
	float SlowdownDistance = 1500.f;

	/**
	 * Goal height (cm) relative to the target's actor location. Negative = below the player's feet, so
	 * the rotor cuts the tiles they run on. The head (actor location) aims here; the rotor is at its height.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Follow")
	float FollowHeightOffset = -150.f;

	/** > 0: the goal is this far (cm) behind the target (against its velocity or facing) instead of on it. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Follow", meta = (ClampMin = "0.0"))
	float KeepBehindDistance = 0.f;

	/** Placed in a level (not spawned by UBurrowerSpawnSubsystem): follow the nearest living player. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Follow")
	bool bAutoTargetNearestPlayer = true;


	// -------------------------------------------------------------------------
	// Orbit (server): near the target it circles instead of chasing
	// -------------------------------------------------------------------------

	/**
	 * Circle the target once close. Player: around him, level with the chase goal (his location + FollowHeightOffset),
	 * so the rotor cuts a ring of tiles round him. Ship (the target drives it, or rides it as pilot, gunner or on deck):
	 * a wider circle round the hull. Off: the chase only, exactly as before (no ship speeds either).
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Orbit")
	bool bOrbitEnabled = true;

	/** Radius (cm) of the circle round a player (the path the head flies). Keep it above the turn radius v / TurnRate. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Orbit", meta = (ClampMin = "100.0"))
	float OrbitRadiusPlayer = 2500.f;

	/**
	 * It starts circling when its horizontal distance to the centre is under radius + this (cm); round a ship also
	 * earlier, at radius + its closing speed x 1.5 s when that is more. It stops (chases again) beyond radius + twice
	 * this (at least 1.15 x radius, and this much beyond the capture distance), and never while it is still within
	 * this of the closest it came since it started circling; round a ship, while it falls away from the centre, that
	 * hold reaches at most radius + 3 x this.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Orbit", meta = (ClampMin = "0.0"))
	float OrbitCaptureMargin = 800.f;

	/** It steers at the point of the circle this far (degrees) ahead of where it is round the centre. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Orbit", meta = (ClampMin = "1.0", ClampMax = "80.0"))
	float OrbitLeadAngleDeg = 30.f;

	/**
	 * Speed (cm/s) along the circle (relative to the ship round a ship). Capped by OrbitTurnSpeedFraction; round a
	 * moving ship it is picked from the ship's speed so the world velocity never passes near zero (less than this for
	 * a ship at about 7 to 21 m/s round the default 43.5 m ship circle).
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Orbit", meta = (ClampMin = "100.0"))
	float OrbitSpeed = 1400.f;

	/** The circling speed is at most this x TurnRate (rad/s) x radius, so the turn the circle needs stays within TurnRate. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Orbit", meta = (ClampMin = "0.1", ClampMax = "1.0"))
	float OrbitTurnSpeedFraction = 0.9f;

	/** Ship circle radius = the hull's flat half diagonal (its local bounds, about 28.5 m) + this (cm). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Orbit", meta = (ClampMin = "0.0"))
	float ShipOrbitMargin = 1500.f;

	/** Ship circle height (cm) relative to the hull's bounds centre. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Orbit")
	float ShipOrbitHeightOffset = 0.f;

	/**
	 * Most speed (cm/s) added for a moving ship: round it the speed is the size of the ship's velocity plus the circling
	 * velocity, at most FollowSpeed + this; chasing it (in the ship's frame), the size of the ship's velocity plus the
	 * catch-up speed toward the circle, at most CatchUpSpeed + this. A ship faster than that (boost) leaves it behind
	 * until it slows down.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Orbit", meta = (ClampMin = "0.0"))
	float ShipChaseSpeed = 6000.f;

	/** CharacterMovement MaxAcceleration (cm/s2) while the target is a ship (it never lowers it); the Blueprint's value otherwise. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Orbit", meta = (ClampMin = "0.0"))
	float ShipChaseAcceleration = 8000.f;

	/** Server, for tests and debugging: 0 chasing (or no target), 1 circling the player, 2 circling a ship. */
	UPROPERTY(VisibleInstanceOnly, BlueprintReadOnly, Transient, Category = "Burrower|Orbit")
	uint8 OrbitMode = 0;

	/** Server: centre of the current circle, at its height (also while chasing: the circle it would fly). */
	UPROPERTY(VisibleInstanceOnly, BlueprintReadOnly, Transient, Category = "Burrower|Orbit")
	FVector OrbitCentre = FVector::ZeroVector;

	/** Server: radius (cm) of the current circle (also while chasing), 0 with no target. */
	UPROPERTY(VisibleInstanceOnly, BlueprintReadOnly, Transient, Category = "Burrower|Orbit")
	float OrbitRadius = 0.f;

	/** Server: +1 the angle round the centre grows (as yaw does: clockwise seen from above), -1 the other way, 0 not circling. */
	UPROPERTY(VisibleInstanceOnly, BlueprintReadOnly, Transient, Category = "Burrower|Orbit")
	int32 OrbitDirection = 0;


	// -------------------------------------------------------------------------
	// Rotor box (server)
	// -------------------------------------------------------------------------

	/** Half size of the rotor in mesh space (cm): half its depth along X, its radius in Y and Z. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Rotor")
	FVector RotorHalfSize = FVector(27.9, 105.8, 105.8);

	/** Added to RotorHalfSize on every side (cm), so tiles go a little before the blades reach them. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Rotor", meta = (ClampMin = "0.0"))
	float RotorBoxPadding = 50.f;

	/** Seconds between the server's tile checks. 0 = every frame. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Rotor", meta = (ClampMin = "0.0"))
	float RotorCheckInterval = 0.05f;

	/**
	 * Stretch the box back over the distance moved since the last check, so a fast rotor can't jump over a tile,
	 * and forward over the distance it moves before the next one, so tiles go when the padded box reaches them.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Rotor")
	bool bSweepRotorBox = true;

	/** Cut the tiles of top platforms. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Rotor")
	bool bCutTopPlatforms = true;

	/** Cut the tiles of bottom platforms (BP_MyHexPlatformBottom). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Rotor")
	bool bCutBottomPlatforms = true;


	// -------------------------------------------------------------------------
	// Bridges (server)
	// -------------------------------------------------------------------------

	/**
	 * A bridge (AMyHexBridge) any part of the body touches collapses whole (AMyHexBridge::CollapseWholeFrom, from the
	 * touch point). The body = the physics asset's capsules at the current bone transforms, plus the swept rotor box.
	 * The bridge = any of its pieces: first its collision (the wooden deck cubes, the stone bridge's walk colliders) by
	 * an engine overlap query, then every PCG piece, colliding or not (AMyHexBridge::FindGeometricTouch: the stone
	 * bridge's visible spans, edge stones and rock layers), of the live bridges whose pieces' bounds meet the body's.
	 * While a live bridge is within reach of the body, the server refreshes the mesh's bones (UpdateBridgePoseRefresh),
	 * so the capsules sit where the bent body is.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Bridges")
	bool bCollapseBridgesOnTouch = true;

	/** Seconds between the server's bridge checks. 0 = every frame. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Bridges", meta = (ClampMin = "0.0"))
	float BridgeCheckInterval = 0.1f;

	/** Added to every capsule's radius and to the rotor box on every side (cm) for the bridge check. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Bridges", meta = (ClampMin = "0.0"))
	float BridgeTouchPadding = 50.f;

	/**
	 * Server, for tests: milliseconds (FPlatformTime) the last bridge check took, both passes (overlap queries and
	 * geometric), the pose test and the debug draw included, the collapses it starts (CollapseWholeFrom) not.
	 */
	UPROPERTY(Transient, VisibleInstanceOnly, BlueprintReadOnly, Category = "Burrower|Bridges")
	float BridgeCheckLastMs = 0.f;

	/** Server, for tests: the longest BridgeCheckLastMs so far. */
	UPROPERTY(Transient, VisibleInstanceOnly, BlueprintReadOnly, Category = "Burrower|Bridges")
	float BridgeCheckMaxMs = 0.f;

	/** Server, for tests: bridge checks run so far. */
	UPROPERTY(Transient, VisibleInstanceOnly, BlueprintReadOnly, Category = "Burrower|Bridges")
	int32 BridgeCheckCount = 0;

	/**
	 * Server, for tests: the circling refresh's RefreshBoneTransforms (UpdateBridgePoseRefresh) after which the bone
	 * revision moved, so the physics asset bodies were put on the new pose.
	 */
	UPROPERTY(VisibleInstanceOnly, Transient, BlueprintReadOnly, Category = "Burrower|Bridges")
	int32 CirclePoseRefreshCount = 0;

	/**
	 * Server, for tests: of CirclePoseRefreshCount, the ones that needed a second RefreshBoneTransforms: the first only
	 * finished the mesh's own pending update task (an unrendered AlwaysTickPose mesh that ticked before the actor this
	 * frame), which doesn't evaluate.
	 */
	UPROPERTY(VisibleInstanceOnly, Transient, BlueprintReadOnly, Category = "Burrower|Bridges")
	int32 CirclePoseRefreshRetryCount = 0;

	/** Server, for tests: circling refreshes after which the bone revision still hadn't moved, the second call included. */
	UPROPERTY(VisibleInstanceOnly, Transient, BlueprintReadOnly, Category = "Burrower|Bridges")
	int32 CirclePoseRefreshStaleCount = 0;


	// -------------------------------------------------------------------------
	// GAS
	// -------------------------------------------------------------------------

	/** Unset: the GameMode's DA_MyEnemyCharacterClassInfo effect for CharacterClass (as the other enemies get). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Burrower|GAS")
	TSubclassOf<UGameplayEffect> PrimaryAttributesEffect;

	/** Unset: DA_MyEnemyCharacterClassInfo->SecondaryAttributesEffect. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Burrower|GAS")
	TSubclassOf<UGameplayEffect> SecondaryAttributesEffect;

	/** Unset: DA_MyEnemyCharacterClassInfo->VitalAttributesEffect. Applied last (fills Health up to MaxHealth). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Burrower|GAS")
	TSubclassOf<UGameplayEffect> VitalAttributesEffect;


	// -------------------------------------------------------------------------
	// Death
	// -------------------------------------------------------------------------

	/**
	 * On: the physics asset ragdolls in C++ (AMyCharBase's death). Off: the Control Rig ragdolls (the mesh
	 * stays kinematic). Turn it off once CR_Burrower's ragdoll works; both at once fight over the bones.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Death")
	bool bUseMeshRagdollFallback = true;

	/** Hide the health bar when it dies. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Death")
	bool bHideHealthBarOnDeath = true;

	/** The ragdoll starts with the velocity it flew at (both ragdolls: every body, on its first simulated frame). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Death")
	bool bInheritVelocityOnDeath = true;

	/** Multiplies the inherited velocity (not the turn). */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Death", meta = (ClampMin = "0.0", UIMax = "2.0"))
	float DeathVelocityScale = 1.f;

	/** The ragdoll also keeps turning as it turned at death (each body gets the turn's share, Omega x offset), so a corpse that dies mid-turn keeps curving. */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Death")
	bool bInheritTurnOnDeath = true;

	/**
	 * Set on the server at death, for clients that get the actor after the death multicast was sent
	 * (they run the same local death in OnRep / BeginPlay).
	 */
	UPROPERTY(ReplicatedUsing = OnRep_BurrowerDead)
	bool bBurrowerDead = false;

	UFUNCTION()
	void OnRep_BurrowerDead();


	// -------------------------------------------------------------------------
	// Server cost
	// -------------------------------------------------------------------------

	/**
	 * The server refreshes the bones every frame even when it doesn't render the Burrower, so its
	 * physics asset hit bodies follow the body wave there too. Costs the full rig evaluation per frame.
	 * Off: every frame only while the bridge check needs the real pose (a live bridge within reach of the body), and
	 * about 10 times a second while it circles a player or a ship with the mesh at AlwaysTickPose
	 * (UpdateBridgePoseRefresh), so the server's hit bodies stay on the bent body there; elsewhere (chasing far from
	 * bridges) they keep the last refreshed pose.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "Burrower|Mesh")
	bool bRefreshBonesOnServer = false;

private:

	/** Server: Primary -> Secondary -> Vital at CharacterLevel. */
	void InitializeBurrowerAttributes();

	/** Every machine, once: from the death multicast or, for a late joiner, bBurrowerDead. */
	void HandleBurrowerDeath();

	/** Every machine, every tick while alive: the last moving velocity and the turn rates the corpse would inherit. */
	void SampleDeathMotion();

	/** Every machine, at death, before the movement stops: DeathVelocity and DeathAngularVelocity. */
	void CaptureDeathMotion();

	/** Mesh ragdoll fallback, right after the bodies start simulating: each one gets DeathVelocity plus the turn's share. */
	void ApplyDeathMotionToMeshBodies();

	/** RotorBox extent from RotorHalfSize + RotorBoxPadding. */
	void ApplyRotorBoxExtent();

	/** Server, every tick: steering and speed toward the target, or round it (Orbit). */
	void UpdateFollow(float DeltaTime);

	/**
	 * Server: the circle for Target this update. Ship (OutMode 2) when UAirshipSubsystem::FindShipCarrying(Target) is a
	 * living ship that is driven (a pilot, or Target is the ship and has a controller) or that Target rides: the hull's
	 * local bounds centre (+ ShipOrbitHeightOffset), its flat half diagonal + ShipOrbitMargin (both GetShipHullCircle),
	 * the hull's velocity.
	 * None (0) when Target is a ship that isn't (no pilot or controller, dead, no hull): chase only, never the player
	 * circle inside the hull. Else player (1): Target + FollowHeightOffset, OrbitRadiusPlayer.
	 */
	void ResolveOrbitCircle(const APawn* Target, uint8& OutMode, FVector& OutCentre, double& OutRadius, FVector& OutCentreVelocity) const;

	/** Server: no circle (no target, or orbit off). */
	void ResetOrbit();

	/** Server: yaw and pitch each turn toward Goal at TurnRate at most (pitch clamped to MaxPitch); sets and returns the heading. */
	FRotator SteerToward(const FVector& Goal, float DeltaTime);

	/** Server: collapses the tiles the rotor box touches. */
	void CheckRotorTiles(float DeltaTime);

	/**
	 * Server: collapses (whole) every bridge the body capsules or the rotor box touch: the bridges' collision (overlap
	 * queries), then every piece of the live bridges near the body (AMyHexBridge::FindGeometricTouch). Times itself
	 * (BridgeCheckLastMs / MaxMs / Count).
	 */
	void CheckBridgeTouch();

	/**
	 * Server, once: BridgeTouchCapsules from the capsules of the physics asset's colliding bodies (Collision Response
	 * Disabled ones, the Control Rig's hose bodies, are skipped; fallback: PA_Burrower's numbers), and BridgeBodyLength.
	 */
	void BuildBridgeTouchShapes();

	/**
	 * Server, every tick while alive: the mesh refreshes its bones (VisibilityBasedAnimTickOption
	 * AlwaysTickPoseAndRefreshBones) while the bridge check is on and a live bridge's pieces are within reach
	 * (IsLiveBridgeNear), and for BridgePoseHoldTime after; then the option it had at the switch on. Nothing with
	 * bRefreshBonesOnServer or a Blueprint option that refreshes anyway, nor while someone else's option holds the mesh:
	 * set to refreshing while the switch is off, or changed while it is on (the switch then lets go without putting
	 * anything back and yields until the hold would have run out, bBridgePoseYielded). With the switch off and not
	 * yielded, while it circles (OrbitMode != 0) and the mesh is AlwaysTickPose (the one option left here that keeps
	 * updating the anim graph unrendered), it also refreshes the bones itself (RefreshBoneTransforms, a second time
	 * when the first only finished the mesh's pending update task) once they haven't moved for 0.1 s, so the server's
	 * physics asset hit bodies follow the bent body; the option isn't touched (CirclePoseRefresh*Count).
	 */
	void UpdateBridgePoseRefresh(float DeltaTime);

	/**
	 * Server: the refresh on (remembers the mesh's option, BridgePoseSavedTickOption, and the bone revision) or off (that
	 * option back while the mesh still has the switch's AlwaysTickPoseAndRefreshBones; else theirs stays).
	 */
	void SetBridgePoseRefresh(bool bOn);

	/**
	 * Server: a live bridge's pieces (AMyHexBridge::GetPiecesBounds) are within BridgeBodyLength + BridgeTouchPadding
	 * + the distance flown in one bridge check and BridgePoseLeadTime of the head.
	 */
	bool IsLiveBridgeNear(float DeltaTime);

	/**
	 * Server, each bridge check: the bones are where the body is. False just after the refresh was switched on, until
	 * the mesh has refreshed them (the bone revision moved), at most BridgePoseMaxWaitTime; and while the switch yielded
	 * to someone else's option, unless the bones moved on since the last check (a listen host rendering it). The check
	 * then skips the capsules (the rotor box doesn't depend on the bones). With the refresh off otherwise, the bones
	 * refresh anyway or no live bridge has been within reach for BridgePoseHoldTime, so the pose is used as it is.
	 */
	bool IsBridgePoseUsable();

	/** Server: nearest living player pawn, or null. */
	APawn* FindNearestLivingPlayer() const;

	bool bTargetManagedBySpawner = false;

	float RotorCheckTimer = 0.f;
	float AutoTargetTimer = 0.f;

	/** Rotor box centre at the last check (for bSweepRotorBox). */
	FVector LastRotorBoxCentre = FVector::ZeroVector;
	bool bHasLastRotorBoxCentre = false;

	/** The target the current circle is for (a new target leaves the circle). */
	TWeakObjectPtr<APawn> OrbitTarget;

	/**
	 * While circling: the closest (cm, flat) it came to the centre since it started, at least radius +
	 * OrbitCaptureMargin. It doesn't leave the circle while it is within OrbitCaptureMargin of this; while it falls away
	 * from the centre this hold reaches at most radius + 3 x OrbitCaptureMargin.
	 */
	double OrbitHoldDistance = 0.0;

	/** Chasing a ship: the way it will go round (+1 / -1 as OrbitDirection), so the tangent point it aims at; 0 none yet. */
	int32 ShipChaseSide = 0;

	/** CharacterMovement MaxAcceleration as the Blueprint set it, read on the first follow update (ship mode raises it). */
	float BaseMaxAcceleration = 0.f;
	bool bHasBaseMaxAcceleration = false;

	/** One body capsule for the bridge check. Its axis is its local Z. */
	struct FBridgeTouchCapsule
	{
		/** Mesh bone it moves with; INDEX_NONE: Local is in component space. */
		int32 BoneIndex = INDEX_NONE;

		/** The capsule's frame relative to the bone (component space without a bone). */
		FTransform Local = FTransform::Identity;

		/** The bone's reference pose in component space, used while the mesh has no pose. */
		FTransform RefPoseBone = FTransform::Identity;

		float Radius = 0.f;

		/** Half the cylinder part (without the end caps). */
		float HalfCore = 0.f;
	};

	TArray<FBridgeTouchCapsule> BridgeTouchCapsules;
	bool bBridgeTouchShapesBuilt = false;

	float BridgeCheckTimer = 0.f;

	/** Rotor box centre at the last bridge check (the box is stretched back over the distance moved since). */
	FVector LastBridgeRotorCentre = FVector::ZeroVector;
	bool bHasLastBridgeRotorCentre = false;

	/**
	 * Unscaled diagonal (cm) of the box round the whole body in the reference pose (capsules + rotor box, mesh space,
	 * about 21.4 m): no part of the body, bent or not, is farther than this from the head.
	 */
	double BridgeBodyLength = 0.0;

	/**
	 * The mesh's VisibilityBasedAnimTickOption (EVisibilityBasedAnimTickOption) as the Blueprint set it, read once in
	 * BeginPlay (server). Only for the switch's log: what the switch decides on is the mesh's option at the time.
	 * bHasBridgeBaseAnimTickOption: that BeginPlay ran on the server.
	 */
	uint8 BridgeBaseAnimTickOption = 0;
	bool bHasBridgeBaseAnimTickOption = false;

	/** The mesh's VisibilityBasedAnimTickOption just before the last switch on, which the switch off puts back. */
	uint8 BridgePoseSavedTickOption = 0;

	/** The bridge check switched the bone refresh on (SetBridgePoseRefresh). */
	bool bBridgePoseRefreshOn = false;

	/**
	 * Someone else changed the mesh's option while the switch was on: it let go without putting anything back, and
	 * doesn't switch on again until the refresh would have gone off (BridgePoseHoldTimer at 0).
	 */
	bool bBridgePoseYielded = false;

	/** While yielded: the mesh's bone revision at the last pose test (IsBridgePoseUsable). */
	uint32 BridgePoseYieldRevision = 0;

	/** Since the switch on, the mesh has refreshed the bones (or the wait ran out). */
	bool bBridgePoseFresh = false;

	/** Warned once that a switched-on refresh never came. */
	bool bWarnedBridgePoseStale = false;

	/** Mesh GetBoneTransformRevisionNumber and world time at the switch on. */
	uint32 BridgePoseRevisionAtSwitch = 0;
	double BridgePoseSwitchTime = 0.0;

	/** Counts down from BridgePoseHoldTime once the refresh is no longer wanted; off at 0 (a yield ends there too). */
	float BridgePoseHoldTimer = 0.f;

	/** The circling refresh (UpdateBridgePoseRefresh): the mesh's bone revision at the last update, and how long (s) it hasn't moved. */
	uint32 CirclePoseRevision = 0;
	float CirclePoseIdleTime = 0.f;

	/** Logged once that the circling refresh is skipped: the mesh's option doesn't update its anim graph while unrendered. */
	bool bLoggedCirclePoseSkip = false;

	/** Warned once that a circling refresh left the bone revision where it was. */
	bool bWarnedCirclePoseStale = false;

	/** GetLiveBridges' result, kept for its allocation (reset after each use: no pointer is kept between ticks). */
	TArray<class AMyHexBridge*> LiveBridgesScratch;

	/** Captured at death (GetDeathVelocity / GetDeathAngularVelocity). */
	FVector DeathVelocity = FVector::ZeroVector;
	FVector DeathAngularVelocity = FVector::ZeroVector;

	/** Last velocity above a crawl, for a client whose replicated velocity is already 0 when the death arrives. */
	FVector LastMovingVelocity = FVector::ZeroVector;

	/** World time when LastMovingVelocity was last refreshed (it expires after MovingVelocityHoldTime). */
	double LastMovingVelocityTime = 0.0;

	/** Smoothed actor turn rates (degrees per second): yaw increasing, and pitch increasing (nose up). */
	double TurnYawRateDeg = 0.0;
	double TurnPitchRateDeg = 0.0;

	/** Actor rotation and world time at the last turn-rate sample. */
	FRotator LastTurnSampleRotation = FRotator::ZeroRotator;
	double LastTurnSampleTime = 0.0;
	bool bHasTurnSample = false;
};
