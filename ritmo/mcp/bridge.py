"""The window's side of the MCP: a local socket, only for this user, that runs scripting commands (ritmo/api.py).

Off until the user turns it on (Windows > Claude (MCP)). Requests run in the interface's thread, one at a time, and
wait while the mouse is dragging; free Python is a second switch, also off.
"""
import base64
import contextlib
import io
import json
import os
import sys
import traceback

from PySide6 import QtCore, QtNetwork, QtWidgets

from .. import __version__, api
from ..ui import prefs
from . import access

MAX_REQUEST = 8 * 1024 * 1024


class Refused(Exception):
    """A readable reason not to do what was asked."""


def _plain(v):
    """Results as JSON: numpy values, tuples, sets, dictionaries with any key; the rest as text."""
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if hasattr(v, "tolist"):
        return _plain(v.tolist())
    if isinstance(v, dict):
        return {k if isinstance(k, str) else str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set, frozenset)):
        return [_plain(x) for x in v]
    return str(v)


class Bridge(QtCore.QObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.busy = False
        self.server = None
        self._buffers = {}
        self._queue = []
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._next)
        prefs.changed.connect(lambda k: self.sync() if k == "mcp/enabled" else None)
        QtWidgets.QApplication.instance().aboutToQuit.connect(self.stop)
        self.sync()

    # ------------------------------------------------------------------ on / off
    def sync(self):
        (self.start if prefs.get("mcp/enabled") else self.stop)()

    def start(self):
        if self.server is not None:
            return
        s = QtNetwork.QLocalServer(self)
        s.setSocketOptions(QtNetwork.QLocalServer.UserAccessOption)
        addr = access.address(os.getpid())
        QtNetwork.QLocalServer.removeServer(addr)        # left by a crashed window that had the same process id
        if not s.listen(addr):
            print("Claude (MCP): could not listen: %s" % s.errorString())
            return
        s.newConnection.connect(self._connected)
        self.server = s

    def stop(self):
        if self.server is None:
            return
        self.server.close()
        self.server = None
        self._queue.clear()
        for sock in list(self._buffers):
            sock.abort()

    # ------------------------------------------------------------------ requests
    def _connected(self):
        while self.server is not None and self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            self._buffers[sock] = b""
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(lambda s=sock: self._gone(s))
            self._read(sock)

    def _gone(self, sock):
        self._buffers.pop(sock, None)
        self._queue = [q for q in self._queue if q[0] is not sock]     # nobody waits for the answer: do not run it
        sock.deleteLater()

    def _read(self, sock):
        if sock not in self._buffers:
            return
        buf = self._buffers[sock] + bytes(sock.readAll())
        *lines, rest = buf.split(b"\n")
        self._buffers[sock] = rest
        if len(rest) > MAX_REQUEST:
            sock.abort()
            return
        for line in lines:
            try:
                req = json.loads(line)
                op = req["op"]
            except (ValueError, KeyError, TypeError):
                self._answer(sock, {"ok": False, "error": "bad request"})
                continue
            if op == "status":                           # answered at once, also when a dialog is open
                self._run(sock, req)
            else:
                self._queue.append((sock, req))
        if self._queue and not self._timer.isActive():
            self._timer.start(0)

    def _next(self):
        if not self._queue:
            return
        if self.busy or QtWidgets.QApplication.mouseButtons() != QtCore.Qt.NoButton:
            self._timer.start(50)                        # the user is dragging, or a command still runs
            return
        sock, req = self._queue.pop(0)
        self.busy = True
        try:
            self._run(sock, req)
        finally:
            self.busy = False
        if self._queue:
            self._timer.start(0)

    def _run(self, sock, req):
        try:
            op = getattr(self, "op_" + str(req["op"]), None)
            if op is None:
                raise Refused("unknown request %r" % req["op"])
            if req["op"] != "status":
                dlg = QtWidgets.QApplication.activeModalWidget()
                if dlg is not None or getattr(self.app, "_loading", False):
                    raise Refused("toolanim is waiting for a dialog%s: answer it in the window first" % (
                        " (%s)" % dlg.windowTitle() if dlg is not None and dlg.windowTitle() else ""))
            ans = {"ok": True, "result": op(req.get("args") or {})}
        except (Refused, api.ToolanimError) as e:
            ans = {"ok": False, "error": str(e)}
        except Exception as e:
            ans = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
        self._answer(sock, ans)

    def _answer(self, sock, ans):
        if sock in self._buffers:
            sock.write(json.dumps(ans).encode("utf-8") + b"\n")
            sock.flush()

    # ------------------------------------------------------------------ what can be asked
    def op_status(self, a):
        s, dlg = self.app.scene, QtWidgets.QApplication.activeModalWidget()
        out = {"version": __version__, "pid": os.getpid(), "scene": s.path, "python_allowed": prefs.get("mcp/python"),
               "busy": self.busy or bool(getattr(self.app, "_loading", False)),
               "dialog_open": None if dlg is None else dlg.windowTitle() or type(dlg).__name__}
        if not getattr(self.app, "_loading", False):
            out.update(frame=api.current_frame(), playback_range=api.playback_range(), fps=api.fps(), rigs=api.rigs(),
                       selection=api.selected(), camera=api.current_camera(), layers=api.layers(),
                       active_layer=api.active_layer())
        return _plain(out)

    def op_commands(self, a):
        return [dict(c, kind=access.kind(c["name"])) for c in api.reference_json()]

    def _call(self, c, kinds):
        name = c.get("command")
        if name not in api._REGISTRY:
            raise Refused("no command %r (list_commands lists them)" % (name,))
        k = access.kind(name)
        if k == "blocked":
            raise Refused("%s is not available here: %s" % (name, access.BLOCKED[name]))
        if k not in kinds:
            raise Refused("%s is a %r command: use the tool for those" % (name, k))
        args = c.get("args") or {}
        if not isinstance(args, dict):
            raise Refused("args of %s must be an object {parameter: value}" % name)
        try:
            return _plain(api._REGISTRY[name][1](**args))
        except TypeError as e:
            raise Refused("%s: %s. Signature: %s%s" % (name, e, name, api._signature(api._REGISTRY[name][1])))

    def op_query(self, a):
        return [self._call(c, {"read"}) for c in a["calls"]]

    def op_edit(self, a):
        """Several commands, one undo step. Stops at the first error and says what was already done."""
        calls, done = a["calls"], []
        history = any(c.get("command") in access.HISTORY for c in calls)
        with contextlib.nullcontext() if history else api.undo_chunk():
            for i, c in enumerate(calls):
                try:
                    done.append(self._call(c, {"read", "edit"}))
                except Exception as e:
                    raise Refused("call %d of %d (%s) failed: %s. %s" % (
                        i + 1, len(calls), c.get("command"), e,
                        "The %d before it were applied%s." % (i, "" if history else " (one undo step)") if i else
                        "Nothing was applied."))
        return done

    def op_file(self, a):
        """A command that reads or writes files. Losing work (a scene replaced, a file overwritten) needs `confirm`."""
        name, args = a.get("command"), a.get("args") or {}
        s = self.app.scene
        if not a.get("confirm") and isinstance(args, dict):
            if name == "open_scene" and s.rigs and s.undo_stack:
                raise Refused("the open scene may have unsaved changes and opening another discards them. Ask the user; "
                              "then save_scene first, or call again with confirm=true")
            p = args.get("path")
            if name in ("save_scene", "export_maya_scene", "export_animation", "export_obj", "export_alembic") and \
                    isinstance(p, str) and os.path.exists(p) and \
                    not (name == "save_scene" and s.path and os.path.realpath(p) == os.path.realpath(s.path)):
                raise Refused("%s already exists. Ask the user; then call again with confirm=true to overwrite it" % p)
        return self._call({"command": name, "args": args}, {"file"})

    def op_ui(self, a):
        return self._call(a, {"ui"})

    def op_menus(self, a):
        from ..ui.extras import all_actions
        find = str(a.get("find") or "").lower()
        paths = ("%s/%s" % (m, act.text()) for m, act in all_actions(self.app) if act.isEnabled())
        return [p for p in dict.fromkeys(paths) if find in p.lower()]

    def op_screenshot(self, a):
        from PySide6 import QtGui
        frame, keep = a.get("frame"), api.current_frame()
        try:
            if frame is not None:
                api.set_frame(frame)
            if a.get("window"):
                img = self.app.grab().toImage()
            else:
                img = self.app.viewport.grabFramebuffer()
        finally:
            if frame is not None:
                api.set_frame(keep)
        if img.isNull():
            raise Refused("the viewport gave no image")
        side = max(64, min(int(a.get("size") or 1280), 2560))
        if max(img.width(), img.height()) > side:
            img = img.scaled(side, side, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
        img = img.convertToFormat(QtGui.QImage.Format_RGB888)
        data = QtCore.QByteArray()
        buf = QtCore.QBuffer(data)
        buf.open(QtCore.QIODevice.WriteOnly)
        img.save(buf, "PNG")
        return {"png": base64.b64encode(bytes(data)).decode("ascii")}

    def op_python(self, a):
        if not prefs.get("mcp/python"):
            raise Refused("free Python is off. The user can allow it in Windows > Claude (MCP) > Allow Python Code")
        from ..ui.script_editor import _namespace
        sys.modules.setdefault("toolanim", api)
        code, buf, res = str(a["code"]), io.StringIO(), None
        ns = _namespace(self.app)
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    c = compile(code, "<mcp>", "eval")
                except SyntaxError:
                    exec(compile(code, "<mcp>", "exec"), ns)
                else:
                    res = eval(c, ns)
        except Exception:
            raise Refused((buf.getvalue() + traceback.format_exc()).strip())
        finally:
            self.app.scene.invalidate()
            self.app.refresh_panels()
        return {"output": buf.getvalue(), "result": _plain(res)}


# ---------------------------------------------------------------------- the menu
def install(app):
    app.mcp_bridge = Bridge(app)


def build_menu(app, menu):
    """Windows > Claude (MCP): the two switches."""
    def switch(text, key, tip):
        act = menu.addAction(text)
        act.setCheckable(True)
        act.setChecked(prefs.get(key))
        act.setToolTip(tip)
        act.toggled.connect(lambda on: prefs.set_(key, bool(on)))
        prefs.changed.connect(lambda k: act.setChecked(prefs.get(key)) if k == key else None)
    menu.setToolTipsVisible(True)
    switch("Allow Claude to Control toolanim", "mcp/enabled",
           "Programs of this user on this computer (Claude, through toolanim --mcp) can run scripting commands here")
    switch("Allow Python Code", "mcp/python",
           "Also any Python code, with the same access to your files as toolanim. Off: only scripting commands")
