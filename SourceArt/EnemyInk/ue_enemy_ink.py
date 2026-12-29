# Enemy ink look - imports the sentinels' and the Burrower's meshes and textures, builds the materials of their comic look
# and puts them on the meshes. Run it inside the Unreal Editor, with Play In Editor stopped:
#
#   Tools > Execute Python Script... > SourceArt/EnemyInk/ue_enemy_ink.py     (Python Editor Script Plugin enabled)
#
# It makes or updates:
#   /Game/Assets/Enemies/EnemyInk    M_EnemyInk (painted surfaces), M_EnemyInkEyes (lenses), M_EnemyInkOutline (outer line),
#                                    T_EnemyInk_Brush
#   /Game/MechSentinel               the four meshes (now with an outline and a second UV set), T_MechSentinel_Head_*,
#                                    MI_MechSentinel_Head / Far / Claw / Eyes / Outline. M_MechSentinelTentacle is rewired in
#                                    place, so the Niagara system needs no change
#   /Game/Assets/Enemies/Burrower    SK_Burrower (same skeleton, physics asset and settings), T_Burrower_*,
#                                    MI_Burrower_Body / Outline
#
# Nothing that exists is touched before all new materials compile. Existing assets are copied to
# Saved/EnemyInk/backup_<time> first, and a creature is only saved when all of its steps worked.
# Running it again is safe: shader code and defaults of the materials are brought up to date, values you changed in the
# material instances stay. Tune the look in the instances (enemy_ink_look.py explains every setting).

import importlib.util
import os
import traceback

import unreal

INK_DIR = "/Game/Assets/Enemies/EnemyInk"
SENTINEL_DIR = "/Game/MechSentinel"
BURROWER_DIR = "/Game/Assets/Enemies/Burrower"
SENTINEL_CONFIG = SENTINEL_DIR + "/Data/DA_MechSentinelConfig"
TENTACLE = SENTINEL_DIR + "/Materials/M_MechSentinelTentacle"
BURROWER = BURROWER_DIR + "/SK_Burrower"

VERSION = "EnemyInk v2"  # raise it when the wiring of the materials below changes (see make_material in ue_ink.py)
# Values that belong to the textures and meshes: always set on the instances, unlike the ones meant for tuning.
BUILT_VALUES = ("InkDistMax", "InkDistNeg", "ShellBuilt")



def script_dir():
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:  # executed without a file name, for example by a tool: the repo layout
        return os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()), "SourceArt", "EnemyInk")


HERE = script_dir()
SENTINEL_ART = os.path.join(os.path.dirname(HERE), "MechSentinel")
BURROWER_ART = os.path.join(os.path.dirname(HERE), "Burrower")


def load_script(path):
    """A script next to this one as a module, read again on every run."""
    name = os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


K = load_script(os.path.join(HERE, "enemy_ink_look.py"))
I = load_script(os.path.join(HERE, "ue_ink.py"))
I.NAME = "EnemyInk"
MEL, EAL, Abort, log, warn, check_source, enum_value = I.MEL, I.EAL, I.Abort, I.log, I.warn, I.check_source, I.enum_value


# ---------------------------------------------------------------------------------------------------------------------
# Material graphs

class Graph(I.Graph):
    def __init__(self, material, top=0):
        scalars = {n: (v, group, note) for n, v, _, group, note in K.SCALARS + K.SHELL_SCALARS}
        scalars.update({n: (v, group, note) for n, v, group, note in K.TENTACLE_SCALARS + K.STATE_SCALARS})
        colors = {K.parameter_name(zone, tone): (c, "Colours: " + zone) for zone in K.ZONES for tone, c in zip(K.TONES, K.ZONE_COLORS[zone])}
        colors.update({n: (c, "Colours") for n, c in K.EXTRA_COLORS.items()})
        colors.update({"Lens%d" % i: (c, "Eyes") for i, c in enumerate(K.LENS_COLORS)})
        colors.update({n: (c, "Swarm") for n, c in K.BUFF_RIM_COLORS + K.EYE_BUFF_COLORS})
        super().__init__(material, K.CODE, scalars, colors, top)

    def custom_data(self, index, default=0.0):
        """One of the seven values UMechSentinelVisualDataProcessor writes per sentinel."""
        return self.once("Data%d" % index, lambda: self.node(unreal.MaterialExpressionPerInstanceCustomData, 5, data_index=index, const_default_value=default))


