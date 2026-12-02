"""The API's process in Lambda (SPEC 12): secrets from SSM, then uvicorn for Lambda Web Adapter."""

import logging
import os

import boto3
import uvicorn

from sobreplano.interface.api.main import create_app
from sobreplano.interface.ssm_settings import SsmClient, settings_from_ssm

DEFAULT_PORT = 8000


def main() -> None:
    """Load the settings and serve the app on 127.0.0.1:$PORT until the instance ends.

    Raises:
        KeyError, ValueError, RuntimeError, pydantic.ValidationError: if the settings cannot
            be read (see settings_from_ssm); the instance then fails its init.
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    for noisy in ("httpx", "httpx2", "openai", "botocore", "boto3", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    client: SsmClient = boto3.client("ssm")  # pyright: ignore[reportUnknownMemberType]
    settings = settings_from_ssm(client, os.environ)
    uvicorn.run(
        create_app(settings, null_pool=True),
        # Lambda Web Adapter connects from inside the instance; nothing else can reach it.
        host="127.0.0.1",
        port=int(os.environ.get("PORT", DEFAULT_PORT)),
        # Lambda sends one request at a time to an instance: one worker is enough.
        workers=1,
        # The client IP comes from the Worker's header, checked with the origin secret;
        # X-Forwarded-For from the function URL must not replace the socket address.
        proxy_headers=False,
        # Use the root logger set above, so the app's and uvicorn's lines look the same.
        log_config=None,
    )


if __name__ == "__main__":
    main()
