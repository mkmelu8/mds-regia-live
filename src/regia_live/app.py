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

from fastapi import Body, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .app_studio import add_studio_routes
from .config import Config
from .director import Director
from .game import CAMERAS, GameError
from .portal import TYPES, Portal
from .screens import KINDS, ROWS, Choices, Stage, catalogue, label_of, playlist, resolve
from .simulator import FakeGame
from .studio import OnAir, Studio

STATIC = Path(__file__).parent / "static"
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; "
    "media-src 'self' blob:; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
# The OBS screens show the site's pictures (cars, tracks, Steam avatars) and the composing
# page previews them in a frame: only those pages get that.
SCREEN_CSP = (
    "default-src 'self'; img-src 'self' https: http: data:; frame-ancestors 'self'"
)
SCREEN_PAGES = ("/schermo", "/sipario", "/popup", "/countdown")


def create_app(
    config: Config,
    director: Director,
    game: FakeGame | None = None,
    desktop: Any = None,
    portal: Portal | None = None,
    choices: Choices | None = None,
    studio: Studio | None = None,
    folder: Path | None = None,
    game_dir: Callable[[], Path | None] = lambda: None,
) -> FastAPI:
    # The game's own control panel, for the graphics' finer settings (not in simulation).
    game_web = None if game else f"http://{config.game_host}:{config.game_port}"
    headers = dict(SECURITY_HEADERS)
    portal = portal or Portal(config.portal_url, None)
    choices = choices or Choices(None)
    stage = Stage()
    studio = studio or Studio(None)
    on_air = OnAir(studio)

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
        if path.startswith(SCREEN_PAGES):
            response.headers["Content-Security-Policy"] = SCREEN_CSP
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
            "transitions": studio.data["transitions"],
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

    # The drivers' site data, the OBS screens and the page that composes them

    def meta() -> dict[str, Any]:
        status = portal.status()
        return {"site": status["site"], "updated_at": status["updated_at"]}

    @app.get("/api/portale")
    async def portal_state() -> dict[str, Any]:
        on = stage.state()
        if on["key"]:
            on["label"] = label_of(on["key"], portal.data)
        elif on["lineup"]:
            lineup = choices.lineup(on["lineup"])
            on["label"] = f"Scaletta {lineup['name']}" if lineup else ""
        return {
            **portal.status(),
            "screens": [
                {**screen, "options": choices.options(screen["key"])}
                for screen in catalogue(portal.data)
            ],
            "kinds": KINDS,
            "rows": {kind: [low, high] for kind, (low, high, _) in ROWS.items()},
            "types": TYPES,
            "lineups": choices.data["lineups"],
            "curtain": choices.data["curtain"],
            "on_air": on,
        }

    @app.get("/api/portale/schermata")
    async def portal_screen(key: str) -> dict[str, Any]:
        return {**resolve(key, portal.data, choices.options(key)), **meta()}

    @app.get("/api/portale/onda")
    async def portal_on_air() -> dict[str, Any]:
        """What /schermo plays: one screen, or a running order in rotation."""
        on = stage.state()
        items: list[dict[str, Any]] = []
        if on["key"]:
            screen = resolve(on["key"], portal.data, choices.options(on["key"]))
            items = [] if "missing" in screen else [{**screen, "seconds": 0}]
        elif on["lineup"] and (lineup := choices.lineup(on["lineup"])):
            items = playlist(lineup["items"], portal.data, choices, curtain=False)
        return {**on, "items": items, **meta()}

    @app.get("/api/portale/scaletta")
    async def portal_lineup(id: str | None = None) -> dict[str, Any]:  # noqa: A002
        """A running order for the curtain (no id: the one chosen for the curtain)."""
        lineup = choices.lineup(id)
        if not lineup:
            return {"id": None, "items": [], **meta()}
        items = playlist(lineup["items"], portal.data, choices, curtain=True)
        return {"id": lineup["id"], "name": lineup["name"], "items": items, **meta()}

    @app.post("/api/portale/aggiorna")
    async def portal_refresh():
        if not portal.enabled:
            raise ValueError("Portale piloti spento: portal_url è vuoto in config.json")
        await asyncio.to_thread(portal.refresh)
        return portal.status()

    @app.post("/api/portale/onda")
    async def portal_show(
        key: str | None = Body(None, embed=True),  # noqa: B008
        lineup: str | None = Body(None, embed=True),  # noqa: B008
    ):
        if lineup is not None and not choices.lineup(lineup):
            raise ValueError("Scaletta non trovata")
        stage.show(key, lineup)
        return {"ok": True}

    @app.post("/api/portale/opzioni")
    async def portal_options(
        key: str = Body(embed=True),
        options: dict[str, Any] = Body(embed=True),  # noqa: B008
    ):
        choices.set_options(key, options)
        return {"ok": True, "options": choices.options(key)}

    @app.post("/api/portale/scalette")
    async def portal_lineups(
        lineups: list[Any] = Body(embed=True),  # noqa: B008
        curtain: str | None = Body(None, embed=True),  # noqa: B008
    ):
        choices.set_lineups(lineups, curtain)
        if stage.lineup and not choices.lineup(stage.lineup):
            stage.show(None)  # the running order on air was deleted
        return {"ok": True, "lineups": choices.data["lineups"], "curtain": choices.data["curtain"]}

    @app.get("/portale")
    async def portal_page():
        """The page that composes the screens: a second monitor or a browser tab."""
        return FileResponse(STATIC / "portale.html")

    @app.get("/schermo")
    async def screen_on_air():
        """For OBS: one browser source showing what is on air from the panel."""
        return FileResponse(STATIC / "schermo.html")

    @app.get("/schermo/{kind}")
    async def screen_fixed(kind: str):
        """For OBS: one screen always, e.g. /schermo/classifica?id=12."""
        if kind not in KINDS or kind == "cartello":
            raise HTTPException(404)
        return FileResponse(STATIC / "schermo.html")

    add_studio_routes(app, config, director, portal, studio, on_air, folder, game_dir)

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/sipario")
    async def sipario():
        """For OBS: a browser source over the game, see-through until the curtain comes down."""
        return FileResponse(STATIC / "sipario.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
