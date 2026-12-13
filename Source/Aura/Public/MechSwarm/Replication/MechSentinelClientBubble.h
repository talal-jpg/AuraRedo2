// Mech Sentinel Swarm - MassReplication client bubble (one per connected client, owned by its PlayerController).
//
// Server: UMechSentinelReplicator adds / updates / removes agents in each client's bubble.
// Client: the fast array callbacks spawn, update and destroy the matching client-side Mass entities.

#pragma once

#include "CoreMinimal.h"
#include "MassClientBubbleHandler.h"
#include "MassClientBubbleInfoBase.h"
#include "Serialization/BitWriter.h"
#include "MassEntityView.h"
#include "MechSwarm/Replication/MechSentinelReplicatedAgent.h"
#include "MechSentinelClientBubble.generated.h"

class FMechSentinelClientBubbleHandler : public TClientBubbleHandlerBase<FMechSentinelFastArrayItem>
{
public:
	typedef TClientBubbleHandlerBase<FMechSentinelFastArrayItem> Super;

#if UE_REPLICATION_COMPILE_SERVER_CODE
	/** Server: stores NewData in the agent and marks it dirty when a client would notice the difference. Returns true when marked. */
	bool SetAgentData(FMassReplicatedAgentHandle Handle, const FMechSentinelReplicatedData& NewData);

	/** Server: bits the fast array wrote for this client (legacy replication), for mech.Swarm.NetBudgetLog. */
	int64 BitsWritten = 0;
#endif // UE_REPLICATION_COMPILE_SERVER_CODE

protected:
#if UE_REPLICATION_COMPILE_CLIENT_CODE
	virtual void PreReplicatedRemove(const TArrayView<int32> RemovedIndices, int32 FinalSize) override;
	virtual void PostReplicatedAdd(const TArrayView<int32> AddedIndices, int32 FinalSize) override;
	virtual void PostReplicatedChange(const TArrayView<int32> ChangedIndices, int32 FinalSize) override;

	/** Keeps only agents whose entity template exists on this client (builds missing templates first). */
	void FilterSpawnableAgents(const TArrayView<int32> Indices, TArray<int32>& OutSpawnable) const;

	/** Writes a replicated snapshot into the client entity. bJustSpawned snaps the transform and suppresses flashes. */
	void ApplyToEntity(const FMassEntityView& EntityView, const FReplicatedMechSentinelAgent& Agent, bool bJustSpawned) const;
#endif // UE_REPLICATION_COMPILE_CLIENT_CODE
};

/** The replicated fast array of sentinel agents of one client. */
USTRUCT()
struct FMechSentinelClientBubbleSerializer : public FMassClientBubbleSerializerBase
{
	GENERATED_BODY()

	FMechSentinelClientBubbleSerializer()
	{
		Bubble.Initialize(Sentinels, *this);
		// Per-property delta for changed items (legacy replication, net.SupportFastArrayDelta): an item whose sentinel only
		// moved sends its position, velocity and rotation, not its NetID, template ID and state bytes again. Asked for
		// here so it does not depend on the engine's default.
		SetDeltaSerializationEnabled(true);
	}

	bool NetDeltaSerialize(FNetDeltaSerializeInfo& DeltaParams)
	{
#if UE_REPLICATION_COMPILE_SERVER_CODE
		const int64 BitsBefore = DeltaParams.Writer ? DeltaParams.Writer->GetNumBits() : 0;
#endif
		const bool bResult = FFastArraySerializer::FastArrayDeltaSerialize<FMechSentinelFastArrayItem, FMechSentinelClientBubbleSerializer>(Sentinels, DeltaParams, *this);
#if UE_REPLICATION_COMPILE_SERVER_CODE
		if (DeltaParams.Writer)
		{
			Bubble.BitsWritten += FMath::Max<int64>(0, DeltaParams.Writer->GetNumBits() - BitsBefore);
		}
#endif
		return bResult;
	}

	FMechSentinelClientBubbleHandler Bubble;

protected:
	/** Free-list on the server (indices are agent handles). Order differs on clients; the NetID is what matches. */
	UPROPERTY(Transient)
	TArray<FMechSentinelFastArrayItem> Sentinels;
};

template<>
struct TStructOpsTypeTraits<FMechSentinelClientBubbleSerializer> : public TStructOpsTypeTraitsBase2<FMechSentinelClientBubbleSerializer>
{
	enum
	{
		WithNetDeltaSerializer = true,
		WithCopy = false,
	};
};

/**
 * The bubble info actor that carries the sentinel fast array to one client. Registered by UMechSentinelSwarmSubsystem
 * and referenced by the engine "Replication" trait (Params -> Bubble Info Class) of the sentinel entity config.
 */
UCLASS()
class AURA_API AMechSentinelClientBubbleInfo : public AMassClientBubbleInfoBase
{
	GENERATED_BODY()

public:
	AMechSentinelClientBubbleInfo(const FObjectInitializer& ObjectInitializer);

	FMechSentinelClientBubbleSerializer& GetSentinelSerializer() { return SentinelSerializer; }

	/** Skips a stale client copy kept through a seamless travel (its serializer's world is gone). */
	virtual void Tick(float DeltaTime) override;

	/**
	 * Server: how much UMechSentinelReplicator stretches this client's movement update intervals this frame (1 = the
	 * Replication trait's UpdateInterval). Above 1 when the sentinels in this bubble want more bytes per second than their
	 * share of the client's net speed (mech.Swarm.NetBudgetFraction). The first call of a frame turns the previous frame's
	 * demand into the scale; later calls of the same frame return it.
	 *
	 * Without it a big swarm saturated the client connection (100 KB/s by default): the bubble then waited until the
	 * connection had room again and went out as one burst of every sentinel, so clients saw them move about once a second.
	 */
	float GetMovementIntervalScale(uint64 FrameNumber);

	/** Server: one sentinel of this bubble wants a movement update every UpdateInterval seconds (this frame). */
	void AddMovementDemand(float UpdateInterval);

	/** Server: a sentinel was added to this bubble or its snapshot changed (measures the real bytes per update). */
	void NoteUpdateMarked() { ++UpdatesMarked; }

protected:
	virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

	UPROPERTY(Replicated, Transient)
	FMechSentinelClientBubbleSerializer SentinelSerializer;

private:
	/** Server: the frame the movement budget is on, its summed demand (updates per second) and the scale it uses. */
	uint64 MovementFrame = 0;
	float MovementDemand = 0.f;
	float MovementIntervalScale = 1.f;

	/** Server: one-second measurement window (real time): updates marked, and the bubble's bits written at its start. */
	double WindowStartTime = -1.0;
	int32 UpdatesMarked = 0;
	int64 WindowStartBits = 0;
};
