# toolanim — animación open source para rigs de Maya

> Antes se llamaba *Ritmo*; el paquete de Python y los módulos de Maya (`ritmo`, `ritmo_maya`) mantienen ese nombre.

toolanim es una herramienta de animación libre y sin fines de lucro, inspirada en el flujo de trabajo de Rumba:
**riggeas en Maya, animas en toolanim y devuelves la animación a Maya.** El objetivo es un playback
rápido y estable, y posar de forma inmediata.

## Estado actual (v0.1)

| Área | Qué hace hoy |
|---|---|
| **Puente con Maya** (`maya_plugin/ritmo_maya.py`) | Exporta transforms, joints (jointOrient, rotateAxis, segment scale compensate, offsetParentMatrix), constraints (parent/point/orient/aim/scale/poleVector), IK RP/SC, driven keys, unitConversion y más de 25 nodos utilitarios (multiplyDivide, PMA, condition, reverse, blendColors, setRange, remapValue, multMatrix, decomposeMatrix, blendMatrix…), formas de controles NURBS y mallas skineadas. |
| **Paridad con Maya** | En el rig de prueba, el error máximo es **0,00004** en las matrices de mundo de todos los joints y controles en 12 poses aleatorias. Los vértices skineados coinciden hasta el 7.º decimal. Las curvas de animación vuelven a Maya con un error de 1e-16 en ambos sentidos. |
| **Motor** | El grafo se compila en un programa plano ordenado topológicamente. Los nodos no soportados se hornean como valores estáticos y el exportador avisa de ellos. |
| **Playback** | Los frames se cachean en segundo plano (barra verde en el timeline) y el skinning se hace en la GPU: por frame solo se suben las matrices de los joints. Unos 130–170 fps con ghosts activos en una RTX 3070. |
| **Animación** | Gizmos de mover y rotar en mundo o local, auto key estilo Maya (crea keys solo en canales que ya tienen animación), set key, borrar key, copiar y pegar pose, reset, tween/breakdown y undo/redo. |
| **Selección** | Clic en curvas, selección por marco y **clic directo sobre la geometría**, que selecciona el control que mueve esa zona (como en Rumba). |
| **Visualización** | Ghosts/onion skin, motion trails con las keys marcadas, joints y grid. |
| **Editores** | Graph editor (mover keys, box select, tangentes auto/spline/linear/flat/step, F para encuadrar), timeline con keys y caché, channel box con virtual slider (botón central), outliner. |
| **Archivos** | Escena `.toolanim` (abre también `.ritmo`), rig `.rrig.json` + `.rgeo` (binario), animación `.ranim.json` para Maya. |

## Instalación (Windows)

