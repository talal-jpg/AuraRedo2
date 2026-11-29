#!/bin/bash
# usage: build.sh [label] -> builds AuraEditor Linux Development in the beam splash clone (no hot reload, 4 actions).
# The shared lock must already be held by beamsplash. Log: Saved/BeamSplash/build_<label>.log
W=/mnt/new_partition/UnrealProjects/_BeamSplashWork
grep -q '^beamsplash' /mnt/new_partition/UnrealProjects/.ue_lock/owner 2>/dev/null || { echo "lock not held by beamsplash"; exit 3; }
L=$W/Saved/BeamSplash/build_${1:-$(date -u +%H%M%S)}.log
mkdir -p $W/Saved/BeamSplash
start=$(date +%s)
/mnt/new_partition/5.8/Engine/Build/BatchFiles/Linux/Build.sh AuraEditor Linux Development -Project=$W/Aura.uproject -MaxParallelActions=4 -NoHotReload -WaitMutex > $L 2>&1
rc=$?
echo "build rc $rc in $(( $(date +%s) - start )) s, log $L"
grep -E 'warning:|error:|Error:|\[Adaptive Build\]|Total time|Result:' $L | grep -v '^\s*$' | head -60
exit $rc
