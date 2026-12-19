"""Routes of the settings page (/impostazioni) and of the OBS layers over /schermo:
settings of config.json, transitions, countdown, pop-ups, uploaded pictures."""

import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

from . import config as config_module
from .config import FIELDS, Config
from .director import Director
from .portal import Portal
from .studio import (
    CARD_TYPES,
    CORNERS,
    COUNTDOWN_POSITIONS,
    MAX_IMAGE_BYTES,
    PLATFORMS,
    POSITIONS,
    PRESETS,
    STYLES,
    TRANSITIONS,
    OnAir,
    Studio,
    wipe_cut,
    write_game_graphics,
)

STATIC = Path(__file__).parent / "static"


def add_studio_routes(
    app: FastAPI,
    config: Config,
    director: Director,
    portal: Portal,
    studio: Studio,
    on_air: OnAir,
    folder: Path | None,
    game_dir: Callable[[], Path | None],
) -> None:
    saved = {"config": config}
    """What is in config.json: it differs from `config` (the running one) until a restart."""
    note = {"game": ""}

    def set_wipe() -> None:
        cut = wipe_cut(studio.transition("replay")["s"])
        director.wipe_s = director.live_wipe_s = cut

    set_wipe()

    # Settings of config.json

    @app.get("/api/impostazioni")
    async def settings_state() -> dict[str, Any]:
        stored = asdict(saved["config"])
        running = asdict(config)
        return {
            "fields": [
                {"name": name, **info, "value": stored[name],
                 "restart": stored[name] != running[name]}
                for name, info in FIELDS.items()
            ],
            "folder": str(folder) if folder else None,
            "transitions": {
                "items": [{"key": k, **{n: v for n, v in info.items() if n != "default"},
                           **studio.transition(k)} for k, info in TRANSITIONS.items()],
                "presets": PRESETS,
                "styles": STYLES,
            },
            "countdown": {**studio.data["countdown"], "positions": COUNTDOWN_POSITIONS},
            "cards": studio.data["cards"],
            "rotation": studio.data["rotation"],
            "card_types": CARD_TYPES,
            "platforms": PLATFORMS,
            "positions": POSITIONS,
            "corners": CORNERS,
            "images": [{**i, "url": f"/media/{i['file']}"} for i in studio.data["images"]],
            "max_image_mb": MAX_IMAGE_BYTES // 1048576,
            "on_air": layers_state(),
            "game_note": note["game"],
            "game_files": game_dir() is not None,
        }

    @app.post("/api/impostazioni")
    async def settings_save(changes: dict[str, Any] = Body()):  # noqa: B008
        new = saved["config"].changed(changes)
        if folder:
            config_module.save(folder, new)
        saved["config"] = new
        for name, info in FIELDS.items():  # what can change while the regia runs
            if info["live"]:
                setattr(config, name, getattr(new, name))
        portal.reconfigure(config.portal_url, config.portal_every_s, config.portal_timeout_s)
        restart = [FIELDS[n]["label"] for n in changes if not FIELDS[n]["live"]
                   and getattr(new, n) != getattr(config, n)]
        return {"ok": True, "restart": restart}

    # Transitions and the game's own graphics files

    def to_game(wipe_s: float, countdown_s: int | None) -> str:
        game = game_dir()
        if game is None:
            return ""
        return write_game_graphics(game, wipe_s, countdown_s, time.strftime("%Y%m%d-%H%M"))

    @app.post("/api/transizioni")
    async def transitions_save(changes: dict[str, Any] = Body()):  # noqa: B008
        if "replay" in changes:
            from .studio import check_transition

            wipe = check_transition("replay", changes["replay"])["s"]
            if wipe != studio.transition("replay")["s"]:
                note["game"] = to_game(wipe, None)  # the regia cuts on it: first the game
        studio.set_transitions(changes)
        set_wipe()
        return {"ok": True, "game_note": note["game"]}

    # Countdown

    @app.post("/api/conto")
    async def countdown_command(action: str = Body(embed=True)):
        commands = {"avvia": on_air.countdown_start, "pausa": on_air.countdown_pause,
                    "ferma": on_air.countdown_stop}
        if action not in commands:
            raise ValueError("Comando sconosciuto")
        commands[action]()
        return {"ok": True}

    @app.post("/api/conto/impostazioni")
    async def countdown_save(
        settings: dict[str, Any] = Body(embed=True),  # noqa: B008
        game: bool = Body(False, embed=True),
    ):
        studio.set_countdown(settings)
        if game:
            seconds = studio.data["countdown"]["seconds"]
            note["game"] = to_game(studio.transition("replay")["s"], seconds) or \
                "Prova senza gioco: niente da scrivere nelle grafiche del gioco."
        return {"ok": True, "game_note": note["game"]}

    # Pop-ups

    @app.post("/api/schede")
    async def cards_save(
        cards: list[Any] = Body(embed=True),  # noqa: B008
        rotation: dict[str, Any] | None = Body(None, embed=True),  # noqa: B008
    ):
        studio.set_cards(cards, rotation)
        on_air.queue[:] = [c for c in on_air.queue if studio.card(c)]
        return {"ok": True, "cards": studio.data["cards"], "rotation": studio.data["rotation"]}

    @app.post("/api/schede/manda")
    async def card_send(id: str = Body(embed=True)):  # noqa: A002
        on_air.send(id)
        return {"ok": True}

    @app.post("/api/schede/togli")
    async def card_clear():
        on_air.clear()
        return {"ok": True}

    @app.post("/api/rotazione")
    async def rotation_save(changes: dict[str, Any] = Body()):  # noqa: B008
        studio.set_rotation(changes)
        on_air.rotation_restart()
        return {"ok": True, "rotation": studio.data["rotation"]}

    # Pictures

    @app.post("/api/immagini")
    async def image_upload(request: Request):
        size = request.headers.get("content-length")
        if size and size.isdigit() and int(size) > MAX_IMAGE_BYTES:
            raise ValueError(f"Immagine troppo grande: al massimo {MAX_IMAGE_BYTES // 1048576} MB")
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_IMAGE_BYTES:
                raise ValueError(
                    f"Immagine troppo grande: al massimo {MAX_IMAGE_BYTES // 1048576} MB")
        from urllib.parse import unquote

        name = unquote(request.headers.get("x-nome", ""))[:200]
        image = studio.add_image(name, bytes(body))
        return {"ok": True, "image": {**image, "url": f"/media/{image['file']}"}}

    @app.post("/api/immagini/{image_id}/elimina")
    async def image_remove(image_id: str):
        studio.remove_image(image_id)
        on_air.forget_image(image_id)
        return {"ok": True}

    @app.get("/media/{file}")
    async def media(file: str):
        path = studio.image_path(file)
        if path is None:
            raise HTTPException(404)
        image = next(i for i in studio.data["images"] if i["file"] == file)
        return FileResponse(path, media_type=image["type"])

    @app.post("/api/grafica")
    async def picture(image: str | None = Body(None, embed=True)):
        on_air.show_picture(image)
        return {"ok": True}

    @app.post("/api/logo")
    async def bug(
        image: str | None = Body(None, embed=True),
        corner: str = Body("alto-destra", embed=True),
        size: int = Body(12, embed=True),
    ):
        on_air.show_bug(image, corner, size)
        return {"ok": True}

    # What the OBS pages draw over /schermo, and /popup and /countdown on their own

    def site_url() -> str:
        return config.site_url or (portal.data or {}).get("site", {}).get("url") or ""

    def image_url(image_id: str) -> str | None:
        image = studio.image(image_id) if image_id else None
        return f"/media/{image['file']}" if image else None

    def card_view(card: dict[str, Any]) -> dict[str, Any]:
        view = {
            **card,
            "image_url": image_url(card["image"]),
            "platform_label": PLATFORMS.get(card["platform"], ""),
            "enter": card.get("enter") or studio.transition("popup_in"),
            "exit": card.get("exit") or studio.transition("popup_out"),
            "event": None,
        }
        if card["type"] == "portale" and not card["url"]:
            view["url"] = site_url()
        if card["type"] == "evento":
            data = portal.data or {}
            events = data.get("live", []) + data.get("next", [])
            if card["event_id"]:
                event = next((e for e in events if str(e.get("id")) == card["event_id"]), None)
            else:
                event = (data.get("next") or data.get("live") or [None])[0]
            if event:
                keep = ("id", "title", "type", "type_label", "status", "start", "race_start",
                        "track", "car", "image_url", "track_image_url", "prize", "url")
                view["event"] = {k: event.get(k) for k in keep}
                view["url"] = view["url"] or event.get("url") or ""
        return view

    def layers_state() -> dict[str, Any]:
        popup = on_air.popup_state()
        current = popup["current"]
        if current:
            card = studio.card(current["card"])
            current = {**current, "view": card_view(card)} if card else None
        countdown = on_air.countdown_state()
        if countdown:
            settings = studio.data["countdown"]
            countdown = {**countdown, **{k: settings[k] for k in ("title", "end_text", "position")}}
        picture = on_air.picture and {"url": image_url(on_air.picture["image"])}
        bug = on_air.bug and {**on_air.bug, "url": image_url(on_air.bug["image"])}
        return {
            "popup": {**popup, "current": current},
            "countdown": countdown,
            "picture": picture,
            "bug": bug,
        }

    @app.get("/api/livelli")
    async def layers() -> dict[str, Any]:
        return {**layers_state(), "transitions": studio.data["transitions"]}

    @app.get("/impostazioni")
    async def settings_page():
        return FileResponse(STATIC / "impostazioni.html")

    @app.get("/popup")
    async def popup_page():
        """For OBS: only the pop-ups, see-through."""
        return FileResponse(STATIC / "schermo.html")

    @app.get("/countdown")
    async def countdown_page():
        """For OBS: only the countdown, see-through."""
        return FileResponse(STATIC / "schermo.html")
