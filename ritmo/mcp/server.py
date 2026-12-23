"""toolanim --mcp : the MCP server (JSON-RPC over stdin / stdout) that a client such as Claude starts.

It only passes requests to the open toolanim window (bridge.py) and needs nothing but the standard library. The
window can be opened, closed or restarted at any time: each call connects again when it has to.
"""
import json
import os
import socket
import sys
import threading
import time

from .. import __version__
from . import access

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
TIMEOUT, FILE_TIMEOUT = 120, 900        # seconds; opening a Maya scene can take minutes
MAX_TEXT = 60000

INSTRUCTIONS = """Controls the toolanim window the user has open (3D character animation, works like Maya).
Start with `status`. Names are Maya-like: control "rig:Control", attribute "rig:Control.rotateX" (short names tx, rz work);
rotations in degrees. `list_commands` and `command_help` describe the scripting commands that `query`, `edit` and
`file_command` run. Send related edits together in one `edit` call: they become one undo step. Look at the result with
`screenshot`. The user may be working in the same window: do not change what was not asked for."""


class Error(Exception):
    pass


# ---------------------------------------------------------------------- the connection with the window
class Window:
    def __init__(self):
        self.pid = None                 # chosen with use_window; None = the only one
        self.conn = None                # (pid, file)

    def _open(self, pid, timeout):
        addr = access.address(pid)
        if sys.platform == "win32":
            end = time.monotonic() + min(timeout, 10)
            while True:
                try:
                    return open(addr, "r+b", buffering=0)
                except FileNotFoundError:
                    raise
                except OSError:                     # busy: the window has not taken the last connection yet
                    if time.monotonic() > end:
                        raise
                    time.sleep(0.05)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            s.connect(addr)
        except OSError:
            s.close()
            raise
        return s

    def alive(self):
        """Windows that answer; the sockets left by crashed ones are removed."""
        if sys.platform == "win32":     # a pipe exists only while its window is open
            return access.windows()
        out = []
        for pid in access.windows():
            try:
                self._open(pid, 5).close()
                out.append(pid)
            except ConnectionRefusedError:
                try:
                    os.remove(access.address(pid))
                except OSError:
                    pass
            except OSError:
                pass
        return out

    def _pick(self):
        pids = self.alive()
        if not pids:
            raise Error("No toolanim window is listening. Ask the user to open toolanim and tick "
                        "Windows > Claude (MCP) > Allow Claude to Control toolanim.")
        if self.pid in pids:
            return self.pid
        if self.pid is not None:
            self.pid = None
            raise Error("The chosen toolanim window was closed. Windows open now: %s (use_window)." % pids)
        if len(pids) > 1:
            raise Error("Several toolanim windows are open (pids %s): choose one with use_window." % pids)
        return pids[0]

    def drop(self):
        if self.conn is not None:
            try:
                self.conn[1].close()
            except OSError:
                pass
            self.conn = None

    def ask(self, op, args=None, timeout=TIMEOUT):
        # a connection per request: nothing to resynchronise after a timeout or when the window restarts
        s = self._open(self._pick(), timeout)
        self.conn = (None, s)
        done = threading.Event()
        timer = None
        if sys.platform == "win32":     # pipes have no timeout: close it from outside
            timer = threading.Timer(timeout, lambda: (done.set(), self.drop()))
            timer.daemon = True
            timer.start()
        try:
            data = json.dumps({"op": op, "args": args or {}}).encode("utf-8") + b"\n"
            if sys.platform == "win32":
                while data:
                    data = data[s.write(data):]
                recv = s.read
            else:
                s.sendall(data)
                recv = s.recv
            buf = bytearray()
            while not buf.endswith(b"\n"):
                part = recv(65536)
                if not part:
                    raise ConnectionError()
                buf += part
        except (TimeoutError, OSError, ValueError) as e:
            if isinstance(e, TimeoutError) or done.is_set():
                raise Error("toolanim did not answer in %d s: it may still be working, or have a dialog open "
                            "(status tells). The command may have been applied: check before repeating it." % timeout)
            raise Error("The connection with toolanim was lost (closed?). Check with status before repeating.")
        finally:
            if timer is not None:
                timer.cancel()
            self.drop()
        ans = json.loads(buf)
        if not ans.get("ok"):
            raise Error(ans.get("error") or "unknown error")
        return ans.get("result")


