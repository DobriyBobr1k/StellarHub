"""The window icon for a source run. pythonw.exe carries Python's icon, so the taskbar button, Alt-Tab and the
window itself show Python until the form is given StellarHub's own; the packaged exe gets it from
packaging/StellarHub.exe (make_assets.py draws the same icon). The .ico is drawn once and cached in the machine-local
folder, because drawing every hand-tuned size costs about half a second."""
import os
import threading

from . import paths
from .tray import save_ico

SIZES = (16, 20, 24, 32, 40, 48, 64)  # the taskbar's sizes at 100-200 % scaling, plus a bigger frame for Alt-Tab
_lock = threading.Lock()


def cache_path():
    return os.path.join(paths.local_dir(), "window.ico")


def ensure_ico():
    """Path to the cached .ico, drawn again only when tray.py (the drawing) is newer than the cache."""
    path = cache_path()
    with _lock:
        try:
            drawing = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tray.py")
            if os.path.isfile(path) and os.path.getmtime(path) >= os.path.getmtime(drawing):
                return path
        except OSError:
            pass
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = "%s.%d.tmp" % (path, os.getpid())
            save_ico(tmp, SIZES)
            os.replace(tmp, path)
        except OSError:
            if not os.path.isfile(path):  # a read-only folder: the caller just keeps Python's icon
                raise
        return path
