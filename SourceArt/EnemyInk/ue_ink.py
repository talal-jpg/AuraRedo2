# Shared by the import scripts of the ink looks, ue_enemy_ink.py (next to this file) and ue_airship_ink.py (../AirshipInk):
# checks and backups, textures, and materials whose nodes are made from the shader code in a look file. It does nothing on its
# own and only works inside the Unreal Editor.
#
# The script that loads it sets NAME, which stands in front of its log lines and names its folder in Saved.

import os
import shutil
import time

import unreal

NAME = "Ink"

MEL = unreal.MaterialEditingLibrary
EAL = unreal.EditorAssetLibrary


class Abort(Exception):
    pass


def log(message):
    unreal.log("%s: %s" % (NAME, message))


def warn(message):
    unreal.log_warning("%s: %s" % (NAME, message))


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
    folder = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir()), NAME, "backup_" + time.strftime("%Y%m%d_%H%M%S"))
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

def import_textures(folder, pictures, normal_maps=(), tiling=()):
    """pictures: asset name -> file. normal_maps are stored as such, all others as plain numbers; tiling ones repeat. Returns
    the textures by name."""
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
        normal = name in normal_maps
        edge = unreal.TextureAddress.TA_WRAP if name in tiling else unreal.TextureAddress.TA_CLAMP
        for key, value in dict(
                srgb=False, flip_green_channel=False, virtual_texture_streaming=False, address_x=edge, address_y=edge,
                compression_settings=unreal.TextureCompressionSettings.TC_NORMALMAP if normal else unreal.TextureCompressionSettings.TC_BC7,
                lod_group=unreal.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP if normal else unreal.TextureGroup.TEXTUREGROUP_WORLD,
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
    like a parameter gets that parameter, so the code in the look file decides what a material needs.
    code: name -> (return type, [(input, type)], HLSL). scalars: name -> (default, group, what it does). colors: name ->
    (colour, group)."""

    def __init__(self, material, code, scalars, colors, top=0):
        self.material, self.code, self.scalars, self.colors, self.top = material, code, scalars, colors, top
        self.rows, self.nodes = {}, {}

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
        returns, inputs, code = self.code[name]
        kinds = {"float": "FLOAT1", "float2": "FLOAT2", "float3": "FLOAT3", "float4": "FLOAT4"}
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

    def mask(self, source, channel, column=5):
        """One channel of a node's output."""
        return self.wire(source, self.node(unreal.MaterialExpressionComponentMask, column, **{c: c == channel for c in "rgba"}))

    def texture(self, name, default, uv=None, normal=False):
        kind = unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL if normal else unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR
        node = self.node(unreal.MaterialExpressionTextureSampleParameter2D, 5, parameter_name=name, texture=default, sampler_type=kind, group="Textures")
        if uv is not None:
            self.wire(uv, node, "UVs", "Coordinates")
        return node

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

    def refresh(self):
        """Brings the code and the default values of a graph that was built earlier up to date. No node is made or deleted."""
        changed = 0
        for node in MEL.get_material_expressions(self.material):
            if isinstance(node, unreal.MaterialExpressionCustom) and str(node.get_editor_property("description")) in self.code:
                want = dict(code=self.code[str(node.get_editor_property("description"))][2].strip())
            elif isinstance(node, unreal.MaterialExpressionScalarParameter) and str(node.get_editor_property("parameter_name")) in self.scalars:
                want = dict(default_value=self.scalars[str(node.get_editor_property("parameter_name"))][0])
            elif isinstance(node, unreal.MaterialExpressionVectorParameter) and str(node.get_editor_property("parameter_name")) in self.colors:
                want = dict(default_value=unreal.LinearColor(*self.colors[str(node.get_editor_property("parameter_name"))][0], 1.0))
            else:
                continue
            for key, value in want.items():
                if node.get_editor_property(key) != value:
                    node.set_editor_property(key, value)
                    changed += 1
        return changed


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


def make_material(path, version, script, graph, build, usages, unlit=False):
    """Builds a material, or brings the one a script built earlier up to date. Returns it once it compiles.
    version: '<name> v<number>', written into the material as a comment. Raise it when the wiring changes: code and default values
    alone are updated in place, but a graph with another wiring has to be built from scratch.
    graph(material, top) makes the Graph, build(graph) its nodes."""
    folder, name = path.rsplit("/", 1)
    material = unreal.load_asset(path) if EAL.does_asset_exist(path) else None
    if material is None:
        material = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.Material, unreal.MaterialFactoryNew())
        if unlit:
            material.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    elif not isinstance(material, unreal.Material):
        raise Abort("%s exists but is not a material." % path)
    notes = [str(n.get_editor_property("text")) for n in MEL.get_material_expressions(material) if isinstance(n, unreal.MaterialExpressionComment)]
    ours = [n for n in notes if n.startswith(version.rstrip("0123456789"))]
    if ours and not ours[0].startswith(version + ":"):
        raise Abort("%s was built by another version of this script (%s). Delete it in the Content Browser (instances keep their values and are "
                    "attached again) and run this once more." % (path, ours[0].split(":")[0]))
    if ours:
        what = "%d values updated" % graph(material, 0).refresh()
    else:
        # nodes that were there before stay in the graph, unconnected: deleting them from a loaded material can crash the editor
        before = MEL.get_num_material_expressions(material)
        g = graph(material, 1600 if before else 0)
        g.node(unreal.MaterialExpressionComment, 8, text="%s: built by %s. Tune the material instances, not this graph." % (version, script))
        build(g)
        what = "%d nodes" % (MEL.get_num_material_expressions(material) - before)
    for usage in usages:
        MEL.set_base_material_usage(material, getattr(unreal.MaterialUsage, "MATUSAGE_" + usage), True)
    errors = MEL.recompile_material(material)
    if errors:
        raise Abort("%s does not compile:\n  %s" % (path, "\n  ".join(str(e) for e in errors)))
    log("%s: %s, compiles" % (name, what))
    return material


