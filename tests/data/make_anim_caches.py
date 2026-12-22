# Blender script (blender -b --factory-startup --python tests/data/make_anim_caches.py -- <out dir>): a cube that moves
# and a box skinned to a bending 2-joint armature, exported as FBX, Alembic and USD, with ref.json (Blender world boxes).
import bpy, sys, json, math
out = sys.argv[sys.argv.index("--") + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)
scn = bpy.context.scene; scn.frame_start, scn.frame_end = 1, 10; scn.render.fps = 24
# 1) object animation: a cube moving +2 m in X
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0)); mover = bpy.context.object; mover.name = "mover"
mover.keyframe_insert("location", frame=1); mover.location.x = 2.0; mover.keyframe_insert("location", frame=10)
# 2) skinned: a tall box bent by a 2-bone armature
bpy.ops.mesh.primitive_cube_add(size=1, location=(5, 0, 1)); body = bpy.context.object; body.name = "body"
body.scale = (0.3, 0.3, 1.0); bpy.ops.object.transform_apply(scale=True)
bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.subdivide(number_cuts=6); bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.armature_add(location=(5, 0, 0)); arm = bpy.context.object; arm.name = "rig"
bpy.ops.object.mode_set(mode="EDIT")
b0 = arm.data.edit_bones[0]; b0.name = "root"; b0.head = (0, 0, 0); b0.tail = (0, 0, 1)
b1 = arm.data.edit_bones.new("tip"); b1.head = (0, 0, 1); b1.tail = (0, 0, 2); b1.parent = b0
bpy.ops.object.mode_set(mode="OBJECT")
body.select_set(True); arm.select_set(True); bpy.context.view_layer.objects.active = arm
bpy.ops.object.parent_set(type="ARMATURE_AUTO")
bpy.ops.object.mode_set(mode="POSE")
pb = arm.pose.bones["tip"]; pb.rotation_mode = "XYZ"
pb.rotation_euler = (0, 0, 0); pb.keyframe_insert("rotation_euler", frame=1)
pb.rotation_euler = (math.radians(80), 0, 0); pb.keyframe_insert("rotation_euler", frame=10)
bpy.ops.object.mode_set(mode="OBJECT")
# reference: world positions (Blender meters, Z up) of a few vertices at frames 1 and 10
ref = {}
for f in (1, 5, 10):
    scn.frame_set(f); dg = bpy.context.evaluated_depsgraph_get()
    for o in (mover, body):
        me = o.evaluated_get(dg).to_mesh()
        pts = [list(o.matrix_world @ v.co) for v in me.vertices]
        ref.setdefault(o.name, {})[f] = {"min": [min(p[i] for p in pts) for i in range(3)], "max": [max(p[i] for p in pts) for i in range(3)]}
        o.evaluated_get(dg).to_mesh_clear()
json.dump(ref, open(out + "/ref.json", "w"))
scn.frame_set(1)
bpy.ops.export_scene.fbx(filepath=out + "/anim.fbx", bake_anim=True, add_leaf_bones=False)
bpy.ops.wm.alembic_export(filepath=out + "/anim.abc", start=1, end=10)
bpy.ops.wm.usd_export(filepath=out + "/anim.usd", export_animation=True)
print("MADE")
