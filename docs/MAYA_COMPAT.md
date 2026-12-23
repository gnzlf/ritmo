# Compatibilidad con Maya: registro y cómo seguir

Este documento resume cómo funciona la capa que hace correr scripts de Maya (`maya.cmds`, `maya.mel`,
`OpenMaya`) dentro de toolanim, en qué estado está y qué falta. Se actualiza cada vez que se agrega o se arregla algo.

Última actualización: 2026-12-23 (v0.14.10).

## Cómo funciona

| Pieza | Dónde | Qué hace |
|---|---|---|
| `maya.cmds` | `ritmo/mayacompat/cmds.py` | Comandos sobre la escena de toolanim: controles = nodos `ns:ctrl`, canales = plugs, claves = animCurves. Un comando que no existe lanza `MayaCompatError` y queda en *Windows > Maya Script Compatibility Report*. |
| Nodos hechos por scripts | `mayacompat/graphcmds.py`, `graphwrap.py` | `createNode`, grupos, locators, joints, constraints, IK, clusters… se vuelven *graph edits* del rig (los evalúa el motor y vuelven a Maya como los mismos nodos). Necesitan un rig exportado con el exportador actual (con datos del motor). |
| Interfaz | `mayacompat/ui.py`, `uilayout.py` | `window`, layouts, controles, `menu` / `menuItem` / `popupMenu`, `workspaceControl`, `scriptJob`. |
| Eventos | `mayacompat/ui.py` (`fire`), `core/scene.py` (`CHANGE_HOOKS`) | `scriptJob`, `MEventMessage`, `MNodeMessage.addAttributeChangedCallback`, `MAnimMessage.addAnimCurveEditedCallback`. |
| `maya.mel` | `mayacompat/mel.py` | Sólo lo que usan las herramientas (globals de la UI, `getModifiers`, `python("…")`) y comandos simples con sintaxis MEL (`select -r a;`). No es un intérprete de MEL. |
| `OpenMaya` | `mayacompat/openmaya.py`, `openmayaanim.py` | Lo mínimo: `MSelectionList`, `MPlug`, `MFnDependencyNode` (con `uuid()`), `MTime`, mensajes, `MAnimControl`. |
| Script Editor | `ritmo/ui/script_editor.py` | Historial, pestañas de Python, Echo All Commands (escribe `cmds.…` cuando Maya tiene el comando, si no `ta.…`), User Commands y shelf. |

## Qué se agregó en esta tanda

- Callbacks de Maya que AnimKey necesita para el **Animation Offset**: `addAttributeChangedCallback`, `addAnimCurveEditedCallback`, UUIDs (`ls -uuid`, `MFnDependencyNode.uuid`).
- Constraints `parent` / `orient` / `scale` / `poleVector`; `getAttr` de un canal constrained devuelve el valor que deja el constraint.
- `createNode`, `joint` (con `orientJoint`), `ikHandle`, `container`, `rename`, `filterCurve`, `move` / `rotate` / `scale`, `hide` / `showHidden`, `lookThru`, `playblast`, `treeView` (capas), `bluePencilFrame`.
- `selectType`, `selectMode`, `viewFit`, `namespace`, `pickWalk`, `mute`, `progressWindow`, `flushUndo`, `dgeval`, `getModifiers`, `setFocus`, `displayPref`, `commandEcho`, `cycleCheck`, `ogs`, `lockNode`, `headsUpDisplay`, `shelfButton`.
- Controles: `textScrollList`, `iconTextCheckBox`, `iconTextButton`, `symbolButton`, `tabLayout`, `radioCollection` / `radioButton`, `popupMenu`.
- Los hotkeys de AnimKey ganan a los de toolanim (como a los de Maya). Los límites de atributos se respetan al evaluar las curvas.

## Qué se agregó en 0.14.9

- Rigs comparados contra Maya real (mayapy) nodo por nodo y vértice por vértice: follicles con parameterU/V normalizados, superficies y curvas NURBS periódicas, tweaks guardados en los shapes (controlPoints / pnts), historia NURBS (rebuildSurface…) exportada como geometría, constraints orient/aim bajo padres espejados (escala negativa), visibilidad de los shapes de los controles y forma deformada de los controles (transformGeometry / ffd).
- Deltas basura de blendShape en exportaciones viejas: se ignoran (el exportador nuevo ya no los produce).
- Graph Editor con las teclas de Maya (1/2/3, T, K, Alt+Z/Y, Shift+9/0, Ctrl+Alt+,/.), regla de tiempo, zoom con caja.
- Selección en el undo, modificadores de selección de Maya, botón del medio en el time slider, X-Ray regulable, AO con la iluminación por defecto.
- File > Import de Alembic / FBX / USD (modelos editables), grupos keyeables de los sets y su exportación (Alembic, OBJ, Maya), Pre/Post Infinity en ciclos.

## Qué se agregó en 0.14.10

- `poseInterpolator` (correctivos por pose del Shape Editor): su solución RBF es interna de Autodesk, así que el exportador muestrea sus salidas en Maya sobre la rotación del joint que lo maneja (tabla cada 10°) y el motor la interpola. Error medido en un rig de producción: pesos a ~0.02 de Maya.
- Graph Editor: H / J bloquean y desbloquean curvas; Grab, Smooth y Smear para esculpir curvas (B + arrastre cambia el tamaño del pincel).
- Aproximación conocida: el `deltaMush` de toolanim no es idéntico al de Maya (su algoritmo no está documentado; `inwardConstraint` no se aplica). Diferencias de unas décimas de unidad.

## Lo que falta (por prioridad)

