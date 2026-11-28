"""Animate on twos: bake the selected controls with a key every 2 frames over the playback range, remove the
keys in between and make them stepped. One undo step."""
import toolanim as ta

STEP = 2
start, end = ta.playback_range()
grid = set(range(start, end + 1, STEP))

with ta.undo_chunk():
    ta.bake(start=start, end=end, step=STEP)               # keys on the grid with the current result
    for t in ta.key_times():
        if start <= t <= end and int(round(t)) not in grid:
            ta.delete_key(frame=t)                          # the original keys between the twos
    ta.set_tangents(tangent="step", start=start, end=end)
ta.message("Animated on %ss" % STEP)
