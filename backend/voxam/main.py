import logging
import os
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from http import HTTPStatus

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.routing import Match

from . import audio, classes, exam, identity, materials, profile, review
from .api import ApiError, problem
from .config import Settings
from .database import Database
from .exam_worker import ExamWorker
from .providers import Providers
from .schema import migrate

log = logging.getLogger(__name__)
SPA_ROUTES = ("/", "/index.html", "/login", "/activate", "/classes", "/classes/{id}", "/attempts/{id}",
              "/projects", "/results", "/history", "/reviews/{id}", "/admin", "/account")


def repeat(stop, seconds, callback):
    while not stop.is_set():
        try:
            callback()
        except Exception:
            log.exception("Scheduled task failed: %s", callback.__name__)
        stop.wait(seconds)


def create_app(settings=None):
    settings = settings or Settings()
    dist = settings.frontend_dist.absolute()

    @asynccontextmanager
    async def lifespan(app):
        db = Database(settings)
        app.state.db = db
        files = materials.Materials(db, settings.data_dir)
        providers = Providers(settings)
        stop = threading.Event()
        threads = []
        try:
            app.state.sessions = identity.Sessions(settings.secure_cookie)
            app.state.materials = files
            app.state.audio = audio.Audio(files)
            app.state.providers = providers
            await run_in_threadpool(migrate, db, settings)
            await run_in_threadpool(identity.bootstrap, db, settings)
            await run_in_threadpool(files.initialize)
            await run_in_threadpool(exam.recover, db)
            worker = ExamWorker(db, app.state.audio, files, providers)

            def exam_jobs():
                if not exam_jobs.purge_at or exam.now() >= exam_jobs.purge_at:
                    try:
                        worker.purge()
                    finally:
                        exam_jobs.purge_at = exam.now() + 86400000
                worker.work()

            exam_jobs.purge_at = 0
            for name, interval, callback in (
                ("materials", 2, files.process_next),
                ("exam", 0.4, exam_jobs),
                ("clock", 1, lambda: exam.sweep(db)),
            ):
                thread = threading.Thread(target=repeat, args=(stop, interval, callback), name=f"voxam-{name}", daemon=True)
                thread.start()
                threads.append(thread)
            yield
        finally:
            stop.set()
            for thread in threads:
                await run_in_threadpool(thread.join)
            files.http.close()
            providers.http.close()
            db.engine.dispose()

    app = FastAPI(
        title="Voxam", docs_url=None, redoc_url=None, openapi_url=None,
        redirect_slashes=False, lifespan=lifespan,
    )
    app.state.settings = settings

    @app.exception_handler(ApiError)
    async def domain_error(request, error):
        return problem(request, error.status, error.detail)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        for issue in error.errors():
            location = issue.get("loc", ())
            if location and location[0] == "path":
                return problem(request, 400, f"Failed to convert '{location[1]}' with value: '{issue.get('input')}'")
            if location and location[0] == "query":
                detail = (f"Required parameter '{location[1]}' is not present." if issue["type"] == "missing"
                          else f"Failed to convert '{location[1]}' with value: '{issue.get('input')}'")
                return problem(request, 400, detail)
            if location and location[0] == "body" and len(location) > 1 and issue["type"] == "missing":
                return problem(request, 400, f"Required part '{location[1]}' is not present.")
        return problem(request, 400, "Failed to read request")

    @app.exception_handler(HTTPException)
    async def http_error(request, error):
        detail = error.detail
        if detail == HTTPStatus(error.status_code).phrase:
            detail = None
        if error.status_code == 404 and detail is None:
            detail = f"No static resource {request.url.path.lstrip('/')}."
        return problem(request, error.status_code, detail, headers=error.headers)

    @app.middleware("http")
    async def intercept(request: Request, call_next):
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)
        request.state.new_cookie = None
        orig_method = request.method
        if orig_method == "HEAD":
            request.scope["method"] = "GET"
        try:
            matches = [(route, route.matches(request.scope)[0]) for route in app.routes]
            exact = [route for route, match in matches if match == Match.FULL]
            allowed = set().union(*(getattr(route, "methods", set()) or set() for route, match in matches if match != Match.NONE))
            if "GET" in allowed:
                allowed.add("HEAD")
            if allowed:
                allowed.add("OPTIONS")
            if orig_method == "OPTIONS" and allowed:
                response = Response(headers={"Allow": ", ".join(sorted(allowed))})
            elif not exact and allowed:
                response = problem(request, 405, f"Method '{orig_method}' is not supported.",
                                   headers={"Allow": ", ".join(sorted(allowed))})
            else:
                await run_in_threadpool(identity.authenticate, request)
                media = request.headers.get("content-type", "").split(";")[0].lower()
                if orig_method == "PUT" and path == "/api/profile" and media != "multipart/form-data":
                    raise ApiError(415, f"Content-Type '{media}' is not supported.")
                if media == "multipart/form-data":
                    length = request.headers.get("content-length", "")
                    if length.isdecimal() and int(length) > 51 * 1024 * 1024:
                        raise ApiError(413, "Maximum upload size exceeded")
                response = await call_next(request)
        except ApiError as error:
            response = problem(request, error.status, error.detail)
        except Exception:
            log.exception("Request failed on %s", path)
            response = JSONResponse(
                {"timestamp": datetime.now(timezone.utc).isoformat(),
                 "status": 500, "error": "Internal Server Error", "path": path}, status_code=500,
            )
        response.headers["Cache-Control"] = "no-store"
        app.state.sessions.cookie(request, response)
        if orig_method == "HEAD":
            return Response(status_code=response.status_code, headers=dict(response.headers))
        return response

    for controller in (identity, profile, classes, materials, exam, audio, review):
        app.include_router(controller.router)

    def website():
        index = dist / "index.html"
        if not index.is_file():
            raise HTTPException(404)
        return FileResponse(index, media_type="text/html", headers={"Cache-Control": "no-store"})

    for route in SPA_ROUTES:
        app.add_api_route(route, website, methods=["GET", "HEAD"])
    for directory in ("assets", "licenses"):
        app.mount(f"/{directory}", StaticFiles(directory=dist / directory, check_dir=False), name=directory)
    return app


app = create_app()


def serve():
    os.umask(0o077)
    uvicorn.run(app, host=os.environ.get("SERVER_ADDRESS", "127.0.0.1"),
                port=int(os.environ.get("VOXAM_PORT") or os.environ.get("PORT", "8080")), workers=1)


if __name__ == "__main__":
    serve()
