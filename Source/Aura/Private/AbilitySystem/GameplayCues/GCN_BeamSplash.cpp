// Beam splash cue (GameplayCue.BeamSplash): arcs from the first enemy the beam hit to every enemy the splash hit, and the zone sphere.

#include "AbilitySystem/GameplayCues/GCN_BeamSplash.h"

#include "NiagaraComponent.h"
#include "NiagaraFunctionLibrary.h"
#include "NiagaraSystem.h"
#include "TimerManager.h"
#include "AbilitySystem/Data/MyGameplayTags.h"
#include "AbilitySystem/GameplayCues/MyBeamSplashCueRelay.h"
#include "AbilitySystem/GameplayCues/MyBeamSplashSphere.h"
#include "Engine/World.h"

UGCN_BeamSplash::UGCN_BeamSplash()
{
	GameplayCueTag = MyTags::GameplayCue_BeamSplash;
	ZoneSphereClass = AMyBeamSplashSphere::StaticClass();
}

bool UGCN_BeamSplash::OnExecute_Implementation(AActor* MyTarget, const FGameplayCueParameters& Parameters) const
{
	UWorld* World = MyTarget ? MyTarget->GetWorld() : nullptr;
	if (!World || World->GetNetMode() == NM_DedicatedServer)
	{
		return false;
	}
	const FVector Center = Parameters.Location;
	const float Radius = Parameters.RawMagnitude;

	if (bShowZone && Radius > 0.f)
	{
		if (AMyBeamSplashSphere* Zone = AMyBeamSplashSphere::SpawnSphere(*World, ZoneSphereClass, Center, ZoneMaterial, ZoneColor, ZoneOpacity))
		{
			Zone->PlayZone(Radius, ZoneGrowTime, ZoneHoldTime, ZoneFadeTime);
		}
	}

	const AMyBeamSplashCueRelay* Relay = Cast<AMyBeamSplashCueRelay>(MyTarget);
	if (!ArcSystem || !Relay)
	{
		return true;
	}
	// A splash: every arc from the centre. A chain: each from the point before it
	const TConstArrayView<FVector_NetQuantize> Targets = Relay->GetArcTargets();
	const bool bChain = Relay->IsChain();
	for (int32 Index = 0; Index < Targets.Num(); ++Index)
	{
		const FVector From = (bChain && Index > 0) ? FVector(Targets[Index - 1]) : Center;
		const FVector Target = Targets[Index];
		const float Delay = Targets.Num() > 1 ? ArcSpreadTime * float(Index) / float(Targets.Num() - 1) : 0.f;
		if (Delay <= KINDA_SMALL_NUMBER)
		{
			SpawnArc(*World, From, Target);
			continue;
		}
		FTimerHandle Handle;
		const TWeakObjectPtr<const UGCN_BeamSplash> WeakThis(this);
		const TWeakObjectPtr<UWorld> WeakWorld(World);
		World->GetTimerManager().SetTimer(Handle, FTimerDelegate::CreateLambda([WeakThis, WeakWorld, From, Target]()
		{
			const UGCN_BeamSplash* Cue = WeakThis.Get();
			UWorld* WorldNow = WeakWorld.Get();
			if (Cue && WorldNow)
			{
				Cue->SpawnArc(*WorldNow, From, Target);
			}
		}), Delay, false);
	}
	return true;
}

void UGCN_BeamSplash::SpawnArc(UWorld& World, const FVector& Start, const FVector& End) const
{
	// Not activated yet: the system's first frame must already see where the arc goes. The system sits at the start;
	// NS_ElectricBeam takes its start relative to the system and its end in the world, as GC_Beam gives them
	UNiagaraComponent* Arc = UNiagaraFunctionLibrary::SpawnSystemAtLocation(&World, ArcSystem, Start, FRotator::ZeroRotator, FVector(1.f),
		/*bAutoDestroy*/ true, /*bAutoActivate*/ false, ENCPoolMethod::None, /*bPreCullCheck*/ true);
	if (!Arc)
	{
		return;
	}
	const FTransform& SystemTransform = Arc->GetComponentTransform();
	Arc->SetVariableVec3(ArcStartParameter, bArcStartIsRelative ? SystemTransform.InverseTransformPosition(Start) : Start);
	Arc->SetVariableVec3(ArcEndParameter, bArcEndIsRelative ? SystemTransform.InverseTransformPosition(End) : End);
	Arc->Activate(true);
	if (ArcLifetime > 0.f)
	{
		FTimerHandle Handle;
		World.GetTimerManager().SetTimer(Handle, FTimerDelegate::CreateWeakLambda(Arc, [Arc]()
		{
			Arc->Deactivate();
		}), ArcLifetime, false);
	}
}
