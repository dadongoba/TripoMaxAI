"""TripoMaxAI. Importing this module never starts Max, a server or a cloud job."""

__version__ = "0.6.1"


def register(data_root=None, show=True):
    from .bootstrap import register as start
    return start(data_root=data_root, show=show)


def unregister():
    from .bootstrap import unregister as stop
    return stop()
