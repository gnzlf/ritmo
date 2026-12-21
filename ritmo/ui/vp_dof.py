"""Viewport: depth of field (camera focus blur in the viewport).
Part of the Viewport class, kept in its own file; Viewport inherits it."""
from OpenGL import GL as gl


class DepthOfFieldMixin:
    def _dof_on(self):
        if not self.show_dof or self.silhouette or getattr(self.cam, "ortho", False):
            return False
        try:
            return bool(self.cam.params()["depthOfField"])
        except Exception:
            return False

    def _dof_target(self):
        if not self._dof_on():
            return 0
        from . import dof
        try:
            return dof.target(self)
        except Exception as e:                  # a graphics card that cannot do it: the viewport goes on without
            print("depth of field not available:", e)
            self.show_dof = False
            self._dof = None
            gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.defaultFramebufferObject())
            return 0

    def _dof_composite(self):
        from . import dof
        dof.composite(self)
