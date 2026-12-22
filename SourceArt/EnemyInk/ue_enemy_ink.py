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
import shutil
import time
import traceback

import unreal

INK_DIR = "/Game/Assets/Enemies/EnemyInk"
SENTINEL_DIR = "/Game/MechSentinel"
BURROWER_DIR = "/Game/Assets/Enemies/Burrower"
SENTINEL_CONFIG = SENTINEL_DIR + "/Data/DA_MechSentinelConfig"
TENTACLE = SENTINEL_DIR + "/Materials/M_MechSentinelTentacle"
BURROWER = BURROWER_DIR + "/SK_Burrower"

# Written into every material as a comment. Raise it when the wiring below changes: code and default values alone are
# updated in place, but a graph with another wiring has to be built from scratch.
VERSION = "EnemyInk v1"
# Values that belong to the textures and meshes: always set on the instances, unlike the ones meant for tuning.
BUILT_VALUES = ("InkDistMax", "InkDistNeg", "ShellBuilt")

MEL = unreal.MaterialEditingLibrary
EAL = unreal.EditorAssetLibrary


class Abort(Exception):
    pass


def log(message):
    unreal.log("EnemyInk: " + message)


def warn(message):
    unreal.log_warning("EnemyInk: " + message)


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


# ---------------------------------------------------------------------------------------------------------------------
# Files and packages

def package_file(asset):
    content = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    return os.path.normpath(os.path.join(content, asset[len("/Game/"):] + ".uasset"))


def check_source(path):
    if not os.path.isfile(path):
        raise Abort("%s is missing." % path)
    with open(path, "rb") as handle:
        if handle.read(20).startswith(b"version https://git"):
            raise Abort("%s is a Git LFS pointer, not the file: run 'git lfs pull'." % path)


def is_playing():
    editor = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    return bool(editor and editor.is_in_play_in_editor())


def back_up(assets):
    """Copies the files of the assets that exist. Refuses if one has unsaved changes or was not downloaded."""
    dirty = {str(p.get_name()) for p in unreal.EditorLoadingAndSavingUtils.get_dirty_content_packages()}
    unsaved = [a for a in assets if a in dirty]
    if unsaved:
        raise Abort("save or revert these first, they have unsaved changes: %s" % ", ".join(unsaved))
    folder = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir()), "EnemyInk", "backup_" + time.strftime("%Y%m%d_%H%M%S"))
    count = 0
    for asset in assets:
        source = package_file(asset)
        if os.path.isfile(source):
            check_source(source)
            target = os.path.join(folder, asset[len("/Game/"):] + ".uasset")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(source, target)
            count += 1
    if count:
        log("copied %d existing assets to %s" % (count, folder))


def close_editors(assets):
    """An open asset editor works on its own copy and would write it back over the new one."""
    editors = unreal.get_editor_subsystem(unreal.AssetEditorSubsystem)
    for asset in assets if editors else ():
        if EAL.does_asset_exist(asset):
            editors.close_all_editors_for_asset(unreal.load_asset(asset))


def save(assets):
    for asset in assets:
        if not EAL.save_loaded_asset(asset, False):
            raise Abort("could not save %s (read only?)." % asset.get_path_name())
    log("saved %d assets" % len(assets))


def enum_value(enum, key):
    """The member of an Unreal enum whose name contains key, underscores ignored: their spelling changes between versions."""
    names = [n for n in dir(enum) if key in n.replace("_", "").lower()]
    if not names:
        raise Abort("unreal.%s has no member like %s" % (enum.__name__, key))
    return getattr(enum, min(names, key=len))  # the shortest: TAN_HALF_FIELD_OF_VIEW, not COTAN_HALF_FIELD_OF_VIEW


# ---------------------------------------------------------------------------------------------------------------------
# Textures

def import_textures(folder, pictures):
    """pictures: asset name -> file. The ending of the name says what it is (see enemy_ink_bake.py). Returns the textures."""
    tasks = []
    for name, path in pictures.items():
        task = unreal.AssetImportTask()
        for key, value in dict(filename=path, destination_path=folder, destination_name=name, automated=True, replace_existing=True, save=False).items():
            task.set_editor_property(key, value)
        tasks.append(task)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)
    out = {}
    for name in pictures:
        texture = unreal.load_asset(folder + "/" + name)
        if not isinstance(texture, unreal.Texture2D):
            raise Abort("could not import %s" % pictures[name])
        light, brush = name.endswith("_Light"), name.endswith("_Brush")
        edge = unreal.TextureAddress.TA_WRAP if brush else unreal.TextureAddress.TA_CLAMP
        for key, value in dict(
                srgb=False, flip_green_channel=False, virtual_texture_streaming=False, address_x=edge, address_y=edge,
                compression_settings=unreal.TextureCompressionSettings.TC_NORMALMAP if light else unreal.TextureCompressionSettings.TC_BC7,
                lod_group=unreal.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP if light else unreal.TextureGroup.TEXTUREGROUP_WORLD,
                filter=unreal.TextureFilter.TF_TRILINEAR).items():
            if texture.get_editor_property(key) != value:
                texture.set_editor_property(key, value)
        out[name] = texture
    log("imported %s" % ", ".join(out))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Material graphs

