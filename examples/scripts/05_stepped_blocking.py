"""Blocking <-> spline: every key of the selected controls to stepped, run again to go back to auto."""
import toolanim as ta

sel = ta.selected()
first = next((k for c in sel for a in ta.attributes(c) for k in ta.keyframes("%s.%s" % (c, a))), None)
to = "auto" if first and first[3] == "step" else "step"
ta.set_tangents(tangent=to)
ta.message("Tangents: %s" % to)
