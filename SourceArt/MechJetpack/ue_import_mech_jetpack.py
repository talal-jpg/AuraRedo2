# Mech jetpacks - Unreal Editor import helper.
# Run inside the editor: Tools > Execute Python Script... (Python Editor Script Plugin enabled), or
#   UnrealEditor-Cmd.exe Aura.uproject -run=pythonscript -script="<repo>/SourceArt/MechJetpack/ue_import_mech_jetpack.py"
#
# 1. Imports the baked textures from Textures/ into /Game/Level/MechChar/JetPack/Textures
#    (Diff = sRGB colour, M / R / AO = linear, TC_Default like the mech's own BodyKit maps, N = DirectX normal map).
# 2. Imports SM_MechJetpack_Back, SM_MechJetpack_Foot_L and SM_MechJetpack_Foot_R from Export/ into
#    /Game/Level/MechChar/JetPack/Meshes. Each mesh has its pivot on the socket it is meant for, and carries
#    nozzle sockets (Nozzle_L / Nozzle_R on the back pack, Nozzle on each foot pack) whose +X axis points along
#    the exhaust, for the jet Niagara systems.
# 3. Creates MI_MechJetpack_Back and MI_MechJetpack_Foot, instances of the mech's own M_MasterMech
#    (texture parameters diff / M / R / N / AO), so the packs get the same stylised lighting, rim and
#    disintegrate effect as the body.
# 4. Assigns the material slots: 0 Body = the new instance, 1 Glow = M_Emissive, 2 Outline = M_Outline
#    (an inverted hull like the mech's own outline section; its shadow casting is switched off).
# 5. Adds the foot sockets FootJetSocket_L / FootJetSocket_R to the mech skeleton (JetPackSocket already exists).
# Re-running is safe: assets are re-imported in place and existing sockets are left alone.
# Importing this file as a module runs nothing; call main().

import os

import unreal

HERE = os.path.dirname(os.path.abspath(__file__))
EXPORT_DIR = os.path.join(HERE, "Export")
TEXTURE_SRC = os.path.join(HERE, "Textures")
ROOT = "/Game/Level/MechChar/JetPack"
MESH_DIR = ROOT + "/Meshes"
TEX_DIR = ROOT + "/Textures"
MAT_DIR = ROOT + "/Materials"

MASTER = "/Game/Level/MechChar/Mats/M_MasterMech"
EMISSIVE = "/Game/Level/MechChar/Mats/Texs/M_Emissive"
OUTLINE = "/Game/Level/MechChar/Mats/M_Outline"
MECH_MESH = "/Game/Assets/Characters/Mech/SKM_mech/SKM_Mech"

# mesh -> material instance, texture set
MESHES = {
    "SM_MechJetpack_Back": "MechJetpack_Back",
    "SM_MechJetpack_Foot_L": "MechJetpack_Foot",
    "SM_MechJetpack_Foot_R": "MechJetpack_Foot",
}
SLOT_NAMES = ["Body", "Glow", "Outline"]

# M_MasterMech texture parameter -> texture suffix (file T_<set>_<suffix>.png)
TEXTURE_PARAMS = {"diff": "Diff", "M": "M", "R": "R", "N": "N", "AO": "AO"}

# Sockets on the mech skeleton, relative to their bone, in the reference pose (values from sockets.json).
# The foot pack meshes are modelled in this frame, so the components need no extra offset.
SKELETON_SOCKETS = {
    "FootJetSocket_L": ("LF_point_3", (0.805, 19.032, 3.209), (-7.932, -92.347, 177.653)),
    "FootJetSocket_R": ("RF_point_3", (-0.805, 19.032, 3.209), (-7.932, -87.653, -177.653)),
}

# Nozzle sockets in mesh space (cm, pitch / yaw / roll). The FBX files already carry them as SOCKET_ nodes;
# these are only used if the importer did not create them.
MESH_SOCKETS = {}  # filled in below from sockets.json when it is present

asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
MEL = unreal.MaterialEditingLibrary
EAL = unreal.EditorAssetLibrary


def _load_mesh_sockets():
    import json
    path = os.path.join(HERE, "sockets.json")
    if os.path.exists(path):
        with open(path) as f:
            data = json.load(f)
        MESH_SOCKETS.update(data.get("static_mesh_sockets", {}))


def _rotator(pyr):
    # unreal.Rotator's positional order is roll, pitch, yaw: always pass keywords.
    return unreal.Rotator(roll=pyr[2], pitch=pyr[0], yaw=pyr[1])


def import_textures():
    tasks = []
    for name in sorted(os.listdir(TEXTURE_SRC)):
        if not name.endswith(".png") or name.endswith("_GL.png"):
            continue
        task = unreal.AssetImportTask()
        task.filename = os.path.join(TEXTURE_SRC, name)
        task.destination_path = TEX_DIR
        task.destination_name = os.path.splitext(name)[0]
        task.automated = True
        task.replace_existing = True
        task.save = False
        tasks.append(task)
    asset_tools.import_asset_tasks(tasks)

    textures = {}
    for task in tasks:
        asset_name = task.destination_name
        tex = unreal.load_asset(TEX_DIR + "/" + asset_name)
        if tex is None:
            unreal.log_error("MechJetpack: texture %s did not import" % asset_name)
            continue
        suffix = asset_name.rsplit("_", 1)[1]
        if suffix == "N":
            tex.set_editor_property("srgb", False)
            tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
            tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP)
            tex.set_editor_property("flip_green_channel", False)  # already DirectX / Unreal convention
        elif suffix == "Diff":
            tex.set_editor_property("srgb", True)
            tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_DEFAULT)
        else:  # M, R, AO: linear, like BodyKit_T2_metalness / BodyKit_T4_ao
            tex.set_editor_property("srgb", False)
            tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_DEFAULT)
        EAL.save_loaded_asset(tex)
        textures[asset_name] = tex
    unreal.log("MechJetpack: textures %s" % sorted(textures))
    return textures


def import_meshes():
    tasks = []
    for name in MESHES:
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
        data = options.static_mesh_import_data
        data.combine_meshes = True
        data.auto_generate_collision = False
        data.generate_lightmap_u_vs = False
        data.normal_import_method = unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS
        task.options = options
        tasks.append(task)
    asset_tools.import_asset_tasks(tasks)
    for task in tasks:
        unreal.log("MechJetpack import: %s -> %s" % (os.path.basename(task.filename), list(task.imported_object_paths)))


def create_instances(textures):
    master = unreal.load_asset(MASTER)
    if master is None:
        unreal.log_error("MechJetpack: %s not found" % MASTER)
        return {}
    known = set(str(n) for n in MEL.get_texture_parameter_names(master))
    unreal.log("M_MasterMech texture parameters: %s" % sorted(known))
    instances = {}
    for tex_set in sorted(set(MESHES.values())):
        name = "MI_" + tex_set
        path = MAT_DIR + "/" + name
        if EAL.does_asset_exist(path):
            mi = unreal.load_asset(path)
        else:
            mi = asset_tools.create_asset(name, MAT_DIR, unreal.MaterialInstanceConstant,
                                          unreal.MaterialInstanceConstantFactoryNew())
        MEL.set_material_instance_parent(mi, master)
        for param, suffix in TEXTURE_PARAMS.items():
            tex = textures.get("T_%s_%s" % (tex_set, suffix))
            if tex is None:
                continue
            match = [k for k in known if k.lower() == param.lower()]
            if not match:
                unreal.log_warning("M_MasterMech has no texture parameter '%s'; set %s by hand" % (param, tex.get_name()))
                continue
            MEL.set_material_instance_texture_parameter_value(mi, match[0], tex)
        MEL.update_material_instance(mi)
        EAL.save_loaded_asset(mi)
        instances[tex_set] = mi
    return instances


