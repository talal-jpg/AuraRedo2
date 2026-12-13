// Beam splash and gun bounce: carries one splash (its centre, radius and the enemies it hit) or one bounce chain to every
// machine and plays its cue there.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "GameplayTagContainer.h"
#include "Engine/NetSerialization.h"
#include "MyBeamSplashCueRelay.generated.h"

/**
 * A short lived replicated actor that plays a beam splash's gameplay cue on every machine. A cue's parameters hold
 * one location, and the enemies a splash hits are often sentinels, which only the server knows about, so one cue
 * execution per enemy would be needed; unreliable multicasts past a couple per net update are dropped. The server
 * spawns one relay per splash instead (PlaySplashCue); its initial replication brings the centre, the radius and the
 * enemies' positions, and each machine (the server too unless it is dedicated) executes CueTag locally on the relay:
 * Location = the splash centre (the first enemy hit), RawMagnitude = the radius, the relay as the cue's target
 * (GetArcTargets). Destroyed after a couple of seconds.
 * GA_GunShoot's bounce uses it in chain mode (IsChain): Center is the shot's hit, ArcTargets the enemies it jumped to in
 * order, so the arcs go from the centre to the first and then from each to the next; Radius 0 (no zone).
 */
UCLASS(NotBlueprintable, NotPlaceable, Transient)
class AURA_API AMyBeamSplashCueRelay : public AActor
{
	GENERATED_BODY()

public:
	AMyBeamSplashCueRelay();

	/**
	 * Server: plays InCueTag for a splash on every machine. InCenter is where the splash starts (the first enemy hit),
	 * InTargets the points the arcs go to (the enemies the splash hit). bInChain: a bounce chain instead, InTargets in
	 * jump order (see IsChain). Null when the cue is empty or the spawn failed.
	 */
	static AMyBeamSplashCueRelay* PlaySplashCue(UWorld& World, AActor* InInstigator, const FGameplayTag& InCueTag, const FVector& InCenter, float InRadius,
		TConstArrayView<FVector> InTargets, bool bInChain = false);

	const FVector& GetSplashCenter() const { return Center; }
	float GetSplashRadius() const { return Radius; }

	/** The points the splash's arcs go to, closest to the centre first; for a chain, in jump order. */
	TConstArrayView<FVector_NetQuantize> GetArcTargets() const { return ArcTargets; }

	/** A bounce chain: the arcs go from the centre to the first target, then from each target to the next (not all from the centre). */
	bool IsChain() const { return bChain; }

	virtual void GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const override;

protected:
	virtual void BeginPlay() override;

private:
	UPROPERTY(Replicated, VisibleInstanceOnly, BlueprintReadOnly, Category = "Beam Splash", meta = (AllowPrivateAccess = "true"))
	FGameplayTag CueTag;

	UPROPERTY(Replicated, VisibleInstanceOnly, BlueprintReadOnly, Category = "Beam Splash", meta = (AllowPrivateAccess = "true"))
	FVector_NetQuantize Center;

	UPROPERTY(Replicated, VisibleInstanceOnly, BlueprintReadOnly, Category = "Beam Splash", meta = (AllowPrivateAccess = "true"))
	float Radius = 0.f;

	UPROPERTY(Replicated, VisibleInstanceOnly, BlueprintReadOnly, Category = "Beam Splash", meta = (AllowPrivateAccess = "true"))
	TArray<FVector_NetQuantize> ArcTargets;

	/** The targets are a bounce chain (IsChain). */
	UPROPERTY(Replicated, VisibleInstanceOnly, BlueprintReadOnly, Category = "Beam Splash", meta = (AllowPrivateAccess = "true"))
	bool bChain = false;

	/** Who fired the splash (the cue's instigator and effect causer). */
	UPROPERTY(Replicated, VisibleInstanceOnly, BlueprintReadOnly, Category = "Beam Splash", meta = (AllowPrivateAccess = "true"))
	TObjectPtr<AActor> CueInstigator;
};
