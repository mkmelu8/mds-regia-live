"""rFactor 2 set up for the broadcast: only the chosen values change, copies are kept, and the
old values come back (with the camera plugin off) once the game is closed."""

import json

from regia_live import gioco

INI = (
    "//[[gMa1.002f (c)2016    ]] [[            ]]\r\n[COMPONENTS]\r\n"
    "LanguagesFile=ITALIANO \xe8.DIC\r\n"
    "VideoResW=2560\r\nVideoResH=1440\r\nVideoRefreshRate=60\r\nWindowedMode=0\r\nBorderless=1\r\n"
    "CustomVidRes=(0, 0)\r\n"
)
PLAYER = (
    '{\r\n  "Graphic Options":{\r\n    "Max Visible Vehicles":12,\r\n'
    '    "Max Visible Vehicles#":"How many cars to draw",\r\n'
    '    "Extra Visible Vehicles":105\r\n  }\r\n}\r\n'
)
PLUGINS_WITH = (
    '{\r\n  "DAMPlugin.dll":{\r\n    " Enabled":1\r\n  },\r\n'
    '  "rF2autocam_x64.dll":{\r\n    " Enabled":0\r\n  }\r\n}\r\n'
)
PLUGINS_WITHOUT = '{\r\n  "DAMPlugin.dll":{\r\n    " Enabled":1\r\n  }\r\n}\r\n'
WANTED = gioco.settings(1920, 1080, 20)


def setup(tmp_path, plugins=PLUGINS_WITH):
    game, data = tmp_path / "rF2", tmp_path / "data"
    (game / "UserData" / "player").mkdir(parents=True)
    data.mkdir()
    files = {
        "ini": game / gioco.INI,
        "player": game / gioco.PLAYER,
        "plugins": game / gioco.PLUGINS,
    }
    files["ini"].write_bytes(INI.encode("latin-1"))
    files["player"].write_bytes(PLAYER.encode("latin-1"))
    files["plugins"].write_bytes(plugins.encode("latin-1"))
    return game, data, files


def text(path):
    return path.read_bytes().decode("latin-1")


def test_the_game_is_set_for_the_broadcast_and_copies_are_kept(tmp_path):
    game, data, files = setup(tmp_path)
    note = gioco.prepare(game, data, WANTED, "20261218-1200")
    assert "impostato per la diretta" in note and "Non cambiato" not in note
    assert text(files["ini"]) == (
        INI.replace("VideoResW=2560", "VideoResW=1920").replace("VideoResH=1440", "VideoResH=1080")
        .replace("WindowedMode=0", "WindowedMode=1").replace("Borderless=1", "Borderless=0")
        .replace("CustomVidRes=(0, 0)", "CustomVidRes=(1920, 1080)")
    )
    assert '"Max Visible Vehicles":20,' in text(files["player"])
    assert '"Extra Visible Vehicles":105' in text(files["player"])
    assert text(files["plugins"]) == PLUGINS_WITH.replace('" Enabled":0', '" Enabled":1')
    for path in files.values():
        copy = path.with_name(f"{path.name}.bak-20261218-1200")
        assert copy.is_file() and copy.read_bytes() != path.read_bytes()
    assert "già a posto" in gioco.prepare(game, data, WANTED, "20261218-1201")


def test_closing_the_game_puts_back_the_old_values_and_switches_the_plugin_off(tmp_path):
    game, data, files = setup(tmp_path, PLUGINS_WITH.replace('" Enabled":0', '" Enabled":1'))
    gioco.prepare(game, data, WANTED, "s1")
    gioco.prepare(game, data, WANTED, "s2")  # a second regia session keeps the first old values
    # the game rewrites its files when it quits: other values it changed stay as it left them
    quit_ini = text(files["ini"]).replace("VideoRefreshRate=60", "VideoRefreshRate=144")
    files["ini"].write_bytes(quit_ini.encode("latin-1"))
    assert "plugin della camera spento" in gioco.put_back(data)
    assert text(files["ini"]) == INI.replace("VideoRefreshRate=60", "VideoRefreshRate=144")
    assert text(files["player"]) == PLAYER
    assert text(files["plugins"]) == PLUGINS_WITH  # off, even though it was on before
    assert gioco.pending(data) is None


def test_a_missing_plugin_entry_is_added_on_and_put_back_off(tmp_path):
    game, data, files = setup(tmp_path, PLUGINS_WITHOUT)
    gioco.prepare(game, data, WANTED, "s1")
    after = json.loads(text(files["plugins"]))
    assert after["rF2autocam_x64.dll"] == {" Enabled": 1}
    assert after["DAMPlugin.dll"] == {" Enabled": 1}
    gioco.put_back(data)
    assert json.loads(text(files["plugins"]))["rF2autocam_x64.dll"] == {" Enabled": 0}


def test_unclear_or_missing_files_are_not_touched(tmp_path):
    game, data, files = setup(tmp_path)
    files["ini"].write_bytes(b"WindowedMode=0\r\nWindowedMode=1\r\n")
    files["player"].unlink()
    note = gioco.prepare(game, data, WANTED, "s1")
    assert "Non cambiato" in note and "WindowedMode" in note and "player.JSON" in note
    assert files["ini"].read_bytes() == b"WindowedMode=0\r\nWindowedMode=1\r\n"
    assert '" Enabled":1' in text(files["plugins"].parent / "CustomPluginVariables.JSON")


def test_the_record_of_the_first_regia_versions_is_still_put_back(tmp_path):
    game, data, files = setup(tmp_path)
    files["ini"].write_bytes(INI.replace("WindowedMode=0", "WindowedMode=1").encode("latin-1"))
    old_record = {"ini": str(files["ini"]), "WindowedMode": "0"}
    (data / gioco.RECORD).write_text(json.dumps(old_record), "utf-8")
    gioco.put_back(data)
    assert text(files["ini"]) == INI
