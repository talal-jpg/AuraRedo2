// Fill out your copyright notice in the Description page of Project Settings.

#pragma once

#include "CoreMinimal.h"
#include "MyGameplayAbility.h"
#include "AbilitySystem/MySplashDamageLibrary.h"
#include "GA_GunShoot.generated.h"

class UMyAbilitySystemComponent;
/**
 * 
 */
UCLASS()
class AURA_API UGA_GunShoot : public UMyGameplayAbility
{
	GENERATED_BODY()
	
	UFUNCTION(BlueprintCallable)
	void MyFunc(FVector ImpactPoint,AActor* TargetActor);
	
public:	
	UGA_GunShoot();

	UPROPERTY(BlueprintReadOnly)
	UAbilitySystemComponent* TargetAsc;
	
	UPROPERTY(EditAnywhere)
	TSubclassOf<UGameplayEffect> DamageEffectClass;

	/**
	 * Mech Sentinels: the server also damages the sentinels along each shot. Sentinels are Mass entities without engine
	 * collision, so the crosshair trace (AT_SendMouseCursorData) passes through them; the shot is swept against their hit
	 * capsules instead, from the character along the aim. It stops at the first wall, which the server traces itself
	 * from the character's capsule on, or at a character when that character is the crosshair trace's first hit, ahead
	 * of the shooter (otherwise shots pass through characters). The task hands each shot to OnServerMouseCursorData
	 * before the graph sees it, so ending the ability on a shot still damages.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Mech Sentinels")
	bool bDamageSentinels = true;

	/**
	 * Sentinel hits take their base damage from DamageEffectClass, the effect the gun applies to characters: the sum of
	 * its additive modifiers on MyAttributeSet.IncomingDamage at this ability's level. One GE then sets the gun's damage
	 * for characters and sentinels; the shooter's AttackDamage and the sentinel's armor / shield still apply on top
	 * (ExecCalc_SentinelDamage). Off, or when that damage can't be read (no DamageEffectClass, an execution calculation, a
	 * magnitude that needs the target): SentinelDamage below.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Mech Sentinels", meta = (EditCondition = "bDamageSentinels"))
	bool bSentinelDamageFromDamageEffect = true;

	/**
	 * Base damage per sentinel hit, evaluated at the ability level, when bSentinelDamageFromDamageEffect is off or can't
	 * read DamageEffectClass. The shooter's AttackDamage x the rules' SourceAttackDamageScale is added to it, then the
	 * sentinel's armor applies. 40 gives the demo's 4 / 5 / 7 / 9 shots per W1-W4 sentinel with AttackDamage 0.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Mech Sentinels", meta = (EditCondition = "bDamageSentinels"))
	FScalableFloat SentinelDamage = FScalableFloat(40.f);

	/** Base damage of one sentinel hit at Level (see bSentinelDamageFromDamageEffect), before the shooter's AttackDamage and the sentinel's armor. */
	UFUNCTION(BlueprintPure, Category = "Mech Sentinels")
	float GetSentinelBaseDamage(float Level) const;

	/** Effect for sentinel hits. Empty: the GameMode rules' DefaultSentinelDamageEffect (GE_SentinelDamage or the built-in one). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Mech Sentinels", meta = (EditCondition = "bDamageSentinels"))
	TSubclassOf<UGameplayEffect> SentinelDamageEffect;

	/** Thickness of the shot, added to the sentinels' capsules: some slack for fast sentinels seen through latency. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Mech Sentinels", meta = (EditCondition = "bDamageSentinels", ClampMin = "0", ForceUnits = "cm"))
	float SentinelShotRadius = 15.f;

	/** How far sentinels can be shot when no wall or character stops the shot. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Mech Sentinels", meta = (EditCondition = "bDamageSentinels", ClampMin = "100", ForceUnits = "cm"))
	float SentinelShotRange = 20000.f;

	/** Sentinels one shot can hit: 1 = the closest one, 0 = every sentinel on the line (piercing). */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Mech Sentinels", meta = (EditCondition = "bDamageSentinels", ClampMin = "0"))
	int32 SentinelMaxTargets = 1;

