# CR_Airship bodies from PA_Airship

Talal, 2026-12-13: "the physics body of both the burrower and the ship is only being made in the control rig, make the
bodies as the physics asset and then import in control rig". His pick on the follow-up question: **everything in
PA_Airship** (the mesh's own physics asset, which is also the walkable deck and the hit boxes), not a separate rig-only
asset. The Burrower does the same for its hoses (Docs/Burrower, branch `claude/project-thread-78otz4`); both use the
pattern below.

Status: scripts written and tested offline (no Unreal in the cloud). Nothing has been run in the editor yet; the PC
steps are at the end.

## The pattern (shared with the Burrower)

* The **physics asset holds the bodies**: shapes, mass override, damping, CCD, collision response, and the **joints**:
  frames at the child bone, cone / twist limits (soft stiffness and damping), linear limits, bDisableCollision.
* The mesh's bodies stay **Kinematic** in the asset (the C++ never simulates SK_Airship); the rig makes them Simulated
  with *Set Physics Body Movement Mode*.
* The rig imports with **Instantiate From Physics Asset** (`bEnableDrives` False) and sets the drives itself with
  *Set Physics Joint Drive Properties*, linked from the same drive makers as before (an imported drive would get
  "use skeletal animation" turned off, and these drives follow the control pose).

## What lives where

| | PA_Airship (as_15 writes it) | CR_Airship (as_12 builds it) |
|---|---|---|
| Bodies (22 bones: Hull + 21 parts) | boxes, mass, damping, CCD, collision on | Simulated / Kinematic per body |
| Wreck solver (death) | everything above | Hull <-> part "Disable Collision Between" for parts flagged `ignore_hull`; the 10 limp joints (cannons, turbine rods) |
| Fx solver (alive wobble) | the 21 joints and their limits | NoCollision, the Fx masses / damping, the 21 drives |
| Forwards Solve (controls, death kick, stepping) | | unchanged (verified offline: identical nodes, pins, links) |

One asset holds one body per bone and one joint per bone pair, so the Fx joints (21, always on) go in the asset and the
Wreck's 10 limp joints (other limits, no drive, collision with the deck kept on the carriages) stay in the rig. The
Wreck imports with `bEnableJoints` False, the Fx with True. The Wreck is spawned first, so its bodies keep the plain
name `PhysicsBody` (the death kick uses them by key); the Fx bodies are `PhysicsBody_2`.

## Bodies

Boxes are the parts' vertex bounds from `Saved/Airship/part_bounds.json`, no padding, as as_11 names them.

| Bone | Kind | Boxes | Wreck mass kg / lin / ang damping | Fx mass kg / lin / ang damping |
|---|---|---|---|---|
| Hull | hull | PA_Airship's 119 deck, prop and stairs boxes, unchanged | Kinematic | Kinematic |
| Thruster_FL/FR/RL/RR | thruster | Pod + NozzleBox (nozzle and petals; the Thruster_*_Nozzle body is merged in) | 4 / 0.05 / 0.3, CCD | 4 / 0 / 0.5 |
| Turbine_L/R | turbine | Nacelle (turbine + rotor) | 6 / 0.05 / 0.3, CCD | 6 / 0 / 0.5 |
| Turbine_L/R_Rod | rod | Rod_Box | 1 / 0.05 / 0.3, CCD | 1 / 0 / 0.3 |
| Rudder | rudder | Rudder_Blade | 3 / 0.05 / 0.3, CCD | 3 / 0 / 0.5 |
| Cannon_L1/L2/R1/R2 | carriage | Carriage (carriage, quoin, 4 wheels) | 3 / 0.1 / 0.5 | 5 / 0 / 0.5 |
| Cannon_*_Barrel | barrel | BarrelBox | 2 / 0.1 / 0.5 | 3 / 0 / 0.3 |
| SearchLight_AftL/MidL/MidR/FwdC | light | Post + HeadBox (the SearchLight_*_Head body is merged in) | 1 / 0.05 / 0.3, CCD | 1 / 0.1 / 0.3 |

PA_Airship goes from 35 bodies / 159 shapes / 119 on Hull / 0 constraints to **27 / 159 / 119 / 21**. Helm,
Helm_Wheel, ChainFwd and the two winches are left exactly as they are (gameplay only, not in the rig).

The asset carries the Wreck's values; the Fx solver sets its own (Set Physics Body Dynamics Properties if the engine
has it, else Set Physics Body Damping only, and then the Fx cannons use the asset's 3 / 2 kg: a WARN in as_12).

**Deck overlap.** The Wreck's Hull body used to be 4 pads under the cannons plus deck slabs cut around every part. Now
it is the real deck. Any part box that starts inside a deck box is trimmed out of it (up to 10 cm or 25 % of that side,
0.5 cm clearance, exact oriented-box test); a part that cannot be trimmed clear is flagged `ignore_hull` and the rig
disables Wreck collision between it and the Hull. Cannons, barrels and searchlight posts must keep resting on the deck,
so for those as_15 FAILs instead of flagging.

## Joints

Fx joints in PA_Airship (child -> parent, limits from the old rig's own joint data when the before-dump exists):

| Child | Parent | Limits (old maker) | Drive (rig) |
|---|---|---|---|
| Thruster_* | Hull | C_FJThruster: soft 1 deg cone and twist | C_FDrvThruster |
| Turbine_L/R | Hull | C_FJTurbine: twist 3, yaw 12, swing 3 deg | C_FDrvTurbine |
| Turbine_*_Rod | Turbine_* | C_FJRod: 10 deg | C_FDrvRod |
| Rudder | Hull | free angular | C_FDrvRudder |
| Cannon_* | Hull | free angular, 80 cm linear | C_FDrvCarriage |
| Cannon_*_Barrel | Cannon_* | free angular | C_FDrvBarrel |
| SearchLight_* | Hull | C_FJPost: 4 deg | C_FDrvPost |

Wreck joints, still spawned by the rig: Cannon_* -> Hull (C_WLimpCarriage, keeps collision with the deck),
Cannon_*_Barrel -> Cannon_* and Turbine_*_Rod -> Turbine_* (C_WLimpBarrel), all with C_WNoDrive.

## Scripts (Docs/Airship/scripts/ue)

| Script | What it does |
|---|---|
| `as_rig_bodies.py` | The shared table: bones, kinds, values, joint makers, box plan, deck trimming, limit conversion, text parser. Pure Python. |
| `as_15a_rig_physics_dump.py` | Dumps every physics component of CR_Airship after Construction. `before` on the old rig, `after` on the new one, then diffs them: intended differences are INFO, anything else FAILs. Also FAILs if the Wreck gained any no-collision pair other than Hull <-> an `ignore_hull` part. Works for CR_Burrower too (see its header). |
| `as_15_pa_rig_bodies.py` | Writes the 21 part bodies and 21 joints into PA_Airship (backup first), checks the result, writes `Saved/Airship/pa_rig_bodies.json`. |
| `as_12_control_rig.py` | `BODIES_FROM_PA = True` (default) builds the import graph; `AS12_BODIES_FROM_PA = False` builds the old graph. |
| `as_13_cr_eval.py` | Numeric checks on a rig instance; uses the PA bodies' centres of mass in this mode. |
| `as_92_r3_pa_stairs.py`, `as_93_r3_verify.py` | Accept both PA layouts (35 bodies / 0 constraints, or 27 / 21). |

Setter names that could not be checked in the cloud (Set Physics Body Collision Type, Set Physics Joint Drive
Properties, Set Physics Body Dynamics, Disable Collision Between) are resolved in the editor the Burrower way: the first
candidate struct that loads is used (none: the engine's matching structs are listed and nothing is built), then on a
throw-away node each guessed pin that does not exist is replaced by the pin of the right C++ type, with a WARN naming it.

## Offline tests done (2026-12-13, cloud, fake `unreal` module)

* `as_12` with `BODIES_FROM_PA = False` rebuilds the current graph exactly: 388 nodes, 1293 pin values, 372 links and
  the execution chains identical to the redo3 version.
* `as_12` PA mode: 431 nodes, 298 links. Construction is Wreck solver -> Instantiate (22 bones, no joints) -> 22
  movement setters -> Hull no-collision pairs -> 10 limp joints -> Fx solver -> Instantiate (with joints) -> 22 x
  (movement, NoCollision, dynamics) -> 21 drive setters. Everything after Construction identical to the old graph.
  Also run with renamed setter pins (resolved by type, 8 WARNs), without the dynamics setter (damping route, WARN) and
  without any drive setter (FAIL with the list, nothing built).
* Deck trimming: a box 3 cm into a flat deck is cut 3.5 cm from below; a rolled deck box and a 45 deg yawed box are
  tested with the oriented-box test; a box deep inside fails (-> `ignore_hull` or FAIL).
* All scripts compile; pyflakes finds no undefined names besides the editor's own (`unreal`, the round-3 library).

## On the PC (clone editor, `_AirshipWork`, no PIE; Talal's AuraRedo3 is not touched)

Each step prints `RESULT:`; stop at the first FAIL.

1. **Before-dump of the old rig** (needed for exact soft limits):
   `{ echo "AS15A_TAG = 'before'"; cat Docs/Airship/scripts/ue/as_15a_rig_physics_dump.py; } > /tmp/as_15a_before.py`
   `Docs/Airship/scripts/harness/inbox.sh 15a /tmp/as_15a_before.py 300`
   If it WARNs "no component-content getter", add the right method name (listed in the WARN) to `content_getter()`
   and run it again; as_15 can still run without it, but then the soft limits come from the formula (WARN).
2. **Write the bodies into PA_Airship**: `inbox.sh 15 Docs/Airship/scripts/ue/as_15_pa_rig_bodies.py 600`
   Read the INFO lines for trimmed boxes and any `ignore_hull` part.
3. **Rebuild CR_Airship**: `inbox.sh 12 Docs/Airship/scripts/ue/as_12_control_rig.py 900`
   Read the `setter ...` and `probe ...` lines: they show which struct and pins the engine has. Update the guesses
   in `SETTERS` if a WARN names other pins.
4. **After-dump and diff**: as step 1 with `AS15A_TAG = 'after'`.
5. **Behaviour check**: `inbox.sh 13 Docs/Airship/scripts/ue/as_13_cr_eval.py 900`.
6. Commit PA_Airship + CR_Airship in the clone, then `as_93_r3_verify.py` (it compares CR_Airship with the clone's
   git HEAD, so it FAILs until the rebuilt rig is committed).
7. PIE: fly, shoot, die. The wobble and the wreck should look as before; cannons and searchlights should land on the
   deck after death.

**Rollback**: PA_Airship backup in `Saved/Airship/backup_r3/<stamp>_as_15`; `AS12_BODIES_FROM_PA = False` rebuilds the old
rig graph.

## Open checks (only the editor can answer)

| # | Question | Where it shows | If it goes wrong |
|---|---|---|---|
| 1 | How Make Articulation Joint Data turns the soft limit's Hz into stiffness / damping | step 1 dump (exact values copied) | without the dump: as_15a after-diff shows the limit values; fix in `as_rig_bodies.strength_to_spring` |
| 2 | Whether Instantiate copies the profile's bDisableCollision | step 4 diff | Fx bodies are NoCollision anyway; Wreck joints are still the rig's |
| 3 | Whether CalculateMass returns MassInKgOverride | step 4 diff (Wreck masses) | set the masses in the rig (Set Dynamics) as for the Fx |
| 4 | Whether the toolset's AddConstraint also fills PA_Airship's collision-disable table, which Instantiate would copy into the Wreck (parts would fall through the deck) | step 4: the Wreck no-collision check FAILs and names the pairs | in the PA editor, select each pair and Enable Collision, then redo steps 3-5 |
| 5 | Setter struct and pin names | step 3 `setter` / `probe` lines | resolved automatically; update `SETTERS` to silence the WARNs |
| 6 | Whether Instantiate with joints off still makes joint components (would shift the Fx joint names) | step 4 component keys | set `AS12_FX_JOINT_COMPONENT_NAMES` to the names the dump shows |
| 7 | The RigHierarchy method that returns a component's content | step 1 WARN lists the methods | add it to `content_getter()` in as_15a |
