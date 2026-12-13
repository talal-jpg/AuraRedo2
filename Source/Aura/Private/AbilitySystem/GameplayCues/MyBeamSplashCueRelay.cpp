// Beam splash and gun bounce: carries one splash (its centre, radius and the enemies it hit) or one bounce chain to every
// machine and plays its cue there.

#include "AbilitySystem/GameplayCues/MyBeamSplashCueRelay.h"

#include "AbilitySystemGlobals.h"
#include "GameplayCueManager.h"
#include "GameplayEffectTypes.h"
#include "Components/SceneComponent.h"
#include "Engine/World.h"
#include "GameFramework/Pawn.h"
#include "Net/UnrealNetwork.h"

AMyBeamSplashCueRelay::AMyBeamSplashCueRelay()
{
	PrimaryActorTick.bCanEverTick = false;
	bReplicates = true;
	SetReplicatingMovement(false);
	// Seen from anywhere: a splash can land far from a player and still be in view (the beam reaches 200 m)
	bAlwaysRelevant = true;
	SetNetUpdateFrequency(100.f);
	NetPriority = 2.f;
	SetCanBeDamaged(false);
	InitialLifeSpan = 2.f;

	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
}

AMyBeamSplashCueRelay* AMyBeamSplashCueRelay::PlaySplashCue(UWorld& World, AActor* InInstigator, const FGameplayTag& InCueTag, const FVector& InCenter, float InRadius,
	TConstArrayView<FVector> InTargets, const bool bInChain)
{
	if (!InCueTag.IsValid() || World.GetNetMode() == NM_Client)
	{
		return nullptr;
	}
	FActorSpawnParameters SpawnParameters;
	SpawnParameters.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	SpawnParameters.Instigator = Cast<APawn>(InInstigator);
	SpawnParameters.bDeferConstruction = true;
	AMyBeamSplashCueRelay* Relay = World.SpawnActor<AMyBeamSplashCueRelay>(StaticClass(), FTransform(InCenter), SpawnParameters);
	if (!Relay)
	{
		return nullptr;
	}
	Relay->CueTag = InCueTag;
	Relay->Center = InCenter;
	Relay->Radius = InRadius;
	Relay->CueInstigator = InInstigator;
	Relay->bChain = bInChain;
	Relay->ArcTargets.Reserve(InTargets.Num());
	for (const FVector& Target : InTargets)
	{
		Relay->ArcTargets.Emplace(Target);
	}
	Relay->FinishSpawning(FTransform(InCenter));
	return Relay;
}

void AMyBeamSplashCueRelay::GetLifetimeReplicatedProps(TArray<FLifetimeProperty>& OutLifetimeProps) const
{
	Super::GetLifetimeReplicatedProps(OutLifetimeProps);

	DOREPLIFETIME_CONDITION(AMyBeamSplashCueRelay, CueTag, COND_InitialOnly);
	DOREPLIFETIME_CONDITION(AMyBeamSplashCueRelay, Center, COND_InitialOnly);
	DOREPLIFETIME_CONDITION(AMyBeamSplashCueRelay, Radius, COND_InitialOnly);
	DOREPLIFETIME_CONDITION(AMyBeamSplashCueRelay, ArcTargets, COND_InitialOnly);
	DOREPLIFETIME_CONDITION(AMyBeamSplashCueRelay, bChain, COND_InitialOnly);
	DOREPLIFETIME_CONDITION(AMyBeamSplashCueRelay, CueInstigator, COND_InitialOnly);
}

void AMyBeamSplashCueRelay::BeginPlay()
{
	Super::BeginPlay();

	// Clients: BeginPlay runs once the initial replication (every property above) has arrived. Dedicated servers
	// show nothing
	if (GetNetMode() == NM_DedicatedServer || !CueTag.IsValid())
	{
		return;
	}
	UGameplayCueManager* CueManager = UAbilitySystemGlobals::Get().GetGameplayCueManager();
	if (!CueManager)
	{
		return;
	}
	FGameplayCueParameters Parameters;
	Parameters.Location = Center;
	Parameters.RawMagnitude = Radius;
	Parameters.Instigator = CueInstigator;
	Parameters.EffectCauser = CueInstigator;
	Parameters.SourceObject = this;
	CueManager->ExecuteGameplayCue_NonReplicated(this, CueTag, Parameters);
}