WINDOW = Window()


# ---------------------------------------------------------------------- the tools
def _text(v):
    t = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    if len(t) > MAX_TEXT:
        t = t[:MAX_TEXT] + "\n[cut: %d characters in all; ask for less (a pattern, fewer controls, a range)]" % len(t)
    return [{"type": "text", "text": t}]


def _calls(a):
    calls = a.get("calls")
    if not isinstance(calls, list) or not calls or not all(isinstance(c, dict) for c in calls):
        raise Error('calls must be a list like [{"command": "get_attr", "args": {"attr": "hero:Root_M.tx"}}]')
    return {"calls": calls}


def t_status(a):
    pids = WINDOW.alive()
    if len(pids) > 1 and WINDOW.pid not in pids:
        return _text({"windows": pids, "note": "several toolanim windows: choose one with use_window"})
    return _text(WINDOW.ask("status", timeout=15))


def t_use_window(a):
    pids = WINDOW.alive()
    if a.get("pid") not in pids:
        raise Error("no toolanim window with pid %r (open: %s)" % (a.get("pid"), pids))
    WINDOW.pid = a["pid"]
    return _text(WINDOW.ask("status", timeout=15))


def t_list_commands(a):
    cmds = [c for c in WINDOW.ask("commands") if c["kind"] != "blocked"]
    cat, find = str(a.get("category") or "").lower(), str(a.get("find") or "").lower()
    lines, last = [], None
    for c in cmds:
        if (cat and c["category"].lower() != cat) or (find and find not in (c["name"] + " " + c["doc"]).lower()):
            continue
        if c["category"] != last:
            last = c["category"]
            lines.append("## " + last)
        lines.append("%s  [%s]  %s" % (c["signature"][3:], c["kind"], (c["doc"].splitlines() or [""])[0]))
    return _text("\n".join(lines) or "Nothing found. Categories: " + ", ".join(dict.fromkeys(c["category"] for c in cmds)))


def t_command_help(a):
    for c in WINDOW.ask("commands"):
        if c["name"] == a.get("command"):
            return _text("%s  [%s, %s]\n%s" % (c["signature"][3:], c["category"], c["kind"], c["doc"]))
    raise Error("no command %r" % a.get("command"))


def t_screenshot(a):
    return [{"type": "image", "data": WINDOW.ask("screenshot", a)["png"], "mimeType": "image/png"}]


def _obj(props=None, required=()):
    return {"type": "object", "properties": props or {}, "required": list(required), "additionalProperties": False}


COMMAND = {"command": {"type": "string", "description": "Command name, e.g. set_key"},
           "args": {"type": "object", "description": "Its parameters by name"}}