def build_surface(g, textures):
    uv = g.node(unreal.MaterialExpressionTextureCoordinate, 6, coordinate_index=1)
    zone, random = g.mask(uv, "r"), g.mask(uv, "g")
    note = "off: plain colours per part, for simple meshes seen from far away"
    ink = g.switch("HasTextures", (g.texture("Ink", textures["T_MechSentinel_Head_Ink"]), "RGBA"), g.custom("InkPlainInk", 4), note)
    paint = g.switch("HasTextures", (g.texture("Paint", textures["T_MechSentinel_Head_Paint"]), "RGBA"), g.custom("InkPlainPaint", 4, Random=random), note)
    straight = g.node(unreal.MaterialExpressionConstant3Vector, 5, constant=unreal.LinearColor(0.0, 0.0, 1.0, 1.0))
    g.output(g.switch("HasTextures", (g.texture("Light", textures["T_MechSentinel_Head_Light"], normal=True), "RGB"), straight, note), "MP_NORMAL")

    normal, camera = g.node(unreal.MaterialExpressionPixelNormalWS, 5), g.node(unreal.MaterialExpressionCameraVectorWS, 5)
    tones = {tone: g.custom("InkPick", 4, Zone=zone, **{"C%d" % i: g.color(K.parameter_name(z, tone)) for i, z in enumerate(K.ZONES)}) for tone in K.TONES}
    color = g.custom("InkSurface", Zone=zone, Ink=ink, Paint=paint, N=normal, V=camera, L=g.light(), **tones)
    outline = g.custom("InkSilhouette", Zone=zone, N=g.node(unreal.MaterialExpressionVertexNormalWS, 5), V=camera)
    inked = g.math(unreal.MaterialExpressionLinearInterpolate, color, g.color("InkColor"))
    g.wire(outline, inked, "Alpha")

    note = "reads health, hit flash and buffs from the swarm's custom data"
    hurt = g.custom("InkDamage", Color=inked, Health=g.custom_data(1, 1.0), Dark=g.scalar("DamagedDarkness"))
    buffs = g.custom("InkBuffs", N=normal, V=camera, Strokes=g.mask(paint, "r", 3),
                     Flash=g.custom_data(2), Armor=g.custom_data(4), Speed=g.custom_data(5), Damage=g.custom_data(6), ArmorColor=g.color("BuffArmorColor"),
                     SpeedColor=g.color("BuffSpeedColor"), DamageColor=g.color("BuffDamageColor"), Intensity=g.scalar("BuffRim"), FlashLevel=g.scalar("HitFlash"))
    g.paint(g.switch("SwarmState", hurt, inked, note), g.switch("SwarmState", buffs, g.node(unreal.MaterialExpressionConstant, 3, r=0.0), note))


def build_eyes(g, textures):
    tint = g.custom("InkEyeTint", Armor=g.custom_data(4), Speed=g.custom_data(5), Damage=g.custom_data(6), ArmorColor=g.color("EyeArmorColor"),
                    SpeedColor=g.color("EyeSpeedColor"), DamageColor=g.color("EyeDamageColor"), Tint=g.scalar("EyeBuffTint"))
    level = g.custom("InkEyeLevel", State=g.custom_data(0), AttackGlow=g.custom_data(3), Time=g.node(unreal.MaterialExpressionTime, 5))
    level = g.math(unreal.MaterialExpressionMultiply, level, g.scalar("EyeBrightness"))
    lens = g.custom("InkLens", 2, N=g.node(unreal.MaterialExpressionVertexNormalWS, 5), V=g.node(unreal.MaterialExpressionCameraVectorWS, 5), Level=level,
                    Tint=tint, **{"C%d" % i: g.color("Lens%d" % i) for i in range(5)})
    g.output(g.hold(lens), "MP_EMISSIVE_COLOR")


