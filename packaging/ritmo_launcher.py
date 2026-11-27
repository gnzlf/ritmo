"""PyInstaller entry point (the ritmo package itself is shipped as .py sources so numba can cache)."""
import runpy
runpy.run_module("ritmo", run_name="__main__")
