"""Install the rF2autocam plugin (2015) with its settings: run by installa-plugin.bat.

The DLL goes into <rFactor 2>\\Bin64\\Plugins, rF2autocam.ini into <rFactor 2>\\UserData\\player.
From 2026-12-19 the package is public (GitHub) and does not carry the DLL, which is not ours: the
settings come from impostazioni-camere\\rF2autocam.ini (ours); the DLL is installed only when the
folder plugin-rF2autocam is next to it, kept when the game already has it, otherwise the installer
says where to download it (PLUGIN_PAGE) and goes on with settings and graphics.
Files already there are kept as copies named .bak-YYYYMMDD-HHMM before being replaced.
It also sets two broadcast options in UserData\\player\\player.json, as Studio 397 advises
(docs.studio-397.com, "Broadcast Overlays"): the game keeps its pace behind the director's window.
And it installs the MDS graphics: the folder overlay-MDS goes to <rFactor 2>\\overlays\\MDS and is
chosen in UserData\\player\\overlays-config.json. Where the game looks for that folder is
DA VERIFICARE on a director PC (the guide says the overlays folder of the installation).
"""

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

STEAM = Path(r"C:\Program Files (x86)\Steam\steamapps\common\rFactor 2")
# Broadcast options in player.json: the game does not slow down or pause behind another window.
PLAYER_OPTIONS = {"Active Sleep Time": "-1", "Pause If Focus Lost": "false"}
DLL = "rF2autocam_x64.dll"
INI = "rF2autocam.ini"
FILES = {
    DLL: Path("Bin64") / "Plugins",
    INI: Path("UserData") / "player",
}
# Where the files are in the package: the author's DLL (only in a private package), our settings.
DLL_FOLDER = "plugin-rF2autocam"
INI_FOLDER = "impostazioni-camere"
# The release page of the author on the Studio 397 forum (2015): the download is linked there.
PLUGIN_PAGE = "https://forum.studio-397.com/index.php?threads/rfactor-2-automated-camera-plugin.49441/"


def running(image: str) -> bool:
    try:
        found = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {image}", "/NH"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # no flash from the panels
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return image.lower() in found.lower()


def _copy(source: Path, game: Path, name: str, stamp: str) -> list[str]:
    folder = game / FILES[name]
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    done = []
    if target.exists():
        backup = target.with_name(f"{name}.bak-{stamp}")
        shutil.copy2(target, backup)
        done.append(f"Copia di sicurezza: {backup}")
    shutil.copy2(source, target)
    done.append(f"Installato: {target}")
    return done


def package_files(package: Path) -> dict[str, Path | None]:
    """Where the DLL and the settings are in the package (None: not there). Also the old layout
    (both in plugin-rF2autocam), and a package folder given as the plugin folder itself."""
    if (package / DLL).is_file() or (package / INI).is_file():
        package = package.parent if package.name == DLL_FOLDER else package
    found: dict[str, Path | None] = {}
    for name, folders in ((DLL, (DLL_FOLDER,)), (INI, (INI_FOLDER, DLL_FOLDER))):
        found[name] = next((package / f / name for f in folders if (package / f / name).is_file()),
                           None)
    return found


def install(package: Path, game: Path, stamp: str) -> list[str]:
    """The settings always; the DLL from the package when it has it, else kept when the game has
    it, else the page where to download it."""
    files = package_files(package)
    done: list[str] = []
    if files[DLL] is not None:
        done += _copy(files[DLL], game, DLL, stamp)
    elif (game / FILES[DLL] / DLL).is_file():
        here = game / FILES[DLL] / DLL
        done.append(f"Plugin delle camere già installato: {here} (lasciato com'è).")
    else:
        done += [
            "ATTENZIONE: il plugin delle camere rF2autocam non è nel pacchetto (non è nostro).",
            f"  Scaricalo dalla pagina del suo autore: {PLUGIN_PAGE}",
            f"  e copia {DLL} in {game / FILES[DLL]}. Poi la regia lo accende da sola.",
        ]
    if files[INI] is not None:
        done += _copy(files[INI], game, INI, stamp)
    else:
        done.append(f"Mancano nel pacchetto le impostazioni delle camere ({INI_FOLDER}\\{INI}).")
    return done


