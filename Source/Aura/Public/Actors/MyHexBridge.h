// Fill out your copyright notice in the Description page of Project Settings.

#pragma once

#include "CoreMinimal.h"
#include "Engine/NetSerialization.h"
#include "GameFramework/Actor.h"
#include "MyHexBridge.generated.h"

class AMyHexPlatform;
class UGeometryCollection;
class UInstancedStaticMeshComponent;
class UPCGComponent;
class USplineComponent;
class UStaticMesh;

/** What happens to a bridge's PCG pieces when an end tile collapses. */
UENUM(BlueprintType)
enum class EMyHexBridgeCollapseMode : uint8
{
	/** The bridge disappears at once. */
	None,

	/** Each piece is swapped for its Geometry Collection (BreakableMeshes); a piece without one falls whole. */
	GeometryCollections,

	/** Each piece is swapped for a static mesh that simulates physics. */
	PhysicsMeshes,
};

/** One end of a bridge: the edge tile it starts from and the point on that tile's open side. */
USTRUCT(BlueprintType)
struct FMyHexBridgeEnd
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "Hex Bridge")
	TObjectPtr<AMyHexPlatform> Platform = nullptr;

	/** Hex coordinate (Q, R, S) of the edge tile on that platform. */
	UPROPERTY(BlueprintReadOnly, Category = "Hex Bridge")
	FIntVector Tile = FIntVector::ZeroValue;

	/** World-space middle of the tile's open side, at walking-surface height. */
	UPROPERTY(BlueprintReadOnly, Category = "Hex Bridge")
	FVector Location = FVector::ZeroVector;
};

/** Both ends, replicated together so a client always gets a matching pair. */
USTRUCT(BlueprintType)
struct FMyHexBridgeEnds
{
	GENERATED_BODY()

	UPROPERTY(BlueprintReadOnly, Category = "Hex Bridge")
	FMyHexBridgeEnd Start;

	UPROPERTY(BlueprintReadOnly, Category = "Hex Bridge")
	FMyHexBridgeEnd End;

	/**
	 * World-space spline tangents at Start and End (UE convention: the derivative with respect to the
	 * input key between the two points). Both zero = a straight bridge.
	 */
	UPROPERTY()
	FVector StartTangent = FVector::ZeroVector;

	UPROPERTY()
	FVector EndTangent = FVector::ZeroVector;
};

DECLARE_DYNAMIC_MULTICAST_DELEGATE_ThreeParams(
	FOnHexBridgeEndTileCollapsedSignature,
	AMyHexBridge*, Bridge,
	AMyHexPlatform*, Platform,
	FIntVector, Tile
);

/**
 * A bridge between two edge tiles of two AMyHexPlatforms.
 *
 * Spawned by UMyHexBridgeSubsystem on the server and replicated. Its spline runs from one tile's
 * open side to the other's, and its PCG component builds the bridge from that spline on every
 * machine (PCG output is not replicated).
 *
 * The bridge listens to both platforms. When either end tile collapses (activates), on any machine,
 * HandleEndTileCollapsed runs and OnEndTileCollapsed broadcasts.
 *
 * With a CollapseMode, the collapse then runs from that end to the other on every machine: each PCG
 * instance (walk colliders included) is removed when the front reaches it and, near the local
 * player, is replaced by falling debris. The server destroys the bridge once the front is through.
 *
 * CollapseWholeFrom (server, e.g. the Burrower touching the bridge) runs the same collapse with the
 * front starting at a point of the deck and spreading both ways.
 */
UCLASS(Blueprintable)
class AURA_API AMyHexBridge : public AActor
{
	GENERATED_BODY()

public:

	AMyHexBridge();

	/** Server only, between SpawnActorDeferred and FinishSpawning. Zero tangents = straight. */
	void InitBridge(const FMyHexBridgeEnd& InStart, const FMyHexBridgeEnd& InEnd, const FVector& InStartTangent = FVector::ZeroVector, const FVector& InEndTangent = FVector::ZeroVector, bool bInIsBottomBridge = false);

