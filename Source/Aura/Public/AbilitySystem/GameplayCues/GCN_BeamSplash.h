// Beam splash cue (GameplayCue.BeamSplash): arcs from the first enemy the beam hit to every enemy the splash hit, and the zone sphere.

#pragma once

#include "CoreMinimal.h"
#include "GameplayCueNotify_Static.h"
#include "GCN_BeamSplash.generated.h"

class AMyBeamSplashSphere;
class UMaterialInterface;
class UNiagaraSystem;

/**
 * GA_Beam's splash, played on every machine (GC_BeamSplash in /Game/Level/GAS/GameplayCues is its asset). Location is
 * the splash centre, which is the first enemy the beam hit, and RawMagnitude the splash radius: a low opacity sphere
 * of that radius shows the zone there. When the cue's target is an AMyBeamSplashCueRelay (how GA_Beam plays it), one
 * ArcSystem runs from the centre to each enemy the splash hit. Executed any other way, only the zone shows.
 * A relay in chain mode (GA_GunShoot's bounce, RawMagnitude 0 so no zone) gets one arc per jump instead: from the centre
 * (the shot's hit) to the first target, then from each target to the next, started one after the other over
 * ArcSpreadTime.
 */
UCLASS(Blueprintable, meta = (DisplayName = "Beam Splash Cue"))
class AURA_API UGCN_BeamSplash : public UGameplayCueNotify_Static
{
	GENERATED_BODY()

public:
	UGCN_BeamSplash();

	virtual bool OnExecute_Implementation(AActor* MyTarget, const FGameplayCueParameters& Parameters) const override;

	//----------------------------------------------------------------------//
	// Arcs: from the first enemy hit to each enemy around it
	//----------------------------------------------------------------------//

	/** A beam system with a start and an end (NS_BeamSplashArc). Empty: no arcs. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Arcs")
	TObjectPtr<UNiagaraSystem> ArcSystem;

	/** The system's user vector for where an arc starts (the first enemy hit). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Arcs")
	FName ArcStartParameter = TEXT("Beam Start");

	/** The system's user vector for where an arc ends (an enemy the splash hit). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Arcs")
	FName ArcEndParameter = TEXT("Beam End");

	/**
	 * On: ArcStartParameter is given relative to the arc's system, which is spawned at the start, so it is 0,0,0
	 * (NS_ElectricBeam's Beam Start: GC_Beam sets it to 0,0,0 too). Off: a world position.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Arcs")
	bool bArcStartIsRelative = true;

	/**
	 * On: ArcEndParameter is given relative to the arc's system (the end minus the start). Off: a world position
	 * (NS_ElectricBeam's Beam End, as GC_Beam sets it).
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Arcs")
	bool bArcEndIsRelative = false;

	/** Seconds an arc runs before it is told to stop (its particles then finish). 0: the system must end by itself. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Arcs", meta = (ClampMin = "0", ForceUnits = "s"))
	float ArcLifetime = 0.5f;

	/** The arcs start one after the other over this many seconds, closest enemy first (a chain: in jump order), like chain lightning. 0: all at once. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Arcs", meta = (ClampMin = "0", ForceUnits = "s"))
	float ArcSpreadTime = 0.12f;

	//----------------------------------------------------------------------//
	// Zone: the splash radius as a low opacity sphere
	//----------------------------------------------------------------------//

	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Zone")
	bool bShowZone = true;

	/** The sphere actor (its mesh, default material and parameter names). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Zone", meta = (EditCondition = "bShowZone"))
	TSubclassOf<AMyBeamSplashSphere> ZoneSphereClass;

	/** Translucent material with the sphere class's Color and Opacity parameters (M_BeamSplashZone). Empty: the class's default. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Zone", meta = (EditCondition = "bShowZone"))
	TObjectPtr<UMaterialInterface> ZoneMaterial;

	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Zone", meta = (EditCondition = "bShowZone"))
	FLinearColor ZoneColor = FLinearColor(0.35f, 0.75f, 1.f);

	/** Opacity of the sphere (the material may brighten its rim on top of it). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Zone", meta = (EditCondition = "bShowZone", ClampMin = "0", ClampMax = "1"))
	float ZoneOpacity = 0.15f;

	/** Seconds to grow from nothing to the splash radius. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Zone", meta = (EditCondition = "bShowZone", ClampMin = "0", ForceUnits = "s"))
	float ZoneGrowTime = 0.12f;

	/** Seconds at full opacity once grown. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Zone", meta = (EditCondition = "bShowZone", ClampMin = "0", ForceUnits = "s"))
	float ZoneHoldTime = 0.25f;

	/** Seconds to fade out. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Beam Splash|Zone", meta = (EditCondition = "bShowZone", ClampMin = "0", ForceUnits = "s"))
	float ZoneFadeTime = 0.5f;

private:
	/** Spawns one arc from Start to End (stopped after ArcLifetime). */
	void SpawnArc(UWorld& World, const FVector& Start, const FVector& End) const;
};
