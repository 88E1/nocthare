from .__version__ import __version__, __version_display__
from .app import main


def cli() -> None:
    from .app import entry_point
    entry_point()


def noct_cli() -> None:
    from .app import noct_entry_point
    noct_entry_point()
