# Airship ink look - paints the airship like the mech: imports the texture pages, builds their material and puts it on the hull,
# its details, the moving parts, the props and the turrets. Run it inside the Unreal Editor, with Play In Editor stopped:
#
#   Tools > Execute Python Script... > SourceArt/AirshipInk/ue_airship_ink.py     (Python Editor Script Plugin enabled)
#
# The second round of ship details has to be in the project first (Docs/Airship/scripts/ue/as_90, as_91, as_91b, pull request
# 32): the pages are painted on those meshes. The script stops without changing anything if they are not there.
#
# It makes or updates, in /Game/Assets/MyShip/Drivable:
#   Textures     T_AirshipInk_<Hull, Detail, Moving, Props>_<Paint, Light, Shade>
#   Materials    M_AirshipInk (built here, don't edit)
#                MI_AirshipInk_YellowRust, _MechPaint, _ShieldPlates: a set of colours and settings each. Tune the look here
#                MI_AirshipInk_Look: its Parent is the set the ship wears. Pick another one there to change it
#                MI_AirshipInk_Hull, _Detail, _Moving, _Props: the textures, on the ship's material slots
# and it changes the material slots of SK_Airship, SM_AirshipR3_HullDetail and the two turret meshes, nothing else of them.
# M_AirshipR3 and its instances stay: LOOK = "today" puts them back on the ship.
#
# Existing assets are copied to Saved/AirshipInk/backup_<time> first, and the meshes are only touched and saved when everything
# before worked. Running it again is safe: shader code and defaults are brought up to date, values you changed in the instances
# stay. airship_ink_look.py explains every setting.

import importlib.util
import json
import os
import traceback

import unreal

# "yellow_rust" (the winner), "mech_paint" or "shield_plates"; "today" for the materials the ship had before. Empty: yellow_rust
# the first time, afterwards what MI_AirshipInk_Look says. A tool can set it as AIRSHIP_LOOK.
LOOK = os.environ.get("AIRSHIP_LOOK", "")

SHIP = "/Game/Assets/MyShip/Drivable"
MATERIALS, TEXTURES = SHIP + "/Materials/", SHIP + "/Textures/"
MESH, DETAIL = SHIP + "/SK_Airship", SHIP + "/SM_AirshipR3_HullDetail"
TURRETS = [SHIP + "/Turret/SM_AirshipTurret_Base", SHIP + "/Turret/SM_AirshipTurret_Gun"]
BLUEPRINTS = [SHIP + "/BP_AirshipPawn", SHIP + "/Turret/BP_AirshipTurret"]
MASTER, CURRENT = MATERIALS + "M_AirshipInk", MATERIALS + "MI_AirshipInk_Look"
VERSION = "AirshipInk v1"  # raise it when the wiring in build() changes (see make_material in ue_ink.py)

KINDS = ("Paint", "Light", "Shade")
# page: (the ship's own ink texture, material the ship had before)
PAGES = {"Hull": ("T_AirshipR3_HullInk", "MI_AirshipR3_Hull"), "Detail": ("T_AirshipR3_DetailInk_H", "MI_AirshipR3_HullDetail"),
         "Moving": ("T_AirshipR3_DetailInk_M", "MI_AirshipR3_Moving"), "Props": ("T_AirshipR3_PropsInk", "MI_AirshipR3_Props")}
# material slots of SK_Airship, named as in its FBX file
SLOTS = {"M_Airship": "Hull", "M_AirshipProps": "Props", "M_AirshipR3_Detail": "Moving"}


def script_dir():
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:  # executed without a file name, for example by a tool: the repo layout
        return os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()), "SourceArt", "AirshipInk")


def load_script(path):
    """A script of the repo as a module, read again on every run."""
    name = os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HERE = script_dir()
K = load_script(os.path.join(HERE, "airship_ink_look.py"))
I = load_script(os.path.join(os.path.dirname(HERE), "EnemyInk", "ue_ink.py"))
I.NAME = "AirshipInk"
MEL, EAL, Abort, log, warn = I.MEL, I.EAL, I.Abort, I.log, I.warn


def settings(look):
    """The numbers of a look, and its colours."""
    with open(os.path.join(HERE, "airship_ink_colors.json")) as handle:
        colors = json.load(handle)[look]
    return {**{s[0]: s[1] for s in K.SCALARS}, **K.OWN[look]}, colors


def instance_name(look):
    return "MI_AirshipInk_" + "".join(word.capitalize() for word in look.split("_"))


