#!/bin/sh
# re-export the production rig ($RITMO_TEST_SCENE) + regenerate reference poses and the pose-1 DAG dump
S="${RITMO_TEST_SCENE:?set RITMO_TEST_SCENE to the Maya scene}"; R="${RITMO_TEST_RIG:-work/prod.rrig.json}"; PZ="${RITMO_TEST_POSES:-work/prod_poses.json}"
M="/c/Program Files/Autodesk/Maya2024/bin/mayapy.exe"
timeout 600 "$M" tests/maya_export_ref.py "$S" "$R" "$PZ" 4 2>&1 | grep -E "Ritmo:|Error|Traceback" | tail -3
timeout 300 "$M" tests/maya_dump.py "$S" "$R" "$PZ" 1 work/dump_p1.json >/dev/null 2>&1
rm -rf ritmo/engine/__pycache__
