"""Bearer-token check for remote (streamable HTTP) servers. Pure ASGI so streaming works."""
import hmac
import os

from dotenv import load_dotenv
from starlette.responses import JSONResponse

load_dotenv()


def require_server_token(token: str | None = None) -> str:
    token = os.getenv("HTTP_SERVER_TOKEN", "") if token is None else token
    if token.strip().casefold() in ("", "change-me"):
        raise RuntimeError("Set HTTP_SERVER_TOKEN to a private value before starting the HTTP server.")
    return token


class BearerAuthMiddleware:
    def __init__(self, app, token: str | None = None):
        self.app = app
        self.token = require_server_token(token)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope["headers"])
        auth = headers.get(b"authorization", b"")
        supplied = auth[7:] if auth[:7].lower() == b"bearer " else b""

        if not hmac.compare_digest(supplied, self.token.encode()):
            response = JSONResponse({"error": "Unauthorized"}, status_code=401)
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)