class Graph:
    """Writes a material's nodes. Parameters are made when they are first needed, and an input of a Custom node that is named
    like a parameter gets that parameter, so the code in enemy_ink_look.py decides what a material needs."""

    def __init__(self, material, top=0):
        self.material, self.top = material, top
        self.rows, self.nodes = {}, {}
        # name -> (default, group, what it does)
        self.scalars = {n: (v, group, note) for n, v, _, group, note in K.SCALARS + K.SHELL_SCALARS}
        self.scalars.update({n: (v, group, note) for n, v, group, note in K.TENTACLE_SCALARS + K.STATE_SCALARS})
        self.colors = {K.parameter_name(zone, tone): (c, "Colours: " + zone) for zone in K.ZONES for tone, c in zip(K.TONES, K.ZONE_COLORS[zone])}
        self.colors.update({n: (c, "Colours") for n, c in K.EXTRA_COLORS.items()})
        self.colors.update({"Lens%d" % i: (c, "Eyes") for i, c in enumerate(K.LENS_COLORS)})
        self.colors.update({n: (c, "Swarm") for n, c in K.BUFF_RIM_COLORS + K.EYE_BUFF_COLORS})

    def node(self, cls, column, **properties):
        row = self.rows.get(column, 0)
        self.rows[column] = row + 1
        node = MEL.create_material_expression(self.material, cls, -420 * column, self.top + 170 * row)
        for key, value in properties.items():
            node.set_editor_property(key, value)
        return node

    def wire(self, source, target, *pins):
        """source: a node or (node, output name). pins: names to try, for pins whose name changed between versions."""
        node, output = source if isinstance(source, tuple) else (source, "")
        if not any(MEL.connect_material_expressions(node, output, target, pin) for pin in pins or ("",)):
            raise Abort("could not connect %s %s to %s %s" % (type(node).__name__, output, type(target).__name__, "/".join(pins)))
        return target

    def math(self, cls, a, b, column=2, pins=("A", "B")):
        node = self.node(cls, column)
        self.wire(a, node, pins[0])
        return self.wire(b, node, pins[1])

    def once(self, name, make):
        if name not in self.nodes:
            self.nodes[name] = make()
        return self.nodes[name]

    def scalar(self, name):
        value, group, note = self.scalars[name]
        return self.once(name, lambda: self.node(unreal.MaterialExpressionScalarParameter, 6, parameter_name=name, default_value=value, group=group,
                                                 desc=note, sort_priority=list(self.scalars).index(name)))

    def color(self, name):
        rgb, group = self.colors[name]
        return self.once(name, lambda: self.node(unreal.MaterialExpressionVectorParameter, 7, parameter_name=name, group=group,
                                                 default_value=unreal.LinearColor(*rgb, 1.0), sort_priority=list(self.colors).index(name)))

    def view(self, name):
        """What the pixel sizes are worked out from."""
        def make():
            if name == "PixelDepth":
                return self.node(unreal.MaterialExpressionPixelDepth, 5)
            key = {"TanHalfFov": "tanhalffieldofview", "ViewSize": "viewsize"}[name]
            return self.node(unreal.MaterialExpressionViewProperty, 5, property=enum_value(unreal.MaterialExposedViewProperty, key))
        return self.once(name, make)

    def source(self, pin):
        return self.scalar(pin) if pin in self.scalars else self.color(pin) if pin in self.colors else self.view(pin)

    def custom(self, name, column=3, **given):
        """A Custom node with one of the pieces of shader code."""
        returns, inputs, code = K.CODE[name]
        kinds = {K.F1: "FLOAT1", K.F2: "FLOAT2", K.F3: "FLOAT3", K.F4: "FLOAT4"}
        node = self.node(unreal.MaterialExpressionCustom, column, description=name, code=code.strip(),
                         output_type=getattr(unreal.CustomMaterialOutputType, "CMOT_" + kinds[returns]))
        pins = []
        for pin, _ in inputs:
            item = unreal.CustomInput()
            item.set_editor_property("input_name", pin)
            pins.append(item)
        node.set_editor_property("inputs", pins)
        for pin, _ in inputs:
            self.wire(given.pop(pin) if pin in given else self.source(pin), node, pin)
        if given:
            raise Abort("%s has no input %s" % (name, ", ".join(given)))
        return node

    def switch(self, name, yes, no, note=""):
        node = self.node(unreal.MaterialExpressionStaticSwitchParameter, 2, parameter_name=name, default_value=True, group="Switches", desc=note)
        self.wire(yes, node, "True", "A")
        return self.wire(no, node, "False", "B")

    def texture(self, name, default, uv=None, normal=False):
        kind = unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL if normal else unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR
        node = self.node(unreal.MaterialExpressionTextureSampleParameter2D, 5, parameter_name=name, texture=default, sampler_type=kind, group="Textures")
        if uv is not None:
            self.wire(uv, node, "UVs", "Coordinates")
        return node

    def custom_data(self, index, default=0.0):
        """One of the seven values UMechSentinelVisualDataProcessor writes per sentinel."""
        return self.once("Data%d" % index, lambda: self.node(unreal.MaterialExpressionPerInstanceCustomData, 5, data_index=index, const_default_value=default))

    def light(self):
        """Direction to the level's directional light, the way the mech's material reads it."""
        output = light_output()
        if output:
            main = (self.node(unreal.MaterialExpressionMainDirectionalLight, 5), output)
        else:
            main = self.node(unreal.MaterialExpressionCustom, 5, description="MainLight", code="return ResolvedView.DirectionalLightDirection;",
                             output_type=unreal.CustomMaterialOutputType.CMOT_FLOAT3)
        return self.custom("InkLight", 4, Main=main, Fallback=self.node(unreal.MaterialExpressionConstant3Vector, 5, constant=unreal.LinearColor(0.4, -0.2, 0.8, 1.0)))

    def output(self, source, *properties):
        node, output = source if isinstance(source, tuple) else (source, "")
        for name in properties:
            if not MEL.connect_material_property(node, output, getattr(unreal.MaterialProperty, name)):
                raise Abort("could not connect %s to %s" % (type(node).__name__, name))

    def hold(self, color):
        """A colour that looks the same whatever the exposure of the level is."""
        node = self.node(unreal.MaterialExpressionEyeAdaptationInverse, 1)
        self.wire(color, node, "LightValueInput", "LightValue")
        return self.wire(self.scalar("LiftLock"), node, "AlphaInput", "Alpha")

    def paint(self, color, glow=None, after=None):
        """The finished colour: a share of it takes the level's light, the rest holds by itself. glow is added to that rest,
        after on top of everything."""
        self.output(self.math(unreal.MaterialExpressionMultiply, color, self.scalar("LitMix"), 1), "MP_BASE_COLOR")
        lift = self.custom("InkLift", 2, C=color)
        if glow is not None:
            lift = self.math(unreal.MaterialExpressionAdd, lift, glow)
        lift = self.hold(lift)
        if after is not None:
            lift = self.math(unreal.MaterialExpressionAdd, lift, after, 1)
        self.output(lift, "MP_EMISSIVE_COLOR")
        self.output(self.scalar("Roughness"), "MP_ROUGHNESS")
        self.output(self.scalar("Specular"), "MP_SPECULAR")
        self.output(self.node(unreal.MaterialExpressionConstant, 1, r=0.0), "MP_METALLIC")


