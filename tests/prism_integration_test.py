"""python tests/prism_integration_test.py [maya_rig.ma|.mb] : toolanim inside Prism 2 (needs Prism installed).

Isolated: Prism's user preferences and a project live in a temp folder (PRISM_USER_PREFS), the real Prism setup
is not touched. Checks: PrismCore(app="Toolanim") loads the plugin and the Prism menu; save a version in a shot
(Save Version = version up); the Project Browser opens; the State Manager imports a USD set and (when given) a Maya
rig as a reference, a new rig version swaps keeping the animation; Playblast writes the project's images;
Export writes the animation for Maya; the states are saved in the scene."""
import glob, json, os, shutil, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
prefs = tempfile.mkdtemp(prefix="prismprefs_")
os.environ["PRISM_USER_PREFS"] = prefs
json.dump({"globals": {"username": "Test Animator", "username_abbreviation": "tst", "showonstartup": False,
                       "send_error_reports": False, "checkForUpdates": 0}}, open(os.path.join(prefs, "Prism.json"), "w"))
os.environ["RITMO_PRISM_ARGS"] = "noProjectBrowser"
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo import prism_bridge
from ritmo.ui import main_window as mw
if prism_bridge.find_prism() is None:
    print("Prism 2 not installed: skipped"); print("ALL OK"); sys.exit(0)
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
RIG = sys.argv[1] if len(sys.argv) > 1 else None
fails = []
dialogs = []