	UFUNCTION(BlueprintPure, Category = "Hex Bridge")
	const FMyHexBridgeEnds& GetEnds() const { return Ends; }

	/** True once either end tile has collapsed, or the whole bridge has (CollapseWholeFrom): the bridge is on its way out. */
	UFUNCTION(BlueprintPure, Category = "Hex Bridge")
	bool HasEndTileCollapsed() const { return bEndTileCollapsed; }

	/**
	 * Server: the whole bridge collapses now, the front starting at the deck point nearest WorldPoint
	 * and spreading both ways (the Burrower touched it there). Runs on every machine
	 * (MulticastCollapseWholeFrom; a late joiner gets bWholeCollapse), with debris near the local
	 * player, and the server destroys the bridge once the front is through, as when an end tile falls.
	 * Does nothing once a collapse has started or while the bridge is being destroyed. The planner never
	 * builds a new bridge on its two end edges (UMyHexBridgeSubsystem::NotifyBridgeCollapsing).
	 */
	UFUNCTION(BlueprintCallable, BlueprintAuthorityOnly, Category = "Hex Bridge")
	void CollapseWholeFrom(FVector WorldPoint);

	/** True once a collapse has started (an end tile fell, or CollapseWholeFrom), also after it has finished. */
	UFUNCTION(BlueprintPure, Category = "Hex Bridge")
	bool IsCollapsingOrCollapsed() const;

	/**
	 * Server and clients: every bridge of World that exists, is not being destroyed and is not IsCollapsingOrCollapsed.
	 * Read from UMyHexBridgeSubsystem's list of bridge actors (BeginPlay / EndPlay keep it, on every machine), so no
	 * actor iterator. Out is reset first (Reset: keep one array to reuse its allocation).
	 */
	static void GetLiveBridges(const UWorld* World, TArray<AMyHexBridge*>& Out);

	/**
	 * World box of all the pieces, colliding or not (the stone bridge's rock layers reach ~18 m below its deck):
	 * GetComponentsBoundingBox(true) plus every ISM's instance boxes plus the parts of the actors attached to the bridge
	 * (FindGeometricTouch says which). Cached when the graph has generated (OnGraphGenerated), and cached again here
	 * when a component has since been attached to or detached from the bridge's root (RefreshPiecesIfAttachChanged).
	 * Invalid (IsValid false) before, when the generation was cancelled or aborted, and on a client that joined after
	 * the bridge started collapsing (no PCG there). Not shrunk while the bridge collapses (it is out of GetLiveBridges
	 * then). The box is where the pieces were at the cache: the bridge and the parts attached to it are assumed
	 * static, so a part that moves later (an attached actor that swings, slides or simulates) is not followed. Only an
	 * attach-count change on the root caches again.
	 */
	const FBox& GetPiecesBounds() const;

	/**
	 * Exact test of capsules and one box against EVERY piece of the bridge:
	 * - every instance of every ISM the graph spawned, visible or not, with collision or without (deck, walk colliders,
	 *   rock layers, edge stones, snow, torch sticks): its static mesh's bounds box through the instance's world
	 *   transform;
	 * - the parts of the actors attached to the bridge (the graph's spawned actors, as StartCollapse gathers them:
	 *   GetPieceActors), and of their child actor components' actors. A part is a mesh component drawn in game, or any
	 *   primitive with physics collision; a trigger (query only), a hidden helper mesh, an effect or a spline is not, and
	 *   lights and sounds are no primitives. So the torch fire actor (a point light) has none. An instanced part goes
	 *   per instance as above, any other is its own bounds (CalcBounds at identity) through the component's transform
	 *   now.
	 * Each piece is an oriented box.
	 *
	 * Capsules: segment CapsuleStart[i] - CapsuleEnd[i] in world space, radius CapsuleRadius[i] (the caller pads it); the
	 * shortest of the three arrays sets the count. The box: at BoxToWorld's location and rotation (its scale is
	 * ignored) with half size BoxHalfExtent (world cm, sign ignored), as AMyHexPlatform::ActivateTilesInWorldBox takes
	 * it; a zero BoxHalfExtent = no box.
	 *
	 * Rejects first by PiecesBounds, then by each ISM's bounds, then per instance by its box against the query bounds
	 * (GetInstancesOverlappingBox's test, inline), then exactly: segment to box distance <= radius, and box against
	 * box by separating axes. The other attached parts (a handful) go straight to the exact test. Returns true on the
	 * first touch, OutTouchPoint = the point of that piece nearest the capsule's axis (or nearest the box's centre).
	 * Game thread, no heap allocation up to 16 capsules (unless a late attach makes it cache the pieces again). Works
	 * on any machine that generated the graph; the pieces are tested as they are now (a collapse removes them, a
	 * destroyed attached actor is skipped). Attached parts are assumed static, though: the exact test reads each ISM's
	 * and part's transform now, but the gates before it (PiecesBounds, and each ISM's Bounds) are from the cache, so
	 * a part that has moved away from its cached place can be rejected there. Only an attach-count change on the root
	 * caches again (RefreshPiecesIfAttachChanged). Nothing attached to today's bridges moves.
	 */
	bool FindGeometricTouch(TConstArrayView<FVector> CapsuleStart, TConstArrayView<FVector> CapsuleEnd, TConstArrayView<float> CapsuleRadius, const FTransform& BoxToWorld, const FVector& BoxHalfExtent, FVector& OutTouchPoint) const;

