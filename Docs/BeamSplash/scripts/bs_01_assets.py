# bs_01_assets.py - the beam splash's editor assets. Run in a work clone (never in Talal's own tree), headless:
#   <engine>/Engine/Binaries/Linux/UnrealEditor-Cmd <clone>/Aura.uproject -run=pythonscript \
#       -script=<clone>/Docs/BeamSplash/scripts/bs_01_assets.py -unattended -nosplash
# or from an editor's Python console / inbox: exec(open('<clone>/Docs/BeamSplash/scripts/bs_01_assets.py').read())
#
# Makes (a second run keeps what exists and only re-applies the cue's settings):
#   /Game/Level/GAS/GameplayAbilities/GA_Beam/Niagara/SplashBeam/NS_BeamSplashArc   a copy of NS_ElectricBeam (the original stays)
#   /Game/Level/GAS/GameplayAbilities/GA_Beam/Niagara/SplashBeam/M_BeamSplashZone   translucent unlit two sided sphere material:
#       vector parameter Color, scalar parameter Opacity, brighter and more opaque at the rim (fresnel), soft where it
#       cuts the ground (depth fade). AMyBeamSplashSphere's default material.
#   /Game/Level/GAS/GameplayCues/GC_BeamSplash   Blueprint of UGCN_BeamSplash (GameplayCue.BeamSplash): ArcSystem =
#       NS_BeamSplashArc, ZoneMaterial = M_BeamSplashZone, the arc's start / end parameter names from the copy.
# Prints what it did, the Niagara copy's user parameters and each emitter's simulation space (Niagara toolset).
# The material is only built when it does not exist yet: AMyBeamSplashSphere hard-loads M_BeamSplashZone at startup
# (ConstructorHelpers), and deleting the expressions of that loaded material asserts (!IsRooted, UE 5.8, seen
# 2026-11-29). To rebuild it: close every editor of the clone, delete the .uasset file, run this again.
import json
import os
import re
import unreal

SRC_NS = '/Game/Assets/Effects/Shock/NS_ElectricBeam'
SPLASH_DIR = '/Game/Level/GAS/GameplayAbilities/GA_Beam/Niagara/SplashBeam'
NS_PATH = SPLASH_DIR + '/NS_BeamSplashArc'
MAT_PATH = SPLASH_DIR + '/M_BeamSplashZone'
CUE_DIR = '/Game/Level/GAS/GameplayCues'
GC_PATH = CUE_DIR + '/GC_BeamSplash'

EAL = unreal.EditorAssetLibrary
TOOLS = unreal.AssetToolsHelpers.get_asset_tools()
MEL = unreal.MaterialEditingLibrary


def log(msg):
    print('[BS01] ' + msg)
    unreal.log('[BS01] ' + msg)


def package_file(asset_path):
    rel = asset_path[len('/Game/'):] + '.uasset'
    return os.path.join(os.path.abspath(unreal.Paths.project_content_dir()), rel)


def niagara_tool(tool, **args):
    """One NiagaraToolsets.NiagaraToolset_System call (AllToolsets plugin); its parsed return value."""
    res = unreal.ToolsetRegistry.execute_tool('NiagaraToolsets.NiagaraToolset_System', tool, json.dumps(args))
    err = str(res.get_editor_property('error') or '')
    if err:
        raise RuntimeError('%s -> %s' % (tool, err))
    raw = str(res.get_editor_property('value') or '')
    d = json.loads(raw) if raw else None
    return d.get('returnValue', d) if isinstance(d, dict) else d


def user_parameters(asset_path):
    """The system's user parameter names without "User." and {emitter: local space}, from the Niagara toolset; else
    names that look like user parameters in the package's name table (the space then unknown: None)."""
    obj = asset_path + '.' + asset_path.split('/')[-1]
    try:
        users = niagara_tool('GetUserVariables', system={'refPath': obj})
        names = sorted(str(u.get('name', '')).replace('User.', '', 1) for u in (users or {}).get('userVariables', []))
        spaces = {}
        for e in (niagara_tool('GetSystemSummary', system={'refPath': obj}) or {}).get('emitters', []):
            name = e.get('emitterName')
            ref = {'system': {'refPath': obj}, 'emitterName': name, 'scriptName': 'None', 'moduleName': 'None',
                   'rendererIndex': -1, 'inputNameStack': []}
            blob = (niagara_tool('GetEmitterData', emitterRef=ref) or {}).get('propertyValues')
            blob = json.loads(blob) if isinstance(blob, str) else blob
            spaces[name] = blob.get('bLocalSpace') if isinstance(blob, dict) else None
        return names, spaces
    except Exception as e:
        log('Niagara toolset not usable (%r): reading names from the package' % e)
    try:
        data = open(package_file(asset_path), 'rb').read()
    except Exception as e:
        log('cannot read %s: %r' % (asset_path, e))
        return [], {}
    names = set()
    for m in re.finditer(rb'User\.([A-Za-z0-9 _]{1,48})\x00', data):
        names.add(m.group(1).decode('ascii', 'replace'))
    for m in re.finditer(rb'\x00(Beam [A-Za-z]{1,16})\x00', data):
        names.add(m.group(1).decode('ascii', 'replace'))
    return sorted(names), {}


# 1. The arc: a copy of NS_ElectricBeam
EAL.make_directory(SPLASH_DIR)
if not EAL.does_asset_exist(SRC_NS):
    raise RuntimeError('source effect missing: ' + SRC_NS)
if EAL.does_asset_exist(NS_PATH):
    log('kept existing ' + NS_PATH)