def build_outline(g, textures):
    g.output(g.hold(g.custom("InkLift", C=g.color("InkColor"))), "MP_EMISSIVE_COLOR")
    # the depth of a vertex: Pixel Depth does not exist in the vertex shader
    here = g.node(unreal.MaterialExpressionWorldPosition, 5, world_position_shader_offset=enum_value(unreal.WorldPositionIncludedOffsets, "camerarelativenooffsets"))
    ahead = g.node(unreal.MaterialExpressionTransform, 4, transform_source_type=enum_value(unreal.MaterialVectorCoordTransformSource, "view"),
                   transform_type=enum_value(unreal.MaterialVectorCoordTransform, "world"))
    g.wire(g.node(unreal.MaterialExpressionConstant3Vector, 5, constant=unreal.LinearColor(0.0, 0.0, 1.0, 1.0)), ahead)
    push = g.custom("InkShellPush", PixelDepth=g.math(unreal.MaterialExpressionDotProduct, here, ahead, 4))
    push = g.math(unreal.MaterialExpressionMultiply, g.node(unreal.MaterialExpressionVertexNormalWS, 5), push)
    still = g.node(unreal.MaterialExpressionConstant3Vector, 3, constant=unreal.LinearColor(0.0, 0.0, 0.0, 1.0))
    g.output(g.switch("SteadyWidth", push, still, "keeps the outline equally thick on screen at any distance. Off is a little faster"), "MP_WORLD_POSITION_OFFSET")


def build_tentacle(g, textures):
    uv = g.node(unreal.MaterialExpressionTextureCoordinate, 5)
    brush = g.texture("Brush", textures["T_EnemyInk_Brush"], g.custom("InkBrushUV", 6, UV=uv))
    colors = {"%s%d" % (letter, i): g.color(K.parameter_name(zone, tone)) for letter, zone in (("A", "armor2"), ("B", "accent"), ("C", "bone")) for i, tone in enumerate(K.TONES)}
    color = g.custom("InkTentacle", UV=uv, Brush=(brush, "RGBA"), N=g.node(unreal.MaterialExpressionPixelNormalWS, 5), V=g.node(unreal.MaterialExpressionCameraVectorWS, 5),
                     L=g.light(), SilWidthPx=g.scalar("TentacleSilPx"), SilFadeStart=g.scalar("TentacleSilFadeStart"), SilFadeEnd=g.scalar("TentacleSilFadeEnd"), **colors)
    # the Niagara system writes the attack glow into the particle colour: rgb = colour, a = strength
    glow = g.node(unreal.MaterialExpressionParticleColor, 3)
    g.paint(color, after=g.math(unreal.MaterialExpressionMultiply, glow, (glow, "A")))


# path: (graph, unlit, where it is used)
MATERIALS = {
    INK_DIR + "/M_EnemyInk": (build_surface, False, ("INSTANCED_STATIC_MESHES", "NANITE", "SKELETAL_MESH", "NIAGARA_MESH_PARTICLES")),
    INK_DIR + "/M_EnemyInkEyes": (build_eyes, True, ("INSTANCED_STATIC_MESHES", "NANITE")),
    INK_DIR + "/M_EnemyInkOutline": (build_outline, True, ("INSTANCED_STATIC_MESHES", "NANITE", "SKELETAL_MESH", "NIAGARA_MESH_PARTICLES")),
    TENTACLE: (build_tentacle, False, ("NIAGARA_RIBBONS", "NIAGARA_MESH_PARTICLES")),
}


def make_material(path, textures):
    build, unlit, usages = MATERIALS[path]
    return I.make_material(path, VERSION, "SourceArt/EnemyInk/ue_enemy_ink.py", Graph, lambda g: build(g, textures), usages, unlit)