	/**
	 * Airship cannonballs block Visibility, so the crosshair sweep can hit one. They have no ASC: MyFunc gives a hit ball
	 * this many gun units of damage on the server (AAirshipCannonball::ApplyShotDamage; its BallMaxHealth is in the same
	 * units, 1 = one hit of this gun). A ball fired by the ship the shooter rides is not damaged.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Airship")
	float CannonballShotUnits = 1.f;

	//----------------------------------------------------------------------//
	// Bounce: the shot jumps on from what it hit to the enemies around it
	//----------------------------------------------------------------------//

	/**
	 * Server: a shot that hits an enemy (a character, a ship or a Mech Sentinel) jumps on to the closest other enemy within
	 * Bounce.Range of it, then from that one to the next, up to Bounce.MaxBounces times, each jump dealing
	 * Bounce.DamageScalePerBounce of the one before it. Nobody is hit twice by one shot, and a jump never passes through
	 * a wall (Bounce.bRequireLineOfSight). It starts from the shot's last hit along its line: the character the
	 * crosshair hit, else the farthest sentinel the shot damaged (SentinelMaxTargets), and it bounces from an enemy the
	 * shot killed too. Never to the ship the shooter rides nor anything on it. Bounce.MaxBounces 0 turns it off.
	 * Sentinel bounces use SentinelDamageEffect (or the rules' default) unless Bounce.SentinelDamageEffect is set.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Bounce")
	FMyBounceDamageSettings Bounce;

	/** Only a shot that hit an enemy bounces. Off: a shot that stops on the ground or a wall jumps to the closest enemy around that point too. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Bounce")
	bool bBounceOnlyFromEnemyHit = true;

	/**
	 * The jumps start from the shot's own damage, then Bounce.DamageScalePerBounce applies (the first jump deals 70% of it
	 * at 0.7). Sentinels: the shot's sentinel damage (GetSentinelBaseDamage). Characters: DamageEffectClass's
	 * IncomingDamage as MyFunc applies it (level 1), read like bSentinelDamageFromDamageEffect reads it. Off, or for
	 * characters when that can't be read (an execution calculation): BounceDamage for both.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Bounce")
	bool bBounceDamageFromShot = true;

	/** Base damage of the jumps (before the falloff), at the ability level, when bBounceDamageFromShot is off or can't read the shot's character damage. */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Bounce")
	FScalableFloat BounceDamage = FScalableFloat(40.f);

	/**
	 * Played on every machine for each shot that bounced, through an AMyBeamSplashCueRelay in chain mode: one arc from the
	 * hit to the first jump, then from each jump to the next. Default GameplayCue.BeamSplash (GC_BeamSplash's arcs; its
	 * zone sphere stays off for a chain). For a look of its own: duplicate GC_BeamSplash as GC_GunBounce (it then
	 * answers GameplayCue.GunBounce), change its ArcSystem, and set GameplayCue.GunBounce here. Empty: no arcs.
	 */
	UPROPERTY(EditDefaultsOnly, BlueprintReadOnly, Category = "Bounce", meta = (Categories = "GameplayCue"))
	FGameplayTag BounceGameplayCue;

	/** Server: a shot's target data from AT_SendMouseCursorData; damages the sentinels along it and bounces (later this frame). */
	virtual void OnServerMouseCursorData(const FGameplayAbilityTargetDataHandle& Data) override;

private:
	/**
	 * DamageEffectClass's damage at Level: the sum of its additive modifiers on MyAttributeSet.IncomingDamage, with
	 * SetDamageByCaller 1 as MyFunc sets it. False when there is none or it can't be read (no DamageEffectClass, an
	 * execution calculation, a magnitude that needs the target, outside an activation).
	 */
	bool ReadDamageEffectAmount(float Level, float& OutDamage) const;

	/** What a shot's bounce needs, made when the shot arrives (the specs need the active ability). */
	struct FBounceShot
	{
		FMyBounceDamageSettings Settings;
		FGameplayEffectSpecHandle CharacterSpec;
		FGameplayEffectSpecHandle SentinelSpec;
		FGameplayTag CueTag;
		/** What the crosshair hit (its damageable actor): MyFunc damages it, so it is never jumped to. */
		TWeakObjectPtr<AActor> HitCharacter;
		/** HitCharacter is an enemy on the server's line of the shot, at HitPoint: the bounce may start there. */
		bool bHitCharacter = false;
		FVector HitPoint = FVector::ZeroVector;
		/** The ship the shooter rides: never bounced to, nor what is attached to it. */
		TWeakObjectPtr<AActor> OwnShip;
		/** Where the shot stopped on something when bBounceOnlyFromEnemyHit is off: the start when it hit no enemy. */
		TOptional<FVector> StopPoint;
	};

	/** Server: the bounce of the shot along Start-End. False when it can't bounce (off, no damage spec). */
	bool MakeBounceShot(const FHitResult& AimHit, const AActor& Avatar, const FVector& Start, const FVector& End, float Level, FBounceShot& OutShot) const;

	/**
	 * Server, outside the Mass phases: the bounce from the shot's last hit along Start-End (LineHits: the sentinels the shot
	 * itself damaged), and its cue.
	 */
	static void PlayBounce(UWorld& World, AActor& Avatar, const FBounceShot& Shot, const FVector& Start, const FVector& End, TConstArrayView<FMechSentinelHit> LineHits);

	/**
	 * The segment swept against the sentinels for an aim trace. False when there is nothing to shoot along: no aim, or a
	 * start that a wall hides from the shooter's capsule.
	 */
	bool GetSentinelShotSegment(const FHitResult& AimHit, const AActor& Avatar, FVector& OutStart, FVector& OutEnd) const;

	/** The last shot handled on the server, kept alive so it is told apart from a replay of the same data (and not from a new shot that reused its memory). */
	TSharedPtr<FGameplayAbilityTargetData> LastServerShot;

	/**
	 * The direction of the shot that hit ImpactPoint: from the camera of the last crosshair hit (OnServerMouseCursorData)
	 * when that hit is this one, else from the pawn's view. Zero without either.
	 */
	FVector GetShotDirection(const FVector& ImpactPoint) const;

	/** Server: the last crosshair hit's trace start and impact (MyFunc only gets the impact point and the actor). */
	FVector LastAimTraceStart = FVector::ZeroVector;
	FVector LastAimImpact = FVector::ZeroVector;
	bool bHasLastAim = false;
};
