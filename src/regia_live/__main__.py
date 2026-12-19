"""Entry point: python -m regia_live [--simulate] [--senza-pannelli | --obs]

Started with pythonw.exe (no console window): the regia is its three floating panels. What
would go to the console goes to regia.log in the data folder.
"""

import argparse
import logging
import socket
import sys
import threading
import time

import uvicorn

from . import config as config_module
from . import gioco, obs
from .app import create_app
from .desktop import Desktop, tell
from .director import Director
from .game import GameLink
from .keys import press_ctrl_a
from .portal import Portal
from .screens import Choices
from .simulator import FakeGame
from .studio import Studio

PANELS = ("mark", "piloti", "comandi")


class Restorer:
    """Puts rFactor 2's settings back once the game closes, while the regia keeps running."""

    def __init__(self, folder):
        self._folder, self._seen, self.closing = folder, False, False
        self.note = ""
        self.show = None  # where the director reads it: the panels' note

    def run(self) -> None:
        while not self.closing:
            time.sleep(3)
            if not gioco.pending(self._folder):
                continue
            if gioco.game_running():
                self._seen = True
            elif self._seen:
                time.sleep(2)  # the game writes its settings as it quits
                self.note = gioco.put_back(self._folder)
                self._seen = False
                logging.info(self.note)
                if self.show is not None:
                    self.show.note = self.note

    def at_exit(self) -> None:
        """The regia closes: put back now, or as soon as the game is closed."""
        self.closing = True
        if not gioco.pending(self._folder):
            return
        if gioco.game_running():
            tell("Rimetto le impostazioni di rFactor 2 come prima appena chiudi il gioco.")
            while gioco.game_running():
                time.sleep(3)
            time.sleep(2)
        logging.info(gioco.put_back(self._folder))


class Background:
    """OBS mode: no windows of its own. The panels are OBS's browser docks, the program runs
    underneath until "Chiudi la regia" in the controls dock."""

    def __init__(self, on_quit, note: str):
        self._on_quit, self.note = on_quit, note

    def request(self, what: str) -> None:
        if what == "quit":
            self._on_quit()

    def state(self) -> dict:
        return {"note": self.note, "obs": True}


def set_up_game(config, folder) -> str:
    """rFactor 2's files for the broadcast (first step of the start)."""
    try:
        return gioco.prepare(
            gioco.game_folder(config.game_folder),
            folder,
            gioco.settings(config.game_width, config.game_height, config.visible_cars),
            time.strftime("%Y%m%d-%H%M"),
        )
    except OSError as exc:
        return f"Impostazioni di rFactor 2 non cambiate: {exc}."


def launch_game() -> str:
    try:
        gioco.launch()
    except OSError:
        return "Non riesco ad avviare rFactor 2 da Steam: avvialo tu."
    return ""


def start_game(config, folder) -> str:
    if gioco.game_running():
        return "rFactor 2 era già aperto: impostazioni non cambiate."
    doubled = obs.doubled_graphics(obs.config_folder())
    if doubled:
        tell(obs.doubled_warning(doubled))
    return " ".join(filter(None, (set_up_game(config, folder), launch_game())))


def start_with_obs(config, folder, show) -> None:
    """OBS mode, in order: rFactor 2's files, OBS with the panels (10 s to open), plugin
    check, then rFactor 2. A step that does not go well is shown and confirmed with OK."""
    if gioco.game_running():
        show("rFactor 2 era già aperto: impostazioni e OBS non toccati.")
        return
    notes = [set_up_game(config, folder)]
    show(notes[0])
    if config.obs_launch:
        exe = obs.find(config.obs_path)
        if obs.obs_running():
            notes.append("OBS era già aperto: pannelli non controllati.")
        elif exe is None:
            tell("Non trovo OBS (obs64.exe): aprilo tu, poi premi OK per avviare rFactor 2.\n"
                 "Se è installato altrove, scrivi il percorso in obs_path di config.json.")
            notes.append("OBS non trovato.")
        else:
            try:
                docks = obs.add_docks(
                    obs.settings_file(obs.config_folder()),
                    obs.docks(config.port),
                    time.strftime("%Y%m%d-%H%M"),
                )
            except OSError as exc:
                docks = f"Pannelli in OBS non aggiunti: {exc}."
            notes.append(docks)
            if "non aggiunti" in docks:
                tell(f"{docks}\nAggiungili a mano in OBS (Pannelli > Pannelli browser "
                     "personalizzati). Premi OK per andare avanti.")
            show(" ".join(notes))
            obs.launch(exe)
            time.sleep(config.obs_wait_s)
    doubled = obs.doubled_graphics(obs.config_folder())
    if doubled:
        notes.append("Grafiche doppie in OBS: " + ", ".join(doubled) + ".")
        tell(obs.doubled_warning(doubled))
    plugin = gioco.game_folder(config.game_folder) / "Bin64" / "Plugins" / gioco.PLUGIN_DLL
    if not plugin.is_file():
        tell("Il plugin rF2autocam non è installato: la camera automatica non funzionerà.\n"
             "Installalo con installa-plugin.bat. Premi OK per avviare comunque rFactor 2.")
        notes.append("Plugin rF2autocam non installato.")
    notes.append(launch_game())
    show(" ".join(filter(None, notes)))


