"""Uvicorn entry point: ``python -m api.main`` or ``uvicorn api.main:app``."""

from __future__ import annotations

from .app import create_app

app = create_app()


def main() -> None:
    import uvicorn

    uvicorn.run("api.main:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
