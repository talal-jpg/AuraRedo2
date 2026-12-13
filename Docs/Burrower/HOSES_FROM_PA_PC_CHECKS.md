# Burrower hose bodies from PA_Burrower: what is left for the PC

On 2026-12-13 Talal asked for the hose physics bodies to be made in the physics asset and imported by the Control
Rig, instead of being spawned by the rig. The scripts and the C++ are changed on branch
`claude/project-thread-78otz4`, but nothing has been run in the editor yet. This file lists what to check and run on
the PC, in order.

## What changed

| File | Change |
|---|---|
| `scripts/bw_03_physics_asset.py` | `ADD_HOSE_BODIES` (default on): PA_Burrower also gets 14 hose bodies and 12 hose joints, built and verified. |
| `scripts/bw_04_control_rig.py` | Deviation 30, `HOSE_BODIES_FROM = 'asset'` (default). Block 4.2 = HoseSolver, then `HoseFromPA` (Instantiate From Physics Asset, the 14 hose bones only, drives off), then `HoseSim_<b>` (10 middle bodies Simulated), then `HoseDrive_<b>` (the rig's SLERP drive on each of the 12 joints). `'rig'` builds the old Spawn-node block. |
| `scripts/bw_04b_cr_check.py` | Check 10: the HoseFromPA graph, stray components, and the hose motion sampled per route and compared between the two routes. |
| `scripts/bw_03b_sim_test.py`, `bw_03c_sim_result.py` | The runtime constraint check looks at the 4 body joints only. |
| `Source/.../BurrowerCharacter.cpp` (+ `.h` comment) | `BuildBridgeTouchShapes` skips bodies whose Collision Response is Disabled, so the bridge check still uses the 5 body capsules. |
| `control_rig_recipe.md` (Step 1.3, 4.2), `EDITOR_SESSION.md`, `cpp_notes.md` | Docs. |

The hose bodies in PA_Burrower are set up as follows.

* **Shapes.** Each capsule runs from its bone to the child bone, with radius L/8 and core 0.75 L, the same as the
  rig's automatic capsule. `_end` is a 6 cm ball with a 0.5 cm core.
* **Mass and damping.** Mass override 20 kg, linear damping 0.5, angular damping 2.0.
* **Physics Type Kinematic.** The mesh never simulates these bodies, and the rig sets the middle ones to Simulated.
* **Collision Response Disabled.** The rig gets NoCollision bodies, the same as before. The mesh gets no hits from
  them.
* **Bounds.** `bConsiderForBounds` is false.
* **Joints.** Linear motion is locked. Swing and twist have 12° soft limits, stiffness 157.9 and damping 25.1. The
  asset holds no drive, and no joint connects to J1.

The cables and the side hoses stay as Dynamics particles in the rig, because a physics asset cannot hold them.

## 0. Before the editor (source reads, no lock needed)

Read these in `/mnt/new_partition/5.8/Engine/Plugins/Experimental/ControlRigPhysics/` and the engine, and fix the
scripts if an answer differs:

1. **Soft-limit conversion.**
   * Where: `RigUnit_MakeArticulationJointData` in `Private/RigPhysicsJointExecution.cpp:202-296`.
   * Check: does SoftStrength f / SoftDampingRatio z become cone and twist `Stiffness = (2 pi f)^2` and
     `Damping = 2 z (2 pi f)`?
   * If not: set `HOSE_SOFT_STIFFNESS` / `HOSE_SOFT_DAMPING` in bw_03 to the maker's numbers for f = 2, z = 1.
2. **Instantiate From Physics Asset.**
   * Where: `Private/RigPhysicsExecution.cpp:171-569`.
   * Check that it copies the cone and twist soft fields (bSoftConstraint, Stiffness, Damping).
   * Check that the mass is `CalculateMass()`, which should return `MassInKgOverride` when `bOverrideMass` is set.
   * Check which projection settings it takes.
   * Check that it **skips joints whose bodies are outside BonesToUse**. Otherwise the ragdoll import (J0..J4) would
     also create the 12 hose joints. bw_04b reports this as stray components.
3. **The joint drive setter.**
   * Where: `Private/RigPhysicsJointExecution.cpp:69-199`, struct "Set Physics Joint Drive Properties".
   * Find its real struct name and pins. bw_04 tries `RigUnit_HierarchySetJointDriveData` first and finds the pins
     by type, and it prints what it used. Put the real names in `JOINT_DRIVE_STRUCTS` / `JOINT_DRIVE_*_PIN`.
   * Check that it works in **Construction**, before `InstHoses`: it should write the joint component's drive data,
     and the first step should pick it up.
4. **Disabled bodies on the mesh.**
   * Where: `Engine/Source/Runtime/Engine/Private/PhysicsEngine/BodyInstance.cpp`, filter data.
   * Check that `BodyCollision_Disabled` makes every channel Ignore, so traces and overlaps never hit the hose bodies.
5. **Kinematic bodies on a simulating mesh.**
   * Check that `USkeletalMeshComponent::SetSimulatePhysics` switches only `PhysType_Default` bodies.
   * Check that `PerformBlendPhysicsBones` puts the bones of non-simulating bodies on their parent. Then the C++
     fallback ragdoll keeps the hoses on J1 and `ApplyDeathMotionToMeshBodies` skips them.

## 1. Build and lint

1. Pull the branch into `/mnt/new_partition/UnrealProjects/_BurrowerWork` and build `AuraEditor`. Only one C++ line
   changed.
2. Run `python3 Docs/Burrower/scripts/tools/stub_lint.py` on `bw_03_physics_asset.py`, `bw_04_control_rig.py`,
   `bw_04b_cr_check.py` and `bw_03b_sim_test.py`. It uses the clone's generated stub. The new names are
   `unreal.ObjectIterator`, `unreal.ScriptStruct`, `unreal.ToolsetRegistry.execute_tool` and `RigVMPin.get_cpp_type`.

## 2. In the editor (take the Unreal lock first)

Before starting:

* Check `bash /mnt/new_partition/UnrealProjects/_AirshipWork_logs/lock.sh status`. The airship thread does the same
  job for CR_Airship, so wait for its editor session.
* `free -g` must show at least 9 GB.
* Run one Unreal at a time, on `_BurrowerWork`, through `Docs/Burrower/scripts/harness/` (`lock.sh`, `launch.sh`,
  `inbox.sh`).

Steps:

1. **Before sample.** Run `inbox.sh 04b Docs/Burrower/scripts/bw_04b_cr_check.py 600` on the CR_Burrower that is
   there now, which is the old Spawn-node route. This writes `Saved/Burrower/bw04b_hose_motion_rig.json`.
2. **Physics asset.** Run `inbox.sh 03 Docs/Burrower/scripts/bw_03_physics_asset.py 300`.
   * Expect PASS for: 19 bodies, the 14 hose capsules (centre and core within 0.25 cm), Kinematic, Collision Response
     Disabled, 20 kg, damping, 16 constraints, the hose joints at 12° soft 157.91 / 25.13, and saved.
   * If `bConsiderForBounds` WARNs, it is harmless.
3. **Sim test.** Run `inbox.sh 03b .../bw_03b_sim_test.py 120`, then `03c` after about 30-60 s. The body ragdoll
   must be unchanged, with the 4 body joints at 20°.
4. **Control Rig.** Run `inbox.sh 04 Docs/Burrower/scripts/bw_04_control_rig.py 600`.
   * Look for "PA_Burrower has bodies on all 14 hose bones" and "joint drive setter ...: key pin ..., drive pin ...".
   * The result line should read `RESULT: PASS`.
   * If the probe fails, the .out lists the setter's pins. Fix the names and run again.
5. **Check and compare.** Run `inbox.sh 04b ...` again.
   * Check 10 should PASS.
   * "hose motion asset vs rig route: largest difference" should be at most 1.5 cm. If it is larger, look at the soft
     numbers (step 0.1), the drive setter (0.3) and projection (0.2).
   * If the middle bones do not trail J1 at all, the drive or the movement type is not applied.
   * "No component beyond the expected ones" should PASS. Stray `pipe_upperhose_*` components mean step 0.2 is
     false: mask the joints, or keep the hoses in a separate asset.
6. **Component dump** (the airship thread's probe, draft PR #27, branch `claude/project-thread-rp0g31`).
   * Until #27 is merged, copy `as_15a_rig_physics_dump.py`, `as_rig_bodies.py` and `as_cr_helpers.py` from that
     branch into `_BurrowerWork/Docs/Airship/scripts/ue/` and don't commit them. Use
     `git show origin/claude/project-thread-rp0g31:<path> > <path>`.
   * Run it through the inbox with a wrapper that sets `AS15A_RIG = '/Game/Assets/Enemies/Burrower/CR_Burrower'`,
     `AS15A_PREFIX = 'burrower_'`, `AS15A_EXPECTED = []` and `AS15A_TAG = 'before'`, then exec()s the script. Run it
     together with step 1, on the old rig.
   * The probe dirties the rig in memory, and its header says not to save the rig in the same editor session.
     Restart the editor (`quit_and_release.sh`, then `launch.sh`) before step 2.
   * After step 5, run it again with `AS15A_TAG = 'after'`. It writes `Saved/Airship/burrower_*.json` and diffs them.
     Expected differences: none on bodies, shapes, mass, damping, movement and collision type, or joint limits.
     Possible small ones: projection settings and the order the bodies were created in.
   * Send the ControlRigPhysics struct and pin names bw_04 printed to the airship thread. It resolves the same
     setters.
7. **PIE** (listen server + 1 client, hex platform map):
   * The upper hoses swing as before and both ends stay attached.
   * Gunfire still damages the body.
   * The bridge collapse is unchanged. The log should read "bridge check uses 5 capsules of PA_Burrower (body length
     2136 cm)".
   * Run `Aura.Burrower.KillAll`. The Control Rig ragdoll should be unchanged.
   * With `bUseMeshRagdollFallback` on once, the hoses should stay on the corpse.
   * Run `stat physics` / `stat anim` with about 10 Burrowers alive, before and after. Each mesh now has 14 more
     kinematic bodies that ignore every channel.
8. **Physics Asset Editor.** Open PA_Burrower and check that the hose bodies show and the preview mesh is still
   SK_Burrower.
9. **Finish.** Release the lock. Commit `PA_Burrower`, `CR_Burrower` and the result files to the branch, and report.

## Rollback

* `BW04_HOSE_BODIES_FROM = 'rig'` makes bw_04 rebuild the old Spawn-node block. It needs nothing from the hose bodies.
* `BW03_ADD_HOSE_BODIES = False` makes bw_03 rebuild the 5-body PA_Burrower.

To use either one, send a wrapper through the inbox that sets the global and then `exec()`s the script, as described
in the bw_04 header.

Talal's AuraRedo3 is updated only after the PR is merged, and only when he asks.
