// Mech Sentinel Swarm - what the server sends to clients for each sentinel (MassReplication fast array item).

#pragma once

#include "CoreMinimal.h"
#include "Engine/NetSerialization.h"
#include "MassClientBubbleHandler.h"
#include "MassReplicationTypes.h"
#include "MechSentinelReplicatedAgent.generated.h"

struct FMechSentinelAttackFragment;
struct FMechSentinelAttributesFragment;
struct FMechSentinelStateFragment;

/**
 * Compact per-sentinel snapshot (~20 bytes on the wire: position ~8, velocity ~6, rotation 3, the rest 1 byte each).
 * Clients do not simulate: they ease toward Position extrapolated with Velocity (PredictPosition), and flash when a
 * serial changes. The server sends movement only when that extrapolation drifts too far (UMechSentinelReplicator).
 */
USTRUCT()
struct FMechSentinelReplicatedData
{
	GENERATED_BODY()

	/**
	 * Clients extrapolate a sample along its Velocity for at most this long (s), then hold it. The server predicts the
	 * same (PredictPosition) and sends a new sample once the prediction is off by more than its tolerance, so this can be
	 * long: a sentinel flying straight needs few updates.
	 */
	static constexpr float MaxExtrapolationTime = 1.f;

	/** World position, 1 cm precision (clients ease toward it; the movement tolerance is tens of cm). */
	UPROPERTY(Transient)
	FVector_NetQuantize Position{ ForceInitToZero };

	/** Velocity (cm/s), integer precision. Used for client extrapolation. */
	UPROPERTY(Transient)
	FVector_NetQuantize Velocity{ ForceInitToZero };

	/** Rotation axes compressed to 8 bits (FRotator::CompressAxisToByte, 1.4 degrees). Roll carries the banking. */
	UPROPERTY(Transient)
	uint8 Yaw = 0;

	UPROPERTY(Transient)
	uint8 Pitch = 0;

	UPROPERTY(Transient)
	uint8 Roll = 0;

	/** EMechSentinelState. */
	UPROPERTY(Transient)
	uint8 State = 0;

	/** Health fraction * 255 (health bar / damage look on the material). */
	UPROPERTY(Transient)
	uint8 HealthByte = 255;

	/** Incremented by the server on each damaging hit / attack. A change triggers the flash / glow on clients. */
	UPROPERTY(Transient)
	uint8 HitSerial = 0;

	UPROPERTY(Transient)
	uint8 AttackSerial = 0;

	/** Active self-buffs (FMechSentinelStateFragment::BuffMask). A level, not an event: clients apply it on every update. */
	UPROPERTY(Transient)
	uint8 BuffMask = 0;

	static FMechSentinelReplicatedData FromEntity(const FTransform& Transform, const FVector& InVelocity, const FMechSentinelStateFragment& StateFragment,
		const FMechSentinelAttributesFragment& Attributes, const FMechSentinelAttackFragment& Attack);

	void SetRotation(const FQuat& Rotation);
	FQuat GetRotation() const;

	/** Where a client shows this sample SecondsSinceSample after receiving it (before easing). */
	FVector PredictPosition(float SecondsSinceSample) const;

	/**
	 * Server (dead reckoning): whether a client that got Sent SecondsSinceSent ago now shows this sentinel more than
	 * MaxPositionError (cm) or MaxRotationError (degrees) away from this snapshot.
	 */
	bool DriftsFrom(const FMechSentinelReplicatedData& Sent, float SecondsSinceSent, float MaxPositionError, float MaxRotationError) const;

	/** Anything a client would notice (with small movement tolerances). */
	bool DiffersFrom(const FMechSentinelReplicatedData& Other) const;

	/** State / health / hit / attack / buff changes: sent right away, not throttled by the LOD update interval. */
	bool HasDiscreteChange(const FMechSentinelReplicatedData& Other) const;
};

/** The replicated agent: MassReplication base (NetID + template ID) + the sentinel snapshot. */
USTRUCT()
struct FReplicatedMechSentinelAgent : public FReplicatedAgentBase
{
	GENERATED_BODY()

	UPROPERTY(Transient)
	FMechSentinelReplicatedData Data;
};

/** Fast array item. Mark it dirty through the bubble handler whenever Agent changes. */
USTRUCT()
struct FMechSentinelFastArrayItem : public FMassFastArrayItemBase
{
	GENERATED_BODY()

	FMechSentinelFastArrayItem() = default;
	FMechSentinelFastArrayItem(const FReplicatedMechSentinelAgent& InAgent, const FMassReplicatedAgentHandle InHandle)
		: FMassFastArrayItemBase(InHandle)
		, Agent(InAgent)
	{
	}

	/** Required by TClientBubbleHandlerBase / UMassReplicatorBase::CalculateClientReplication. */
	typedef FReplicatedMechSentinelAgent FReplicatedAgentType;

	UPROPERTY()
	FReplicatedMechSentinelAgent Agent;
};
