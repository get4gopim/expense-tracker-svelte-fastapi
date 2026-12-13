from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .api import router
from .config import get_settings
from .db import engine

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await engine.dispose()


app = FastAPI(
    title="Expense Tracker API",
    docs_url="/api/docs" if settings.app_env == "development" else None,
    redoc_url=None,
    debug=settings.app_env == "development",
    lifespan=lifespan,
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)
app.include_router(router)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exception: RequestValidationError):
    details = [
        {
            "field": ".".join(str(part) for part in error["loc"] if part != "body"),
            "message": error["msg"],
        }
        for error in exception.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": details})
