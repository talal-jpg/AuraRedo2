// Beam splash: carries one splash (its centre, radius and the enemies it hit) to every machine and plays its cue there.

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
 */
UCLASS(NotBlueprintable, NotPlaceable, Transient)
class AURA_API AMyBeamSplashCueRelay : public AActor
{
	GENERATED_BODY()

public:
	AMyBeamSplashCueRelay();

	/**
	 * Server: plays InCueTag for a splash on every machine. InCenter is where the splash starts (the first enemy hit),
	 * InTargets the points the arcs go to (the enemies the splash hit). Null when the cue is empty or the spawn failed.
	 */
	static AMyBeamSplashCueRelay* PlaySplashCue(UWorld& World, AActor* InInstigator, const FGameplayTag& InCueTag, const FVector& InCenter, float InRadius,
		TConstArrayView<FVector> InTargets);

	const FVector& GetSplashCenter() const { return Center; }
	float GetSplashRadius() const { return Radius; }

	/** The points the splash's arcs go to, closest to the centre first. */
	TConstArrayView<FVector_NetQuantize> GetArcTargets() const { return ArcTargets; }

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

	/** Who fired the splash (the cue's instigator and effect causer). */
	UPROPERTY(Replicated, VisibleInstanceOnly, BlueprintReadOnly, Category = "Beam Splash", meta = (AllowPrivateAccess = "true"))
	TObjectPtr<AActor> CueInstigator;
};
