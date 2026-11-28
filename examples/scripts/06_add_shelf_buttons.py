"""Add your own buttons to a "Custom" shelf tab. Put this in a startup script or run it once per session."""
import toolanim as ta

ta.add_shelf_button("Off+2", "import toolanim as ta; ta.shift_keys(offset=2)", "Move selected keys 2 frames later")
ta.add_shelf_button("Off-2", "import toolanim as ta; ta.shift_keys(offset=-2)", "Move selected keys 2 frames earlier")
ta.add_shelf_button("Step", lambda: ta.set_tangents(tangent="step"), "Stepped tangents on the selection")
ta.add_shelf_button("Spline", lambda: ta.set_tangents(tangent="auto"), "Auto tangents on the selection")