CALLS = {"calls": {"type": "array", "minItems": 1, "items": _obj(COMMAND, ["command"])}}
RO, EDIT, RISK = ({"readOnlyHint": True, "openWorldHint": False},
                  {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
                  {"readOnlyHint": False, "destructiveHint": True, "openWorldHint": False})

TOOLS = {   # name: (function, annotations, schema, description)
    "status": (t_status, RO, _obj(),
               "The open toolanim window: scene, frame, range, fps, rigs, selection, camera, layers, open dialogs."),
    "use_window": (t_use_window, RO, _obj({"pid": {"type": "integer"}}, ["pid"]),
                   "Choose which toolanim window to control when several are open."),
    "list_commands": (t_list_commands, RO, _obj({
        "category": {"type": "string", "description": "e.g. Keys, Attributes, Selection, Animation layers"},
        "find": {"type": "string", "description": "Text to look for in names and descriptions"}}),
        "Scripting commands with their parameters and kind: read (query), edit (edit), file (file_command), ui (ui_command)."),
    "command_help": (t_command_help, RO, _obj({"command": {"type": "string"}}, ["command"]),
                     "Full documentation of one scripting command."),
    "query": (lambda a: _text(WINDOW.ask("query", _calls(a))), RO, _obj(CALLS, ["calls"]),
              "Run read commands (controls, attributes, get_attr, get_pose, keyframes, world_position, trajectory...). "
              "Returns their results in order."),
    "edit": (lambda a: _text(WINDOW.ask("edit", _calls(a))), EDIT, _obj(CALLS, ["calls"]),
             "Run edit commands (select, set_frame, set_attr, set_key, set_tangents, shift_keys, add_layer, undo...) in "
             "order, as one undo step in toolanim. Read commands may be mixed in. Stops at the first error."),
    "file_command": (lambda a: _text(WINDOW.ask("file", a, FILE_TIMEOUT)), RISK,
                     _obj(dict(COMMAND, confirm={"type": "boolean", "description":
                          "The user agreed to discard unsaved changes or overwrite an existing file"}), ["command"]),
                     "Run one command that reads or writes files: open_scene, save_scene, load_rig, import_animation, "
                     "export_maya_scene, export_alembic, save_pose, playblast... Use absolute paths."),
    "list_menus": (lambda a: _text("\n".join(WINDOW.ask("menus", a)) or "Nothing found"), RO,
                   _obj({"find": {"type": "string"}}), "Menu items of the toolanim window, as Menu/Item paths."),
    "ui_command": (lambda a: _text(WINDOW.ask("ui", a)), RISK, _obj(COMMAND, ["command"]),
                   "run_menu {path} or press_button {label}: what no scripting command does. It can open dialogs that the "
                   "user has to answer, or replace the scene: prefer edit and file_command."),
    "screenshot": (t_screenshot, RO, _obj({
        "frame": {"type": "number", "description": "Frame to show; the current one is restored after"},
        "window": {"type": "boolean", "description": "The whole window instead of the viewport"},
        "size": {"type": "integer", "description": "Longest side in pixels (1280)"}}),
        "Image of the viewport, or of the whole window."),
    "run_python": (lambda a: _text(WINDOW.ask("python", a, FILE_TIMEOUT)), RISK,
                   _obj({"code": {"type": "string"}}, ["code"]),
                   "Run Python inside toolanim (`ta` is the scripting API, `cmds` the Maya layer). Only when the user "
                   "allowed it in toolanim; for what the commands cannot do."),
}


# ---------------------------------------------------------------------- MCP
def _handle(method, params):
    if method == "initialize":
        want = params.get("protocolVersion")
        return {"protocolVersion": want if want in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {}},
                "serverInfo": {"name": "toolanim", "version": __version__}, "instructions": INSTRUCTIONS}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": s, "annotations": h}
                          for n, (f, h, s, d) in TOOLS.items()]}
    if method == "tools/call":
        t = TOOLS.get(params.get("name"))
        if t is None:
            raise LookupError("unknown tool %r" % params.get("name"))
        try:
            return {"content": t[0](params.get("arguments") or {}), "isError": False}
        except Exception as e:
            msg = str(e) if isinstance(e, Error) else "%s: %s" % (type(e).__name__, e)
            return {"content": [{"type": "text", "text": msg}], "isError": True}
    return None


def main():
    fin, out = open(0, "rb", closefd=False), open(1, "wb", closefd=False)

    def send(msg):
        out.write(json.dumps(dict(msg, jsonrpc="2.0")).encode("utf-8") + b"\n")
        out.flush()
    for line in fin:
        if not line.strip():
            continue
        try:
            req = json.loads(line)
        except ValueError:
            send({"id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        if not isinstance(req, dict) or "method" not in req or "id" not in req:
            continue                    # notifications and answers need nothing
        try:
            res = _handle(req["method"], req.get("params") or {})
        except LookupError as e:
            send({"id": req["id"], "error": {"code": -32602, "message": str(e)}})
            continue
        if res is None:
            send({"id": req["id"], "error": {"code": -32601, "message": "unknown method %s" % req["method"]}})
        else:
            send({"id": req["id"], "result": res})
    return 0