def make_instance(path, parent, creature, switches=None, textures=None):
    """creature: 0 for the sentinels' values, 1 for the Burrower's."""
    values = {n: (sentinel, burrower if creature and burrower is not None else sentinel) for n, sentinel, burrower, _, _ in K.SCALARS + K.SHELL_SCALARS}
    return I.make_instance(path, parent, switches, textures, fixed={n: v for n, (_, v) in values.items() if n in BUILT_VALUES},
                           start={n: v for n, (default, v) in values.items() if v != default})


def import_textures(folder, pictures):
    """The ending of a name says what the picture is (see enemy_ink_bake.py)."""
    return I.import_textures(folder, pictures, [n for n in pictures if n.endswith("_Light")], [n for n in pictures if n.endswith("_Brush")])


# ---------------------------------------------------------------------------------------------------------------------
# Sentinels

SENTINEL_PICTURES = ["T_MechSentinel_Head_" + n for n in ("Ink", "Paint", "Light")]
SENTINEL_FILES = ["SM_MechSentinel_Head", "SM_MechSentinel_Far", "SM_MechSentinel_Tentacle", "SM_MechSentinel_TentacleTip"]
SENTINEL_INSTANCES = ["MI_MechSentinel_" + n for n in ("Head", "Far", "Claw", "Eyes", "Outline")]
# which instance goes on which slot
SENTINEL_SLOTS = {
    "SM_MechSentinel_Head": {"MI_MechSentinel_Body": "MI_MechSentinel_Head", "MI_MechSentinel_Eyes": "MI_MechSentinel_Eyes", "MI_MechSentinel_Outline": "MI_MechSentinel_Outline"},
    "SM_MechSentinel_Far": {"MI_MechSentinel_Body": "MI_MechSentinel_Far", "MI_MechSentinel_Eyes": "MI_MechSentinel_Eyes"},
    "SM_MechSentinel_Tentacle": {"MI_MechSentinel_Body": "MI_MechSentinel_Claw", "MI_MechSentinel_Eyes": "MI_MechSentinel_Eyes"},
    "SM_MechSentinel_TentacleTip": {"MI_MechSentinel_Body": "MI_MechSentinel_Claw", "MI_MechSentinel_Outline": "MI_MechSentinel_Outline"},
}


def dress_sentinels(masters, textures):
    folder = SENTINEL_DIR + "/Materials/"
    pages = {n: textures["T_MechSentinel_Head_" + n] for n in ("Ink", "Paint", "Light")}
    surface = masters[INK_DIR + "/M_EnemyInk"]
    made = {
        "MI_MechSentinel_Head": make_instance(folder + "MI_MechSentinel_Head", surface, 0, dict(HasTextures=True, SwarmState=True), pages),
        "MI_MechSentinel_Far": make_instance(folder + "MI_MechSentinel_Far", surface, 0, dict(HasTextures=False, SwarmState=True)),
        "MI_MechSentinel_Claw": make_instance(folder + "MI_MechSentinel_Claw", surface, 0, dict(HasTextures=False, SwarmState=False)),
        "MI_MechSentinel_Eyes": make_instance(folder + "MI_MechSentinel_Eyes", masters[INK_DIR + "/M_EnemyInkEyes"], 0),
        "MI_MechSentinel_Outline": make_instance(folder + "MI_MechSentinel_Outline", masters[INK_DIR + "/M_EnemyInkOutline"], 0),
    }
    load_script(os.path.join(SENTINEL_ART, "ue_import_mech_sentinel.py")).import_meshes(save=False)
    editor = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    meshes = []
    for name, slots in SENTINEL_SLOTS.items():
        mesh = unreal.load_asset(SENTINEL_DIR + "/Meshes/" + name)
        for slot, instance in slots.items():
            index = mesh.get_material_index(slot)
            if index < 0:
                raise Abort("%s has no slot %s: was the import skipped?" % (name, slot))
            mesh.set_material(index, made[instance])
        if name == "SM_MechSentinel_Head":  # 4096 px textures need exact UVs
            settings = editor.get_lod_build_settings(mesh, 0)
            if not settings.get_editor_property("use_full_precision_u_vs"):
                settings.set_editor_property("use_full_precision_u_vs", True)
                editor.set_lod_build_settings(mesh, 0, settings)
        outline = mesh.get_material_index("MI_MechSentinel_Outline")
        for lod in range(editor.get_lod_count(mesh)):
            for section in range(mesh.get_num_sections(lod)):
                if outline >= 0 and editor.get_lod_material_slot(mesh, lod, section) == outline:
                    editor.enable_section_cast_shadow(mesh, False, lod, section)
                    editor.enable_section_affect_distance_field_lighting(mesh, False, lod, section)
                    editor.enable_section_visible_in_ray_tracing(mesh, False, lod, section)
        meshes.append(mesh)
    changed = list(made.values()) + meshes
    config = clear_overrides()
    return changed + ([config] if config else [])