	/** Fires once, on every machine, when the first of the two end tiles collapses. */
	UPROPERTY(BlueprintAssignable, Category = "Hex Bridge")
	FOnHexBridgeEndTileCollapsedSignature OnEndTileCollapsed;

	/**
	 * Both end platforms are on the lower chain (HexLower). Set by UMyHexBridgeSubsystem at spawn and
	 * replicated with the first update, so every machine has it in BeginPlay. Never changes.
	 */
	UPROPERTY(Replicated, VisibleInstanceOnly, BlueprintReadOnly, Category = "Hex Bridge")
	bool bIsBottomBridge = false;

	/**
	 * Testing (console Aura.CollapseBridges): runs the collapse on this machine only, with debris,
	 * from the end nearer Near, as if that end tile had collapsed.
	 */
	void DebugCollapse(const FVector& Near);

protected:

	virtual void BeginPlay() override;

	virtual void EndPlay(const EEndPlayReason::Type EndPlayReason) override;

	/** Only ticks while a collapse is running. */
	virtual void Tick(float DeltaSeconds) override;

	virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

	/**
	 * Runs once, on every machine, when the first end tile collapses. The default destroys the
	 * bridge on the server after DestroyDelay (when bDestroyWhenEndTileCollapses is set).
	 * Override in Blueprint to play an effect; call the parent to keep the destroy.
	 */
	UFUNCTION(BlueprintNativeEvent, Category = "Hex Bridge")
	void HandleEndTileCollapsed(AMyHexPlatform* Platform, FIntVector Tile);

	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Hex Bridge")
	TObjectPtr<USplineComponent> BridgeSpline;

