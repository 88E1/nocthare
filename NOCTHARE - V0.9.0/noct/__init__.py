from .__version__ import __version__, __version_display__  # noqa: F401


def main(*args, **kwargs):  # type: ignore[no-untyped-def]
    # Lazy import to keep `import noct` lightweight (and avoid importing optional deps).
    from .app import main as _main

    return _main(*args, **kwargs)


def cli() -> None:
    """Console script entrypoint: `noct`."""
    # Lazy import to avoid importing the entire app at module import time.
    from .app import entry_point

    entry_point()


def noct_cli() -> None:
    """Console shortcut entrypoint for BABBLE mode."""
    from .app import noct_entry_point

    noct_entry_point()