def clear_overrides():
    """The swarm's config can carry its own materials, which would hide the new ones. Returns the config if it was changed."""
    config = unreal.load_asset(SENTINEL_CONFIG) if EAL.does_asset_exist(SENTINEL_CONFIG) else None
    if not config:
        warn("%s not found: check that no material overrides are set in your swarm's Visualization trait." % SENTINEL_CONFIG)
        return None
    for trait in config.get_editor_property("config").get_editor_property("traits") or []:
        if not isinstance(trait, unreal.MassVisualizationTrait_Copy):
            continue
        desc = trait.get_editor_property("static_mesh_instance_desc")
        names = [m.get_name() for m in desc.get_editor_property("material_overrides") if m]
        if set(names) & {"M_MechSentinelBody", "M_MechSentinelEyes"}:
            desc.set_editor_property("material_overrides", [])
            trait.set_editor_property("static_mesh_instance_desc", desc)
            log("removed the old material overrides %s from %s" % (names, SENTINEL_CONFIG))
            return config
        if names:
            warn("%s overrides the sentinels' materials with %s: clear them to see the new look." % (SENTINEL_CONFIG, names))
    return None


# ---------------------------------------------------------------------------------------------------------------------
# Burrower

BURROWER_FBX = os.path.join(BURROWER_ART, "Burrower_Ink_UE.fbx")
BURROWER_PICTURES = ["T_Burrower_" + n for n in ("Ink", "Paint", "Light")]
BURROWER_SLOTS = {"MI_Burrower_Body": "MI_Burrower_Body", "MI_Burrower_Outline": "MI_Burrower_Outline"}


def import_burrower():
    """Imports the FBX over SK_Burrower. A re-import uses the settings stored in the asset (Docs/Burrower/scripts/bw_02_import.py
    set them: imported normals, no unit tricks), so only the file changes."""
    mesh = unreal.load_asset(BURROWER)
    data = mesh.get_editor_property("asset_import_data")
    data.scripted_add_filename(BURROWER_FBX, 0, "")
    if type(data).__name__ == "InterchangeAssetImportData":
        options = unreal.ImportAssetParameters()
        options.set_editor_property("is_automated", True)
        options.set_editor_property("replace_existing", True)
        unreal.InterchangeManager.get_interchange_manager_scripted().reimport_asset(mesh, options)
        return unreal.load_asset(BURROWER)
    normals = unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS
    if data.get_editor_property("normal_import_method") != normals:
        data.set_editor_property("normal_import_method", normals)
    options = unreal.FbxImportUI()
    for key, value in dict(
            import_mesh=True, import_as_skeletal=True, mesh_type_to_import=unreal.FBXImportType.FBXIT_SKELETAL_MESH,
            original_import_type=unreal.FBXImportType.FBXIT_SKELETAL_MESH, automated_import_should_detect_type=False, override_full_name=True,
            create_physics_asset=False, import_animations=False, import_materials=False, import_textures=False,
            skeleton=mesh.get_editor_property("skeleton")).items():
        options.set_editor_property(key, value)
    details = options.get_editor_property("skeletal_mesh_import_data")
    for key, value in dict(normal_import_method=normals, convert_scene=True, force_front_x_axis=False, convert_scene_unit=False, import_uniform_scale=1.0,
                           import_morph_targets=False, use_t0_as_ref_pose=False, update_skeleton_reference_pose=False).items():
        details.set_editor_property(key, value)
    task = unreal.AssetImportTask()
    # an explicit factory: without one, Interchange takes over and drops some of these options
    for key, value in dict(filename=BURROWER_FBX, destination_path=BURROWER_DIR, destination_name="SK_Burrower", replace_existing=True,
                           replace_existing_settings=False, automated=True, save=False, factory=unreal.FbxFactory(), options=options).items():
        task.set_editor_property(key, value)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    return unreal.load_asset(BURROWER)