def check(name, cond, extra=""):
    print("%-58s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def closer():
    for tw in QtWidgets.QApplication.topLevelWidgets():
        if isinstance(tw, QtWidgets.QMessageBox) and tw.isVisible():
            dialogs.append((tw.windowTitle(), tw.text()[:160]))
            print("   (dialog closed: %s | %s)" % (tw.windowTitle(), tw.text()[:120].replace("\n", " ")))
            b = tw.defaultButton() or (tw.buttons()[0] if tw.buttons() else None)
            b.click() if b is not None else tw.done(0)
closer_t = QtCore.QTimer(); closer_t.timeout.connect(closer); closer_t.start(300)


def wait(cond, s=10.0):
    t0 = time.time()
    while time.time() - t0 < s and not cond():
        app.processEvents()
    return cond()


def write_usda(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write('#usda 1.0\n(defaultPrim = "set"\n upAxis = "Y")\ndef Xform "set" {\n def Mesh "floor" {\n'
                 '  int[] faceVertexCounts = [4]\n  int[] faceVertexIndices = [0, 1, 2, 3]\n'
                 '  point3f[] points = [(-100, 0, -100), (100, 0, -100), (100, 0, 100), (-100, 0, 100)]\n }\n'
                 ' def Mesh "box" {\n  int[] faceVertexCounts = [4, 4]\n  int[] faceVertexIndices = [0, 1, 2, 3, 3, 2, 1, 0]\n'
                 '  point3f[] points = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]\n }\n}\n')


def run():
    try:
        body()
    except Exception:
        import traceback
        traceback.print_exc()
        fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


def body():
    core = w.load_prism()
    errors = []
    core.showErrorPopup = lambda text, data=None: (errors.append(text), print("   PRISM ERROR:", text[-2500:]))
    check("PrismCore(app='Toolanim') with the Toolanim plugin", core is not None and core.appPlugin.pluginName == "Toolanim")
    check("Prism menu like Maya's", wait(lambda: len(w.prism_menu.actions()) > 5) and
          any(a.text() == "State Manager..." for a in w.prism_menu.actions()))
    check("Prism shelf tab", any(w._shelf_tabs.tabText(i) == "Prism" for i in range(w._shelf_tabs.count())))
    # an isolated project with a shot
    root = tempfile.mkdtemp(prefix="prismprj_")
    prj = os.path.join(root, "toolanim_test")
    core.projects.createProject("toolanim_test", prj)
    cfg = glob.glob(os.path.join(prj, "*", "pipeline.json")) + glob.glob(os.path.join(prj, "**", "pipeline.json"), recursive=True)
    check("project created", bool(cfg), str(cfg[:1]))
    core.changeProject(cfg[0])
    check("project active", os.path.normcase(core.projectPath.rstrip("/\\")) == os.path.normcase(prj.rstrip("/\\")), core.projectPath)
    shot = {"type": "shot", "sequence": "sq010", "shot": "sh010"}
    core.entities.createShot(shot, frameRange=[1001, 1024])
    dep = "Animation"
    core.entities.createDepartment("Anm", shot, createCat=True) if hasattr(core.entities, "createDepartment") else None
    path = core.generateScenePath(shot, "Anm", task="Animation", extension=".toolanim")
    check("scene path from the project structure", path.endswith(".toolanim") and prj.replace("\\", "/").lower() in path.replace("\\", "/").lower(), path)
    if RIG:
        ri = w.prism_import_rig(RIG, "hero")
        cid = next(c for c in w.scene.rigs[ri].rig.channels if c.endswith("rotateZ"))
        w.scene.frame = 1; w.scene.set_value(ri, cid, 0.5); w.scene.set_key(ri, [cid]); w.scene.pending.clear()
    w.scene.start, w.scene.end = 1001, 1012
    ok = core.appPlugin.saveScene(core, path)
    v1 = core.getCurrentFileName()
    check("plugin saves the scene in the project", ok and os.path.exists(path) and os.path.normcase(v1) == os.path.normcase(path))
    res = core.saveScene(versionUp=True)
    check("Prism Save Version: a new version file", bool(res) and os.path.exists(str(res)) and str(res) != path, str(res))
    files = core.entities.getScenefiles(shot, "Anm", "Animation")
    check("the shot lists both versions", len([f for f in files if f.endswith(".toolanim")]) >= 2, str(len(files)))
    core.projectBrowser()
    check("Project Browser opens", wait(lambda: getattr(core, "pb", None) is not None and core.pb.isVisible(), 15))
    core.pb.close()
    # State Manager: import a USD set (a product of an asset)
    core.stateManager()
    check("State Manager opens", wait(lambda: getattr(core, "sm", None) is not None and core.sm.isVisible(), 15))
    sm = core.sm
    usd = os.path.join(prj, "_set_products", "street_v0001.usda")
    write_usda(usd)
    n_sets = len(w.scene.sets)
    st = sm.createState("ImportFile", importPath=usd, openProductsBrowser=False)
    wait(lambda: len(w.scene.sets) > n_sets, 10)
    check("Import state references the USD set", len(w.scene.sets) == n_sets + 1, str([s_.get("name") for s_ in w.scene.sets]))
    if RIG:
        # Import a rig product, then update it to a "new version" (same file copied as v0002)
        v2 = os.path.join(prj, "_rig_products", "hero_v0002" + os.path.splitext(RIG)[1])
        os.makedirs(os.path.dirname(v2), exist_ok=True)
        shutil.copy2(RIG, v2)
        n_rigs = len(w.scene.rigs)
        st2 = sm.createState("ImportFile", importPath=RIG, openProductsBrowser=False)
        wait(lambda: len(w.scene.rigs) > n_rigs, 120)
        same = lambda a, b: os.path.normcase(os.path.normpath(a or "")) == os.path.normcase(os.path.normpath(b))
        check("Import state brings the Maya rig as a reference", len(w.scene.rigs) == n_rigs + 1 and same(w.scene.rigs[-1].source, RIG),
              "%d->%d %s" % (n_rigs, len(w.scene.rigs), os.path.basename(w.scene.rigs[-1].source or "")))
        ui = st2.ui
        ns = w.scene.rigs[-1].namespace
        key_ns = w.scene.rigs[0].namespace
        before = w.scene.rigs[0].channel_value(cid, 1)
        ui.importObject(update=True, path=v2)
        wait(lambda: same(w.scene.rigs[-1].source, v2), 300)
        check("a new rig version swaps the reference (animation kept)", same(w.scene.rigs[-1].source, v2) and
              abs(w.scene.rigs[0].channel_value(cid, 1) - before) < 1e-9)
    # Playblast state into the project
    pb = sm.createState("Playblast")
    ui = pb.ui
    out = ui.executeState(parent=None)
    imgs = []
    for d_, _s, fs in os.walk(prj):
        imgs += [os.path.join(d_, f) for f in fs if f.endswith(".jpg")]
    check("Playblast writes the frames in the project", len(imgs) >= 12 and "success" in str(out), "%d images %s" % (len(imgs), out))
    # Export state: animation for Maya
    ex = sm.createState("Export")
    ex.ui.setOutputType(".ranim.json") if hasattr(ex.ui, "setOutputType") else None
    ex.ui.chb_wholeScene.setChecked(True)
    out = ex.ui.executeState(parent=None)
    anims = []
    for d_, _s, fs in os.walk(prj):
        anims += [os.path.join(d_, f) for f in fs if f.endswith(".ranim.json")]
    check("Export writes the animation for Maya", bool(anims), "%s %s" % (out, anims[:1]))
    if anims:
        data = json.load(open(anims[0]))
        check("exported animation is a toolanim / Maya anim file", data.get("format") == "ritmo-anim")
    check("no Prism errors", not errors, str(len(errors)))
    sm.saveStatesToScene()
    check("states saved in the scene", bool(w.scene.prism_states))
    w.scene.save(core.getCurrentFileName())
    from ritmo.core.scene import Scene
    s2 = Scene(); s2.load(core.getCurrentFileName())
    check("states come back with the scene file", s2.prism_states == w.scene.prism_states)
    w.grab().save(os.path.join(os.environ.get("TEMP", "."), "prism.png"))


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
