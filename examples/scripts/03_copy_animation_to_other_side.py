"""Copy the animation of the selected left controls onto their right counterparts (_L -> _R), offset in time.
Rotations / translations are copied as they are: for mirrored rigs flip the attributes in FLIP."""
import toolanim as ta

OFFSET = 0                        # frames (e.g. 12 for a walk: the other leg half a cycle later)
FLIP = {"translateX": -1}         # attributes whose sign changes across the mirror

with ta.undo_chunk():
    for ctrl in ta.selected():
        other = ta.mirror_name(ctrl)
        if not other:
            continue
        for attr in ta.attributes(ctrl):
            src, dst = "%s.%s" % (ctrl, attr), "%s.%s" % (other, attr)
            if not ta.exists(dst):
                continue
            sign = FLIP.get(attr, 1)
            ta.set_keyframes(dst, [(t + OFFSET, v * sign, it) for t, v, it, ot in ta.keyframes(src)])
ta.message("Copied to the other side")
