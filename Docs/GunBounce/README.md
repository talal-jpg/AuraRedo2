# Gun bounce (chain damage for GA_GunShoot)

A gun shot that hits an enemy jumps on to the closest other enemy around it, then from that one to the next. It is
meant for the sentinel waves: one shot into a cluster hurts several sentinels. Characters (goblins, the Burrower,
enemy ships and turrets) are bounced to as well.

Written in the cloud on 2026-12-13 without an editor: **not compiled and not play-tested yet**. The test plan is at
the end.

## What happens on a shot (server)

```
 OnServerMouseCursorData          once per shot (as before)
   segment                        GetAimShotSegment: along the client's aim, stopped by the first wall or the
                                  crosshair's character hit (unchanged)
   sentinel spec                  the shot's own sentinel hit (unchanged)
   MakeBounceShot                 the jumps' specs (made now, while the ability is active):
                                    characters: Bounce.CharacterDamageEffect (empty: UMySetByCallerDamageEffect),
                                      SetByCaller = DamageEffectClass's IncomingDamage at level 1 (what MyFunc deals),
                                      else BounceDamage
                                    sentinels: Bounce.SentinelDamageEffect, else SentinelDamageEffect, else the rules'
                                      DefaultSentinelDamageEffect; SetByCaller = GetSentinelBaseDamage (what the shot deals)
                                  the crosshair's character: never jumped to (MyFunc damages it); the bounce may start
                                  there when it is an enemy within 100 cm (+0.25 s of its movement) of the server's
                                  line and in the open from the shot's start
                                  the ship the shooter rides (IsRiderForDamage): never a target, nor what is attached to it
 MyFunc (GA_GunShootBP)           damages the character the shot hit (unchanged)
 next timer tick (same frame)     the shot's sentinel hits (unchanged), then PlayBounce:
   origin                         the shot's last hit along the line: the crosshair's character, else the farthest
                                  sentinel the shot damaged; else, with bBounceOnlyFromEnemyHit off, where the shot
                                  stopped (not in the air at the end of its range). A hit that killed still bounces.
   ApplyBounceDamageWithSpecs     per jump: the closest character (to its collision) or living sentinel (to its capsule
                                  axis) within Bounce.Range of the last point, not hit yet in this shot, in sight
                                  (Bounce.bRequireLineOfSight: the server's wall trace, pawns looked past; at most 6
                                  hidden candidates of each kind are tried). Damage x DamageScalePerBounce^n.
   cue                            AMyBeamSplashCueRelay::PlaySplashCue(..., bChain = true): every machine executes
                                  BounceGameplayCue; GCN_BeamSplash draws one arc per jump, hop by hop over ArcSpreadTime
```

## Settings (GA_GunShootBP > Class Defaults > Bounce)

