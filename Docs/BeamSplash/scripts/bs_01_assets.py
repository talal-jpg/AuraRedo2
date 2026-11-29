# bs_01_assets.py - the beam splash's editor assets. Run in a work clone (never in Talal's own tree), headless:
#   <engine>/Engine/Binaries/Linux/UnrealEditor-Cmd <clone>/Aura.uproject -run=pythonscript \
#       -script=<clone>/Docs/BeamSplash/scripts/bs_01_assets.py -unattended -nosplash
# or from an editor's Python console / inbox: exec(open('<clone>/Docs/BeamSplash/scripts/bs_01_assets.py').read())
#
# Makes (and re-makes on a second run, keeping the paths):
#   /Game/Level/GAS/GameplayAbilities/GA_Beam/Niagara/SplashBeam/NS_BeamSplashArc   a copy of NS_ElectricBeam (the original stays)
#   /Game/Level/GAS/GameplayAbilities/GA_Beam/Niagara/SplashBeam/M_BeamSplashZone   translucent unlit two sided sphere material:
#       vector parameter Color, scalar parameter Opacity, brighter and more opaque at the rim (fresnel), soft where it
#       cuts the ground (depth fade). AMyBeamSplashSphere's default material.
#   /Game/Level/GAS/GameplayCues/GC_BeamSplash   Blueprint of UGCN_BeamSplash (GameplayCue.BeamSplash): ArcSystem =
#       NS_BeamSplashArc, ZoneMaterial = M_BeamSplashZone, the arc's start / end parameter names from the copy.
# Prints what it did and the user parameters it found in the Niagara copy.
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


def user_parameters(asset_path):
    """Names that look like Niagara user parameters, read from the package's name table (no Niagara Python API for it)."""
    try:
        data = open(package_file(asset_path), 'rb').read()
    except Exception as e:
        log('cannot read %s: %r' % (asset_path, e))
        return [], False
    names = set()
    for m in re.finditer(rb'User\.([A-Za-z0-9 _]{1,48})\x00', data):
        names.add(m.group(1).decode('ascii', 'replace'))
    for m in re.finditer(rb'\x00(Beam [A-Za-z]{1,16})\x00', data):
        names.add(m.group(1).decode('ascii', 'replace'))
    return sorted(names), (b'bLocalSpace' in data)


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
params, local_space = user_parameters(NS_PATH)
log('user parameters in the copy: %s; an emitter in local space: %s' % (params, local_space))
start_param = 'Beam Start' if 'Beam Start' in params else None
end_param = 'Beam End' if 'Beam End' in params else None
if not start_param or not end_param:
    log('WARNING: "Beam Start" / "Beam End" not both found; GC_BeamSplash keeps its defaults, check the arc parameters by hand')

# 2. The zone material
if EAL.does_asset_exist(MAT_PATH):
    mat = EAL.load_asset(MAT_PATH)
    MEL.delete_all_material_expressions(mat)
    log('rebuilding ' + MAT_PATH)
else:
    mat = TOOLS.create_asset('M_BeamSplashZone', SPLASH_DIR, unreal.Material, unreal.MaterialFactoryNew())
    log('created ' + MAT_PATH)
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
        return v.get_path_name() if hasattr(v, 'get_path_name') else str(v)
    except Exception as e:
        return '<%s: %r>' % (name, e)
log('cue tag %s, name %s, arc %s, zone material %s, parameters %s / %s' % tuple(prop(cdo, n) for n in (
    'gameplay_cue_tag', 'gameplay_cue_name', 'arc_system', 'zone_material', 'arc_start_parameter', 'arc_end_parameter')))
log('done')
