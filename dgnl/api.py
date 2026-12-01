"""Standalone local/dev FastAPI app. No DB startup and no Node.js bridge."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .errors import InputError
from .policy import MAX_INPUT_BYTES, POLICY_VERSION
from .router import router


class RequestLimit:
    """Bound POST bodies while receiving chunks, before JSON/Pydantic allocation."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        if headers.get(b"content-type", b"").split(b";", 1)[0].lower() != b"application/json":
            return await JSONResponse({"message": "Cần Content-Type application/json"}, status_code=415)(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > MAX_INPUT_BYTES:
                return await JSONResponse({"message": "JSON vượt giới hạn 2 MiB"}, status_code=413)(scope, receive, send)
            if not message.get("more_body", False):
                break
        replayed = False

        async def replay():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


def create_app() -> FastAPI:
    app = FastAPI(title="DGNL Bloom API", version="2.0.0", description="Đánh giá theo chủ đề, hai hồ sơ Ôn/Test; chính sách cố định, không dùng AI hoặc DB.")
    app.add_middleware(RequestLimit)
    app.include_router(router)

    @app.get("/health", tags=["Health"])
    def health() -> dict:
        return {"status": "ok", "implementation": "python-fastapi", "policyVersion": POLICY_VERSION}

    @app.exception_handler(InputError)
    async def input_error(request: Request, error: InputError):
        return JSONResponse({"message": str(error), "issues": error.issues}, status_code=422)

    @app.exception_handler(RequestValidationError)
    async def request_error(request: Request, error: RequestValidationError):
        return JSONResponse({"message": "JSON đầu vào DGNL chưa hợp lệ", "issues": [
            {"path": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in error.errors()
        ]}, status_code=422)

    return app


app = create_app()
