"""Kangan Modem — Persian 4G/5G modem storefront."""

__all__ = ["app"]


def __getattr__(name: str):
    if name == "app":
        from kangan.app import app as application

        return application
    raise AttributeError(name)
