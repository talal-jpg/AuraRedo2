// Beam splash: a see-through sphere showing a splash zone, where the splash lands and at the crosshair while charging.

#include "AbilitySystem/GameplayCues/MyBeamSplashSphere.h"

#include "Components/StaticMeshComponent.h"
#include "Engine/CollisionProfile.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Materials/MaterialInterface.h"
#include "UObject/ConstructorHelpers.h"

AMyBeamSplashSphere::AMyBeamSplashSphere()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.bStartWithTickEnabled = false;
	// Outside the Mass phases: the charge preview's follow function reads the sentinels (Mass entities) each frame
	PrimaryActorTick.TickGroup = TG_PostUpdateWork;
	bReplicates = false;
	SetCanBeDamaged(false);

	Sphere = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Sphere"));
	RootComponent = Sphere;
	Sphere->SetCollisionProfileName(UCollisionProfile::NoCollision_ProfileName);
	Sphere->SetGenerateOverlapEvents(false);
	Sphere->SetCanEverAffectNavigation(false);
	Sphere->SetCastShadow(false);
	Sphere->bReceivesDecals = false;
	Sphere->SetMobility(EComponentMobility::Movable);

	static ConstructorHelpers::FObjectFinder<UStaticMesh> SphereMesh(TEXT("/Engine/BasicShapes/Sphere.Sphere"));
	if (SphereMesh.Succeeded())
	{
		Sphere->SetStaticMesh(SphereMesh.Object);
	}

	// A hard reference, so the material is cooked and loaded with the class (the charge preview has no asset of its own)
	static ConstructorHelpers::FObjectFinder<UMaterialInterface> ZoneMaterial(TEXT("/Game/Level/GAS/GameplayAbilities/GA_Beam/Niagara/SplashBeam/M_BeamSplashZone.M_BeamSplashZone"));
	if (ZoneMaterial.Succeeded())
	{
		DefaultMaterial = ZoneMaterial.Object;
	}
}

AMyBeamSplashSphere* AMyBeamSplashSphere::SpawnSphere(UWorld& World, TSubclassOf<AMyBeamSplashSphere> SphereClass, const FVector& Location,
	UMaterialInterface* Material, const FLinearColor& Color, float Opacity)
{
	if (!SphereClass)
	{
		SphereClass = StaticClass();
	}
	if (!Material)
	{
		Material = SphereClass->GetDefaultObject<AMyBeamSplashSphere>()->DefaultMaterial;
	}
	if (!Material)
	{
		static bool bWarned = false;
		if (!bWarned)
		{
			bWarned = true;
			UE_LOG(LogTemp, Warning, TEXT("%s: no material for the splash sphere (M_BeamSplashZone missing?), not shown."), *SphereClass->GetName());
		}
		return nullptr;
	}
	FActorSpawnParameters SpawnParameters;
	SpawnParameters.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	SpawnParameters.ObjectFlags |= RF_Transient;
	AMyBeamSplashSphere* SphereActor = World.SpawnActor<AMyBeamSplashSphere>(SphereClass, Location, FRotator::ZeroRotator, SpawnParameters);
	if (!SphereActor)
	{
		return nullptr;
	}

	if (const UStaticMesh* Mesh = SphereActor->Sphere->GetStaticMesh())
	{
		const float Extent = float(Mesh->GetBounds().BoxExtent.GetMax());
		SphereActor->MeshRadius = Extent > KINDA_SMALL_NUMBER ? Extent : 50.f;
	}
	SphereActor->MaterialInstance = UMaterialInstanceDynamic::Create(Material, SphereActor);
	SphereActor->Sphere->SetMaterial(0, SphereActor->MaterialInstance);
	SphereActor->MaterialInstance->SetVectorParameterValue(SphereActor->ColorParameter, Color);
	SphereActor->BaseOpacity = Opacity;
	SphereActor->SetOpacityScale(1.f);
	SphereActor->SetRadius(0.f);
	return SphereActor;
}

void AMyBeamSplashSphere::PlayZone(float Radius, float GrowTime, float HoldTime, float FadeTime)
{
	bZone = true;
	FollowFunction = nullptr;
	ZoneRadius = FMath::Max(Radius, 0.f);
	ZoneGrowTime = FMath::Max(GrowTime, 0.f);
	ZoneHoldTime = FMath::Max(HoldTime, 0.f);
	ZoneFadeTime = FMath::Max(FadeTime, 0.f);
	ZoneAge = 0.f;
	SetRadius(ZoneGrowTime > 0.f ? 0.f : ZoneRadius);
	SetOpacityScale(1.f);
	SetActorTickEnabled(true);
}

void AMyBeamSplashSphere::Follow(TFunction<EMyBeamSplashSphereFollow(FVector& OutCenter, float& OutRadius)>&& InFollow)
{
	bZone = false;
	FollowFunction = MoveTemp(InFollow);
	SetActorTickEnabled(true);
	Tick(0.f);
}

void AMyBeamSplashSphere::SetRadius(float Radius)
{
	const bool bVisible = Radius > KINDA_SMALL_NUMBER;
	CurrentRadius = bVisible ? Radius : 0.f;
	Sphere->SetVisibility(bVisible);
	if (bVisible)
	{
		SetActorScale3D(FVector(Radius / MeshRadius));
	}
}

void AMyBeamSplashSphere::SetOpacityScale(float Scale)
{
	CurrentOpacity = BaseOpacity * FMath::Clamp(Scale, 0.f, 1.f);
	if (MaterialInstance)
	{
		MaterialInstance->SetScalarParameterValue(OpacityParameter, CurrentOpacity);
	}
}

void AMyBeamSplashSphere::Tick(float DeltaSeconds)
{
	Super::Tick(DeltaSeconds);

	if (FollowFunction)
	{
		FVector Center = GetActorLocation();
		float Radius = 0.f;
		switch (FollowFunction(Center, Radius))
		{
		case EMyBeamSplashSphereFollow::Show:
			SetActorLocation(Center);
			SetRadius(Radius);
			break;
		case EMyBeamSplashSphereFollow::Hide:
			SetRadius(0.f);
			break;
		case EMyBeamSplashSphereFollow::Destroy:
			FollowFunction = nullptr;
			Destroy();
			break;
		}
		return;
	}

	if (!bZone)
	{
		return;
	}
	ZoneAge += DeltaSeconds;
	if (ZoneAge >= ZoneGrowTime + ZoneHoldTime + ZoneFadeTime)
	{
		bZone = false;
		Destroy();
		return;
	}
	const float Grow = ZoneGrowTime > 0.f ? FMath::Clamp(ZoneAge / ZoneGrowTime, 0.f, 1.f) : 1.f;
	// Ease out: fast at first, settling on the radius
	SetRadius(ZoneRadius * (1.f - FMath::Square(1.f - Grow)));
	const float FadeAge = ZoneAge - ZoneGrowTime - ZoneHoldTime;
	SetOpacityScale(FadeAge > 0.f && ZoneFadeTime > 0.f ? 1.f - FadeAge / ZoneFadeTime : 1.f);
}
