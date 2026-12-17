"""ASGI entry point for the Kangan Modem storefront.

Run it with ``uvicorn kangan_app:app --host 0.0.0.0 --port 8000``.
The existing SpiderPanel application (``app.py`` / ``main.py``) is untouched.
"""

from __future__ import annotations

import os

from kangan.app import app

__all__ = ["app"]


def main() -> None:
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
