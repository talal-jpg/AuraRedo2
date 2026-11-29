// Beam splash: a see-through sphere showing a splash zone, where the splash lands and at the crosshair while charging.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "MyBeamSplashSphere.generated.h"

class UMaterialInstanceDynamic;
class UMaterialInterface;
class UStaticMeshComponent;

/** What a following sphere does this frame (AMyBeamSplashSphere::Follow). */
enum class EMyBeamSplashSphereFollow : uint8
{
	Show,
	Hide,
	Destroy,
};

/**
 * Local only, never replicated: a low opacity sphere of a given radius, the engine's sphere mesh with no collision and
 * no shadow. UGCN_BeamSplash plays one where a beam's splash lands (grows, holds, fades, then destroys itself);
 * UGA_Beam keeps one at the shooter's crosshair while the beam charges (Follow). The material is read through the
 * vector parameter ColorParameter and the scalar parameter OpacityParameter (M_BeamSplashZone).
 */
UCLASS(Blueprintable, NotPlaceable)
class AURA_API AMyBeamSplashSphere : public AActor
{
	GENERATED_BODY()

public:
	AMyBeamSplashSphere();

	/**
	 * Spawns a sphere at Location on this machine only. Material: null keeps the class's DefaultMaterial. Color and
	 * Opacity go to the material's parameters; the sphere starts at radius 0. Null when no material is set (the mesh's
	 * own material is opaque: no sphere rather than a solid ball).
	 */
	static AMyBeamSplashSphere* SpawnSphere(UWorld& World, TSubclassOf<AMyBeamSplashSphere> SphereClass, const FVector& Location,
		UMaterialInterface* Material, const FLinearColor& Color, float Opacity);

	/** Grows from radius 0 to Radius over GrowTime, stays HoldTime, fades out over FadeTime, then destroys itself. */
	void PlayZone(float Radius, float GrowTime, float HoldTime, float FadeTime);

	/**
	 * Each frame InFollow gives the centre and the radius, and whether to show the sphere, hide it or destroy it. The
	 * sphere stays until destroyed. It runs in the actor's tick (TG_PostUpdateWork, when no Mass phase runs), and once
	 * right away from here.
	 */
	void Follow(TFunction<EMyBeamSplashSphereFollow(FVector& OutCenter, float& OutRadius)>&& InFollow);

	/** Radius in cm (the mesh is scaled to it; 0 hides the sphere). */
	void SetRadius(float Radius);

	/** Multiplies the opacity given at spawn (1 = as spawned). */
	void SetOpacityScale(float Scale);

	/** Radius shown now in cm (0 while hidden). */
	UFUNCTION(BlueprintPure, Category = "Splash Sphere")
	float GetRadius() const { return CurrentRadius; }

	/** Opacity now (the spawn opacity times the fade). */
	UFUNCTION(BlueprintPure, Category = "Splash Sphere")
	float GetOpacity() const { return CurrentOpacity; }

	/** True for a sphere that follows something (the charge preview), false for a zone. */
	UFUNCTION(BlueprintPure, Category = "Splash Sphere")
	bool IsFollowing() const { return bool(FollowFunction); }

	virtual void Tick(float DeltaSeconds) override;

protected:
	UPROPERTY(VisibleAnywhere, Category = "Splash Sphere")
	TObjectPtr<UStaticMeshComponent> Sphere;

	/** The look when no material is given at spawn: a translucent material with ColorParameter and OpacityParameter (M_BeamSplashZone). */
	UPROPERTY(EditDefaultsOnly, Category = "Splash Sphere")
	TObjectPtr<UMaterialInterface> DefaultMaterial;

	UPROPERTY(EditDefaultsOnly, Category = "Splash Sphere")
	FName ColorParameter = TEXT("Color");

	UPROPERTY(EditDefaultsOnly, Category = "Splash Sphere")
	FName OpacityParameter = TEXT("Opacity");

private:
	UPROPERTY(Transient)
	TObjectPtr<UMaterialInstanceDynamic> MaterialInstance;

	TFunction<EMyBeamSplashSphereFollow(FVector&, float&)> FollowFunction;

	/** Radius of the mesh at scale 1 (50 for the engine's sphere). */
	float MeshRadius = 50.f;

	float BaseOpacity = 0.15f;
	float CurrentRadius = 0.f;
	float CurrentOpacity = 0.f;

	bool bZone = false;
	float ZoneRadius = 0.f;
	float ZoneGrowTime = 0.f;
	float ZoneHoldTime = 0.f;
	float ZoneFadeTime = 0.f;
	float ZoneAge = 0.f;
};
