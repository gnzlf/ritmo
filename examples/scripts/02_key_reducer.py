"""Delete redundant keys: a key in the middle of a flat or straight stretch (its value is on the line between
its neighbours).
Works on the selected controls; TOLERANCE in the attribute's units (degrees for rotations)."""
import toolanim as ta

TOLERANCE = 0.01

removed = 0
with ta.undo_chunk():
    for ctrl in ta.selected():
        for attr in ta.attributes(ctrl):
            name = "%s.%s" % (ctrl, attr)
            keys = ta.keyframes(name)
            for i in range(len(keys) - 2, 0, -1):            # from the end: neighbours stay valid
                (t0, v0, _, _), (t, v, _, _), (t1, v1, _, _) = keys[i - 1], keys[i], keys[i + 1]
                linear = v0 + (v1 - v0) * (t - t0) / (t1 - t0)
                if abs(v - linear) < TOLERANCE:
                    ta.delete_key(name, frame=t)
                    removed += 1
ta.message("Removed %d redundant keys" % removed)
