"""Compatibility launcher for existing installations and Windows batch files."""
import sys
if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    if len(sys.argv) == 2 and sys.argv[1] == "--qt-production-self-test":
        from dbd_tracker.ui.production_smoke import run_smoke
        sys.exit(run_smoke())
    if len(sys.argv) == 2 and sys.argv[1] in ("--qt-preview", "--qt-self-test"):
        from dbd_tracker.ui.application import run_preview
        sys.exit(run_preview(self_test=sys.argv[1] == "--qt-self-test"))
from dbd_tracker import tracker as _tracker


if __name__ == "__main__":
    _tracker.run_cli()
else:
    # Preserve the module identity for third-party scripts importing tracker.
    sys.modules[__name__] = _tracker