_light_output = None


def light_output():
    """Name of the direction output of the Main Directional Light node, or '' if there is no such node (tried on a throwaway
    material, because nodes must not be deleted from a material that was loaded from disk)."""
    global _light_output
    if _light_output is None:
        _light_output = ""
        if hasattr(unreal, "MaterialExpressionMainDirectionalLight"):
            node = MEL.create_material_expression(unreal.new_object(unreal.Material), unreal.MaterialExpressionMainDirectionalLight, 0, 0)
            names = [str(n) for n in MEL.get_material_expression_output_names(node)]
            _light_output = next((n for n in names if "direction" in n.lower() or "vector" in n.lower()), "")
            log("Main Directional Light outputs %s, using %s" % (names, _light_output or "the view's light direction instead"))
    return _light_output


def build_surface(g, textures):
    uv = g.node(unreal.MaterialExpressionTextureCoordinate, 6, coordinate_index=1)
    zone = g.wire(uv, g.node(unreal.MaterialExpressionComponentMask, 5, r=True, g=False, b=False, a=False))
    random = g.wire(uv, g.node(unreal.MaterialExpressionComponentMask, 5, r=False, g=True, b=False, a=False))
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
    buffs = g.custom("InkBuffs", N=normal, V=camera, Strokes=g.wire(paint, g.node(unreal.MaterialExpressionComponentMask, 3, r=True, g=False, b=False, a=False)),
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
    g.output(g.switch("SteadyWidth", push, still, "keeps the outline the same width in pixels at any distance. Off is a little faster"), "MP_WORLD_POSITION_OFFSET")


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


def refresh(material):
    """Brings the code and the default values of a graph this script built up to date. No node is made or deleted."""
    g, changed = Graph(material), 0
    for node in MEL.get_material_expressions(material):
        if isinstance(node, unreal.MaterialExpressionCustom) and str(node.get_editor_property("description")) in K.CODE:
            want = dict(code=K.CODE[str(node.get_editor_property("description"))][2].strip())
        elif isinstance(node, unreal.MaterialExpressionScalarParameter) and str(node.get_editor_property("parameter_name")) in g.scalars:
            want = dict(default_value=g.scalars[str(node.get_editor_property("parameter_name"))][0])
        elif isinstance(node, unreal.MaterialExpressionVectorParameter) and str(node.get_editor_property("parameter_name")) in g.colors:
            want = dict(default_value=unreal.LinearColor(*g.colors[str(node.get_editor_property("parameter_name"))][0], 1.0))
        else:
            continue
        for key, value in want.items():
            if node.get_editor_property(key) != value:
                node.set_editor_property(key, value)
                changed += 1
    return changed


def make_material(path, textures):
    """Builds the material, or brings the one this script built earlier up to date. Returns it once it compiles."""
    build, unlit, usages = MATERIALS[path]
    folder, name = path.rsplit("/", 1)
    material = unreal.load_asset(path) if EAL.does_asset_exist(path) else None
    if material is None:
        material = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.Material, unreal.MaterialFactoryNew())
        if unlit:
            material.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    elif not isinstance(material, unreal.Material):
        raise Abort("%s exists but is not a material." % path)
    notes = [str(n.get_editor_property("text")) for n in MEL.get_material_expressions(material) if isinstance(n, unreal.MaterialExpressionComment)]
    ours = [n for n in notes if n.startswith("EnemyInk v")]
    if ours and not ours[0].startswith(VERSION + ":"):
        raise Abort("%s was built by another version of this script (%s). Delete it in the Content Browser (instances keep their values and are "
                    "attached again) and run this once more." % (path, ours[0].split(":")[0]))
    if ours:
        what = "%d values updated" % refresh(material)
    else:
        # nodes that were there before stay in the graph, unconnected: deleting them from a loaded material can crash the editor
        before = MEL.get_num_material_expressions(material)
        g = Graph(material, top=1600 if before else 0)
        g.node(unreal.MaterialExpressionComment, 8, text=VERSION + ": built by SourceArt/EnemyInk/ue_enemy_ink.py. Tune the material instances, not this graph.")
        build(g, textures)
        what = "%d nodes" % (MEL.get_num_material_expressions(material) - before)
    for usage in usages:
        MEL.set_base_material_usage(material, getattr(unreal.MaterialUsage, "MATUSAGE_" + usage), True)
    errors = MEL.recompile_material(material)
    if errors:
        raise Abort("%s does not compile:\n  %s" % (path, "\n  ".join(str(e) for e in errors)))
    log("%s: %s, compiles" % (name, what))
    return material


