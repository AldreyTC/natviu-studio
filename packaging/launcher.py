"""Entry point of the installed program (PyInstaller). Same as `python -m studio.desktop`."""
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()      # torch / ultralytics may start worker processes
    from studio.desktop import main
    sys.exit(main())
