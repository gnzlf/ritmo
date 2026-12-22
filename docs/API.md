# toolanim scripting API

Generated from `ritmo/api.py` (toolanim 0.14.7). Inside toolanim: *Windows > General Editors > Script Editor*, the *Command Line*, or any `.py` run from the script editor; `ta` and `toolanim` are already imported.

```python
import toolanim as ta
ta.help()                 # every command by category
ta.help("set_key")        # one command
```


    import toolanim as ta            # inside toolanim: Windows > Script, the Command Line, or any .py you run
    ta.select("hero:FKShoulder_L")
    ta.set_attr("hero:FKShoulder_L.rotateZ", 45, key=True)
    for f in ta.key_times():         # keys of the selected controls
        print(f, ta.get_attr("hero:FKShoulder_L.rz", frame=f))

Names work like Maya:
  * control:   "namespace:Control"  (the namespace is the rig name in the Outliner; it may be left out when
               only one rig has a control with that name)
  * attribute: "namespace:Control.rotateX"; Maya short names work too (tx ty tz rx ry rz sx sy sz v).
  * rotations are in degrees, translations in scene units, like Maya's Channel Box.
Commands that take `targets` accept a control, an attribute, or a list of them; None means the selection.
Every editing command is one undo step (group several with `with ta.undo_chunk():`).

Outside the program (no window) the same commands work on a scene of their own:
    from ritmo import api as ta
    ta.load_rig("hero.rrig.json"); ta.set_key("hero:Root_M.tx", frame=10, value=5); ta.save_scene("shot.toolanim")

`ta.commands()` lists every command, `ta.help("set_key")` documents one. docs/API.md is generated from this file.

## Contents