# ---------------------------------------------------------------------------------------------------------------------
# The material

class Graph(I.Graph):
    """The defaults of the material are the winner's."""

    def __init__(self, material, top=0):
        numbers, colors = settings(K.WINNER)
        super().__init__(material, K.CODE, {name: (numbers[name], group, note) for name, _, group, note in K.SCALARS},
                         {name: (colors[name], "Colours: " + (zone if tone is not None else "lines")) for name, zone, tone in K.color_names()}, top)


def build(g, textures, lines):
    slot = g.mask(g.node(unreal.MaterialExpressionTextureCoordinate, 6, coordinate_index=1), "r")
    zone = g.custom("ShipZone", 5, Slot=slot)
    uv = g.switch("UseUV2", g.node(unreal.MaterialExpressionTextureCoordinate, 6, coordinate_index=2), g.node(unreal.MaterialExpressionTextureCoordinate, 6, coordinate_index=0),
                  "on for the hull, whose pages lie on its third UV set")
    ink = g.texture("Ink", lines, uv)
    paint, light, shade = (g.texture(kind, textures["T_AirshipInk_Hull_" + kind], uv) for kind in KINDS)
    g.output(g.custom("ShipNormal", 4, Light=(light, "RGBA")), "MP_NORMAL")

    normal, camera, sun = g.node(unreal.MaterialExpressionPixelNormalWS, 5), g.node(unreal.MaterialExpressionCameraVectorWS, 5), g.light()
    tones = {"C%d" % i: g.custom("ShipPick", 4, Zone=zone, **{"C%d" % k: g.color(K.parameter_name(z, tone)) for k, z in enumerate(K.ZONES)}) for i, tone in enumerate(K.TONES)}
    color = g.custom("ShipSurface", Zone=zone, Paint=(paint, "RGBA"), Light=(light, "RGBA"), Shade=(shade, "RGBA"), N=normal, V=camera, L=sun, **tones)
    dots = g.switch("HasDots", (ink, "G"), g.node(unreal.MaterialExpressionConstant, 3, r=0.0), "off for the props, whose ink texture has no rivets")
    g.paint(g.custom("ShipInk", 2, Color=color, Slot=slot, Zone=zone, Ink=(ink, "R"), Dots=dots, Strokes=(paint, "R"), N=normal,
                     Round=g.node(unreal.MaterialExpressionVertexNormalWS, 5), V=camera, L=sun))


def make_materials(look, textures):
    """Everything from the material down to the four instances on the ship. Returns the instances by page, and all assets."""
    lines = {page: unreal.load_asset(TEXTURES + ink) for page, (ink, _) in PAGES.items()}
    master = I.make_material(MASTER, VERSION, "SourceArt/AirshipInk/ue_airship_ink.py", Graph, lambda g: build(g, textures, lines["Hull"]), ("SKELETAL_MESH", "NANITE"))
    standard, sets = settings(K.WINNER)[0], {}
    for name in K.LOOKS:
        numbers, colors = settings(name)
        sets[name] = I.make_instance(MATERIALS + instance_name(name), master, start={k: v for k, v in numbers.items() if v != standard[k]},
                                     colors=None if name == K.WINNER else colors)
    # without a wish, a set that was picked by hand in the editor stays
    parent = sets[look or K.WINNER] if look or not EAL.does_asset_exist(CURRENT) else None
    current = I.make_instance(CURRENT, parent)
    worn = {page: I.make_instance(MATERIALS + "MI_AirshipInk_" + page, current, switches=dict(UseUV2=page == "Hull", HasDots=page != "Props"),
                                  textures=dict({kind: textures["T_AirshipInk_%s_%s" % (page, kind)] for kind in KINDS}, Ink=lines[page]),
                                  two_sided=page == "Hull") for page in PAGES}
    return worn, [master] + list(sets.values()) + [current] + list(worn.values())


# ---------------------------------------------------------------------------------------------------------------------
# The ship

def check_ship():
    """The pages fit the meshes of iteration 2 only. Those are recognised by the folder their ink textures came from."""
    before = "Import the airship's second round of details first (Docs/Airship/scripts/ue/as_90, as_91, as_91b; pull request 32)."
    needed = [MESH, DETAIL] + TURRETS + [TEXTURES + ink for ink, _ in PAGES.values()]
    missing = [a for a in needed if not EAL.does_asset_exist(a)]
    if missing:
        raise Abort("%s not found. %s" % (", ".join(missing), before))
    for ink, _ in PAGES.values():
        source = unreal.load_asset(TEXTURES + ink).get_editor_property("asset_import_data").get_first_filename().replace("\\", "/")
        if source.split("/")[-2:-1] != ["i2"]:
            raise Abort("%s was imported from %s, not from SourceArt/Airship/textures/i2. %s" % (ink, source or "an unknown file", before))


