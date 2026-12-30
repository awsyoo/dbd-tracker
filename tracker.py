"""Compatibility launcher for existing installations and Windows batch files."""
import sys
if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
from dbd_tracker import tracker as _tracker


if __name__ == "__main__":
    _tracker.run_cli()
else:
    # Preserve the module identity for third-party scripts importing tracker.
    sys.modules[__name__] = _tracker