| Setting | Default | Meaning |
|---|---|---|
| `Bounce.MaxBounces` | 3 | jumps after the hit; 0 turns the bounce off |
| `Bounce.Range` | 800 cm | how far each jump reaches, from the enemy hit last to the next |
| `Bounce.DamageScalePerBounce` | 0.7 | each jump deals this share of the one before it: 70%, 49%, 34% of the shot. 1 = no falloff |
| `Bounce.bRequireLineOfSight` | on | a jump never passes through a wall |
| `Bounce.bDamageCharacters` | on | GAS characters and pawns can be jumped to |
| `Bounce.Players` | InMatch | Never / InMatch (players of the other teams while a match runs, nobody in co-op) / Always |
| `Bounce.bDamageSentinels` | on | sentinels can be jumped to |
| `Bounce.CharacterDamageEffect` | empty | the jumps' effect for characters; empty: the built-in SetByCaller damage |
| `Bounce.SentinelDamageEffect` | empty | the jumps' effect for sentinels; empty: the gun's `SentinelDamageEffect` or the rules' default |
| `bBounceOnlyFromEnemyHit` | on | off: a shot that stops on the ground or a wall near enemies jumps to the closest one too |
| `bBounceDamageFromShot` | on | the jumps start from the shot's own damage; off: `BounceDamage` |
| `BounceDamage` | 40 | base of the jumps when `bBounceDamageFromShot` is off, or for characters when DamageEffectClass can't be read |
| `BounceGameplayCue` | GameplayCue.BeamSplash | the arcs (GC_BeamSplash's NS_BeamSplashArc); empty: no arcs |

Numbers with the committed values (sentinel base 40, AttackDamage 0): a shot deals 40 to the sentinel it hits, then 28,
19.6 and 13.7 to three sentinels around it. The falloff scales the SetByCaller base only, so the shooter's AttackDamage
bonus (ExecCalc_SentinelDamage) stays whole on every jump. With a local GE_GunShootDamage of 1000 the jumps deal 700,
490 and 343, which kills every sentinel they reach: lower `DamageScalePerBounce` or `MaxBounces` to tune.

**A look of its own.** The arcs use GC_BeamSplash (the beam splash's electric arcs), so they work without a new asset.
For a different arc: duplicate GC_BeamSplash and name the copy `GC_GunBounce` (its cue tag comes from its name:
GameplayCue.GunBounce, a native tag now; check its Class Defaults show that tag), give it its own ArcSystem, and set
`BounceGameplayCue` to GameplayCue.GunBounce.

**Other reading of "bounce".** This is chain damage (enemy to enemy). A ricochet off walls and floors is a different
feature (the shot reflects off the surface and flies on); `bBounceOnlyFromEnemyHit` off is the closest thing here: a shot
into the ground next to a swarm jumps to the nearest sentinel.

## Files

* `Source/Aura/{Public,Private}/AbilitySystem/MySplashDamageLibrary.*`: `FMyBounceDamageSettings`,
  `EMyBouncePlayers`, `FMyBounceDamageResult`, `ApplyBounceDamageWithSpecs`, `ShouldBounceToPlayers`; the character
  candidates now keep the point on their collision (`FCharacterCandidate::Point`).
* `Source/Aura/{Public,Private}/AbilitySystem/Abilities/GA_GunShoot.*`: the settings, `MakeBounceShot`, `PlayBounce`,
  `ReadDamageEffectAmount` (shared with `GetSentinelBaseDamage`, same results as before). The shot dedupe
  (`LastServerShot`) now gates the bounce too.
* `MyBeamSplashCueRelay.*`: `bChain` (replicated, initial only), `PlaySplashCue(..., bInChain)`. `GCN_BeamSplash.cpp`:
  chain arcs. `MyGameplayTags.*`: GameplayCue.GunBounce.

## Still to do on the PC

1. Build (Linux editor target), fix anything the compiler finds.
2. PIE on L_MechSentinelDemo, standalone, `log LogGunShoot Verbose` and `log LogMySplashDamage Verbose`:
   * shoot one sentinel in a dense wave: `shot bounced 3 time(s)`; the sentinels' health drops by 28 / 19.6 / 13.7
     (+ AttackDamage) as above; three arcs hop from the hit sentinel on, one after another.
   * shoot an isolated sentinel (nobody within 8 m): no bounce line, no arc.
   * a sentinel behind a hex platform from the hit one: not jumped to (line of sight).
   * a kill shot in a wave still bounces.
   * `Bounce.MaxBounces 0`: no bounce, the shot's own damage unchanged.
3. Listen server (2 players): client and host shots bounce; the client sees the arcs; the other player standing in
   the swarm is never hit by a jump (Players = InMatch, no match running).
4. Shooting a goblin or the Burrower next to sentinels: the jumps reach the sentinels; from a ship's deck, the ship's
   own turrets and gunners are never hit.
5. The beam splash harness (`Docs/BeamSplash/scripts/pie/bs_pie.py`) counts every `AMyBeamSplashCueRelay`: if a beam
   run also fires the gun, leave out the relays whose `chain` property is true.