def make_instance(path, parent, creature, switches=None, textures=None):
    """creature: 0 for the sentinels' values, 1 for the Burrower's. They are only written when the instance is new."""
    folder, name = path.rsplit("/", 1)
    new = not EAL.does_asset_exist(path)
    if new:
        instance = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    else:
        instance = unreal.load_asset(path)
        if not isinstance(instance, unreal.MaterialInstanceConstant):
            raise Abort("%s exists but is not a material instance." % path)
    MEL.set_material_instance_parent(instance, parent)
    for key, value in (switches or {}).items():
        MEL.set_material_instance_static_switch_parameter_value(instance, key, value)
    for key, value in (textures or {}).items():
        MEL.set_material_instance_texture_parameter_value(instance, key, value)
    known = {str(n) for n in MEL.get_scalar_parameter_names(parent)}
    for key, sentinel, burrower, _, _ in K.SCALARS + K.SHELL_SCALARS:
        value = burrower if creature and burrower is not None else sentinel
        if key in known and (key in BUILT_VALUES or (new and value != sentinel)):
            MEL.set_material_instance_scalar_parameter_value(instance, key, value)
    MEL.update_material_instance(instance)
    stats = MEL.get_statistics(instance)
    log("%s: %d pixel shader instructions" % (name, stats.get_editor_property("num_pixel_shader_instructions")))
    return instance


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
        if is_playing():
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
        back_up(existing)
        close_editors(existing)

        textures = {}
        for folder, files in pictures.items():
            textures.update(import_textures(folder, files))
        masters = {path: make_material(path, textures) for path in MATERIALS if path != TENTACLE}
        save(list(textures.values()) + list(masters.values()))

        touched = True
        if sentinel:
            masters[TENTACLE] = make_material(TENTACLE, textures)
            save([masters[TENTACLE]] + dress_sentinels(masters, textures))
        if burrower:
            save(dress_burrower(masters, textures))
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