def main() -> None:
    parser = argparse.ArgumentParser(prog="regia_live")
    parser.add_argument("--simulate", action="store_true", help="con un gioco finto")
    parser.add_argument("--senza-pannelli", action="store_true", help="solo la pagina, nel browser")
    parser.add_argument("--obs", action="store_true", help="in sottofondo: i pannelli sono in OBS")
    args = parser.parse_args()

    folder = config_module.data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    if sys.stderr is None:  # pythonw: no console
        log_file = open(folder / "regia.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stderr = log_file
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = config_module.load(folder)

    if not args.simulate and gioco.server_here():
        tell(
            "Qui gira il server di gioco: la regia va su un altro PC.\n"
            "Su questo PC si può usare solo la prova senza gioco."
        )
        return

    listener = socket.socket(socket.AF_INET)
    try:
        listener.bind((config_module.HOST, config.port))
    except OSError:
        tell("La regia è già aperta (oppure un altro programma usa la sua porta).")
        return

    fake = None
    if args.simulate:
        fake = FakeGame(demo=True)
        game, press, settings_path = fake, fake.press_ctrl_a, None
    else:
        game = GameLink(config.game_host, config.game_port)
        press, settings_path = press_ctrl_a, folder / "settings.json"
    director = Director(config, game, settings_path, press_key=press)

    with_panels = not args.senza_pannelli and not args.obs
    note = ""
    if with_panels and not args.simulate and config.launch_game:
        note = start_game(config, folder)

    url = f"http://{config_module.HOST}:{config.port}/"
    server = uvicorn.Server(uvicorn.Config(None, access_log=False))
    desktop = None
    if with_panels:
        panels = (*PANELS, "gioco") if args.simulate else PANELS
        desktop = Desktop(
            url,
            folder,
            panels,
            lambda: setattr(server, "should_exit", True),
            place_game=not args.simulate,
        )
        desktop.note = note
    elif args.obs:
        desktop = Background(
            lambda: setattr(server, "should_exit", True),
            "Modalità OBS: il programma gira in sottofondo.",
        )
        if not args.simulate and config.launch_game:
            def show(text: str) -> None:
                desktop.note = f"Modalità OBS: il programma gira in sottofondo. {text}".strip()
                logging.info(text)

            threading.Thread(
                target=start_with_obs, args=(config, folder, show), name="avvio", daemon=True
            ).start()
    portal = Portal(config.portal_url, folder, config.portal_every_s, config.portal_timeout_s)
    portal.start()
    def game_dir():
        return None if args.simulate else gioco.game_folder(config.game_folder)

    server.config.app = create_app(
        config, director, fake, desktop, portal, Choices(folder), Studio(folder), folder, game_dir
    )
    restorer = None
    if not args.simulate:
        restorer = Restorer(folder)
        restorer.show = desktop
        threading.Thread(target=restorer.run, name="ripristino", daemon=True).start()
    if with_panels:
        threading.Thread(target=desktop.run, name="pannelli", daemon=True).start()
    print(f"Regia: {url}")
    server.run(sockets=[listener])
    if restorer:
        restorer.at_exit()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # with no console, the director must still see what went wrong
        logging.exception("regia failed")
        tell(f"La regia si è fermata per un errore:\n{exc}\n\nDettagli in regia.log.")
        raise