def dress(worn):
    """Puts the materials on the ship. worn: page -> material. Returns the meshes."""
    ship = unreal.load_asset(MESH)
    slots, found = ship.get_editor_property("materials"), set()
    for i in range(len(slots)):
        slot = slots[i]
        for name in {str(slot.get_editor_property("imported_material_slot_name")), str(slot.get_editor_property("material_slot_name"))} & set(SLOTS):
            slot.set_editor_property("material_interface", worn[SLOTS[name]])
            slots[i] = slot  # the array hands out copies
            found.add(name)
    if found != set(SLOTS):
        raise Abort("SK_Airship has no material slot %s." % ", ".join(sorted(set(SLOTS) - found)))
    ship.modify()
    ship.materials = slots  # as an attribute: set_editor_property would build the whole mesh again
    meshes = [ship]
    for path, page in [(DETAIL, "Detail")] + [(path, "Props") for path in TURRETS]:
        mesh = unreal.load_asset(path)
        for i in range(len(mesh.get_editor_property("static_materials"))):
            mesh.set_material(i, worn[page])
        meshes.append(mesh)
    return meshes


def find_overrides():
    """Components can carry materials of their own, which would hide the new ones. They are only reported."""
    try:
        library, subsystem = unreal.SubobjectDataBlueprintFunctionLibrary, unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
        for path in BLUEPRINTS:
            for handle in subsystem.k2_gather_subobject_data_for_blueprint(unreal.load_asset(path)) if EAL.does_asset_exist(path) else ():
                component = library.get_object(library.get_data(handle))
                names = [m.get_name() for m in component.get_editor_property("override_materials") if m] if isinstance(component, unreal.MeshComponent) else []
                if any("Airship" in n for n in names):
                    warn("%s has its own materials on %s (%s): clear them there to see the new look." % (path, component.get_name(), ", ".join(names)))
    except Exception as error:
        warn("could not look for material overrides in the ship's blueprints: %s" % error)


def main(look=None):
    """Returns True when everything worked."""
    touched = False
    try:
        look = LOOK if look is None else look
        if look not in ["", "today"] + list(K.LOOKS):
            raise Abort('there is no look "%s": use %s or today.' % (look, ", ".join(K.LOOKS)))
        if I.is_playing():
            raise Abort("stop Play In Editor first.")
        meshes = [MESH, DETAIL] + TURRETS
        if look == "today":
            old = {page: unreal.load_asset(MATERIALS + name) for page, (_, name) in PAGES.items()}
            if not all(old.values()):
                raise Abort("the old materials MI_AirshipR3_* are not in the project any more.")
            I.back_up(meshes)
            I.close_editors(meshes)
            touched = True
            I.save(dress(old))
            log("done, the ship wears the materials it had before.")
            return True

        check_ship()
        files = {"T_AirshipInk_%s_%s" % (page, kind): os.path.join(HERE, "Textures", "T_AirshipInk_%s_%s.png" % (page, kind)) for page in PAGES for kind in KINDS}
        for path in files.values():
            I.check_source(path)
        existing = ([TEXTURES + n for n in files] + [MASTER, CURRENT] + [MATERIALS + instance_name(n) for n in K.LOOKS]
                    + [MATERIALS + "MI_AirshipInk_" + n for n in PAGES] + meshes)
        I.back_up(existing)
        I.close_editors(existing)
        textures = I.import_textures(TEXTURES[:-1], files)
        worn, materials = make_materials(look, textures)
        I.save(list(textures.values()) + materials)
        touched = True
        I.save(dress(worn))
        find_overrides()
    except Exception as error:
        text = str(error) if isinstance(error, Abort) else traceback.format_exc()
        unreal.log_error("AirshipInk: stopped. %s" % text)
        if touched:
            unreal.log_error("AirshipInk: the ship's meshes are NOT saved. Restart the editor without saving to drop the half-finished changes.")
        return False
    log("done, the ship wears %s. Open StartupMap and look at it from the ice, from the deck and from far away."
        % unreal.load_asset(CURRENT).get_editor_property("parent").get_name())
    return True


# Executed as a script: do it. Loaded as a module: only when main() is called.
if __name__ != "ue_airship_ink":
    main()
