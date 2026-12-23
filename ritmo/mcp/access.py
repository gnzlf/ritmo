"""What the window (bridge.py) and the MCP server (server.py) share. No Qt here: the server must start fast.

The connection is a local socket of this user (a file in the data folder, a named pipe on Windows), never a network
port. One line of JSON per request and per answer.
"""
import os
import re
import sys

PREFIX = "toolanim-mcp-"

# What each command of ritmo/api.py may do. A command that is in no list edits the animation (undoable).
READ = {
    "scene_path", "references", "rigs", "controls", "exists", "attributes", "attribute_info", "parent", "mirror_name",
    "lights", "constraints", "deformers", "selected", "current_frame", "playback_range", "fps", "is_playing",
    "get_attr", "get_pose", "key_times", "keyframes", "is_keyed", "layers", "active_layer", "world_matrix",
    "world_position", "distance", "trajectory", "rotate_order", "list_poses", "cameras", "current_camera",
    "camera_attr", "resolution", "bookmarks", "grease_frames", "skin_info", "get_skin_weights", "commands"}
FILES = {                               # read or write files, or replace the scene
    "open_scene", "save_scene", "open_maya_scene", "load_rig", "reference_set", "import_animation",
    "export_maya_scene", "export_animation", "export_obj", "export_alembic", "export_crowd_c4d", "unload_reference",
    "load_reference", "reload_reference", "save_pose", "playblast", "add_image_plane"}
UI = {"run_menu", "press_button"}       # can reach anything the window can do
HISTORY = {"undo", "redo"}              # not inside an undo chunk
BLOCKED = {"add_shelf_button": "it stores Python code in the shelf; use run_python (off by default)",
           "undo_chunk": "edit() already makes one undo step", "help": "use command_help"}


def kind(name):
    for k, names in (("blocked", BLOCKED), ("read", READ), ("file", FILES), ("ui", UI)):
        if name in names:
            return k
    return "edit"


def socket_dir():
    from ..app_paths import data_dir
    d = os.path.join(data_dir(), "mcp")
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def address(pid):
    if sys.platform == "win32":
        return r"\\.\pipe\%s%d" % (PREFIX, pid)
    return os.path.join(socket_dir(), "%s%d" % (PREFIX, pid))


def windows():
    """Process ids of the toolanim windows that seem to be listening."""
    try:
        names = os.listdir("\\\\.\\pipe\\" if sys.platform == "win32" else socket_dir())
    except OSError:
        return []
    return sorted(int(m.group(1)) for m in (re.fullmatch(re.escape(PREFIX) + r"(\d+)", n) for n in names) if m)