def exact_uvs(mesh):
    """4096 px textures need full UVs, and corners must not be merged when their UVs are a few pixels apart: the parts of the
    texture lie that close together."""
    settings, changed = unreal.SkeletalMeshEditorSubsystem.get_lod_build_settings(mesh, 0), False
    for key, value in dict(use_full_precision_u_vs=True, threshold_uv=1.0 / 65536.0, recompute_normals=False).items():
        now = settings.get_editor_property(key)
        if abs(now - value) > 1e-9:
            settings.set_editor_property(key, value)
            changed = True
    if changed:
        unreal.SkeletalMeshEditorSubsystem.set_lod_build_settings(mesh, 0, settings)


def dress_burrower(masters, textures):
    pages = {n: textures["T_Burrower_" + n] for n in ("Ink", "Paint", "Light")}
    made = {
        "MI_Burrower_Body": make_instance(BURROWER_DIR + "/MI_Burrower_Body", masters[INK_DIR + "/M_EnemyInk"], 1, dict(HasTextures=True, SwarmState=False), pages),
        "MI_Burrower_Outline": make_instance(BURROWER_DIR + "/MI_Burrower_Outline", masters[INK_DIR + "/M_EnemyInkOutline"], 1),
    }
    old = unreal.load_asset(BURROWER)
    skeleton, physics, size = old.get_editor_property("skeleton"), old.get_editor_property("physics_asset"), old.get_bounds().box_extent
    nanite = old.get_editor_property("nanite_settings").get_editor_property("enabled")
    exact_uvs(old)
    mesh = import_burrower()
    if mesh.get_editor_property("skeleton") != skeleton:
        raise Abort("SK_Burrower came back with another skeleton (%s)." % mesh.get_editor_property("skeleton"))
    new_size = mesh.get_bounds().box_extent
    if max(abs(new_size.x - size.x), abs(new_size.y - size.y), abs(new_size.z - size.z)) > 12.0:
        raise Abort("SK_Burrower changed size: half extents %s, were %s." % (new_size, size))
    editor = unreal.get_editor_subsystem(unreal.SkeletalMeshEditorSubsystem)
    if mesh.get_editor_property("physics_asset") != physics and physics:
        unreal.SkeletalMeshEditorSubsystem.assign_physics_asset(mesh, physics)
        log("put %s back on SK_Burrower" % physics.get_name())

    exact_uvs(mesh)  # does nothing unless the import reset it

    materials, found = mesh.get_editor_property("materials"), {}
    for i in range(len(materials)):
        slot = materials[i]
        # a re-import can keep the old label on a slot, but not the name it had in the file
        names = {str(slot.get_editor_property("imported_material_slot_name")), str(slot.get_editor_property("material_slot_name"))}
        for name in names & set(BURROWER_SLOTS):
            slot.set_editor_property("material_interface", made[BURROWER_SLOTS[name]])
            materials[i] = slot
            found[name] = i
    used = {editor.get_lod_material_slot(mesh, 0, section) for section in range(editor.get_num_sections(mesh, 0))}
    if set(found) != set(BURROWER_SLOTS) or used != set(found.values()):
        raise Abort("SK_Burrower draws with the slots %s of %s, expected %s." % (
            sorted(used), [str(m.get_editor_property("material_slot_name")) for m in materials], list(BURROWER_SLOTS)))
    mesh.modify()
    mesh.materials = materials  # as an attribute: set_editor_property would build the whole mesh again
    for section in range(editor.get_num_sections(mesh, 0)):
        if editor.get_lod_material_slot(mesh, 0, section) == found["MI_Burrower_Outline"]:
            editor.set_section_cast_shadow(mesh, 0, section, False)
    log("SK_Burrower: %d vertices, %d slots, Nanite %s (was %s)" % (
        editor.get_num_verts(mesh, 0), len(materials), "on" if mesh.get_editor_property("nanite_settings").get_editor_property("enabled") else "off", "on" if nanite else "off"))
    return list(made.values()) + [mesh]