1. **`skinCluster` en modo consulta** (`-q -influence / -geometry / -weightValue`): lo usa Isolate de AnimKey sólo en rigs sin namespace, pero otras herramientas (copiar pesos, selección por influencia) lo piden. Los datos están en el rig (`ta.skin_info`).
2. **Modo de edición de pivote** (`ctxEditMode`, tecla Insert): hoy no hace nada. Temp Pivot de AnimKey lo usa. Hay que darle al manipulador de toolanim un modo "mover el pivote" y conectarlo.
3. **`setDrivenKeyframe`**: crear driven keys (un animCurveU entre dos plugs) como graph edit.
4. **`animCurveEdited` desde el Graph Editor y el Dope Sheet**: hoy el aviso sale al poner claves (autokey, Set Key). Si se arrastran claves en los editores, las herramientas que escuchan ese evento no se enteran. Hay que llamar a `core.scene._notify("keys", …)` desde las ediciones de claves de esos editores.
5. **`headsUpDisplay` que dibuje**: hoy sólo responde a consultas; hacer secciones de HUD reales en el viewport.
6. **`timeEditor`, `character`, `clip`, `keyingGroup`, `snapshot`, `motionTrail` (comando), `camera` (crear), `instance`, `reorder`, `editorTemplate`, `graphEditor` / `dopeSheetEditor` como controles con sus flags**: menos usados por animadores; agregar cuando una herramienta los pida (mirar el Compatibility Report).
7. **MEL**: sólo comandos simples. Si algún script de producción usa MEL con variables o procedimientos, conviene convertirlo a Python antes que escribir un intérprete.

## Cómo agregar un comando

1. Abre la herramienta en toolanim, úsala, y mira *Windows > Maya Script Compatibility Report*: lista los comandos y flags que pidió y no existen, ordenados por cuántas veces.
2. Escribe el comando en `mayacompat/cmds.py` (o `graphcmds.py` si crea nodos de rig, o `uilayout.py` si es un control). Usa los helpers `_flag`, `_has`, `_q`, `_list`, `B.find_node`, `B.find_plug`, `B.scene()`. Si no se puede hacer bien, mejor `_unsupported("cmd", "flag")` (falla claro) que un resultado falso.
3. Si el comando sale de un botón o menú de toolanim, agrega su línea a Echo All Commands: en el botón `b._echo = lambda on: "cmds.…"`, o en `MAYA_MENU_COMMANDS` de `script_editor.py` para menús.
4. Agrega un chequeo en un test (`tests/ui_maya_cmds_more_test.py` o `ui_animkey_compat_test.py`).

## Rendimiento (medido en un rig de producción, este PC)

| Qué | Costo |
|---|---|
| `Scene.set_value` (un canal, como en un arrastre) | ~87 µs sin callbacks, ~95 µs con un `addAttributeChangedCallback` (+9 %) |
| Evaluar un cuadro completo del rig | ~25 ms |
| `print` pasando por el historial del Script Editor | ~1,3 µs por línea |
| Límites de atributos al evaluar | un `np.clip` de ~440 canales por cuadro (despreciable) |

Ideas para mejorar:
- `CHANGE_HOOKS` llama a Python por cada canal de cada paso de un arrastre. Con muchos callbacks (varias herramientas escuchando) conviene juntar los avisos del paso y mandarlos una vez (como hace Maya con el `idle`).
- `graphcmds.flush` compila el rig entero cuando una herramienta crea nodos. Para herramientas que crean y borran nodos seguido (Temp Controls, Trail) habría que compilar sólo la parte nueva.
- `getAttr` de un canal driven lee el valor del último cuadro evaluado. Si una herramienta hace un bake con `currentTime` + `getAttr`, cada cuadro evalúa el rig completo (25 ms). Un `bakeResults` nativo que evalúe sólo lo necesario sería mucho más rápido.
- Los filtros de eventos globales (hotkeys de AnimKey, Echo All Commands) revisan cada evento de teclado y de mouse. Son chequeos simples, pero si aparece lentitud en la interfaz son lo primero que hay que medir.

## Estabilidad

- **Cierre del 2026-12-21**: el Attribute Editor se reconstruía dentro de sí mismo al cambiar la selección y Qt abortaba (`crash.log` con `attr_editor.rebuild` repetido). Arreglado con un guard; `tests/ui_tearoff_test.py` lo reproduce (sin el arreglo da segfault).
- **Regla para la interfaz**: una señal de Qt que se dispara al construir un panel (`currentChanged`, `toggled`, `textChanged`) no debe volver a construir ese mismo panel. Usar `blockSignals` o un guard como `_updating`.
- **Errores en callbacks de scripts**: `mayacompat.ui.fire` y `core.scene._notify` atrapan las excepciones para que un error de una herramienta no tumbe toolanim; quedan en el historial del Script Editor y en `~/.local/share/toolanim/logs/toolanim.log`.
- **Logs**: `~/.local/share/toolanim/logs/crash.log` (Linux) tiene el stack de Python y de C de cualquier cierre; pásalo cuando algo se caiga.
- **Pendiente**: un test que abra AnimKey y apriete cada botón de su barra con un rig de producción (hoy se prueban los comandos uno por uno, no los botones reales).

## Tests de esta parte

```bash
python tests/ui_maya_compat_test.py samples/hero.rrig.json
python tests/ui_animkey_compat_test.py <rig de producción>   # constraints / IK necesitan uno
python tests/ui_maya_cmds_more_test.py samples/hero.rrig.json
python tests/ui_animkey_shelf_test.py
python tests/ui_script_editor_test.py
python tests/test_channel_limits.py <rig de producción>
```
