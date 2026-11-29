# Scripts en toolanim

toolanim trae una librería de Python, `toolanim`, para automatizar la animación igual que se hace en Maya con `maya.cmds`.

- La referencia completa de cada comando está en [API.md](API.md).
- La misma información, en formato máquina, está en [api.json](api.json), para editores y asistentes de código.
- Los dos archivos se generan desde [`ritmo/api.py`](../ritmo/api.py) y siempre coinciden con el programa.

## Dónde escribir scripts

| Lugar | Cómo |
|---|---|
| **Windows → Script** (`Ctrl+Shift+P`) | Editor de scripts: `Ctrl+Enter` ejecuta y *Run file…* ejecuta un `.py`. |
| **Command Line** (abajo, como en Maya) | Una línea de Python; `Enter` la ejecuta y el resultado sale a la derecha. |
| **Botones de la Shelf** | `ta.add_shelf_button("Off+2", "ta.shift_keys(offset=2)")` crea un botón en la pestaña *Custom*. |
| **Fuera del programa** | `python mi_script.py` con el repositorio en el `PYTHONPATH`: `import toolanim as ta` trabaja sobre una escena propia, sin ventana. |

`ta` y `toolanim` ya están importados en el editor y en la línea de comandos.

## Nombres, como en Maya

- **Control:** `"namespace:Control"`. El namespace es el nombre del rig en el Outliner; puedes omitirlo si el nombre del control es único en la escena.
- **Atributo:** `"namespace:Control.rotateX"`. También valen los nombres cortos de Maya: `tx ty tz rx ry rz sx sy sz v`.
- **Unidades:** las rotaciones van en **grados** y las traslaciones en unidades de escena, igual que en el Channel Box.
- **`targets`:** se le puede pasar un control, un atributo o una lista; con `None` (el valor por defecto) actúa sobre **la selección**.
- **Undo:** cada comando de edición es un paso de undo. `with ta.undo_chunk():` agrupa varios en uno solo.
- **Errores:** un nombre que no existe lanza `ta.ToolanimError` con un mensaje claro.

```python
import toolanim as ta

ta.help()                                   # todos los comandos por categoría
ta.help("set_key")                          # la ayuda de uno

ta.select("hero:FKShoulder_L")
ta.set_frame(12)
ta.set_attr("hero:FKShoulder_L.rz", 45, key=True)
print(ta.keyframes("hero:FKShoulder_L.rz"))   # [(12.0, 45.0, 'auto', 'auto')]
```

## De `maya.cmds` a `toolanim`

