"""python tests/ui_mcp_test.py samples/hero.rrig.json : the MCP server (toolanim --mcp) against a window of its own."""
import base64, json, os, subprocess, sys, tempfile, threading
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_LAYOUT_PROFILE="toolanim_test", RITMO_NO_STARTUP_SCRIPTS="1",
                  RITMO_DEFAULT_THEME="1", RITMO_DEFAULT_LAYOUT="1", RITMO_NO_DIALOGS="1")
TMP = tempfile.mkdtemp(prefix="toolanim_mcp_")
os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = TMP       # not the user's folder, nor their open window
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw, prefs
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1300, 850); w.show()
for _ in range(5):                       # the viewport gets its GL context before the rig is loaded
    app.processEvents()
w.load_rig(os.path.abspath(sys.argv[1])); app.processEvents()
fails = []


def check(name, cond, extra=""):
    print("%-58s %s %s" % (name, "OK" if cond else "FAIL", "" if cond else extra))
    if not cond:
        fails.append(name)


class Main(QtCore.QObject):             # run something in the interface's thread
    go = QtCore.Signal(object)

    def __init__(self):
        super().__init__()
        self.go.connect(lambda f: f(), QtCore.Qt.BlockingQueuedConnection)


main = Main()
proc = subprocess.Popen([sys.executable, "-m", "ritmo", "--mcp"], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
ids = iter(range(1, 1000))


def rpc(method, **params):
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": next(ids), "method": method, "params": params}).encode() + b"\n")
    proc.stdin.flush()
    return json.loads(proc.stdout.readline())


def tool(name, **args):
    """-> (worked, text or image bytes)"""
    r = rpc("tools/call", name=name, arguments=args)["result"]
    c = r["content"][0]
    return not r["isError"], c["text"] if c["type"] == "text" else base64.b64decode(c["data"])


def c(command, **args):
    return {"command": command, "args": args}


def drive():
    r = rpc("initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "test", "version": "0"})
    check("initialize", r["result"]["serverInfo"]["name"] == "toolanim", r)
    check("tools/list", len(rpc("tools/list")["result"]["tools"]) == 11)
    check("unknown method is an error", "error" in rpc("nope"))
    ok, t = tool("status")
    check("off by default", not ok and "No toolanim window" in t, t)
    main.go.emit(lambda: prefs.set_("mcp/enabled", True))
    ok, t = tool("status")
    st = json.loads(t) if ok else {}
    check("status after the switch", ok and len(st["rigs"]) == 1 and st["pid"] == os.getpid(), t)
    ok, t = tool("list_commands", category="Keys")
    check("list_commands", ok and "set_key(" in t and "[edit]" in t, t)
    ok, t = tool("query", calls=[c("controls")])
    ctrl = next(n for n in json.loads(t)[0] if n.endswith("head_ctrl"))
    before = len(w.scene.undo_stack)
    ok, t = tool("edit", calls=[c("select", names=ctrl), c("set_key", targets=ctrl + ".rz", frame=1, value=0),
                                c("set_key", targets=ctrl + ".rz", frame=10, value=35), c("set_frame", frame=10)])
    check("edit: two keys", ok, t)
    ok, t = tool("query", calls=[c("key_times", targets=ctrl + ".rz"), c("get_attr", attr=ctrl + ".rz")])
    v = json.loads(t)
    check("query reads them back", v[0] == [1, 10] and abs(v[1] - 35) < 1e-4, t)
    check("one undo step", len(w.scene.undo_stack) == before + 1, len(w.scene.undo_stack) - before)
    ok, t = tool("edit", calls=[c("undo")])
    ok, t = tool("query", calls=[c("key_times", targets=ctrl + ".rz")])
    check("undo takes both back", json.loads(t) == [[]], t)
    ok, t = tool("edit", calls=[c("set_frame", frame=5), c("set_attr", attr="nothing.tx", value=1)])
    check("error says what was applied", not ok and "call 2 of 2" in t and "1 before" in t, t)
    ok, t = tool("query", calls=[c("get_attr", wrong=1)])
    check("wrong parameter shows the signature", not ok and "get_attr(attr" in t, t)
    check("query refuses to edit", not tool("query", calls=[c("set_frame", frame=3)])[0])
    check("edit refuses files", not tool("edit", calls=[c("save_scene", path=os.path.join(TMP, "x.toolanim"))])[0])
    check("shelf code refused", not tool("edit", calls=[c("add_shelf_button", label="x", code="1")])[0])
    p, other = os.path.join(TMP, "a.toolanim"), os.path.join(TMP, "b.toolanim")
    open(other, "w").close()
    ok, t = tool("file_command", command="save_scene", args={"path": p})
    check("save_scene", ok and os.path.getsize(p) > 0, t)
    ok, t = tool("file_command", command="save_scene", args={"path": other})
    check("does not overwrite another file", not ok and os.path.getsize(other) == 0, t)
    ok, t = tool("file_command", command="open_scene", args={"path": p})
    check("does not discard changes", not ok and "confirm" in t, t)
    ok, t = tool("file_command", command="open_scene", args={"path": p}, confirm=True)
    check("open_scene with confirm", ok and json.loads(tool("status")[1])["scene"] == p, t)
    ok, t = tool("list_menus", find="frame all")
    check("list_menus + run_menu", ok and tool("ui_command", command="run_menu", args={"path": t.splitlines()[0]})[0], t)
    ok, png = tool("screenshot", size=900)
    check("screenshot", ok and png[:4] == b"\x89PNG", png if not ok else "")
    if ok and len(sys.argv) > 2:
        open(os.path.join(sys.argv[2], "mcp_screenshot.png"), "wb").write(png)
    ok, t = tool("run_python", code="1+1")
    check("Python off by default", not ok and "off" in t, t)
    main.go.emit(lambda: prefs.set_("mcp/python", True))
    ok, t = tool("run_python", code="print('hi'); x = ta.fps()")
    check("Python when allowed", ok and json.loads(t)["output"] == "hi\n", t)
    dlg = []
    main.go.emit(lambda: (dlg.append(QtWidgets.QMessageBox(w)), dlg[0].setModal(True), dlg[0].show()))
    ok, t = tool("edit", calls=[c("set_frame", frame=2)])
    check("a dialog open: says so, does nothing", not ok and "dialog" in t, t)
    check("...and status still answers", json.loads(tool("status")[1])["dialog_open"])
    main.go.emit(lambda: dlg[0].close())
    main.go.emit(lambda: prefs.set_("mcp/enabled", False))
    check("switched off again", not tool("status")[0])
    proc.stdin.close()
    check("the server ends with its client", proc.wait(10) == 0)


def run():
    try:
        drive()
    except Exception as e:
        import traceback; traceback.print_exc()
        fails.append(repr(e)); proc.kill()
    print("ALL OK" if not fails else "FAILED %s" % fails)
    main.go.emit(lambda: QtCore.QTimer.singleShot(0, app.quit))


QtCore.QTimer.singleShot(500, lambda: threading.Thread(target=run, daemon=True).start())
QtCore.QTimer.singleShot(110000, app.quit)
app.exec()
