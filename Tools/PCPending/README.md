# Pending PC work in one run

`run_pending.py` does all the Unreal work that waits for the desktop PC. Once started it needs nobody.

## Start it on the PC

```
cd /mnt/new_partition/UnrealProjects && mkdir -p _PendingRun
curl -fsSL -o _PendingRun/run_pending.py \
  https://raw.githubusercontent.com/talal-jpg/AuraRedo2/claude/project-thread-7wq1l2/Tools/PCPending/run_pending.py
python3 _PendingRun/run_pending.py --check     # looks at the PC for up to a minute, changes nothing
python3 _PendingRun/run_pending.py --start     # starts it in the background
```

`--check` ends with `CAN START`, or with the reasons why not. Its first line is the version of the script, the same number
that `git hash-object` gives for the file.

| Command | |
|---|---|
| `--status` | where it is, what is done, what failed (`--json` for programs) |
| `--stop` | stops after the editor job that is running; a play-test stops at once |
| `--stop-now` | stops at once; the job in progress is undone |
| `--start` again | goes on where it stopped. Finished jobs are skipped, also after a power cut |
| `--start --no-play` | without the play-tests |
| `--start --only NAME`, `--redo NAME` | one job or play-test (`--help` lists the names) |

It waits by itself while your own Unreal editor is open, while another Claude thread holds the Unreal lock, and while less
than 9 GB of memory is free. It never closes an editor that it did not start.

## What it does

1. Takes the shared Unreal lock and keeps the PC awake.
2. Picks a work copy next to `AuraRedo3`: one of the copies earlier threads made, if nobody has unfinished work in it,
   else a new `_PendingWork`. `AuraRedo3` itself is only read.
3. Merges every open pull request into `redo3` there and builds the editor. One that does not merge or compile is left
   out and reported, the others go on. Pull requests from forks or other people are never built.
4. Runs the editor jobs:

   | Name | Pull request | Job |
   |---|---|---|
   | `burrower` | #26 | hose bodies and joints into PA_Burrower, CR_Burrower rebuilt from it, drop test, hoses move like before |
   | `airship_look` | #32 | second round of plates, pipes and rivets: textures, material, meshes, hull detail |
   | `airship_rig` | #27 | rig bodies and joints into PA_Airship, CR_Airship rebuilt from it and measured |
   | `airship_ink` | #30 | the ship's new paint: textures, material, on the hull, its details, moving parts, props and turrets. Again after every `airship_look`, which puts the old materials back |
   | `ink` | #30 | high-poly sentinel, comic look of the sentinels and the Burrower, 23 points per tentacle |
   | `jetpack` | #32 | jetpack meshes, textures, materials, foot sockets on the mech |
   | `jetpack_bp` | #32 | the packs on BP_MyCharMech (skipped when AuraRedo3 has its own changes in that Blueprint) |

   A job is committed and pushed when all its checks pass. When one fails, its files are put back (the changed ones are
   kept in `_PendingRun/failed`) and the next job starts. `airship_ink` needs `airship_look`, `jetpack_bp` needs `jetpack`.
5. Runs the play-tests that exist in `Docs/`, a short test of everything together, and takes pictures of the new looks in the
   light of StartupMap, for which they are made.
6. Writes the report, pushes it to `Docs/PCPending/runs/`, and releases the lock.

Everything goes to the branch `claude/project-thread-7wq1l2`. `redo3` is never pushed to and no pull request is merged.

## Good to know

* Disk: about 6 GB free with an existing work copy, 14 GB for a new one. When it is short, the run stops before it starts and
  lists what takes the space (`_PendingRun/local/disk.txt`). It deletes nothing.
* The disk may hang somewhere else than at `/mnt/new_partition`, for example after a new system. The script finds it by itself
  once it is open in the Files app; put the script into any folder then. `--check` names the disks that are not open.
* The airship job needs `Saved/Airship/part_bounds.json`, a measurement that is not in the repository. It is taken from
  `_AirshipWork`; when it is gone, Blender measures the rig file again.
* A pull request that does not compile can get a small fix without touching its branch: put a patch in
  `Tools/PCPending/fixups/pr<number>-<name>.patch` on this branch and start again.
* The harness scripts name the copies of the threads that wrote them. The run points them at its own copy and puts them
  back at the end. `PendingEditorHelper` in `Source/Aura` also exists only during a run.
* `_PendingRun/local` holds a read-only look at the PC (local changes, disk, engine source excerpts). It is not pushed,
  because the repository is public.
* Paths and limits are at the top of the script (`CFG`); `--config file.json` replaces them.