def make_instance(path, parent, switches=None, textures=None, fixed=None, start=None, colors=None, two_sided=None):
    """A material instance. Numbers in fixed belong to the textures and meshes and are always set. The ones in start and the colours are
    only set when the instance is new, so that values tuned by hand stay. parent=None leaves the parent of an existing one."""
    folder, name = path.rsplit("/", 1)
    new = not EAL.does_asset_exist(path)
    if new:
        instance = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    else:
        instance = unreal.load_asset(path)
        if not isinstance(instance, unreal.MaterialInstanceConstant):
            raise Abort("%s exists but is not a material instance." % path)
    if parent is not None:
        MEL.set_material_instance_parent(instance, parent)
    for key, value in (switches or {}).items():
        MEL.set_material_instance_static_switch_parameter_value(instance, key, value)
    for key, value in (textures or {}).items():
        MEL.set_material_instance_texture_parameter_value(instance, key, value)
    if fixed or start:
        known = {str(n) for n in MEL.get_scalar_parameter_names(parent)}
        for key, value in {**(start or {} if new else {}), **(fixed or {})}.items():
            if key in known:
                MEL.set_material_instance_scalar_parameter_value(instance, key, value)
    for key, value in (colors or {}).items() if new else ():
        MEL.set_material_instance_vector_parameter_value(instance, key, unreal.LinearColor(*value, 1.0))
    if two_sided is not None:
        overrides = instance.get_editor_property("base_property_overrides")
        overrides.set_editor_property("override_two_sided", two_sided)
        overrides.set_editor_property("two_sided", two_sided)
        instance.set_editor_property("base_property_overrides", overrides)
    MEL.update_material_instance(instance)
    log("%s: %d pixel shader instructions" % (name, MEL.get_statistics(instance).get_editor_property("num_pixel_shader_instructions")))
    return instance