Descarga `toolanimSetup-<versión>.exe` de [Releases](https://github.com/gnzlf/ritmo/releases/latest) y ejecútalo.

- Instala por usuario, sin permisos de administrador, en `%LOCALAPPDATA%\Programs\toolanim`.
- Crea accesos en el menú Inicio y el escritorio, asocia los archivos `.toolanim` y `.ritmo` y aparece en "Agregar o quitar programas".
- Al instalar se precompila el motor (1–2 min una sola vez), así que la app abre en segundos.
- Modo silencioso: `toolanimSetup.exe /S` (opcional `/D=carpeta`).

**Actualizaciones automáticas:**
- Al arrancar, toolanim consulta la última *release* de GitHub (`ritmo.UPDATE_REPO`, o `RITMO_UPDATE_REPO`). También puedes comprobarlo en *Help → Check for updates*.
- Si hay una versión nueva, la descarga, cierra la app, muestra una ventana de progreso mientras instala y la vuelve a abrir. Si la carpeta está en uso, instala al lado en vez de fallar. Las instalaciones antiguas llamadas *Ritmo* se migran solas: se borran su carpeta, sus accesos directos y su entrada de desinstalación.
- `RITMO_NO_UPDATE_CHECK=1` desactiva la comprobación.

**Publicar una versión:**
1. Sube `__version__` en `ritmo/__init__.py`.
2. Haz `git tag vX.Y.Z` y `git push --tags`.
3. El workflow `.github/workflows/release.yml` compila el instalador en Windows y crea la *release*.

Desde el PC también sirve: `.venv\Scripts\python packaging\release.py`.

**Compilar localmente:** `.venv\Scripts\python packaging\build.py` genera `dist\toolanim\toolanim.exe` y `dist\toolanimSetup-<versión>.exe` (PyInstaller).

## Instalación (Linux)

Necesita Python 3.11 o más nuevo (probado con 3.13).

```bash
git clone https://github.com/gnzlf/ritmo.git toolanim && cd toolanim
bash packaging/install_linux.sh
```

También sirve el `toolanim-<versión>-linux.tar.gz` de [Releases](https://github.com/gnzlf/ritmo/releases/latest), descomprimido. El script crea `.venv` con las versiones probadas, el comando `toolanim` en `~/.local/bin` y la entrada en el menú de aplicaciones.

- **Actualizar:** `git pull` (o descomprime la versión nueva encima) y vuelve a correr el script.
- **Desinstalar:** `bash packaging/install_linux.sh --uninstall`. Las escenas y la configuración se mantienen.
- Si no abre, faltan librerías de Qt: `sudo apt install libxcb-cursor0 libgl1 libegl1` (Ubuntu/Debian).
- Maya se busca en `/usr/autodesk/maya20*/bin` (o en `RITMO_MAYA_BIN`), y Blender en el PATH o en `/opt/blender*`.

## Uso

```powershell
py -3.13 -m venv .venv; .venv\Scripts\pip install -r requirements.txt
.\ritmo.bat samples\hero.rrig.json
```

**En Maya** (añade `maya_plugin` al PYTHONPATH o copia el archivo a tu carpeta de scripts):

```python
import ritmo_maya
ritmo_maya.show_ui()      # selecciona el grupo raíz del rig -> "Export selected rig to toolanim"
ritmo_maya.import_animation("C:/shots/sh010.ranim.json")   # cada rig va a su namespace de toolanim
```

**Volver a Maya con todo armado:** *File > Export to Maya Scene (.ma)…* crea una escena de Maya lista para abrir:
- Si la escena vino de un shot de Maya, parte de ese shot (con sus cámaras, luces y referencias). Si no, crea una escena nueva con los fps de toolanim.
- Referencia cada rig (su `.ma`/`.mb`) y cada set (`.ma`/`.mb`/`.abc`/`.fbx`/`.usd`) con el mismo namespace que tienen en toolanim, sin duplicar lo que el shot ya tiene.
- Aplica la animación de todos los rigs. En los canales con *blendParent* las keys van a la curva del pairBlend, así que el blendParent y su constraint siguen funcionando. Los canales que mueve un constraint sin blendParent o una capa de animación se dejan como están y se avisa cuáles son.
- Lleva los cambios hechos a los sets en toolanim: objetos apagados con el ojo del Outliner y objetos movidos, rotados o escalados.
- Solo escribe el archivo que elegiste: el shot y los archivos de los rigs nunca se sobrescriben.

Desde un script: `ta.export_maya_scene("C:/shots/sh010_anim.ma")`.

### Atajos (estilo Maya)
`Q/W/E` seleccionar/mover/rotar · `X` mundo/local · `S` key · `Shift+W/E` key de traslación/rotación ·
`Alt+Shift+S` borrar key · `,` `.` key anterior/siguiente · `Alt+,` `Alt+.` frame anterior/siguiente · `Espacio` play ·
`G` ghosts · `F` encuadrar · `Ctrl+Z/Y` undo/redo · `Ctrl+C/V` copiar/pegar pose · `Ctrl+R` reset ·
`Alt+LMB/MMB/RMB` cámara · botón central en el channel box = virtual slider.

## Tests

```powershell
& "C:\Program Files\Autodesk\Maya2024\bin\mayapy.exe" tests\maya_build_test_rig.py samples   # construye y exporta el rig de prueba en Maya
.venv\Scripts\python tests\test_parity.py samples\hero.rrig.json samples\hero_poses.json   # toolanim vs Maya
.venv\Scripts\python tests\ui_smoke.py samples\hero.rrig.json samples                     # UI, benchmark, gizmo, undo
```

## Arquitectura

```
maya_plugin/ritmo_maya.py   exportador de rigs + importador de animación (OpenMaya API 2.0)
ritmo/core/mathutil.py      matrices estilo Maya (vectores fila, rotate orders, cuaterniones)
ritmo/core/nodes.py         implementación de los nodos (transform/joint, constraints, IK, utilidades)
ritmo/core/graph.py         carga, resolución de plugs, orden topológico y evaluación
ritmo/core/animation.py     curvas Hermite compatibles con las tangentes de Maya
ritmo/core/scene.py         instancias de rigs, keys, caché por frame, undo, guardar/cargar
ritmo/ui/                   viewport OpenGL (skinning GPU, picking por ID), paneles y ventana principal
```

### Módulo en Rust (`native/`)

Los bucles de Python que más pesaban están también en Rust (`toolanim_native`, con PyO3): evaluar y recalcular curvas, los pasos de deshacer, abrir escenas y las normales del export Alembic. El motor de rigs sigue en numba, que ya es código nativo.

- Los instaladores lo traen listo. Para desarrollar: instala [Rust](https://rustup.rs) y corre `pip install ./native`.
- Sin el módulo toolanim funciona igual, con el código de Python. `TOOLANIM_NO_NATIVE=1` lo apaga para comparar.
- Un cambio en una versión va también en la otra: `python tests/test_native.py --need` comprueba que dan los mismos números, bit a bit. Si cambian los argumentos de una función, sube `API` en `native/src/lib.rs` y `ritmo/native.py`.

Decisiones clave:
* Todo se maneja en **unidades internas de Maya** (radianes, cm), así `unitConversion` y los nodos se comportan igual que en el DG.
* Las lecturas de `parentMatrix`/`parentInverseMatrix` se redirigen al `worldMatrix` del padre. Esto elimina los falsos ciclos típicos de los constraints.
* El IK se resuelve de forma analítica desde la pose de reposo (sin drift) y alinea el plano con la normal, así que también funciona con la cadena totalmente estirada.

## Motor v2 para rigs de producción (`ritmo/engine`)

Para rigs grandes, como el personaje de producción de prueba (Advanced Skeleton) (11k nodos, 307 controles, 35k vértices visibles), hay un motor nuevo:

1. **Exportador v2** (`maya_plugin/ritmo_export.py`, `ritmo_export.export_rig([...], "x.rrig.json")`). Exporta el subgrafo dinámico (todo lo que depende de un control), incluida la geometría, y hornea los valores estáticos (constant folding). Además del grafo de transforms, cubre skinCluster (LBS y DQ), blendShape, cluster, softMod, ffd local y global, tweak, transformGeometry, curveFromMeshEdge, pointOnCurveInfo, motionPath, curveInfo, follicle, aimMatrix, blendMatrix, pickMatrix, blendWeighted, IK RP, SC y spline.
2. **Compilador** (`compiler.py`). Convierte el grafo en bytecode plano y resuelve las conexiones como alias de memoria. Las dependencias se calculan registrando lo que lee cada operación, y la planificación es por partes (local/world de cada transform y cada geometría de cada deformador), lo que elimina los falsos ciclos típicos de Advanced Skeleton.
3. **VM numba** (`vm.py`, `fast.py`, `nurbs.py`). Kernels compilados con aritmética afín sin allocations y deformadores en paralelo. Libera el GIL, así que varios rigs se evalúan en hilos.

| Rig de producción (RTX 3070, i5-12400) | toolanim | Maya 2024 |
|---|---|---|
| Evaluación exacta de un frame (ciclos resueltos) | **18–22 ms** | ~40 ms (parallel EM, standalone) |
| 3 rigs a la vez | **33–39 ms** | ~120 ms estimado (3 × 40 ms) |
| Playback cacheado, 1 rig | **170–200 fps** (80–110 con ghosts) | — |
| Playback cacheado, 3 rigs | **87–108 fps** | — |
| Carga del rig | 7 s | ~10 s |

Los tiempos varían según la carga de la máquina.

**Paridad con Maya en el rig de producción** (`tests/test_engine.py`, `tests/test_per_control.py`):

| Prueba | Resultado |
|---|---|
| Pose de reposo | controles a 0,00003; 16 de 16 mallas exactas |
| Cada control movido por separado | **290 de 290** coinciden (control < 0,01 y malla < 0,2) |
| Atributos personalizados (FK/IK, follow, curls, Fatness, sticky lips, ojos…) | **159 de 159** coinciden |
| 10 poses aleatorias con **todos** los controles a la vez | controles ≤ 0,11; mallas ≤ 0,14 (la media de Body está en 0,001–0,002) |

Los residuos que quedan (≤ 0,1) están en los controles de los párpados.

Comportamientos de Maya replicados para llegar ahí (todos comprobados contra Maya):
- **Spline IK con advanced twist:** el up de cada joint es el *slerp* de los vectores up de inicio y fin en i/(n-2), proyectado sobre el hueso. Se suma el *twist ramp* (rampa en grados). Un joint más allá del final de la curva se coloca en el extremo, y un hueso de longitud cero conserva su relación de reposo.
- **Skin dual quaternion:**
  - Cada influencia se descompone X-first en escala, cizalla y rotación. En modo legacy solo se aplica la escala diagonal.
  - El signo del cuaternión se elige de forma secuencial contra la suma acumulada.
- **Constraints:**
  - parentConstraint calcula local = target × parentInverse con Gram-Schmidt X-first. orient y aim usan solo la rotación del padre.
  - Con dos targets se mezcla con *slerp*.
  - La solución Euler elegida es la más cercana al valor anterior.
- **Nodos:**
  - `setRange` recorta al rango antiguo.
  - `aimMatrix` respeta el envelope y `blendMatrix` usa la rotación Gram-Schmidt.
  - Las curvas de driven keys con tangentes de longitud cero son lineales.
- **IK de una cadena (ikSC):** sigue la relación joint/handle capturada en reposo.
- **Geometría:**
  - Hay curvas movidas por `controlPoints` (locators).
  - Los arrays `input[]` estáticos (blendTwoAttr, blendWeighted) se exportan.
  - Los blendShapes en modo *tangent space* se muestrean en Maya al exportar.
- **Ciclos reales** (clusters "sticky" que leen la malla que deforman):
  - Se planifican como componentes fuertemente conexas y se iteran hasta el punto fijo dentro de un solo frame.
  - Mientras arrastras un manipulador se hace una sola pasada, por velocidad.

Flujo de depuración:
- `maya_dump.py` y `maya_probe.py` leen plugs en Maya.
- `first_diff.py` localiza el primer nodo divergente.
- `trace.py` rastrea aguas arriba hasta el nodo causante.
- `geo_compare.py` compara la geometría etapa por etapa (incluye lattices).
- `chain_cmp.py` separa errores de posición y de rotación.
- `tests/reexport.sh` vuelve a exportar y regenera las referencias.

## Viewport

- **Iluminación:** luz principal, de relleno y de contorno, más ambiente hemisférico, con curva fílmica (ACES) y gamma.
- **Sombras:** shadow map de 2048 px con PCF 5×5 y *normal offset* (sin acne), más un suelo que recibe sombras y se desvanece.
- **Ambient occlusion:** SSAO a media resolución con 16 muestras y blur.
- **Antialiasing:** MSAA 8×.
- **Botones:** *Lit*, *Shadows*, *AO* y *Floor*. `Alt+A` oculta los controles.
- El coste es de ~1–3 ms por frame en una RTX 3070.

## Scripts: la librería `toolanim`

toolanim se programa en Python con `import toolanim as ta`, igual que Maya con `maya.cmds`:

- Nombres al estilo Maya: `"rig:Control.rotateX"`, también `tx` o `ry`.
- Rotaciones en grados.
- Cada comando es un paso de undo.

Hay más de 90 comandos para escena, controles, selección, tiempo, atributos, keys, capas, espacio de mundo, herramientas, poses, viewport y shelf.

```python
import toolanim as ta
ta.select("hero:FKShoulder_L")
ta.set_key("hero:FKShoulder_L.rz", frame=12, value=45)
ta.shift_keys(offset=2)                 # las keys de la selección, 2 frames más tarde
ta.add_shelf_button("Off+2", "ta.shift_keys(offset=2)")
```

- [docs/SCRIPTING.md](docs/SCRIPTING.md): guía y tabla de equivalencias `maya.cmds` → `toolanim`.
- [docs/API.md](docs/API.md): referencia de cada comando, generada desde `ritmo/api.py`.
- [docs/MAYA_COMPAT.md](docs/MAYA_COMPAT.md): la capa de compatibilidad con Maya (scripts, AnimKey): qué hay, qué falta, rendimiento y estabilidad, y cómo agregar comandos.
- [docs/api.json](docs/api.json): la misma referencia, para editores y asistentes.
- [examples/scripts](examples/scripts): ejemplos.
- [docs/MCP.md](docs/MCP.md): el servidor MCP para que Claude maneje la ventana abierta (`toolanim --mcp`).

Los scripts se ejecutan desde *Windows → Script* (con un menú *Examples*), desde la *Command Line* o desde botones de shelf. Los de `%LOCALAPPDATA%\toolanim\scripts\startup` se ejecutan al abrir el programa.

## Interfaz (estilo Maya / Rumba)

**Cámaras como en Maya.** toolanim usa el modelo de cámara de Maya: focal length, film back, *film fit* (Fill / Horizontal / Vertical / Overscan), film offset, overscan, lens squeeze, clipping, *2D Pan/Zoom* y profundidad de campo.
- **Verificado contra Maya:** la región visible coincide con `MFnCamera.getViewingFrustum` hasta 1e-6 en 48 combinaciones de film fit, offset, overscan, pan/zoom y aspecto de ventana (`tests/test_camera.py`).
- **Atributos animados:** de las cámaras del plano se exportan todos, frame a frame, junto con la resolución de render.
- **Barra del viewport:**
  - *Film gate*, *Resolution gate* (con su "1920 x 1080") y *Gate mask* (opacidad y color configurables). Al mostrar un gate, el overscan pasa a 1.3, como hace Maya.
  - *2D Pan/Zoom*: `\` + botón central arrastra, `\` + botón izquierdo o derecho (o la rueda) hacen zoom, sin salir de la cámara del plano.
  - *Depth of field*: según la focal, el *f-stop* y el *focus distance*; los controles se siguen viendo nítidos encima.
- **Panel *Camera Attributes*:** edita cualquier parámetro de la cámara actual (incluida la persp) y la resolución de render. Los cambios se guardan con la escena y se ven en amarillo; *Reset* vuelve a lo que exportó Maya.
- **Playblasts:** siempre usan la región de render exacta.

**Ordenado como Maya.**
- **Menús:** *File, Edit, Select, Modify, Display, Windows, Key, Playback, Visualize, Deform, Help*, con los mismos atajos.
- **Paneles:** a la izquierda quedan el Outliner y el Reference Editor; las demás herramientas se abren desde *Windows* o la shelf.
- **Outliner:**
  - icono por tipo de objeto (control, joint, malla, grupo, IK, constraint, cámara, set) y el tipo en el tooltip;
  - marca **R** azul en las referencias, con "(unloaded)" si están descargadas;
  - ojo para mostrar u ocultar personajes, controles, mallas y sets;
  - menú contextual para cargar, descargar o recargar referencias, aislar y seleccionar.
- **Controles ocultos por el rig:** los que oculta el propio rig (el switch FK/IK, los toggles de detalle, los grupos ocultos) no se dibujan ni se seleccionan, frame a frame, igual que en Maya.
- **Joints:** *Display → Show/Hide Joints* muestra los joints que el rig deja visibles.
- **Geometría:** con *Select → Select Geometry* (o desde el Outliner), al hacer clic se selecciona la malla del rig: se ve su wireframe verde y el Attribute Editor muestra sus datos y materiales.
- **Display Layers:**
  - filas con **V** (visible), **P** (visible al reproducir) y **T/R** (template/referencia: no seleccionable), color y número de miembros;
  - *From selection* crea una capa con los controles, la geometría o los personajes seleccionados;
  - las capas que vienen del plano de Maya aparecen también.
- **Anim Layers:** filas con **M** (mute), **S** (solo) y **L** (lock: la capa no recibe keys), slider de peso y *BaseAnimation* abajo, como en Maya.

**Referencias como en Maya.** Una escena abierta desde Maya sigue siendo una referencia al plano y a los archivos de Maya.
- **Archivo pequeño:** el `.toolanim` guarda las referencias (plano, rigs y sets) y solo lo que cambiaste en toolanim (curvas editadas, nuevas o borradas, y statics), comprimido. Con 18 personajes pasa de 88 MB a 25 KB y se guarda en 0,04 s.
- **Al abrir:** se lee la animación del plano de Maya y encima se aplican tus cambios. Si la caché se borró, se vuelve a leer de Maya.
- **Reference Editor** (*File → Reference Editor*):
  - *Unload*: el personaje se oculta y no se evalúa, pero conserva su animación.
  - *Load*: lo vuelve a cargar.
  - *Reload*: lo vuelve a leer cuando su archivo de Maya cambió.
  - *Replace*: lo cambia por otra versión.
  - *Folder*: abre la carpeta del archivo.
- **Desde scripts:** `ta.references`, `ta.unload_reference`, `ta.load_reference` y `ta.reload_reference`.

**Navegación y manipuladores como Maya.**
- **Alt + arrastrar:** orbita, desplaza y hace dolly en las mismas direcciones que Maya (arrastrar hacia arriba gira el mundo hacia arriba).
- **Manipulador de rotación:**
  - los anillos se agarran con un margen generoso y solo por su mitad delantera (la trasera se ve atenuada);
  - la rotación sigue la dirección en que arrastras sobre el anillo;
  - el anillo exterior gira alrededor de la vista;
  - la esfera interior rota libremente en varios ejes a la vez (trackball).

**Grease pencil** (pestaña *Grease Pencil*, herramienta del toolbox o `Shift+D`), al estilo de las anotaciones de Blender:
- **Dibujar:** arrastrar con el botón izquierdo; con `Shift`, línea recta; con el botón derecho o `Ctrl`, borrar.
- **Por frame:** los dibujos viven sobre el plano de la cámara y cada uno se mantiene hasta el siguiente frame dibujado.
- **Onion skin:** dibujos anteriores en rojo y siguientes en verde, con número y opacidad configurables.
- **Organización:** capas con color, modo aditivo y marcas en el time slider.
- **Persistencia:** sale en los playblasts (opcional), se guarda con la escena y tiene undo.
- **Pinceles como en una app de dibujo (Procreate):** lee la presión del lápiz (Wacom, Windows Ink y tabletas en Linux, a través de Qt). Con el mouse, la presión sale de la velocidad. *Pen* e *Ink* cambian el grosor con la presión, *Pencil* cambia grosor y opacidad, y *Marker* traza con grosor constante. *StreamLine* suaviza la mano mientras dibujas y vuelve a suavizar el trazo al terminar. *Taper* afina las puntas. Cada trazo se rellena como un único contorno, así que con transparencia no aparecen zonas más oscuras donde se superpone.

**Comodidades de Maya:**
- *Pickwalk* con las flechas (padre, hijo, hermanos).
- *Isolate select* (`Ctrl+1`).
- *Ocultar personajes* (`Ctrl+H`) y *mostrar lo último oculto* (`Ctrl+Shift+H`).
- *Bookmarks* en el time slider (`Ctrl+Shift+K`), que se guardan con la escena.

**Distribución como Maya.**
- **Arriba:** menús, *Status Line* (menu set, abrir/guardar, undo/redo, tween) y el panel de **AnimKey**: se arrastra por su agarre para acoplarlo en cualquier lado, o con clic derecho > *Tear Off* (también *Windows > Tear Off AnimKey*) queda en su propia ventana. La *Shelf* aparece cuando tiene pestañas (Prism, botones propios).
- **Izquierda:** Outliner, con pose library, picker, sculpt, dynamics y selection sets en pestañas.
- **Derecha:** *Channel Box* y *Attribute Editor* en pestañas (`Ctrl+A` cambia entre ellos), y debajo *Anim Layers* / *Display Layers*.
- **Abajo, a todo el ancho:** *Time Slider* con el frame actual y los controles de reproducción, *Range Slider* (rango de animación y de reproducción, fps y botón de *Auto key*, rojo cuando está activo) y *Command Line* en Python. La barra de estado hace de *Help Line*.

Cada panel se arrastra por su título para moverlo o apilarlo en pestañas con otro, y con doble clic queda flotante. El layout se guarda al cerrar; *Windows → Reset layout* vuelve al de Maya.

**Attribute Editor.**
- *Transform Attributes*, *Extra Attributes*, *Limit Information* y el rotate order. Al cambiarlo, las keys se convierten para que la pose no cambie.
- El color del control (*Drawing Overrides*).
- Los materiales del personaje: color, textura y peso, editables. Los cambios se ven en el viewport y se guardan con la escena.

- **Viewport**: menús propios del panel (*View, Shading, Show, Panels*) y barra de iconos para mostrar u ocultar controles (Alt+A), joints, mallas, sets, suelo, luces, sombras, AO, ghosts y trails, y para mirar por las cámaras del shot.
- **Caja de herramientas vertical** a la izquierda: Select (Q), Move (W), Rotate (E), Scale (R); T / Shift+T cambian de herramienta. Debajo, un botón pequeño con el espacio del manipulador.
- **Espacio del manipulador**: Ctrl+Shift+clic en el viewport abre un marking menu radial (World / Object / Gimbal); X los recorre.
- **Outliner**: la jerarquía DAG completa del rig con iconos por tipo (joint, control, malla, IK, grupo…) y los **colores de texto del outliner de Maya**; buscador con comodines, filtro "solo controles" y namespaces opcionales.
- **Graph editor**: lista de objetos y canales a la izquierda (X rojo, Y verde, Z azul), barra con *Stats* (frame / valor editables) y tangentes (Auto, Spline, Clamped, Linear, Flat, Stepped, Break, Unify). LMB selecciona o hace caja (Shift alterna, Ctrl quita), MMB arrastra las keys (Shift restringe el eje), R + MMB escala keys, I + MMB inserta una key, A encuadra todo, F la selección, Alt+MMB/Alt+RMB pan/zoom, clic derecho con menú. Atajos de Rumba: Shift+A/S/C/L/F/P para tangentes, Shift+B/U break/unify.
- **Display layers del shot de Maya**: las layers que vienen del shot (`GEO_LAYER`, `CTRLs_LAYER` de cada personaje y las del set) se listan en el Layer Editor. Al apagarlas ocultan todo lo que cuelga de sus miembros (mallas y controles), y *T/R* deja los controles visibles pero no seleccionables. Como en Maya, manda la layer más cercana: `Geometry` en `GEO_LAYER` no se oculta con la layer de su grupo padre. Una layer apagada gana sobre la visibilidad animada. Al devolver la escena, Maya recibe el estado de esas layers (V/P/T-R) y las layers creadas en toolanim con sus miembros.
- **Time slider como el de Maya**: cada frame ocupa la celda que empieza en su línea; el número, las keys y el bloque del frame actual arrancan en esa línea. Muestra las keys de los controles seleccionados (o solo las de los canales seleccionados en el Channel Box) como marcas rojas. *Shift + arrastrar* selecciona un rango (banda roja con flechas); arrastrar el centro mueve sus keys por frames enteros (las keys que quedan debajo se reemplazan), y arrastrar un extremo las escala. Doble clic selecciona todo el rango. El clic derecho tiene *Set Key, Cut, Copy, Paste, Paste Insert, Delete, Snap*, tangentes, *Select All* y *Set Range to Selection*. Arrastrar con el botón del medio cambia de frame manteniendo la pose, que queda lista para guardarla con S.
- **Timeline**: Insert añade un frame en el frame actual y Shift+Insert lo quita (desplaza las keys de la selección, o de todo si no hay selección).

## Para animadores que vienen de Maya

**Aspecto**: tema gris de Maya (#444, campos #2b2b2b, selección azul #5285a6), fondo en degradado con grid gris y ejes negros (Alt+B cambia de fondo), eje de la vista abajo a la izquierda y nombre de la cámara abajo al centro, controles seleccionados en verde claro con el último en blanco, channel box con el nombre del objeto y los colores de Maya (rosa: key en este frame, rojo: animado, amarillo: cambiado sin key) y time slider gris con las keys en rojo.

**Color Settings** (*Windows → Settings/Preferences → Color Settings…*, como en Maya): todos esos colores se pueden cambiar y se guardan entre sesiones.

- Pestañas **Interface** (fondo, menús, campos, botones, texto, color de selección, Auto Key, tamaño de letra), **3D Views** (degradado superior/inferior o fondo sólido, líneas, divisiones y ejes del grid, controles seleccionados y el último seleccionado) y **Animation** (time slider: fondo, rango, marcas, keys, key en el frame actual, tiempo actual, rango seleccionado; fondo del Graph Editor; colores del Channel Box).
- Cada fila tiene la muestra de color (clic: selector de color, el cambio se ve en vivo), el deslizador de brillo como en Maya, el valor hexadecimal y ↺ para volver al color del preset.
- **Presets**: *Maya Default*, *Maya Dark*, *Maya Light*, *Maya Classic* (fondo gris sólido de las versiones antiguas) y *High Contrast*; también en *Settings/Preferences → Color Preset*.
- **Export… / Import…** guardan y cargan la paleta en JSON para compartirla con el equipo.
- Test: `python tests/ui_color_settings_test.py samples/hero.rrig.json [carpeta]` (no toca la paleta guardada del usuario).

**Atajos de Maya** (además de los de Rumba):

| Atajo | Acción |
|---|---|
| Q / W / E / R | Select / Move / Rotate / Scale |
| S, Shift+W / Shift+E / Shift+R | Key de todo / translate / rotate / scale |
| Alt+V, Alt+Shift+V | Play / stop, ir al inicio (Space también) |
| , / . | Key anterior / siguiente |
| Alt+, / Alt+. | Frame anterior / siguiente |
| K + arrastrar | Scrub de tiempo en el viewport (K solo = frame siguiente) |
| F / A | Encuadrar selección / todo (en el panel bajo el ratón) |
| 4 / 5 / 6 / 7 | Wireframe / shaded / textured / luces |
| Alt+B | Fondo: degradado, gris oscuro, gris claro, negro |
| + / - | Manipulador más grande / más pequeño |
| X, Ctrl+Shift+clic | Espacio World / Object / Gimbal |
| Z / Shift+Z (y Ctrl+Z / Ctrl+Y) | Undo / redo |
| Alt+LMB / MMB / RMB | Orbitar / pan / zoom |

Los atajos de vista (F, A, 4–7, I…) son del panel que tiene el foco, como en Maya: en el graph editor, F, A e I+MMB siguen siendo los suyos.

## Capas de sculpt y de dinámica, selección y librería (Rumba)

- **Sculpt layer** (pestaña *Sculpt* o herramienta pincel en la caja de herramientas): pinceles Push/Pull (Ctrl invierte), Inflate, Smooth, Grab y Erase sobre el personaje deformado, con radio en píxeles (`[` `]`), fuerza y solo sobre vértices visibles. Cada pincelada se guarda como key en el frame actual, en el espacio local de la superficie (sigue al personaje cuando se mueve); entre keys interpola. **D** borra el sculpt del frame actual. La capa se puede apagar o bajar de peso, entra en el undo y se guarda con la escena. Durante un trazo el rig no se reevalúa: cada pincelada solo toca los vértices bajo el pincel (~25 ms por pincelada con redibujado en un personaje de producción, antes ~130 ms).
- **Dynamics layer** (pestaña *Dynamics*): seleccionas un chain FK (cola, pelo, orejas…) y *Simulate* calcula overlap / follow-through con rigidez, amortiguación, gravedad y substeps. El resultado se hornea como keys de rotación en una **capa de animación nueva** que puedes mutear, bajar de peso o borrar.
- **Select visible** (*View → Select visible only* o el icono de la barra): la selección por caja ignora los controles tapados por la geometría. Por defecto se selecciona "a través", como en Maya.
- **Librería de poses**: arrastrar con el botón del medio sobre una pose la mezcla en vivo (0–100 % hacia la derecha) y la aplica al soltar.

## Shots de producción

Se abren shots con muchos personajes y **referencias anidadas** (por ejemplo, un layout que referencia extras): cada rig se exporta por separado una sola vez, los sets se exportan con sus deformaciones del shot y se mira por la **RENDER_CAM** si existe. Un shot de 18 rigs y 2 sets evalúa a ~114 ms por frame.

**Animar escenas grandes de forma fluida.** Cada rig guarda su propia caché de frames: al mover o poner una key en un personaje solo se recalcula ese personaje, y el resto de la escena se reutiliza. En ese shot de 18 rigs, dibujar el viewport cuesta ~8–14 ms; arrastrar un control del personaje principal, ~18 ms por paso (evaluación y dibujo incluidos); y recalcular todo el rango después de una key, ~2 s en segundo plano (antes, 8 s). El viewport arranca como el de Maya: luz por defecto, sin sombras ni oclusión ambiental (se activan en *Shading*). Cada objeto del set conserva su propia geometría (no se fusionan mallas): el bucle de dibujo llama directamente a OpenGL, sin las capas de PyOpenGL, y un escenario de 360 objetos se dibuja en ~4.5 ms. *Display > Frustum Culling* (activo por defecto) no dibuja lo que queda fuera de cámara: en un plano cercano del mismo shot se dibujan ~100 de 316 objetos y el viewport baja de 4.0 a 2.7 ms.

**Evaluación incremental (como la propagación "dirty" de Maya).** El rig recuerda con qué valores se evaluó por última vez y solo vuelve a ejecutar las partes que dependen de los canales que cambiaron: al mover un hombro se recalculan el brazo y la piel que mueve, no todo el personaje. En un personaje de producción, una edición cuesta de media ~2 ms en vez de ~11 ms. El resultado es idéntico al de una evaluación completa: `tests/test_partial_eval.py` lo compara canal por canal (unos 17,000 canales de 10 rigs, cero diferencias), y cada rig se verifica de nuevo al prepararse; si algo no coincidiera, ese rig vuelve a la evaluación completa. La preparación (~0.5 s por personaje) se hace cuando la aplicación está ociosa o en la primera edición del personaje, así que abrir un shot no tarda más. `RITMO_FULL_EVAL=1` la desactiva. Además, la caché de frames deja preparados los vértices para la GPU, así que recorrer el timeline solo los sube. Los controles se dibujan con su color de Maya (drawing override de la shape o de un grupo padre, o color de la display layer); sin override salen en el azul oscuro de Maya. Al hacer clic en un control solo se recalcula su rig, y el graph editor solo vuelve a muestrear las curvas que cambian. Los constraints creados en el propio shot sobre nodos del rig (por ejemplo, un personaje pegado a otro objeto) se hornean frame a frame para que cada personaje quede donde lo pone Maya.

## Deformadores y velocidad

Además de skinCluster, blendShape (incluidos los targets en tangent space), cluster, softMod, ffd/lattice, tweak, IK, constraints y folículos, el motor evalúa **wire**, **shrinkWrap**, **textureDeformer** y **tension**. Un deformador que toolanim todavía no calcula deja pasar la malla tal cual (nunca la hace desaparecer). Cuando un trozo del rig no tiene equivalente (por ejemplo, un parpadeo hecho con una esfera NURBS, wrap y deltaMush), el exportador lo muestrea en Maya en función de los controles que lo mueven y toolanim lo interpola.

### Crear deformadores en toolanim (menú *Deform*)

Como en Maya: selecciona geometría (*Select > Select Geometry*, o un control del personaje para usar todas sus mallas) y elige *Deform > Nonlinear > Bend / Flare / Sine / Squash / Twist / Wave*, *Cluster* o *Delta Mush*. El handle se ajusta a la caja de la malla, aparece en el viewport y en el outliner (grupo `deformers`) y sus parámetros (curvature, start/endAngle, amplitude, envelope…) se editan y se animan en el Channel Box con keys, capas y undo. Se guardan con la escena.

Al exportar la animación a Maya (`ritmo_maya.import_animation`), el plugin crea los mismos `nonLinear`, `cluster` y `deltaMush` sobre las mallas de la referencia, con sus keys. Bend, twist, flare, sine, wave y cluster dan los mismos puntos que Maya (error < 1e-6, `tests/test_deformers.py` y `tests/maya_deformer_import_probe.py`). En squash, el estiramiento es exacto pero la expansión lateral es una aproximación (hasta ~0.4 unidades en un cubo de 2.4). Delta mush es una aproximación del de Maya.

Desde un script: `ta.create_deformer("bend", ["body_geo"])`, `ta.deformers()`, `ta.delete_deformer("bend1")`.

Velocidad de evaluación de un shot real (154 frames, rig de producción, sin dibujar), con `python tests/speed_compare.py shot.ma [copias]`:

| | Maya 2024 DG | Maya 2024 Parallel | toolanim |
|---|---|---|---|
| 1 rig | 101 ms (9.9 fps) | 61 ms (16.3 fps) | 42–48 ms (21–24 fps) |
| 4 rigs | 412 ms (2.4 fps) | 125 ms (8.0 fps) | 89 ms (11.3 fps) |

## Constraints (menú *Constrain*), compatibles con Maya

Como en Maya: selecciona el o los *targets* y al final el control que va a seguirlos, y elige *Constrain > Parent / Point / Orient / Scale*. *Maintain Offset* viene activado por defecto. Los targets pueden ser controles o joints de cualquier personaje.
- Cada constraint tiene un nodo en el grupo `constraints` del outliner, con un peso por target (`w0`, `w1`…) y un `blend`, igual al *blendParent* de Maya (0 = la animación propia del control, 1 = constrained). Se animan en el Channel Box como cualquier canal.
- *Bake Constraints of Selected* convierte el resultado en keys y quita el constraint. Todo tiene undo y se guarda con la escena.
- Al devolver la escena a Maya, el plugin crea constraints reales con *maintainOffset* en el mismo frame y con los pesos y el blend keyeados. Si Maya no puede constrainear un canal con keys (por ejemplo, la escala), pone como keys los valores que resolvió toolanim.
- La matemática coincide con Maya hasta ~1e-15 en los cuatro tipos y en todos los órdenes de rotación, con el target y el padre animados (`tests/test_constraints_maya.py`).

## Node Editor y Attribute Editor completo

*Windows > Node Editor* (o *Show in Node Editor* desde el Attribute Editor) muestra el grafo real del rig alrededor del nodo seleccionado: conexiones de entrada, de salida o ambas, con la profundidad que elijas. Cada nodo va coloreado por tipo y muestra sus plugs conectados. Doble clic hace un nuevo grafo alrededor de ese nodo; botón del medio desplaza, la rueda hace zoom y F encuadra. Es de solo lectura: el rig de Maya está compilado, como una referencia en Maya.

El Attribute Editor tiene la pestaña *all attributes*, con **todos** los atributos del nodo: valores en vivo de lo que el motor calcula, valores del archivo y, en cada plug conectado, de dónde viene (clic para ir a ese nodo), además de las conexiones de salida. En el outliner, un clic en cualquier nodo (grupos, joints, deformadores) lo muestra en el Attribute Editor.

## Crowds (menú *Crowd*)

Sirve para llenar un plano con muchos personajes hechos a partir de pocas variantes y animaciones:
1. **Variantes:** selecciona controles de los personajes del shot y pulsa *+ Selected characters*, o carga otro rig.
2. **Clips:** *+ Clip from selected character* toma la animación de ese personaje en el rango de reproducción. Un clip lo puede usar cualquier variante de la misma familia de rig (mismos nombres de controles).
3. **Scatter:**
   - **Sobre pivotes de objetos del set:** por nombre (por ejemplo `*seat*, *chair*` para todas las sillas de un estadio). *Place at* elige el pivote, la base o la parte de arriba de cada objeto.
   - **En un área:** con cantidad y distancia mínima.
   - **Orientación y variación:** mirando a un punto, al azar o con la dirección del objeto. Admite variación de giro, de posición y de escala, y desfase de tiempo aleatorio. La semilla hace el resultado reproducible.
4. **Editar e intercambiar:**
   - *Edit agents* permite seleccionar agentes con clic o caja, moverlos arrastrando sobre el suelo y girarlos con Ctrl + arrastrar.
   - *Random variant / clip / time offset*, o *Use list variant / clip*, cambian los agentes seleccionados (o todos).

Cada par variante × clip se hornea una vez (el rig evaluado con el clip, unos segundos) y se dibuja con **GPU instancing**: un agente es solo una matriz y un frame, y los que quedan fuera de cámara no se dibujan. 30 agentes cuestan ~8 ms de viewport. El crowd se guarda con la escena y tiene undo. Al exportar a Maya, cada agente se crea como una **referencia del rig original**, dentro de un grupo con su ubicación y con el clip keyeado en cada frame (el desfase y el loop ya aplicados).

**Crowds en Cinema 4D** (*Crowd > Export Crowd for Cinema 4D…*): escribe un script `.py` y una carpeta `abc` con **un Alembic por rig** (sus clips van uno detrás del otro). En Cinema 4D, *Extensions > User Scripts > Run Script…* y elige el `.py`. Deja el crowd como en toolanim, con objetos nativos de MoGraph:

- Cada rig está una sola vez en la escena: los materiales se ponen ahí y el Cloner los repite.
- *Crowd*: el Cloner. *Placement*: el Python Effector que pone cada clon en su lugar; después se agregan otros effectors y fields.
- *Agents*: un null por agente. Se mueve, gira, escala u oculta, y en su User Data se elige rig, clip, desfase y velocidad. El cambio se ve al pasar de frame.

`MODE`, al principio del script, dice cómo se anima cada clon: `time` (cada clon con su propio tiempo, exacto), `steps` (el Cloner repite hasta `STEPS` momentos de cada rig y clip: más liviano con muchos agentes) o `auto` (`time` si esa versión de Cinema 4D puede con Alembic; si no, `steps`).

## Herramientas de animación (estilo Rumba)

| Herramienta | Dónde | Qué hace |
|---|---|---|
| **Capas de animación** | panel *Layers*, menú *Animation* (`Ctrl+L`) | Capas aditivas sobre Base, con peso, mute y solo. Las keys van a la capa activa (el graph editor muestra sus curvas). *Merge* aplana en las keys de unión y *Bake* pone una key por frame. Undo, guardado y exportación a Maya (horneado por frame). |
| **Espejo de pose** | `Ctrl+M` espejo, `Ctrl+Shift+M` flip | Detecta el lado opuesto (`_L`/`_R`, `L_`, `Left`…). Los signos por eje se calculan con los ejes de reposo de cada control, así que el resultado es simétrico de verdad (error 0 en el rig de producción). Los controles centrales se reflejan sobre sí mismos. |
| **Pose library** | pestaña *Pose Library* | Guarda la pose de los controles seleccionados con una miniatura del viewport. Aplica con doble clic, mezcla con el slider (preview en vivo) y puede aplicar en espejo o solo a la selección. Tiene búsqueda; la carpeta se cambia con `RITMO_POSE_LIBRARY`. |
| **Euler filter** | menú *Animation* | Hace que cada key de rotación sea la equivalente más cercana a la anterior (sin saltos de 360° ni gimbal). |
| **Autosave y backup** | automático, `Ctrl+Alt+S` | Autosave cada 300 s (`RITMO_AUTOSAVE`, 0 lo desactiva) en `autosave/`, rotando 3 copias. *Save and backup* copia la versión anterior a `backup/`. El guardado es atómico. |
| **Picker 2D** | pestaña *Picker* | Se genera solo a partir de la pose de reposo, con páginas *Body* y *Face* y colores por lado (L azul, R rojo, centro amarillo). Selección por clic, `Shift`/`Ctrl` o marco, y *Mirror sel.* para seleccionar el lado opuesto. En *Edit* se mueven los botones y el layout se guarda junto al rig (`.picker.json`). |
| **Space switch** | *Animation → Space switch* (`Ctrl+Shift+W`) | Cambia un atributo follow/space/global manteniendo la posición en el mundo (error ~1e-14). Se aplica al frame actual o a todas las keys del rango. |
| **Gimbal (como Maya)** | `X` alterna World → Local → Gimbal | En gimbal, cada anillo es el eje Euler real según el rotate order. Arrastrar un anillo cambia solo ese canal. |
| **Tangentes en el graph editor** | arrastrar los manejadores, `B` break, `U` unify | Los manejadores de las keys seleccionadas se arrastran para cambiar la pendiente. Con *unify* se mueven juntos y con *break* son independientes. |
| **Rotate order switch** | *Animation → Rotate order switch…* | Convierte todas las keys de rotación al nuevo orden con la misma orientación (error ~1e-16) y continuidad Euler. Sugiere el orden con menos gimbal lock y lo exporta a Maya. |
| **Sets y props (FBX, Alembic, USD)** | *File → Reference set* (`Ctrl+Shift+R`) | Lectores propios de FBX (binario y ASCII) y Alembic (Ogawa, sin dependencias), y USD vía `usd-core` (`.usd/.usda/.usdc/.usdz`). Leen geometría, jerarquía, normales, UVs, materiales por cara y texturas. Coinciden con Maya en ~1e-6. Lo animado se reproduce: objetos que se mueven, caches que se deforman (Alembic, USD), personajes con skin (FBX y UsdSkel) y animación de transforms de FBX, cuadro a cuadro en el viewport, el playblast y Cycles. |
| **Mover objetos del set y actualizar versión** | clic en un objeto del set + `W`/`E`; *File → Set references → Update to latest version* | Lo que mueves se guarda como *override* por ruta de objeto (`/set/props/ball`), no por índice. Al cambiar a otra versión (`set_v001 → set_v002`), o al reemplazar el archivo, los objetos movidos mantienen su posición, los demás siguen a la nueva versión y aparecen los objetos nuevos. Funciona igual en FBX, Alembic y USD, y tiene undo y *Reset overrides*. `Ctrl+Shift+D` activa o desactiva la edición del set. |
| **Cámaras** | *File → Import camera* · *View → Look through* | Cámaras animadas desde Alembic, USD o un shot de Maya, con focal, film back y film fit de Maya. El viewport mira por la cámara con su encuadre exacto. |
| **Exportar Alembic (sin Maya)** | *Cache → Alembic Cache → Export All / Export Selection to Alembic…* · `ta.export_alembic(path)` | toolanim escribe el `.abc` (Ogawa) por su cuenta, sin abrir Maya: las mallas de los personajes deformadas cuadro a cuadro, en espacio mundo, cada una bajo su transform, con UVs y normales, con la estructura que escribe el AbcExport de Maya. Usa las opciones de Maya (rango, paso, UV write, no normals, strip namespaces). Comprobado leyéndolo con la biblioteca oficial de Alembic (importador de Blender). |
| **Abrir escenas de Maya** | *File → Open* (`.ma/.mb`), arrastrar o `toolanim.exe escena.ma` | Con `mayapy` lee el shot: exporta solo los rigs referenciados (una vez, en caché en `%LOCALAPPDATA%\toolanim\maya_cache`), la animación por namespace, los props de la escena con su movimiento, cada **set referenciado** por separado (con sus colores y texturas) y la cámara del shot. No escribe nada en las carpetas de producción. |
| **Comparar playblasts Maya vs toolanim** | `python tests/compare_playblast.py shot.ma rig.rrig.json salida/` | Hace el playblast en Maya y en toolanim con la misma cámara y resolución, y genera `maya_vs_ritmo.mp4` con tres paneles: Maya, toolanim y siluetas superpuestas (rojo solo Maya, cian solo toolanim, blanco ambos). También da el IoU por frame. |
| **Texturas del personaje** | automático al exportar el rig | El exportador guarda UVs, materiales por cara y texturas (con UDIM). El viewport las muestra con luces, sombras y AO. Hay que reexportar los rigs antiguos para verlas. |
| **Selection sets** | pestaña *Selection Sets* | Grupos de controles con nombre que se guardan en la escena. |
| **Script Editor** | *Windows → General Editors → Script Editor* (`Ctrl+Shift+P`) | Como el de Maya: historial arriba (lo que se imprime, `# Result: … #`, errores) y pestañas de Python abajo que se guardan entre sesiones. `Ctrl+Enter` ejecuta la selección o toda la pestaña. *History → Echo All Commands* escribe el comando de cada botón, menú y selección como lo escribe Maya cuando Maya tiene ese comando (`cmds.selectType(polymesh=True)`, `cmds.select([...], replace=True)`, `cmds.viewFit()`), y si no, como comando de toolanim (`ta.run_menu("Edit/Copy Pose")`). `cmds` ya está importado. Con clic derecho sobre unas líneas: *Save Script to Shelf* (pestaña *Custom*) o *Create Hotkey*, que crea un comando en *Windows → User Commands* con su tecla, editable en el Hotkey Editor. |
| **Shortcuts Manager** | *Windows → Shortcuts Manager* | Busca y reasigna atajos (doble clic), avisa de conflictos y restaura los de fábrica. Se guarda en `~/.ritmo/shortcuts.json`. |
| **Audio** | *File → Import audio (WAV)* | Muestra la forma de onda en el timeline y suena sincronizado con el playback. |
| **Playblast** | *File → Playblast* (`Ctrl+Shift+B`) | Exporta la secuencia PNG del viewport. Con `ffmpeg` en el PATH genera además un MP4 con el audio. |
| **Manipuladores como Maya** | `W` / `E` / `R` | Mover tiene flechas con cono en cada eje, cuadrados para mover en los planos XY / YZ / XZ (con el color del eje normal) y un cuadrado central para mover en el plano de la vista. El control queda exactamente bajo el cursor: en un eje sigue el punto del eje más cercano al rayo del mouse, y en un plano, el punto de ese plano bajo el cursor. Funciona aunque el rig tenga pivotes, offset parents o controles que mueven a su propio padre, porque mide cuánto se mueve el control por unidad de translate. Escalar tiene cubos en los ejes, cuadrados de plano y un centro para escalar uniforme. Rotar muestra el sector del ángulo barrido mientras arrastras. |
| **Modos de evaluación (Maya)** | barra de estado (*Parallel / DG*, *Cache*), *Playback → Evaluation Mode* | **Parallel** evalúa los personajes en hilos paralelos con evaluación incremental. **DG** los evalúa uno tras otro, recalculando todos los nodos cada vez (como el DG de Maya, más lento). **Cached Playback** guarda los frames evaluados en segundo plano y reproduce desde memoria; sin caché, cada frame se evalúa en vivo (los motion trails se calculan aparte, ±20 frames). Se recuerda entre sesiones. En un shot de 18 personajes: Parallel con caché, ~30 ms por paso al arrastrar y 132 fps de playback; Parallel sin caché, ~37 ms y 13 fps; DG con caché, ~52 ms y 150 fps; DG sin caché, ~56 ms y 9 fps. Lo más rápido para animar es Parallel con caché, que es el modo por defecto. |
| **Luces (como Maya)** | *Create → Lights* (Ambient, Directional, Point, Spot), `7` *Use All Lights* | Las luces son nodos que se mueven y rotan con los manipuladores y se animan en el Channel Box: intensidad, color R/G/B, *Cone Angle* y *Penumbra Angle* (spot) y *Emit Shadows*. Igual que en Maya, iluminan a lo largo de su -Z. Con *Use All Lights* (7) el viewport sombrea con las luces de la escena, y con *Shadows* proyecta la sombra de la primera luz que emite sombras. Se guardan con la escena, tienen undo y, al devolver la escena, el plugin crea luces reales de Maya con sus keys. |
| **Polígonos y modelado hard-surface** | *Create → Polygon Primitives*, menús *Mesh* y *Edit Mesh*, `F8` / `F9` / `F10` / `F11` | Primitivas con los conteos de Maya por defecto: cubo, esfera, cilindro, cono, plano y toroide. Clic para seleccionar el modelo; `W` / `E` / `R` mueven su transform, que es animable. `F9` vértices, `F10` aristas, `F11` caras (clic o caja, Shift alterna), y los manipuladores mueven, rotan o escalan los componentes. `F8` vuelve a objeto. *Edit Mesh*: Extrude (`Ctrl+E` sobre caras, deja el manipulador para arrastrar), Inset, Bevel (`Ctrl+B` sobre aristas, cierra bien las esquinas), Insert Edge Loop, Delete Faces (`Delete`) y Merge Vertices. *Mesh*: Mirror X/Y/Z (suelda la costura), Smooth (Catmull-Clark) y *Smooth Mesh Preview* (`3` / `1`). Aristas duras y suaves según el ángulo. Se guarda con la escena, tiene undo y vuelve a Maya como mallas reales con sus keys (`tests/test_models_maya.py`). |
| **Barra espaciadora (como Maya)** | `Space` | Un toque maximiza el panel que está bajo el mouse y otro toque lo restaura; desde un solo panel abre las cuatro vistas. Si la mantienes, aparece el **hotbox** con todos los menús alrededor del cursor. En campos de texto escribe un espacio normal. El playback queda en `Alt+V`, como en Maya. |
| **Varios animadores, un master** | *File → Collaboration…* / *Windows → Collaboration* | El archivo de escena guardado en la red es el **master**. Cada animador lo abre, pulsa *Join* y anima. *Publish my changes* escribe solo los canales que cambió, respecto de la versión del master que abrió (curvas de todas las capas y valores estáticos). *Update* trae lo que publicaron los demás; el panel avisa cuando hay novedades, porque revisa la carpeta compartida cada 3 s. Cada uno puede **reclamar** los personajes que anima: para los demás quedan visibles pero bloqueados, y en un conflicto gana quien los reclamó. Si nadie los reclamó, eliges *Take theirs* o *Keep mine*. Un personaje que agrega otro animador se carga solo, y borrar curvas también se transmite. El **dueño del master** (el primero que se une, o *Make me the owner*) pulsa *Merge into master*: el master se guarda con el trabajo de todos, sube de versión y los deltas se archivan en `history/`. Con el siguiente *Update*, los demás pasan a la versión nueva sin perder lo que no publicaron. Al volver a abrir el master, *Join* recupera tu trabajo publicado. Todo vive en `escena.toolanim.collab/` (`master.json`, `claims.json`, `deltas/`), con escrituras atómicas. |
| **Layouts de paneles (como Maya)** | menú *Panels* de cada panel, *Display → Panel Layouts*, `Shift+Space` | *Single Pane*, *Two Panes Side by Side*, *Two Panes Stacked*, *Three Panes Split Top / Left*, *Four Panes* (top · persp / front · side, como Maya), *Persp / Graph* y *Persp / Dope Sheet*. Cada panel tiene su propia cámara: perspectiva o *Orthographic → top / front / side* (sin tumble; pan y zoom, con la grilla en el plano de la vista) o cualquier cámara del shot (*Look Through*). Con *Panels → Panel*, un panel puede mostrar el Graph Editor, el Dope Sheet, el Outliner o el Node Editor (el editor sale de su ventana y vuelve al cambiar). El panel donde hiciste clic es el activo: los menús, la cámara y el Attribute Editor de cámara actúan sobre él, y la herramienta es la misma en todos. La barra espaciadora (un toque) maximiza el panel bajo el mouse y lo restaura, como en Maya (`Shift+Space` también funciona). El layout se recuerda entre sesiones. Todos los paneles se redibujan juntos con la escena. |
| **Motion trails editables** | *Visualize → Motion Trails* | Muestran la trayectoria del control seleccionado, con un punto amarillo por frame y uno rojo por key. Al arrastrar un punto de key, el control se mueve en ese frame (key de translate) y el tramo del trail se recalcula mientras arrastras. Funciona con cualquier rig, incluso con pivotes, offset parents o controles que mueven a su propio padre, porque resuelve la posición numéricamente: el control queda exactamente bajo el mouse. |
| **Dope Sheet** | *Windows → Dope Sheet* | Muestra las keys de los controles seleccionados, una fila por control (clic en el nombre para ver sus canales). Clic o caja para seleccionar (Shift suma), arrastrar para mover por frames enteros (reemplaza las keys de destino) y Delete para borrar. Rueda para zoom, botón del medio para desplazar, clic en la regla para ir al frame y F para encuadrar. |
| **Stepped preview (blocking)** | *Key → Stepped Preview* (`Alt+Shift+B`) | Muestra a todos los personajes con las keys sostenidas, sin interpolar y sin cambiar las tangentes. Al apagarlo, vuelven las curvas como estaban. |
| **Offset progresivo (overlap)** | *Key → Offset Keys Progressively…* | Desplaza las keys de los controles seleccionados, en orden, 0, N, 2N… frames, para dar overlap a cadenas como colas, brazos o pelo. |
| **Filtros de curva** | *Key → Smooth Keys… / Simplify Curves…* | *Smooth* acerca cada key a la línea entre sus vecinas y quita el ruido (por ejemplo, de mocap). *Simplify* borra las keys que no hacen falta mientras la curva no se aleje más de la tolerancia en ningún frame (en grados para las rotaciones). Actúan sobre los canales seleccionados en el Channel Box o sobre todos los de los controles seleccionados. |
| **Image plane** | *Display → Image Plane…* | Imagen o secuencia de referencia en la cámara, detrás de la escena o delante con opacidad, ajustada al resolution gate con su proporción. Un nombre terminado en número (`ref.0001.png`) es una secuencia: sigue el frame (más un desfase) y, donde faltan imágenes, sostiene la más cercana. Se guarda con la escena y tiene undo. |
| **Outliner como Maya** | panel *Outliner* | Flechitas para expandir y colapsar, y un **ojo en cada nodo**: grupos, mallas, controles, joints, shapes y cada objeto de los sets referenciados. Apagar un grupo esconde todo lo que tiene debajo, aunque la visibilidad venga keyeada desde el shot de Maya. Los nodos escondidos se ven en gris. Si el nodo está seleccionado, el ojo actúa sobre toda la selección. *Shapes* muestra los nodos shape bajo sus transforms (*Display > Shapes*). Los ojos se guardan con la escena. |
| **Channel Box completo** | panel *Channel Box* | Muestra todos los atributos que muestra Maya, con sus colores: bloqueados (gris azulado), no-keyables, movidos por un constraint (azul), por un *blendParent* / pairBlend (verde), por una conexión (amarillo), una expresión (violeta) o un driven key. Los valores son los del rig evaluado y esos canales no se editan, igual que en Maya. Los constraints y blendParent creados en el shot de Maya también se marcan. Los rigs exportados antes de esta versión se vuelven a exportar solos la próxima vez que se abre el shot. |
| **Reference Editor como Maya** | *File > Reference Editor* | Menús *File* y *Edit*, lista plana con *Reference Node*, *Namespace* y ruta (las que faltan en rojo), check para cargar/descargar y un recuadro *Reference File* con los detalles. Crear, recargar, reemplazar, duplicar, quitar y seleccionar el contenido de una referencia. |
| **Shots de Maya más fieles** | abrir un `.ma`/`.mb` | Las texturas con rutas de otra unidad o de otro proyecto (por ejemplo una ruta mapeada que no existe en esta máquina) se buscan solas dentro del proyecto. Los rigs colgados de grupos del shot o de nodos estáticos movidos en el shot quedan donde están en Maya. Las caras escondidas con *Hide > Faces* no se dibujan. Un rig puesto dentro del grupo de un set ya no aparece dos veces. |
| **Depth of field en perspectiva** | *Show > Depth of Field* | En la cámara de perspectiva libre el foco sigue al punto que miras, así que el desenfoque ya no impide acercarte. Al hacer zoom muy cerca, la cámara avanza en vez de chocar contra el punto de interés. |
| **blendParent animable** | Channel Box (verde) | Los controles que en el shot de Maya tienen *blendParent* (por ejemplo un prop en la mano) se animan en toolanim: sus keys se mezclan con el constraint según el peso del blendParent, igual que el pairBlend de Maya, y vuelven a Maya en el mismo lugar. |
| **Exportar escena de Maya** | *File > Export to Maya Scene (.ma)…* | Una escena de Maya lista para abrir con los rigs y sets referenciados y la animación aplicada (ver *Uso*). |
| **Controles detrás de la geometría** | *Shading > X-Ray controls* (icono en la barra del panel) | Como en Maya, la malla que está delante tapa a los controles, así que se ven rodeando el cuerpo. Con *X-Ray controls* se ven a través de la geometría. Aunque estén tapados se pueden seleccionar con un clic; solo cuando la selección de geometría está activa gana la malla que está delante. |
| **Máscara de selección (como Maya)** | barra de estado: *Ctrl*, *Jnt*, *Geo*, *Set* | Elige qué se selecciona con un clic o un rectángulo: controles (curvas), controles que son joints, geometría (clic en una malla selecciona la malla) y objetos del set (set dressing). Desde scripts: `ta.select_mask(geometry=True)`. |
| **F encuadra la selección** | `F` | Encuadra justo lo seleccionado (la forma de los controles, un objeto del set o los componentes) sin cambiar la dirección de la vista. Si se mira por la cámara del shot, sigue en la perspectiva. Al acercarse con la rueda o con *Alt + clic derecho* ya no hay tope: la cámara sigue avanzando. |
| **Wrap deformer** | rigs de Maya | El deformador *wrap* de Maya (una malla pegada a otra, por ejemplo adornos sobre una capa) ahora se aplica en toolanim. |
| **Pintar pesos de skin (como Maya)** | *Deform > Paint Skin Weights Tool*, panel *Paint Skin Weights* | Muestra los pesos del skinCluster de la malla seleccionada (gris: blanco = 1, o *Color ramp*) y los pinta con *Replace / Add / Scale / Smooth*, valor, opacidad y radio (`[` `]`). Ctrl+clic pinta lo contrario; la casilla de cada influencia la bloquea. Normaliza como Maya, *Flood* y *Reset Mesh Weights*. Cada trazo se deshace, se guarda con la escena y va a Maya con *Export to Maya Scene*. Desde scripts: `ta.paint_skin_weights(...)`. |
| **Deformadores no lineales de Maya en rigs** | rigs de Maya | Bend, Twist, Squash, Flare, Sine y Wave de los rigs (con su handle, envelope y pesos) se evalúan igual que en Maya. Squash y Wave de *Deform > Nonlinear* ahora también son exactos. |
| **uvPin (rivets)** | rigs de Maya | Los controles pegados con *uvPin* siguen la superficie: exacto sobre NURBS (ribbons) y muy cercano a Maya sobre mallas. |
| **Status Line como la de Maya** | barra superior | Mismo orden que Maya: menu set, New / Open / Save, Undo / Redo, modo de selección (jerarquía, objeto, componente), máscara de selección (menú + iconos por tipo: Joints, Curves, Surfaces...), *Select by name* con comodines y los botones de Outliner, Attribute Editor, Tool Settings y Channel Box. El Tween pasó al shelf y Parallel / Cache a la fila del range slider. |
| **Scripts de Maya (maya.cmds) y AnimKey** | *Windows > AnimKey (Maya toolbar)* | Una capa `maya.cmds` / `maya.mel` / `OpenMaya` / `OpenMayaUI` sobre la escena de toolanim: los controles son nodos `ns:ctrl`, sus canales plugs y sus claves animCurves; `workspaceControl`, `MQtUtil` y `scriptJob` dan widgets y eventos reales. AnimKey se carga desde donde está instalado para Maya (`Documents/maya/AnimKey`): su barra completa, el Tweener y los sliders Blend / Curve / Push-Pull / Mirror Blend funcionan. Lo que un script pide y aún no existe se lista en *Windows > Maya Script Compatibility Report* (p. ej. los sliders *world space*). |
| **Escenas de Maya más rápidas** | *File > Open Maya Scene* | La segunda vez que se abre un shot, los rigs compilados y los sets (Alembic) se leen desde el caché en disco (`maya_cache/compiled`, `maya_cache/sets`) y la geometría sube a la GPU una sola vez. La primera vez, la visibilidad de las mallas se calcula sin recorrer la escena frame a frame y los rigs nuevos se exportan en paralelo (`TOOLANIM_RIG_EXPORT_JOBS`, 3 por defecto). |
| **Paneles independientes como en Maya** | *Panels > Layouts* / Shift+Space | Cada panel tiene su propia cámara: F, A, 4-7, Alt+B y +/- actúan sobre el panel bajo el ratón, y la barra de cada panel actúa sobre ese panel. Mover la cámara repinta solo el panel donde estás. |
| **Atajos Rumba** | | `J`/`K` frame anterior/siguiente y `U`/`I` key anterior/siguiente (además de los de Maya). |

Tests: `tests/test_layers.py`, `tests/test_tools.py`, `tests/ui_tools_test.py` y `tests/ui_sets_test.py` (versiones de sets en FBX, Alembic y USD), más `tests/shot_compare.py` y `tests/compare_playblast.py` (contra Maya).

## Prism Pipeline (como en Maya)

toolanim trae un plugin de app para **Prism 2** (`prism_plugin/Toolanim`). Si Prism está instalado, se carga solo al abrir toolanim y aparecen el menú **Prism** y una pestaña *Prism* en la shelf, igual que en Maya. También se puede cargar con *Prism → Load Prism*.

- **Instalación:** no hay que hacer nada. La primera vez, toolanim agrega el plugin a `Documents/Prism2/PluginPaths.json` (deja una copia `PluginPaths.json.toolanim.bak`). Prism se busca en `PRISM_ROOT`, en `~/.ritmo/prism.json` o en `C:\Program Files\Prism2`. Para no cargarlo: `RITMO_NO_PRISM=1` o `{"enabled": false}` en `~/.ritmo/prism.json`. Desde *Prism Settings → DCC apps → Toolanim* se activa o quita la integración.
- **Project Browser:** abre las escenas `.toolanim` de cada shot o asset, y los `.ma` / `.mb` también (los abre como shot de Maya, con el *Open in toolanim* del menú contextual).
- **Save Version / Save with Comment:** guardan en la estructura del proyecto (`Scenefiles/<dep>/<task>/..._v0002.toolanim`), con la versión, el comentario, el rango de frames y la miniatura del viewport.
- **State Manager:**
  - *Import*: los **rigs de Maya** (`.ma` / `.mb`) entran como referencia, con el namespace del asset. Se exportan una vez con mayapy y quedan en caché. Al pasar a una versión nueva del producto, se cambia la referencia y la animación se mantiene, como en Maya. Los **sets y props** (`.abc`, `.fbx`, `.usd*`) entran como set referenciado, y al cambiar de versión mantienen sus overrides. Los archivos que solo tienen cámaras se importan como **cámara del shot**. También acepta animación de toolanim (`.ranim.json`) y **audio** (`.wav`).
  - *Playblast*: graba la secuencia por la cámara elegida, en la carpeta de playblasts del proyecto. Prism hace el MP4 si tiene ffmpeg.
  - *Export*: la animación para Maya (`.ranim.json`, que el plugin de Maya aplica a los rigs) o las mallas del frame en `.obj`, ya sea de toda la escena o de los personajes elegidos.
  - Los states se guardan dentro de la escena, como en Maya.
- **Limitaciones:** todavía no exporta cámaras (se exportan desde Maya) y no hay render; toolanim solo hace playblasts.

Test: `python tests/prism_integration_test.py [rig.ma|.mb]`. Usa preferencias de Prism y un proyecto temporales, así que no toca la configuración real.

## Hoja de ruta para igualar o superar a Rumba

1. **Núcleo de evaluación en C++ o Rust** (pybind11). El evaluador en Python cuesta unos 65 µs por nodo. Con miles de nodos, posar en vivo se vuelve lento, aunque el playback cacheado siga siendo fluido. Hay que llevar el mismo programa plano a código nativo y añadir evaluación multihilo e invalidación parcial del caché.
2. Deformadores: blendShapes (correctivos), deltaMush, cluster y lattice, en GPU o compute.
3. Ribbons, `uvPin`/`proximityPin`, deltaMush.
4. Dope sheet, *retiming*, *offset* de curvas y rotate order switch.
5. Image planes y exportación de cámaras a FBX.
6. Sculpt/sticky layers, capas de dinámica e imágenes en el picker.
7. Exportación de la animación a USD/Alembic.
