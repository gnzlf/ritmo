"""Compile every numba kernel once (installer runs `toolanim.exe --warmup`) so the first launch is fast."""
import time

import numpy as np


def warmup(log=print):
    t0 = time.time()
    from . import vm
    from .adapter import vertex_normals
    P = np.zeros(0, np.int64); V = np.zeros(16); G = np.zeros(3); D = np.zeros(1); I = np.zeros(1, np.int64)
    vm.run(P, V, G, D, I, 0, 0)                      # compiles the dispatcher and every op it can call
    vertex_normals(np.zeros((3, 3)), np.array([[0, 1, 2]], np.int64))
    for name in dir(vm):                             # serial / helper variants compiled separately
        f = getattr(vm, name)
        if hasattr(f, "signatures") and hasattr(f, "py_func") and name.endswith("_s"):
            pass
    log("engine compiled in %.1fs" % (time.time() - t0))
