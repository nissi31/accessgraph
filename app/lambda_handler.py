"""AWS Lambda entry point.

Mangum adapts API Gateway (HTTP API, payload v2) events into ASGI
requests, so the exact same FastAPI `app` runs locally under uvicorn and
on Lambda -- there is no Lambda-specific routing code.

`lifespan="auto"` runs FastAPI's startup hook (create tables, optional
seed) once per cold start, then reuses the warm container afterwards.
"""
from mangum import Mangum

from app.main import app

handler = Mangum(app, lifespan="auto")
