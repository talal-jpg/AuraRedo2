# Mech Sentinel - Unreal Editor import helper.
# Run inside the editor, with Play In Editor stopped: Tools > Execute Python Script... (Python Editor Script Plugin enabled).
#
# 1. Imports the four FBX files from Export/ into /Game/MechSentinel/Meshes (sockets SOCKET_Tentacle_XX become
#    static mesh sockets Tentacle_XX on SM_MechSentinel_Head) and checks size, slots and sockets. The head is high poly
#    (~520k triangles, plus its outline) and is switched to Nanite, so a big swarm of them should cost about what the
#    old low-poly head did.
# 2. Imports the head's textures, builds the materials of the comic look and puts them on the meshes. That part is
#    ../EnemyInk/ue_enemy_ink.py, which does the same for the Burrower: run that one instead to update both creatures.
#
# Re-running is safe: values you changed in the material instances stay. Importing this file as a module
# (import ue_import_mech_sentinel) runs nothing; call main().
# The Niagara system itself is built with the recipe in MyMechEntitySystemReadme.md ("Tentacles").

import importlib.util
import json
import os

import unreal

HERE = os.path.dirname(os.path.abspath(__file__))
EXPORT_DIR = os.path.join(HERE, "Export")
MESH_DIR = "/Game/MechSentinel/Meshes"
ASSETS = ["SM_MechSentinel_Head", "SM_MechSentinel_Far", "SM_MechSentinel_Tentacle", "SM_MechSentinel_TentacleTip"]
# High poly meshes drawn with Nanite. The far LOD stays a plain ~2k triangle mesh (it is drawn for the whole far swarm).
NANITE_ASSETS = ["SM_MechSentinel_Head"]
TOLERANCE = 1.5  # cm


def import_meshes(save=True):
    """Imports the four meshes and checks them against Export/meshes.json. Nothing is saved when one comes in wrong."""
    with open(os.path.join(EXPORT_DIR, "meshes.json")) as handle:
        expected = json.load(handle)
    todo = ASSETS
    for old_importer in (False, True):
        _import(todo, old_importer)
        wrong = {name: problem for name, problem in ((n, _problem(n, expected[n])) for n in todo) if problem}
        if not wrong:
            break
        # Unreal re-imports a mesh with the settings stored in it, which can lose the turn from Y up to Z up
        unreal.log_warning("MechSentinel import: %s. Trying Unreal's older FBX importer." % wrong)
        todo = list(wrong)
    if wrong:
        raise RuntimeError("the imported meshes do not match the exported ones, nothing was saved: %s" % wrong)
    enable_nanite(save)
    if save:
        for name in ASSETS:
            unreal.EditorAssetLibrary.save_loaded_asset(unreal.load_asset(MESH_DIR + "/" + name))


def _import(names, old_importer):
    tasks = []
    for name in names:
        task = unreal.AssetImportTask()
        task.filename = os.path.join(EXPORT_DIR, name + ".fbx")
        task.destination_path = MESH_DIR
        task.destination_name = name
        task.automated = True
        task.replace_existing = True
        task.save = False

        options = unreal.FbxImportUI()
        options.import_mesh = True
        options.import_as_skeletal = False
        options.import_materials = False
        options.import_textures = False
        options.import_animations = False
        options.mesh_type_to_import = unreal.FBXImportType.FBXIT_STATIC_MESH
        settings = [options.static_mesh_import_data]
        if old_importer:
            task.factory = unreal.FbxFactory()
            task.replace_existing_settings = True
            options.automated_import_should_detect_type = False
            mesh = unreal.load_asset(MESH_DIR + "/" + name)
            stored = mesh.get_editor_property("asset_import_data") if mesh else None
            if isinstance(stored, unreal.FbxStaticMeshImportData):  # these win over the ones in the task
                settings.append(stored)
        for data in settings:
            data.set_editor_property("combine_meshes", True)
            data.set_editor_property("auto_generate_collision", False)
            data.set_editor_property("generate_lightmap_u_vs", False)
            data.set_editor_property("normal_import_method", unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS)
            data.set_editor_property("convert_scene", True)
            data.set_editor_property("transform_vertex_to_absolute", True)
        task.options = options
        tasks.append(task)

    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)
    for task in tasks:
        unreal.log("MechSentinel import: %s -> %s" % (os.path.basename(task.filename), list(task.imported_object_paths)))


def _problem(name, expected):
    """What is wrong with an imported mesh, or an empty string."""
    mesh = unreal.load_asset(MESH_DIR + "/" + name)
    if not mesh:
        return "not imported"
    box = mesh.get_bounding_box()
    got = [[p.x, p.y, p.z] for p in (box.min, box.max)]
    if max(abs(a - b) for one, other in zip(got, (expected["min"], expected["max"])) for a, b in zip(one, other)) > TOLERANCE:
        return "it spans %s, expected %s to %s" % (got, expected["min"], expected["max"])
    missing = [slot for slot in expected["slots"] if mesh.get_material_index(slot) < 0]
    if missing:
        return "material slots %s are missing" % missing
    for socket, place in expected["sockets"].items():
        # UStaticMesh.Sockets is protected in Python (5.8): look the sockets up by name instead
        found = mesh.find_socket(socket)
        if not found:
            return "socket %s is missing" % socket
        at = found.get_editor_property("relative_location")
        if max(abs(a - b) for a, b in zip((at.x, at.y, at.z), place)) > TOLERANCE:
            return "socket %s is at %s, expected %s" % (socket, (at.x, at.y, at.z), place)
    return ""


def enable_nanite(save=True):
    """Turns Nanite on for NANITE_ASSETS (re-import keeps it, this just makes sure)."""
    subsystem = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    for name in NANITE_ASSETS:
        mesh = unreal.load_asset(MESH_DIR + "/" + name)
        if not mesh:
            continue
        settings = subsystem.get_nanite_settings(mesh)
        if settings.enabled:
            unreal.log("%s: Nanite already on" % name)
            continue
        settings.enabled = True
        subsystem.set_nanite_settings(mesh, settings, True)  # apply_changes: rebuilds the mesh
        if save:
            unreal.EditorAssetLibrary.save_loaded_asset(mesh)
        unreal.log("%s: Nanite on" % name)


def main():
    path = os.path.join(os.path.dirname(HERE), "EnemyInk", "ue_enemy_ink.py")
    spec = importlib.util.spec_from_file_location("ue_enemy_ink", path)
    look = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(look)
    # it calls import_meshes() at the right moment: after its materials compile, and with a backup made
    if look.main(sentinel=True, burrower=False):
        unreal.log("MechSentinel: next, build NS_MechSentinelTentacles (README section 15) and the entity config (README section 1), "
                   "if you do not have them yet.")


# Run as a script (Tools > Execute Python Script, or executed by a tool): do the import. ue_enemy_ink.py loads this file
# as the module "ue_import_mech_sentinel" for import_meshes(), and then nothing runs.
if __name__ != "ue_import_mech_sentinel":
    main()