def tune_player(game: Path, stamp: str) -> list[str]:
    """Set PLAYER_OPTIONS in player.json, changing only those values and keeping a dated copy."""
    path = game / "UserData" / "player" / "player.json"
    if not path.is_file():
        return ["player.json non c'è ancora: avvia il gioco una volta e rilancia l'installazione."]
    # Byte for byte: only ASCII values change, whatever the encoding of the rest.
    text = path.read_bytes().decode("latin-1")
    done, changed = [], text
    for name, value in PLAYER_OPTIONS.items():
        pattern = re.compile(rf'("{re.escape(name)}"\s*:\s*)(-?\d+|true|false)')
        found = pattern.findall(changed)
        if len(found) != 1:
            done.append(f"«{name}» non trovata in player.json: impostala a mano a {value}.")
            continue
        if found[0][1] != value:
            changed = pattern.sub(lambda m, v=value: m.group(1) + v, changed)
            done.append(f"player.json: «{name}» da {found[0][1]} a {value}")
    if changed != text:
        backup = path.with_name(f"player.json.bak-{stamp}")
        shutil.copy2(path, backup)
        path.write_bytes(changed.encode("latin-1"))
        done.insert(0, f"Copia di sicurezza: {backup}")
    elif not done:
        done.append("player.json era già a posto.")
    return done


OVERLAY = "MDS"


def install_graphics(source: Path, game: Path, stamp: str) -> list[str]:
    """The MDS look of rFactor 2's own broadcast graphics."""
    if not (source / "config.json").is_file():
        return [f"Grafiche MDS non trovate in {source}: saltate."]
    done = []
    target = game / "overlays" / OVERLAY
    if target.exists():
        backup = target.with_name(f"{OVERLAY}.bak-{stamp}")
        target.rename(backup)
        done.append(f"Copia di sicurezza: {backup}")
    shutil.copytree(source, target)
    done.append(f"Grafiche MDS installate: {target}")
    chooser = game / "UserData" / "player" / "overlays-config.json"
    settings: dict = {"customConfig": OVERLAY, "clients": []}
    if chooser.is_file():
        try:
            stored = json.loads(chooser.read_text("utf-8-sig"))
        except ValueError:
            stored = None
        if not isinstance(stored, dict):
            return [*done, f"{chooser} illeggibile: metti a mano \"customConfig\": \"{OVERLAY}\"."]
        if stored.get("customConfig") == OVERLAY:
            return [*done, "overlays-config.json sceglie già le grafiche MDS."]
        backup = chooser.with_name(f"overlays-config.json.bak-{stamp}")
        shutil.copy2(chooser, backup)
        done.append(f"Copia di sicurezza: {backup}")
        settings = {**stored, "customConfig": OVERLAY}
    chooser.parent.mkdir(parents=True, exist_ok=True)
    chooser.write_text(json.dumps(settings, indent=2) + "\n", "utf-8")
    done.append("overlays-config.json: grafiche MDS scelte.")
    return done


def main() -> None:
    package = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    if package.name == DLL_FOLDER:  # an old installa-plugin.bat passes the plugin folder
        package = package.parent
    print("Installazione del plugin delle camere rF2autocam.\n")
    while True:
        answer = input(f"Cartella di rFactor 2 [{STEAM}]: ").strip().strip('"')
        game = Path(answer) if answer else STEAM
        if (game / "Bin64").is_dir():
            break
        print("  Qui non c'è rFactor 2 (manca la cartella Bin64): controlla il percorso.")
    if running("rFactor2 Dedicated.exe"):
        print("\nQui gira il server di gioco: la regia va su un altro PC. Nulla è cambiato.")
        return
    if running("rFactor2.exe"):
        print("\nrFactor 2 è aperto: chiudilo e rilancia l'installazione.")
        return
    stamp = time.strftime("%Y%m%d-%H%M")
    lines = install(package, game, stamp) + tune_player(game, stamp)
    lines += install_graphics(package / "overlay-MDS", game, stamp)
    for line in lines:
        print(line)
    print("\nFatto. Ora:")
    print("- nelle opzioni del gioco porta la durata del replay istantaneo al massimo;")
    print("- limita i fotogrammi del gioco a quelli della diretta (Max Framerate, es. 60);")
    print("- il plugin lo accende la regia quando avvia il gioco, e lo spegne alla chiusura.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nAnnullato: nulla è stato cambiato.")
    except OSError as exc:
        print(f"\nErrore: {exc}.")
        print("Se la cartella è protetta: tasto destro > Esegui come amministratore.")
    input("\nPremi Invio per chiudere.")