def setup_meshes(instances):
    emissive = unreal.load_asset(EMISSIVE)
    outline = unreal.load_asset(OUTLINE)
    sme = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    for name, tex_set in MESHES.items():
        mesh = unreal.load_asset(MESH_DIR + "/" + name)
        if mesh is None:
            unreal.log_error("MechJetpack: %s did not import" % name)
            continue
        slots = list(mesh.get_editor_property("static_materials"))
        if len(slots) != 3:
            unreal.log_warning("%s has %d material slots, expected 3 (Body, Glow, Outline)" % (name, len(slots)))
        outline_slot = 2
        for i, slot in enumerate(slots):
            # Slots come from the FBX material names (MI_..., M_Emissive_preview, M_Outline_preview).
            src = str(slot.get_editor_property("imported_material_slot_name") or slot.get_editor_property("material_slot_name"))
            kind = 2 if "outline" in src.lower() else 1 if ("emissive" in src.lower() or "glow" in src.lower()) else 0
            if kind == 2:
                outline_slot = i
            slot.set_editor_property("material_slot_name", SLOT_NAMES[kind])
            slot.set_editor_property("material_interface", [instances.get(tex_set), emissive, outline][kind])
        mesh.set_editor_property("static_materials", slots)

        # The outline hull should not cast a shadow (the mech's ink outline is a camera-only effect).
        for section in range(sme.get_number_materials(mesh)):
            try:
                if sme.get_lod_material_slot(mesh, 0, section) == outline_slot:
                    sme.enable_section_cast_shadow(mesh, False, 0, section)
            except Exception as exc:  # section count can differ from slot count
                unreal.log_warning("%s section %d: %s" % (name, section, exc))

        # Nozzle sockets: normally created from the FBX SOCKET_ nodes.
        for sock_name, sock in MESH_SOCKETS.get(name, {}).items():
            if mesh.find_socket(sock_name):
                continue
            s = unreal.StaticMeshSocket(outer=mesh)
            s.set_editor_property("socket_name", sock_name)
            s.set_editor_property("relative_location", unreal.Vector(*sock["location"]))
            s.set_editor_property("relative_rotation", _rotator(sock["rotation_PYR"]))
            mesh.add_socket(s)
            unreal.log("%s: added socket %s" % (name, sock_name))
        names = [n for n in ("Nozzle", "Nozzle_L", "Nozzle_R") if mesh.find_socket(n)]
        unreal.log("%s sockets: %s" % (name, names))
        EAL.save_loaded_asset(mesh)


def add_skeleton_sockets():
    mech = unreal.load_asset(MECH_MESH)
    if mech is None:
        unreal.log_error("MechJetpack: %s not found, add the foot sockets by hand (README)" % MECH_MESH)
        return
    skeleton = mech.get_editor_property("skeleton")
    for name, (bone, loc, pyr) in SKELETON_SOCKETS.items():
        if mech.find_socket(name):
            unreal.log("%s already exists, left as is." % name)
            continue
        s = unreal.SkeletalMeshSocket(outer=skeleton)
        s.set_editor_property("socket_name", name)
        s.set_editor_property("bone_name", bone)
        s.set_editor_property("relative_location", unreal.Vector(*loc))
        s.set_editor_property("relative_rotation", _rotator(pyr))
        mech.add_socket(s, True)  # True: on the skeleton, next to JetPackSocket
        unreal.log("Added skeleton socket %s on %s" % (name, bone))
    EAL.save_loaded_asset(skeleton)
    EAL.save_loaded_asset(mech)


def main():
    _load_mesh_sockets()
    textures = import_textures()
    import_meshes()
    instances = create_instances(textures)
    setup_meshes(instances)
    add_skeleton_sockets()
    unreal.log("MechJetpack: done. Hook the meshes up in BP_MyCharMech as described in README.md.")


if __name__ == "__main__":
    main()