# ---------------------------------------------------------------------------------------------------------------------

def main(sentinel=True, burrower=True):
    """Returns True when everything worked."""
    touched = False
    try:
        if I.is_playing():
            raise Abort("stop Play In Editor first.")
        if burrower and not EAL.does_asset_exist(BURROWER):
            warn("%s not found, so the Burrower is left out (Docs/Burrower/scripts/bw_02_import.py makes it)." % BURROWER)
            burrower = False
        pictures = {INK_DIR: {"T_EnemyInk_Brush": os.path.join(HERE, "Textures", "T_EnemyInk_Brush.png")}}
        # the materials need default textures, so the head's are always imported
        pictures[SENTINEL_DIR + "/Textures"] = {n: os.path.join(SENTINEL_ART, "Textures", n + ".png") for n in SENTINEL_PICTURES}
        sources = []
        existing = list(MATERIALS)
        if sentinel:
            sources += [os.path.join(SENTINEL_ART, "Export", n + ".fbx") for n in SENTINEL_FILES]
            existing += [SENTINEL_DIR + "/Meshes/" + n for n in SENTINEL_FILES] + [SENTINEL_DIR + "/Materials/" + n for n in SENTINEL_INSTANCES] + [SENTINEL_CONFIG]
        if burrower:
            sources.append(BURROWER_FBX)
            pictures[BURROWER_DIR + "/Textures"] = {n: os.path.join(BURROWER_ART, "Textures", n + ".png") for n in BURROWER_PICTURES}
            existing += [BURROWER] + [BURROWER_DIR + "/" + n for n in BURROWER_SLOTS]
        existing += [folder + "/" + n for folder, files in pictures.items() for n in files]
        for path in sources + [p for files in pictures.values() for p in files.values()]:
            check_source(path)
        I.back_up(existing)
        I.close_editors(existing)

        textures = {}
        for folder, files in pictures.items():
            textures.update(import_textures(folder, files))
        masters = {path: make_material(path, textures) for path in MATERIALS if path != TENTACLE}
        I.save(list(textures.values()) + list(masters.values()))

        touched = True
        if sentinel:
            masters[TENTACLE] = make_material(TENTACLE, textures)
            I.save([masters[TENTACLE]] + dress_sentinels(masters, textures))
        if burrower:
            I.save(dress_burrower(masters, textures))
    except Exception as error:
        text = str(error) if isinstance(error, Abort) else traceback.format_exc()
        unreal.log_error("EnemyInk: stopped. %s" % text)
        if touched:
            unreal.log_error("EnemyInk: the creature it was working on is NOT saved. Restart the editor without saving to drop the half-finished changes.")
        return False
    log("done. Open StartupMap and look at them from close and from far away.")
    return True


# Executed as a script: do it. Loaded as a module (ue_import_mech_sentinel.py does that): only when main() is called.
if __name__ != "ue_enemy_ink":
    main()
