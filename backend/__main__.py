"""Run the ATHENA backend with configuration from the environment/.env."""

from __future__ import annotations

import sys

import uvicorn
from pydantic import ValidationError

from backend.app.config import Settings, format_settings_error
from backend.app.logging_config import configure_logging
from backend.app.main import create_app


def main() -> None:
    try:
        settings = Settings()
    except ValidationError as exc:
        print(format_settings_error(exc), file=sys.stderr)
        raise SystemExit(2) from None

    configure_logging(settings)
    app = create_app(settings)
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_config=None,
        access_log=False,
    )


if __name__ == "__main__":
    main()