| Maya (`cmds`) | toolanim (`ta`) |
|---|---|
| `cmds.ls(sl=True)` | `ta.selected()` |
| `cmds.select("a", "b")` / `add=True` | `ta.select(["a", "b"])` / `ta.select("c", add=True)` |
| `cmds.getAttr("c.rx")` / `time=10` | `ta.get_attr("c.rx")` / `ta.get_attr("c.rx", frame=10)` |
| `cmds.setAttr("c.rx", 30)` | `ta.set_attr("c.rx", 30)` (con `key=True` además pone key) |
| `cmds.setKeyframe("c", t=10)` | `ta.set_key("c", frame=10)` |
| `cmds.setKeyframe("c.rx", t=10, v=30)` | `ta.set_key("c.rx", frame=10, value=30)` |
| `cmds.cutKey("c", t=(1, 20))` | `ta.cut_keys("c", start=1, end=20)` |
| `cmds.keyframe("c.rx", q=True, tc=True)` | `[k[0] for k in ta.keyframes("c.rx")]` o `ta.key_times("c.rx")` |
| `cmds.keyframe("c", e=True, relative=True, tc=5)` | `ta.shift_keys("c", offset=5)` |
| `cmds.scaleKey("c", ts=2, tp=1)` | `ta.scale_keys("c", factor=2, pivot=1)` |
| `cmds.keyTangent("c", itt="linear", ott="linear")` | `ta.set_tangents("c", tangent="linear")` |
| `cmds.bakeResults("c", t=(1, 50))` | `ta.bake("c", 1, 50)` |
| `cmds.currentTime(10)` / `q=True` | `ta.set_frame(10)` / `ta.current_frame()` |
| `cmds.playbackOptions(min=1, max=100)` | `ta.set_playback_range(1, 100)` |
| `cmds.xform("c", q=True, ws=True, t=True)` | `ta.world_position("c")` |
| `cmds.xform("c", q=True, ws=True, m=True)` | `ta.world_matrix("c")` |
| `cmds.listAttr("c", keyable=True)` | `ta.attributes("c")` |
| `cmds.animLayer("fix")` | `ta.add_layer("fix")` |
| `cmds.undoInfo(openChunk=True)` … | `with ta.undo_chunk(): …` |
| `cmds.playblast(...)` | `ta.playblast("C:/salida")` |
| `cmds.getAttr("cam.focalLength")` | `ta.camera_attr("focalLength")` (cámara actual) |
| `cmds.setAttr("camShape.zoom", 0.5)` | `ta.set_camera_attr("zoom", 0.5)` |
| `cmds.camera("cam", e=True, displayResolution=True)` | `ta.set_gates(resolution_gate=True, gate_mask=True)` |
| `cmds.setAttr("defaultResolution.width", 2048)` | `ta.set_resolution(2048, 858)` |
| (Blender) anotaciones / grease pencil | `ta.grease_tool(True)`, `ta.grease_frames()`, `ta.clear_grease(12)`, `ta.set_onion_skin(2, 2, 0.4)` |
| `cmds.nonLinear("body_geo", type="bend")` | `ta.create_deformer("bend", ["body_geo"])` (devuelve `"deformers:bend1"`) |
| `cmds.cluster("body_geo")` / `cmds.deltaMush(...)` | `ta.create_deformer("cluster", ...)` / `ta.create_deformer("deltaMush", ...)` |
| `cmds.setAttr("bend1.curvature", 45)` | `ta.set_attr("deformers:bend1.curvature", 45)` |
| `cmds.delete("bend1")` | `ta.delete_deformer("bend1")` |
| `cmds.parentConstraint("hand", "prop", mo=True)` | `ta.create_constraint("parent", ["hero:FKWrist_L"], "prop:Main")` |
| `cmds.orientConstraint` / `pointConstraint` / `scaleConstraint` | `ta.create_constraint("orient" / "point" / "scale", targets, driven)` |
| `cmds.bakeResults(...)` sobre un constraint | `ta.bake_constraint("constraints:Main_parentConstraint1")` |
| `cmds.delete("Main_parentConstraint1")` | `ta.delete_constraint("Main_parentConstraint1")` |
| (Maya stepped preview) | `ta.stepped_preview(True)` |
| `cmds.filterCurve(f="simplify")` / suavizar | `ta.simplify_curves(tolerance=0.05)` / `ta.smooth_keys(strength=0.5)` |
| overlap entre controles | `ta.offset_keys_progressive(["FKTail1_M", "FKTail2_M", "FKTail3_M"], step=2)` |
| `cmds.imagePlane(fileName="ref.0001.png")` | `ta.add_image_plane("ref.0001.png", depth="back")` |
| `cmds.polyCube()` / `polySphere` / `polyCylinder`… | `ta.create_polygon("cube", size=10)` |
| `cmds.polyExtrudeFacet("pCube1.f[1]", ltz=2)` | `ta.edit_mesh("pCube1", "extrude", [1], offset=2)` |
| `cmds.polyBevel`, `polySplitRing`, `polyMirrorFace`, `polySmooth` | `ta.edit_mesh(m, "bevel" / "loop" / "mirror" / "smooth", ...)` |
| `cmds.directionalLight()` / `spotLight` / `pointLight` | `ta.create_light("directional", position=(0, 300, 0))` |
| `cmds.file("x.ma", o=True)` | `ta.open_scene("x.ma")` (abre la escena de Maya con sus rigs) |

## Ejemplos

En [`examples/scripts`](../examples/scripts); se abren desde el editor de scripts con *Examples*.

| Script | Qué hace |
|---|---|
| `01_offset_selected_keys.py` | Mueve en el tiempo las keys de la selección. |
| `02_key_reducer.py` | Borra las keys redundantes (las que caen en un tramo plano o recto). |
| `03_copy_animation_to_other_side.py` | Copia la animación de `_L` a `_R`, con desfase opcional. |
| `04_print_trajectory.py` | Imprime la trayectoria y la velocidad del control principal. |
| `05_stepped_blocking.py` | Alterna las tangentes entre stepped (blocking) y auto. |
| `06_add_shelf_buttons.py` | Crea botones propios en la Shelf. |
| `07_bake_on_twos.py` | Anima "on twos": una key cada 2 frames, en stepped. |

## Escribir tus propios comandos

- **Script de arranque:** un `.py` en `%LOCALAPPDATA%\toolanim\scripts\startup` (*Examples → Open startup scripts folder* lo abre) se ejecuta al abrir el programa. Ahí puedes definir funciones y botones de shelf.
- **Para revisar o contribuir a la librería:**
  - Cada comando es una función con `@command("Categoría")` en `ritmo/api.py`.
  - `python -m ritmo.api docs` regenera `API.md` y `api.json`.
  - `python tests/test_api.py samples/hero.rrig.json` prueba los comandos y los ejemplos.