- [Scene](#scene)
- [Rigs and controls](#rigs-and-controls)
- [Selection](#selection)
- [Time](#time)
- [Attributes](#attributes)
- [Keys](#keys)
- [Animation layers](#animation-layers)
- [World space](#world-space)
- [Constraints](#constraints)
- [Deform](#deform)
- [Tools](#tools)
- [Poses](#poses)
- [Viewport and UI](#viewport-and-ui)
- [Undo](#undo)
- [Help](#help)

## Scene

### `ta.export_alembic(path, start=None, end=None, step=1.0, selection=False, uv=True, normals=True, strip_namespaces=False)`

Write an Alembic cache (.abc) of the characters' deformed meshes and the polygon models, without Maya
(Cache > Alembic Cache > Export All / Selection). start / end: frames (None = the playback range).
Returns {"file", "frames", "meshes", "samples"}.

### `ta.export_animation(path)`

Export the animation for Maya (.ranim.json; in Maya: ritmo_maya.import_animation()).

### `ta.export_maya_scene(path)`

Write a Maya scene (.ma / .mb) ready to open: the Maya shot this came from (or a new scene), every rig and
set referenced with its namespace and the animation applied. Needs Maya. Only `path` is written.

### `ta.export_obj(path, nodes=None, frame=None)`

Write the characters' deformed meshes and the polygon models of a frame as an OBJ (nodes: namespaces /
model names to keep; None = everything).

### `ta.import_animation(path, rig=None)`

Apply a .ranim.json (from toolanim or Maya) to the rigs it names, or to `rig`. Returns (rigs, channels, missing).

### `ta.load_reference(rig)`

Load an unloaded rig again.

### `ta.load_rig(path, namespace=None)`

Load a rig (.rrig.json exported from Maya). Returns its namespace.

### `ta.open_maya_scene(path)`

Open a Maya animation scene: its referenced rigs, animation, sets, props and cameras.

### `ta.open_scene(path)`

Open a toolanim scene (.toolanim) or a Maya scene (.ma / .mb, needs Maya installed).

### `ta.reference_set(path)`

Reference an environment / prop (FBX, Alembic, USD).

### `ta.references()`

The Maya files this scene references: {'shot': Maya scene, 'rigs': {namespace: Maya rig file}, 'sets': [...]}

### `ta.reload_reference(rig, maya_file=None)`

Read a rig again from its Maya file (or from `maya_file`, e.g. a new version), keeping the animation.

### `ta.save_scene(path=None)`

Save the scene (to `path`, or where it was last saved). Returns the path.

### `ta.scene_path()`

Path of the current scene file, or None.

### `ta.unload_reference(rig)`

Unload a rig: hidden and not evaluated (lighter), its animation is kept (Maya: Unload Reference).


## Rigs and controls

### `ta.attribute_info(attr)`

{'type', 'min', 'max', 'default', 'enum', 'nice'} of an attribute (angles in degrees).

### `ta.attributes(control)`

Animatable attributes of a control (long names: translateX, rotateY, ikFkBlend...).

### `ta.controls(rig=None, pattern='*')`

Controls as 'namespace:Control', of one rig or all, filtered by a wildcard ('*IK*', 'FK*_L').

### `ta.exists(name)`

True when a control or attribute with that name exists.

### `ta.mirror_name(control)`

The control on the other side ('FKArm_L' -> 'FKArm_R'), or None.

### `ta.parent(control)`

Parent node of a control (inside its rig), or None.

### `ta.rigs()`

Namespaces of the rigs in the scene.

### `ta.set_rig_visible(rig, visible=True)`

Show / hide a whole rig (Outliner eye).


## Selection

### `ta.clear_selection()`

Select nothing.

### `ta.deselect(names)`

Remove controls from the selection.

### `ta.pickwalk(direction='up')`

Walk the control hierarchy like Maya's arrow keys: 'up', 'down', 'left' or 'right'.

### `ta.select(names, add=False)`

Select controls (a name or a list). add=True keeps the current selection.

### `ta.select_all(rig=None)`

Select every control (of one rig, or of the scene).

### `ta.select_mask(curves=None, joints=None, geometry=None, sets=None)`

Maya selection mask (status line): which object types a click or box selects. Each argument True / False
turns that type on or off (None leaves it). curves = controls, joints = joint controls, geometry = meshes,
sets = set objects and props (set dressing). Returns the mask, e.g. {"curves": True, "joints": True, ...}.

### `ta.selected()`

Selected controls, the last one is the lead (like Maya).


## Time

### `ta.add_bookmark(name, start=None, end=None, color=(90, 140, 220))`

Add a time slider bookmark (a coloured, named range) — default: the current frame.

### `ta.bookmarks()`

Time slider bookmarks: [{'name', 'start', 'end', 'color'}].

### `ta.current_frame()`

The current frame.

### `ta.fps()`

Frames per second of the scene.

### `ta.is_playing()`

True while playing.

### `ta.next_key(targets=None)`

Go to the next key of the targets (default: selection) and return its frame (None when there is none).

### `ta.play()`

Start playback.

### `ta.playback_range()`

(start, end) of the playback range.

### `ta.previous_key(targets=None)`

Go to the previous key of the targets and return its frame (None when there is none).

### `ta.remove_bookmark(name)`

Remove the bookmarks with this name.

### `ta.set_fps(value)`

Set the frames per second.

### `ta.set_frame(frame)`

Go to a frame (like clicking the time slider). 12.5 goes between frames.

### `ta.set_playback_range(start, end)`

Set the playback range (range slider).

### `ta.stop()`

Stop playback.


## Attributes

### `ta.get_attr(attr, frame=None)`

Value of an attribute (degrees for rotations) at the current frame or `frame`.

### `ta.get_pose(targets=None, frame=None)`

{attribute: value} of controls / attributes (default: selection).

### `ta.reset(targets=None)`

Put controls back to their rest (bind) values.

### `ta.set_attr(attr, value, key=None)`

Set an attribute at the current frame. key=True keys it, key=False never keys, None follows Auto key.

### `ta.set_pose(pose, key=None)`

Apply a {attribute: value} dict (as returned by get_pose) — one undo step.


## Keys

### `ta.bake(targets=None, start=None, end=None, step=1)`

Key every `step` frames between start and end (default: playback range) with the current result.

### `ta.copy_keys(source, destination, offset=0)`

Copy every key of one attribute onto another (optionally shifted by `offset` frames).

### `ta.cut_keys(targets=None, start=None, end=None)`

Delete every key between start and end (inclusive; default: all keys).

### `ta.delete_key(targets=None, frame=None)`

Delete the keys at the current frame (or `frame`).

### `ta.is_keyed(attr)`

True when the attribute has keys on the active layer.

### `ta.key_times(targets=None)`

Sorted frames that have a key on any of the targets (default: selection).

### `ta.keyframes(attr)`

[(frame, value, in tangent, out tangent)] of an attribute on the active layer.

### `ta.offset_keys_progressive(controls, step=2)`

Overlap: controls[i] keys move by i * step frames (controls in chain order).

### `ta.scale_keys(targets=None, factor=1.0, pivot=None, value_factor=1.0, value_pivot=0.0)`

Scale keys in time around `pivot` (default: current frame) and optionally in value.

### `ta.set_key(targets=None, frame=None, value=None, tangent=None)`

Key controls / attributes (default: selection) at the current frame or `frame`.
value: the value to key (degrees for rotations; with several attributes, the same value for all).
tangent: one of auto, spline, clamped, linear, flat, step.

### `ta.set_keyframes(attr, keys, replace=True)`

Write keys [(frame, value), ...] (or (frame, value, tangent)) on an attribute; replace=True clears it first.

### `ta.set_tangents(targets=None, tangent='auto', start=None, end=None)`

Set the tangent type of the keys between start and end (default: all).

### `ta.shift_keys(targets=None, offset=1, start=None, end=None)`

Move keys in time by `offset` frames (only those between start and end when given).

### `ta.simplify_curves(targets=None, tolerance=0.01)`

Remove the keys a curve does not need (stays within tolerance on every frame). Returns keys removed.

### `ta.smooth_keys(targets=None, strength=0.5, iterations=1)`

Pull interior keys toward their neighbours (removes jitter). Returns the number of keys changed.

### `ta.stepped_preview(on=True)`

Blocking: show every character with its keys held (no interpolation) without changing tangents.


## Animation layers

### `ta.active_layer()`

Name of the layer keys go to.

### `ta.add_layer(name=None)`

Add an additive animation layer, make it active and return its name.

### `ta.delete_layer(name)`

Delete an animation layer.

### `ta.layers()`

Animation layer names, 'Base' first.

### `ta.merge_layer(name, bake=False)`

Merge a layer into Base (bake=True keys every frame, exact).

### `ta.mute_layer(name, mute=True)`

Mute / unmute an animation layer.

### `ta.set_active_layer(name)`

Choose the layer keys go to.

### `ta.set_layer_weight(name, weight)`

Weight of an animation layer (0..1).


## World space

### `ta.distance(a, b, frame=None)`

World distance between two controls.

### `ta.trajectory(control, start=None, end=None)`

[(frame, (x, y, z))] world positions over a range (default: playback range).

### `ta.world_matrix(control, frame=None)`

4x4 world matrix of a control (rows; translation in the last row, like Maya's xform -q -m).

### `ta.world_position(control, frame=None)`

(x, y, z) world position of a control.


## Constraints

### `ta.bake_constraint(name, start=None, end=None)`

Key the constrained channels on every frame (default: playback range) and remove the constraint.

### `ta.constraints()`

Constraints in the scene: [{"name", "type", "driven", "targets"}].

### `ta.create_constraint(type, targets, driven, maintain_offset=True)`

Maya-style constraint (parent, point, orient, scale): `driven` ("rig:control") follows `targets`
(["rig:control_or_joint", ...]). Returns the constraint node ("constraints:NAME") with keyable weights
w0, w1... and blend.

### `ta.delete_constraint(name)`

Remove a constraint (the control goes back to its own animation).


## Deform

### `ta.get_skin_weights(rig, mesh, vertices)`

Weights of some vertices of a rig mesh: {vertex: {influence: weight}}.

### `ta.paint_skin_weights(rig, mesh, influence, vertices, value=1.0, mode='replace', strength=1.0, locked=())`

Maya Paint Skin Weights on some vertices of a rig mesh. mode: replace / add / scale / smooth; strength 0..1
(opacity); locked: influences whose weights stay. The other influences are normalized like Maya's interactive
normalization. One undo step; saved with the scene and exported to Maya.

### `ta.reset_skin_weights(rig, mesh=None)`

Back to the rig's own skin weights (one mesh, or every painted mesh of the rig).

### `ta.skin_info(rig, mesh)`

The skinCluster of a rig mesh: {"skinCluster", "influences": [...], "vertices": n, "painted": vertices edited}.


## Tools

### `ta.create_camera(type='camera', position=None, rotation=None, name=None, aim=None, **attrs)`

Maya Create > Cameras: "camera", "aim" (camera and aim) or "up" (camera, aim and up). attrs: any attribute of
Maya's camera (focalLength=50, fStop=2.8...). Returns "cameras:NAME": move / key it with set_attr / set_key.

### `ta.create_curve(points, degree=3, ep=False)`

Maya CV Curve Tool (points are the CVs) or EP Curve Tool (ep=True: the curve passes through them).
Returns "models:NAME".

### `ta.create_deformer(type, targets=None, name=None)`

Make a deformer like Maya's Deform menu: bend, twist, flare, sine, squash, wave (nonLinear), cluster or
deltaMush. targets: ["rig:mesh", ...] (or just "mesh"); None = the selected geometry, else every mesh of the selected
characters. Returns the name of its handle control ("deformers:bend1"): animate it with set_attr / set_key.

### `ta.create_light(type='directional', position=None, rotation=None, intensity=1.0, color=(1.0, 1.0, 1.0))`

Maya Create > Lights: "ambient", "directional", "point" or "spot" (shines down its -Z). Returns
"lights:NAME": move / key it with set_attr / set_key (intensity, colorR/G/B, coneAngle, emitShadows...).

### `ta.create_nurbs(kind='sphere', size=1.0, position=None, **params)`

Maya Create > NURBS Primitives: "sphere", "cylinder", "cone", "plane", "torus", "circle" (Maya defaults
times size; params: sections / spans / r / hr / w / lr / pu / pv). Returns "models:NAME".

### `ta.create_polygon(kind='cube', size=1.0, position=None, **params)`

Maya Create > Polygon Primitives: "cube", "sphere", "cylinder", "cone", "plane", "torus" (Maya default
proportions times size; params such as sx / sa / sh subdivide). Returns "models:NAME".

### `ta.deformers()`

Deformers made in toolanim: [{'name', 'type', 'targets'}].

### `ta.delete_camera(name)`

Remove a camera made in toolanim.

### `ta.delete_deformer(name)`

Delete a deformer made in toolanim (its handle name, e.g. 'deformers:bend1').

### `ta.delete_light(name)`

Remove a light.

### `ta.edit_mesh(model, operation, components=None, **options)`

Modelling on a model: operation = "extrude" (faces, offset=), "inset" (faces, amount=), "bevel" (edges as
(a, b), width=), "loop" (an edge), "delete" (faces), "mirror" (axis=), "smooth" (levels=), "merge" (tol=).
Returns the number of faces.

### `ta.euler_filter(targets=None)`

Fix rotation flips (±180°/360° jumps) on the keys of the controls.

### `ta.insert_time(frames=1, at=None)`

Insert (positive) or remove (negative) frames at a frame, shifting every later key of every rig.

### `ta.lights()`

Lights in the scene: [{"name", "type"}].

### `ta.mirror(targets=None, mode='mirror')`

Mirror the pose of controls to the other side (mode='mirror') or swap both sides (mode='flip').

### `ta.rotate_order(control)`

Rotate order of a control ('xyz', 'zxy'...).

### `ta.set_rotate_order(control, order)`

Change a control's rotate order converting its keys so the pose does not change.

### `ta.space_switch(attr, value, frames=None, key=True)`

Change a space / follow attribute keeping the control where it is in the world.

### `ta.tween(amount=0.5, targets=None)`

Breakdown between the previous and next key (0 = previous, 1 = next) at the current frame.


## Poses

### `ta.apply_pose(path, amount=1.0, mirror=False, rig=None, key=None)`

Apply a pose file to a rig (default: the rig of the selection) — amount blends it, mirror flips sides.

### `ta.list_poses(folder=None)`

Poses of the pose library (paths).

### `ta.save_pose(name, targets=None, folder=None)`

Save the pose of controls (default: selection) to the pose library. Returns the file.


## Viewport and UI

### `ta.add_image_plane(path, camera=None, depth='back', opacity=1.0, offset=0)`

Reference image / sequence on a camera (None: the current one, "*": every camera), "back" or "front",
fitted to the resolution gate. A file name ending in a number is a sequence (frame + offset).

### `ta.add_shelf_button(label, code, tooltip='', shelf='Custom')`

Add a button to a shelf tab (created if needed) that runs Python `code` (a string or a function).

### `ta.camera_attr(attr, camera=None)`

A Maya camera attribute at the current frame (focalLength, horizontalFilmAperture, filmFit, overscan,
panZoomEnabled, horizontalPan, verticalPan, zoom, depthOfField, focusDistance, fStop, nearClipPlane...).

### `ta.cameras()`

Cameras of the scene (names), the first is the perspective view.

### `ta.clear_grease(frame=None, layer=None)`

Delete the grease pencil drawing at `frame` (default: every frame) of a layer (default: all layers).

### `ta.current_camera()`

Name of the camera the viewport looks through ('persp' for the free view).

### `ta.depth_of_field(on=True, focus_distance=None, f_stop=None, camera=None)`

Depth of field in the viewport for the camera (focus distance in scene units, f-stop like Maya).

### `ta.grease_frames(layer=None)`

Frames with a grease pencil drawing (of one layer, by name, or of all).

### `ta.grease_interpolate(frame=None, easing='linear', all_layers=False)`

Grease pencil Interpolate Sequence: in-betweens from the drawing held at `frame` (default: current) to the
next one, stroke by stroke. easing: linear, ease in, ease out, ease in out. Returns the frames made.

### `ta.grease_mode(mode=None)`

Grease pencil mode, like Blender: "draw", "erase", "fill" or "edit". Returns the mode.

### `ta.grease_placement(placement=None, plane=None)`

Where new grease pencil strokes go, like Blender: placement "origin", "cursor" (the orbit pivot), "surface"
(on the meshes) or "view" (2D notes on the camera's film); plane "view", "front" (X-Y), "side" (Y-Z) or "top"
(X-Z). Returns (placement, plane).

### `ta.grease_tool(on=True)`

Turn the grease pencil tool on / off (left drag draws, right drag erases).

### `ta.isolate_select()`

Toggle isolate select: only the characters of the selection visible (Maya Ctrl+1).

### `ta.look_through(camera)`

Look through a camera by name ('persp' for the free view).

### `ta.message(text, seconds=4)`

Show a message in the help line (and print it).

### `ta.playblast(folder, start=None, end=None, width=1280, height=720)`

Render the viewport to images (and an MP4 when ffmpeg is installed). Returns (image folder, mp4 or None).

### `ta.press_button(label)`

Press a button of the toolanim window by its tooltip or text (what Echo All Commands writes for buttons).

### `ta.refresh()`

Redraw every panel (after many low-level changes).

### `ta.remove_image_planes()`

Remove every image plane.

### `ta.resolution()`

(width, height) of the render resolution (the resolution gate).

### `ta.run_menu(path)`

Run a menu item by its path "Menu/Item" (what Script Editor > Echo All Commands writes for menus), e.g.
ta.run_menu("Display/Frame All").

### `ta.set_camera_attr(attr, value, camera=None)`

Change a camera attribute (overrides the animation from Maya, saved with the scene). value=None removes the edit.

### `ta.set_frustum_culling(on=True)`

Skip drawing the objects the camera does not see (Display > Frustum Culling). Returns (drawn, visible)
objects of the last frame drawn.

### `ta.set_gates(film_gate=None, resolution_gate=None, gate_mask=None, mask_opacity=None)`

Show / hide the film gate, the resolution gate and the gate mask (None leaves it as it is).

### `ta.set_onion_skin(before=None, after=None, opacity=None, on=None)`

Grease pencil onion skin: drawings shown before / after the current one and their opacity.

### `ta.set_panel_layout(layout='four')`

Maya panel layout: single, side, stacked, three_top, three_left, four, persp_graph, persp_dope.

### `ta.set_panel_view(pane, view)`

What a pane shows: "persp", "top", "front", "side" or an editor ("Graph Editor", "Dope Sheet",
"Outliner", "Node Editor"). pane: 0 = main perspective, 1-3 = the other panes of the layout.

### `ta.set_resolution(width, height)`

Render resolution used by the resolution gate.

### `ta.set_tool(name)`

Active manipulator: select, translate, rotate, scale or sculpt (Q W E R).

### `ta.show_panel(name, visible=True)`

Show / hide a panel: 'Outliner', 'Channel Box', 'Attribute Editor', 'Graph Editor', 'Pose Library'...

### `ta.use_all_lights(on=True)`

Maya Lighting > Use All Lights (7): shade with the scene's lights (and their shadows).


## Undo

### `ta.redo()`

Redo.

### `ta.undo()`

Undo the last edit.

### `ta.undo_chunk()`

`with ta.undo_chunk():` — every edit inside is one undo step and the panels refresh once at the end.


## Help

### `ta.commands(category=None)`

Names of every command (of one category).

### `ta.help(name=None)`

Print the documentation of a command, or the list of commands by category.

## Errors

Commands raise `ta.ToolanimError` with a readable message for a name that does not exist, an ambiguous name (write `rig:Control`) or a bad argument.
