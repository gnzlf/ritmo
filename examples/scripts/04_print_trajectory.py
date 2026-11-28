"""Print the world path of the lead selected control and its speed per frame (units / frame)."""
import toolanim as ta

ctrl = ta.selected()[-1]
prev = None
for f, p in ta.trajectory(ctrl):
    speed = 0.0 if prev is None else sum((a - b) ** 2 for a, b in zip(p, prev)) ** 0.5
    print("%4d  x %8.3f  y %8.3f  z %8.3f   speed %.3f" % (f, p[0], p[1], p[2], speed))
    prev = p
