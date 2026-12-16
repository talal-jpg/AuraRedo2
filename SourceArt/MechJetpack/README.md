# Mech jetpacks: back pack + two foot thrusters

Three static meshes made to sit on the mech (`SKM_Mech`) and match its look: dark teal-green faceted armour,
round three-boss plates, bolt rows, bare-steel wear on the edges, blue emissive strips and the black ink outline.

| Asset | Socket on the mech | Triangles (body + glow + outline) | Textures |
|---|---|---|---|
| `SM_MechJetpack_Back` | `JetPackSocket` (already on `SK_Mech`, bone `chest`) | 88,944 + 1,416 + 19,124 | `T_MechJetpack_Back_*` 2048 |
| `SM_MechJetpack_Foot_L` | `FootJetSocket_L` (new, bone `LF_point_3`) | 17,472 + 360 + 6,388 | `T_MechJetpack_Foot_*` 1024 |
| `SM_MechJetpack_Foot_R` | `FootJetSocket_R` (new, bone `RF_point_3`) | same, mirrored | shares the foot textures |

For scale: `SKM_Mech` itself is about 1.83 million triangles, so the three packs add roughly 9 percent.

Each mesh has its pivot on its socket, so the component on the mech needs a zero transform.

## Folder

- `Export/` FBX files (Unreal units, sockets as `SOCKET_` nodes).
- `Textures/` baked maps per set: `Diff` (sRGB base colour), `M` metallic, `R` roughness, `AO`, `N` normal in
  DirectX / Unreal convention (the .blend flips its green channel in the material).
- `MechJetpack.blend` the three meshes in place on the mech's reference pose, with image-textured preview materials.
- `Previews/` Blender renders on the mech (JPG; colour with the ink outline, and clay).
- `sockets.json` socket values (skeleton and mesh sockets) and triangle counts.
- `scripts/` the Blender build: `build_back.py`, `build_foot.py` (modelling), `kit.py` (part library),
  `materials.py` (wear/grime shader that gets baked), `pipeline.py` (unwrap, bake, outline hull, FBX export),
  `render_final.py` (previews), `verify_fbx.py` (re-imports the FBX files and writes the mesh sockets to
  `sockets.json`). They are the build record: paths inside point at the build machine, and they need the mech
  mesh extracted from `SKM_Mech.uasset` (`mech_load.py`). Blender 5.x (`bpy`).
- `ue_import_mech_jetpack.py` the Unreal import.

The files in this folder are plain git files, not LFS (see `.gitattributes` here), because the cloud session that
made them cannot reach the Git LFS server. Same as `SourceArt/Burrower` and `SourceArt/MechSentinel`.

## Materials

Material slots: 0 `Body`, 1 `Glow`, 2 `Outline`.

- **Body**: `MI_MechJetpack_Back` / `MI_MechJetpack_Foot`, instances of the mech's own `M_MasterMech` with the
  texture parameters `diff`, `M`, `R`, `N`, `AO` set to the baked maps. Same stylised lighting, rim, sparkle and
  disintegrate effect as the body.
- **Glow**: `M_Emissive` (the blue the mech already uses).
- **Outline**: `M_Outline`. Like section 19 of `SKM_Mech`, this is an inverted hull about 0.4 to 0.6 cm outside
  the pack with its normals flipped, so only the silhouette shows as ink. Its section has Cast Shadow off.

## Unreal steps

1. Run `ue_import_mech_jetpack.py` in the editor (Tools > Execute Python Script). It imports textures and meshes
   into `/Game/Level/MechChar/JetPack/`, creates the two material instances, assigns the slots and adds
   `FootJetSocket_L` / `FootJetSocket_R` to the mech skeleton.
2. Open `BP_MyCharMech`:
   - `JetPackMeshComponent` (parent socket `JetPackSocket`): set Static Mesh to `SM_MechJetpack_Back`,
     location 0, rotation 0, scale 1. Hide or delete the old `JetPackScaled` mesh on `JetPackMeshComponent1`
     if it is the old back pack.
   - Add two Static Mesh components under `Mesh`: `FootJetL` with Parent Socket `FootJetSocket_L` and mesh
     `SM_MechJetpack_Foot_L`, `FootJetR` with `FootJetSocket_R` and `SM_MechJetpack_Foot_R`. Zero transform.
     Collision: NoCollision (they are cosmetic).
3. Jets: attach the Niagara components (`NS_Jet` / `NS_Thrusters`) to the jetpack components at the mesh
   sockets `Nozzle_L` and `Nozzle_R` (back) and `Nozzle` (each foot). Each socket sits at the nozzle exit with its
   +X axis pointing along the exhaust (Z roughly up). If the effect is authored to fire along another axis, add
   that rotation on the Niagara component.

If the skeleton socket step fails in your engine version, add them by hand in the Skeleton editor:

| Socket | Bone | Location | Rotation (P, Y, R) |
|---|---|---|---|
| FootJetSocket_L | LF_point_3 | 0.805, 19.032, 3.209 | -7.932, -92.347, 177.653 |
| FootJetSocket_R | RF_point_3 | -0.805, 19.032, 3.209 | -7.932, -87.653, -177.653 |

These put the foot pack pivot just behind and above the heel, axis-aligned with the mech's component space in the
reference pose, so the packs follow the feet when they turn or tilt.
