"""Move every key of the selected controls N frames later (negative: earlier). One undo step."""
import toolanim as ta

OFFSET = 2

if not ta.selected():
    ta.message("Select controls first")
else:
    ta.shift_keys(offset=OFFSET)                 # targets=None -> the selection
    ta.message("Moved keys of %d controls by %d frames" % (len(ta.selected()), OFFSET))
