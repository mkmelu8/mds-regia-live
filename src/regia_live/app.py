"""The director's window: one page on the PC that does the direction, nothing else.

It answers only on 127.0.0.1, so no password is needed. Two guards stay, because any web
page open in the same browser could otherwise talk to it: commands need a header that
other sites cannot send, and requests must name this PC as their host.
"""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import Config
from .director import Director
from .game import CAMERAS, GameError
from .simulator import FakeGame

STATIC = Path(__file__).parent / "static"
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; "
    "media-src 'self' blob:; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def create_app(
    config: Config,
    director: Director,
    game: FakeGame | None = None,
    desktop: Any = None,
) -> FastAPI:
    # The game's own control panel, for the graphics' finer settings (not in simulation).
    game_web = None if game else f"http://{config.game_host}:{config.game_port}"
    headers = dict(SECURITY_HEADERS)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(director.run())
        yield
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    hosts = {f"127.0.0.1:{config.port}", f"localhost:{config.port}"}

    @app.middleware("http")
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]):
        if request.headers.get("host") not in hosts:
            return JSONResponse({"detail": "Indirizzo non valido"}, 403)
        path = request.url.path
        if path.startswith("/api/") and request.method != "GET":
            if request.headers.get("x-regia") != "1":
                return JSONResponse({"detail": "Richiesta non valida"}, 403)
        response = await call_next(request)
        response.headers.update(headers)
        response.headers["Cache-Control"] = "no-store" if path.startswith("/api/") else "no-cache"
        return response

    @app.exception_handler(GameError)
    async def game_failed(_: Request, exc: GameError):
        return JSONResponse({"detail": str(exc)}, 502)

    @app.exception_handler(ValueError)
    async def bad_value(_: Request, exc: ValueError):
        return JSONResponse({"detail": str(exc)}, 400)

    @app.get("/api/state")
    async def state() -> dict[str, Any]:
        race = director.race
        if race:
            race = {**race, "cars": [{**c, "name": c["driver"]} for c in race["cars"]]}
        return {
            **director.state(),
            "simulated": game.view() if game else None,
            "game_web": game_web,
            "race": race,
            "cameras": {key: label for key, (label, _) in CAMERAS.items()},
            "desktop": desktop.state() if desktop else None,
        }

    @app.post("/api/hold")
    async def hold(slot: int | None = Body(embed=True)):
        await director.hold(slot)
        return {"ok": True}

    @app.post("/api/camera")
    async def camera(name: str = Body(embed=True)):
        await director.camera(name)
        return {"ok": True}

    @app.post("/api/plugin/toggle")
    async def toggle_plugin():
        await director.toggle_plugin()
        return {"ok": True}

    @app.post("/api/graphic")
    async def graphic(key: str = Body(embed=True)):
        await director.graphic(key)
        return {"ok": True}

    @app.post("/api/graphic/driver")
    async def driver_options(
        car_data: bool | None = Body(None, embed=True),  # noqa: B008
        entry_info: str | None = Body(None, embed=True),  # noqa: B008
    ):
        await director.driver_options(car_data, entry_info)
        return {"ok": True}

    @app.post("/api/curtain")
    async def curtain():
        await director.toggle_curtain()
        return {"ok": True}

    @app.post("/api/replay/stop")
    async def stop():
        await director.stop()
        return {"ok": True}

    @app.post("/api/replay/{mark_id}")
    async def play(mark_id: int):
        await director.play(mark_id)
        return {"ok": True}

    @app.post("/api/settings")
    async def settings(changes: dict[str, Any] = Body()):  # noqa: B008
        await director.change_settings(changes)
        return {"ok": True}

    @app.post("/api/desktop/{what}")
    async def panels(what: str):
        """Floating panels: put back in place, reopen the closed ones, close the regia."""
        if what not in ("layout", "reopen", "quit"):
            raise ValueError("Comando sconosciuto")
        if not desktop:
            raise ValueError("I pannelli non sono attivi: la regia è aperta nel browser")
        desktop.request(what)
        return {"ok": True}

    if game:

        @app.post("/api/simulate/{event}")
        async def simulate(event: str):
            game.trigger(event)
            return {"ok": True}

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/sipario")
    async def sipario():
        """For OBS: a browser source over the game, see-through until the curtain comes down."""
        return FileResponse(STATIC / "sipario.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
