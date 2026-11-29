# bs_probe.py - quick check of the Python API the PIE harness uses (no PIE needed; inbox).
import unreal
for n in ('MyBeamSplashSphere', 'MyBeamSplashCueRelay', 'GA_Beam', 'GCN_BeamSplash', 'MechSentinelCombatLibrary', 'MechSentinelHit'):
    print(n, hasattr(unreal, n))
c = unreal.MyBeamSplashSphere
print('sphere fns', [f for f in ('get_radius', 'get_opacity', 'is_following') if hasattr(c, f)])
print('ga fns', [f for f in ('get_charge_time', 'get_splash_radius_for_charge_time', 'get_avatar_actor_from_actor_info') if hasattr(unreal.GA_Beam, f)])
cdo = unreal.get_default_object(unreal.MyBeamSplashSphere)
print('sphere default material', cdo.get_editor_property('default_material') if True else None)
ga = unreal.get_default_object(unreal.load_class(None, '/Game/Level/GAS/GameplayAbilities/GA_Beam/GA_BeamBP.GA_BeamBP_C'))
for p in ('splash', 'full_charge_time', 'min_charge_splash_scale', 'splash_gameplay_cue', 'charge_preview_opacity', 'max_splash_arcs', 'b_scale_splash_with_charge', 'b_show_charge_preview', 'input_tag', 'b_splash_only_on_enemy_hit', 'splash_damage', 'hit_damage'):
    try:
        v = ga.get_editor_property(p)
        print('GA_BeamBP', p, v.export_text() if hasattr(v, 'export_text') else v)
    except Exception as e:
        print('GA_BeamBP', p, 'ERR', e)
cfg = unreal.load_asset('/Game/Level/PlayerInput/Data/DA_MyInputCofig')
try:
    for a in cfg.get_editor_property('ability_input_actions'):
        print('input', a.export_text()[:200])
except Exception as e:
    print('input config', e, [p for p in dir(cfg) if not p.startswith('_')][:40])
gc = unreal.get_default_object(unreal.load_class(None, '/Game/Level/GAS/GameplayCues/GC_BeamSplash.GC_BeamSplash_C'))
for p in ('arc_system', 'zone_material', 'arc_lifetime', 'arc_spread_time', 'zone_opacity', 'zone_grow_time', 'zone_hold_time', 'zone_fade_time'):
    print('GC', p, gc.get_editor_property(p))