	/** Set its graph in a Blueprint child. Generation is started from BeginPlay, not on load. */
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "Hex Bridge")
	TObjectPtr<UPCGComponent> PCGComponent;

	/** Run the PCG graph in BeginPlay, once the spline has its points. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Hex Bridge")
	bool bGenerateOnBeginPlay = true;

	/**
	 * A top bridge (not bIsBottomBridge) dips like a rope bridge: its middle sits this fraction of the
	 * distance between its ends below the planned deck. 0 = no dip. Bottom bridges never dip.
	 * The planner's slope and clearance checks don't include the dip.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge", meta = (ClampMin = "0.0"))
	float SagRatio = 0.1143f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Hex Bridge")
	bool bDestroyWhenEndTileCollapses = true;

	/**
	 * Seconds between the end tile collapsing and the server destroying the bridge. With a
	 * CollapseMode, counted from when the collapse has reached the far end instead.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Hex Bridge", meta = (ClampMin = "0.0", EditCondition = "bDestroyWhenEndTileCollapses"))
	float DestroyDelay = 0.f;

	/** How the pieces go when an end tile collapses. None = the bridge just disappears. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse")
	EMyHexBridgeCollapseMode CollapseMode = EMyHexBridgeCollapseMode::PhysicsMeshes;

	/** GeometryCollections mode: the Geometry Collection each PCG mesh breaks into. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse", meta = (EditCondition = "CollapseMode == EMyHexBridgeCollapseMode::GeometryCollections"))
	TMap<TObjectPtr<UStaticMesh>, TObjectPtr<UGeometryCollection>> BreakableMeshes;

	/** How fast the collapse travels along the bridge from the end whose tile broke, in cm/s. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse", meta = (ClampMin = "1.0"))
	float CollapseSpeed = 1500.f;

	/** Up to this many seconds of random delay per piece, so pieces at the same distance don't all go together. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse", meta = (ClampMin = "0.0"))
	float CollapseJitter = 0.15f;

	/** Debris (Geometry Collections and physics meshes) is removed this many seconds after it starts falling. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse", meta = (ClampMin = "0.0"))
	float DebrisLifeSpan = 8.f;

	/** Starting velocity of each piece of debris; each also gets a random sideways spread of up to half its size. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse")
	FVector DebrisVelocity = FVector(0.f, 0.f, -100.f);

	/** Physics meshes start spinning at up to this many degrees per second around each axis. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse", meta = (ClampMin = "0.0"))
	float DebrisMaxSpin = 90.f;

	/** Geometry Collections break into their fragments this many seconds after they start falling (< 0 = never). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse")
	float CrumbleDelay = 0.25f;

	/** No debris when the bridge is further than this (horizontally) from the local player: pieces just vanish. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse", meta = (ClampMin = "0.0"))
	float DebrisMaxDistance = 5000.f;

	/**
	 * Pieces more than this far (cm) below the bridge spline spawn no debris: they just vanish when the
	 * front reaches them. For the deep rock layers under the stone bridges. 0 = every depth.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse", meta = (ClampMin = "0.0"))
	float DebrisMaxDepth = 0.f;

	/** Pieces smaller than this (bounds radius, cm, scaled) spawn no debris. 0 = every size. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse", meta = (ClampMin = "0.0"))
	float DebrisMinRadius = 0.f;

	/**
	 * Most debris pieces (Geometry Collections or physics meshes) one collapse spawns, spread evenly
	 * along the bridge; the other pieces just vanish. 0 = no limit.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse", meta = (ClampMin = "0"))
	int32 MaxDebrisPieces = 0;

	/** Debris casts dynamic shadows. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Collapse")
	bool bDebrisCastShadow = false;

	/**
	 * Desired Max Draw Distance (cm) put on every ISM the graph spawns, once it has generated: the
	 * bridge is not drawn when its pieces' bounds are further away. 0 = always drawn.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Hex Bridge|Optimization", meta = (ClampMin = "0.0"))
	float MaxDrawDistance = 0.f;

private:

	UPROPERTY(ReplicatedUsing = OnRep_Ends)
	FMyHexBridgeEnds Ends;

	UFUNCTION()
	void OnRep_Ends();

	/**
	 * CollapseWholeFrom ran on the server. Replicated (not InitialOnly) for a client that joins while
	 * the bridge is coming down, or that missed the multicast: it then skips the PCG or runs the collapse.
	 */
	UPROPERTY(ReplicatedUsing = OnRep_WholeCollapse, VisibleInstanceOnly, Category = "Hex Bridge|Collapse")
	bool bWholeCollapse = false;

	/** Where the whole collapse started (CollapseWholeFrom's point, rounded to the cm the net quantization keeps). */
	UPROPERTY(Replicated, VisibleInstanceOnly, Category = "Hex Bridge|Collapse")
	FVector_NetQuantize WholeCollapseOrigin = FVector::ZeroVector;

	UFUNCTION()
	void OnRep_WholeCollapse();

	/** Runs RunWholeCollapse on the server and every client. */
	UFUNCTION(NetMulticast, Reliable)
	void MulticastCollapseWholeFrom(FVector_NetQuantize WorldPoint);

	/**
	 * Every machine, once (the multicast and OnRep_WholeCollapse can both reach a client): the
	 * collapse from Origin, both ways. Nothing when an end tile already brought the bridge down here.
	 */
	void RunWholeCollapse(const FVector& Origin);

	/** Puts the spline on the two end points, with the custom tangents when there are any and the dip of a top bridge. */
	void ApplyEnds();

	/**
	 * (Re)binds to both platforms' tile-activated delegates. Safe to call more than once: on a client
	 * a platform reference can arrive after the bridge, and OnRep_Ends runs again when it resolves.
	 */
	void BindToPlatforms();

	void OnPlatformTileActivated(AMyHexPlatform* Platform, const FIntVector& Tile);

	/** Server. An end platform was destroyed (culled) or streamed out: the bridge goes with it. */
	UFUNCTION()
	void HandleEndPlatformEndPlay(AActor* Actor, EEndPlayReason::Type EndPlayReason);

	void NotifyEndTileCollapsed(AMyHexPlatform* Platform, const FIntVector& Tile);

	/**
	 * Sets bEndTileCollapsed. On the server also tells UMyHexBridgeSubsystem, so no new bridge is ever
	 * built on this one's two end edges.
	 */
	void MarkCollapsed();

	/** The collapse (CollapseMode) on this machine, or with None the server's destroy. Both triggers end here. */
	void CollapseOrDestroy(bool bWithDebris);

	/**
	 * A collapse has started on this machine: an end tile fell, or the whole bridge went (CollapseWholeFrom).
	 * The bridge is on its way out (no PCG on a late BeginPlay, the walkway to it stays).
	 */
	bool bEndTileCollapsed = false;

	/** The end tile went down while this machine watched. False on a late join: the pieces just vanish. */
	bool bEndTileCollapseSeen = true;

	/** The end the collapse starts from (the tile that broke first) is Ends.Start. */
	bool bCollapseFromStart = true;

	/**
	 * A whole collapse: the front starts at the deck point nearest CollapseFrontPoint and spreads both
	 * ways, instead of at the bCollapseFromStart end.
	 */
	bool bCollapseFromPoint = false;

	FVector CollapseFrontPoint = FVector::ZeroVector;

	/** RunWholeCollapse has run on this machine. */
	bool bWholeCollapseRun = false;

	// ---- Collapse (every machine) ----

	/** One PCG instance or attached actor, in the order the collapse reaches it. */
	struct FCollapsePiece
	{
		/** Seconds after the collapse starts. */
		float Time = 0.f;

		/** Into CollapseISMs, or INDEX_NONE for an attached actor. */
		int32 Owner = INDEX_NONE;

		/** Current instance index in its ISM. */
		int32 Instance = INDEX_NONE;

		FTransform WorldTransform;

		TWeakObjectPtr<AActor> Actor;

		/** Spawns debris when the front reaches it (DebrisMaxDepth, DebrisMinRadius, MaxDebrisPieces). */
		bool bDebris = true;
	};

	struct FCollapseISM
	{
		TWeakObjectPtr<UInstancedStaticMeshComponent> ISM;

		/** Piece at each current instance index, kept in step with the ISM's remove-at-swap. */
		TArray<int32> PieceAtInstance;

		/** Spawn debris for its instances (a visible mesh, near the local player). */
		bool bDebris = false;

		UGeometryCollection* Collection = nullptr;
	};

	/**
	 * Starts the front at the bCollapseFromStart end, or at CollapseFrontPoint (bCollapseFromPoint).
	 * bWithDebris false = pieces just vanish.
	 */
	void StartCollapse(bool bWithDebris);

	/** Removes every piece the front has reached by CollapseElapsed. */
	void AdvanceCollapse();

	void FinishCollapse();

	void SpawnDebris(const FCollapseISM& Entry, const FTransform& WorldTransform);

	void SpawnDebrisCollection(UGeometryCollection* Collection, const FTransform& WorldTransform, const FVector& Velocity);

	void SpawnDebrisMesh(UInstancedStaticMeshComponent* Source, const FTransform& WorldTransform, const FVector& Velocity);

	/** True if any point of the bridge is within DebrisMaxDistance of the local player. */
	bool IsNearLocalPlayer() const;

	/** PCGComponent finished: caches the pieces (CachePieces), applies MaxDrawDistance to the ISMs it spawned. */
	void OnGraphGenerated(UPCGComponent* InComponent);

	/**
	 * The actors attached to the bridge that are its pieces: the ones the graph spawned (torches; PCG's Spawn Actor
	 * attaches them to the root while the graph runs, so they are there by OnGraphGenerated). AActor::GetAttachedActors:
	 * the actors attached to any of the bridge's components (not their own attachments), that are valid and not
	 * replicated (PCG output is local; a replicated actor attached to the bridge is someone else's). StartCollapse
	 * removes these, CachePieces takes their parts.
	 */
	void GetPieceActors(TArray<AActor*>& Out) const;

	/**
	 * Fills PieceISMs, PieceParts and PiecesBounds from the ISMs the graph spawned and the parts of GetPieceActors
	 * (FindGeometricTouch says which count), and remembers PiecesAttachCount. Const: the pieces are a cache, which the
	 * const queries rebuild (RefreshPiecesIfAttachChanged).
	 */
	void CachePieces() const;

	/**
	 * GetPiecesBounds and FindGeometricTouch: CachePieces again when the number of components attached to the root
	 * (the graph's ISMs and the attached actors' roots) is not PiecesAttachCount, so an actor attached after the graph
	 * finished counts (a Blueprint's own On Graph Generated and post-generate functions run after OnGraphGenerated), and
	 * one detached no longer does. Nothing before the first cache, while the graph is generating (an editor refresh:
	 * OnGraphGenerated caches again at the end) or once a collapse has started. One compare otherwise. A detach and an
	 * attach between two queries, or a component added to an attached actor later, go unseen; so does an actor attached
	 * late to another bridge component (GetPieceActors gathers it at the next cache, but only the root's count triggers
	 * one; nothing attaches there). A part that moves doesn't trigger one either: the cache assumes static parts.
	 */
	void RefreshPiecesIfAttachChanged() const;

	/** One ISM the graph spawned, or one of an attached actor, for FindGeometricTouch. */
	struct FPieceISM
	{
		TWeakObjectPtr<UInstancedStaticMeshComponent> ISM;

		/**
		 * World box of its instances when the pieces were cached, from the instance matrices (what the ISM's own
		 * Bounds sum, but never behind them). Instances only go after that, so it stays a bound while the ISM stays
		 * where it was; an attached actor's ISM is assumed static (one that moves is not re-cached).
		 */
		FBox Bounds = FBox(ForceInit);
	};

	/** One part of an attached actor that is not an ISM (those are in PieceISMs), for FindGeometricTouch. */
	struct FPiecePart
	{
		TWeakObjectPtr<UPrimitiveComponent> Component;

		/** Its own bounds in its own space (CalcBounds at identity; for a static mesh, the mesh's), when cached. */
		FBox LocalBox = FBox(ForceInit);
	};

	// The piece cache (CachePieces), mutable so that the const queries can rebuild it after a late attach. Its boxes
	// (PiecesBounds, FPieceISM::Bounds) are from cache time: the bridge and its attached parts are assumed static, and
	// only an attach-count change on the root caches them again

	mutable TArray<FPieceISM> PieceISMs;

	mutable TArray<FPiecePart> PieceParts;

	/** See GetPiecesBounds. */
	mutable FBox PiecesBounds = FBox(ForceInit);

	/** Components attached to the root when the pieces were cached; INDEX_NONE = not cached yet (no generation finished). */
	mutable int32 PiecesAttachCount = INDEX_NONE;

	TArray<FCollapsePiece> CollapsePieces;

	/** CollapsePieces indices sorted by Time; CollapseCursor = next to go. */
	TArray<int32> CollapseOrder;

	int32 CollapseCursor = 0;

	TArray<FCollapseISM> CollapseISMs;

	float CollapseElapsed = 0.f;

	bool bCollapsing = false;

	/** Holds the physics mesh debris, so it outlives the bridge. Spawned on first use. */
	TWeakObjectPtr<AActor> DebrisHolder;
};