else:
    if not EAL.duplicate_asset(SRC_NS, NS_PATH):
        raise RuntimeError('duplicate failed: ' + NS_PATH)
    EAL.save_asset(NS_PATH, only_if_is_dirty=False)
    log('copied %s -> %s' % (SRC_NS, NS_PATH))
arc_system = EAL.load_asset(NS_PATH)
params, spaces = user_parameters(NS_PATH)
log('user parameters in the copy: %s; emitters in local space: %s' % (params, spaces))
if any(spaces.values()):
    log('WARNING: a local space emitter gets the world space arc ends offset by the component location')
start_param = 'Beam Start' if 'Beam Start' in params else None
end_param = 'Beam End' if 'Beam End' in params else None
if not start_param or not end_param:
    log('WARNING: "Beam Start" / "Beam End" not both found; GC_BeamSplash keeps its defaults, check the arc parameters by hand')

# 2. The zone material (built only when missing, see the note at the top)
def build_zone_material(mat):
    mat.set_editor_property('blend_mode', unreal.BlendMode.BLEND_TRANSLUCENT)
    mat.set_editor_property('shading_model', unreal.MaterialShadingModel.MSM_UNLIT)
    mat.set_editor_property('two_sided', True)

    def expr(cls, x, y, **props):
        e = MEL.create_material_expression(mat, cls, x, y)
        for k, v in props.items():
            e.set_editor_property(k, v)
        return e

    color = expr(unreal.MaterialExpressionVectorParameter, -900, -100, parameter_name='Color', default_value=unreal.LinearColor(0.35, 0.75, 1.0, 1.0))
    opacity = expr(unreal.MaterialExpressionScalarParameter, -900, 250, parameter_name='Opacity', default_value=0.15)
    fresnel = expr(unreal.MaterialExpressionFresnel, -900, 80, exponent=2.5, base_reflect_fraction=0.0)
    glow = expr(unreal.MaterialExpressionLinearInterpolate, -600, 0, const_a=0.8, const_b=2.5)
    rim = expr(unreal.MaterialExpressionLinearInterpolate, -600, 220, const_a=0.35, const_b=1.0)
    emissive = expr(unreal.MaterialExpressionMultiply, -350, -60)
    alpha = expr(unreal.MaterialExpressionMultiply, -350, 240)
    fade = expr(unreal.MaterialExpressionDepthFade, -150, 240, fade_distance_default=40.0)
    MEL.connect_material_expressions(fresnel, '', glow, 'Alpha')
    MEL.connect_material_expressions(fresnel, '', rim, 'Alpha')
    MEL.connect_material_expressions(color, '', emissive, 'A')
    MEL.connect_material_expressions(glow, '', emissive, 'B')
    MEL.connect_material_expressions(opacity, '', alpha, 'A')
    MEL.connect_material_expressions(rim, '', alpha, 'B')
    MEL.connect_material_expressions(alpha, '', fade, 'Opacity')
    MEL.connect_material_property(emissive, '', unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    MEL.connect_material_property(fade, '', unreal.MaterialProperty.MP_OPACITY)
    MEL.recompile_material(mat)
    EAL.save_asset(MAT_PATH, only_if_is_dirty=False)
    log('material saved, %d expressions' % MEL.get_num_material_expressions(mat))


if EAL.does_asset_exist(MAT_PATH):
    mat = EAL.load_asset(MAT_PATH)
    log('kept existing %s (%d expressions); to rebuild it delete the file with the editor closed' % (
        MAT_PATH, MEL.get_num_material_expressions(mat)))
else:
    mat = TOOLS.create_asset('M_BeamSplashZone', SPLASH_DIR, unreal.Material, unreal.MaterialFactoryNew())
    log('created ' + MAT_PATH)
    build_zone_material(mat)

# 3. The cue: GC_BeamSplash (UGCN_BeamSplash)
if EAL.does_asset_exist(GC_PATH):
    bp = EAL.load_asset(GC_PATH)
    log('updating ' + GC_PATH)
else:
    factory = unreal.BlueprintFactory()
    factory.set_editor_property('parent_class', unreal.GCN_BeamSplash)
    bp = TOOLS.create_asset('GC_BeamSplash', CUE_DIR, unreal.Blueprint, factory)
    if not bp:
        raise RuntimeError('cue blueprint not created: ' + GC_PATH)
    log('created ' + GC_PATH)
unreal.BlueprintEditorLibrary.compile_blueprint(bp)
cdo = unreal.get_default_object(EAL.load_blueprint_class(GC_PATH))
cdo.set_editor_property('arc_system', arc_system)
cdo.set_editor_property('zone_material', mat)
if start_param and end_param:
    cdo.set_editor_property('arc_start_parameter', start_param)
    cdo.set_editor_property('arc_end_parameter', end_param)
cdo.modify()
EAL.save_asset(GC_PATH, only_if_is_dirty=False)
def prop(obj, name):
    try:
        v = obj.get_editor_property(name)
        if hasattr(v, 'get_path_name'):
            return v.get_path_name()
        # structs (the cue's GameplayTag) print as {} otherwise
        return v.export_text() if hasattr(v, 'export_text') else str(v)
    except Exception as e:
        return '<%s: %r>' % (name, e)
# GameplayCueName (what the cue manager finds the notify by) is not editable, so Python cannot read it: the saved
# asset's registry tag holds it
cue_name = EAL.find_asset_data(GC_PATH).get_tag_value('GameplayCueName')
log('cue tag %s, registry GameplayCueName %s, arc %s, zone material %s, parameters %s / %s' % (
    prop(cdo, 'gameplay_cue_tag'), cue_name, prop(cdo, 'arc_system'), prop(cdo, 'zone_material'),
    prop(cdo, 'arc_start_parameter'), prop(cdo, 'arc_end_parameter')))
log('done')
