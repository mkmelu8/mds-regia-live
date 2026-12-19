"""The plugin installer: files in place, old ones kept as dated copies."""

import json

from regia_live.plugin import install


def test_install_keeps_a_copy_of_what_was_there(tmp_path):
    source, game = tmp_path / "pkg", tmp_path / "rF2"
    (source / "plugin-rF2autocam").mkdir(parents=True)
    (source / "impostazioni-camere").mkdir()
    (source / "plugin-rF2autocam" / "rF2autocam_x64.dll").write_bytes(b"new dll")
    (source / "impostazioni-camere" / "rF2autocam.ini").write_text("[AUTOCAM]\nlowinc=40000\n")
    (game / "Bin64" / "Plugins").mkdir(parents=True)
    old_ini = game / "UserData" / "player" / "rF2autocam.ini"
    old_ini.parent.mkdir(parents=True)
    old_ini.write_text("old settings")

    lines = install(source, game, "20261218-0900")

    assert (game / "Bin64" / "Plugins" / "rF2autocam_x64.dll").read_bytes() == b"new dll"
    assert "lowinc=40000" in old_ini.read_text()
    assert (old_ini.parent / "rF2autocam.ini.bak-20261218-0900").read_text() == "old settings"
    assert sum("Copia di sicurezza" in line for line in lines) == 1


def test_public_package_without_the_dll_says_where_to_get_it(tmp_path):
    from regia_live.plugin import PLUGIN_PAGE

    source, game = tmp_path / "pkg", tmp_path / "rF2"
    (source / "impostazioni-camere").mkdir(parents=True)
    (source / "impostazioni-camere" / "rF2autocam.ini").write_text("[AUTOCAM]\nlowinc=40000\n")

    lines = install(source, game, "20261219-1200")

    assert not (game / "Bin64" / "Plugins" / "rF2autocam_x64.dll").exists()
    assert any(PLUGIN_PAGE in line for line in lines)
    assert "lowinc=40000" in (game / "UserData" / "player" / "rF2autocam.ini").read_text()


def test_dll_already_in_the_game_is_kept(tmp_path):
    source, game = tmp_path / "pkg", tmp_path / "rF2"
    (source / "impostazioni-camere").mkdir(parents=True)
    (source / "impostazioni-camere" / "rF2autocam.ini").write_text("[AUTOCAM]\n")
    dll = game / "Bin64" / "Plugins" / "rF2autocam_x64.dll"
    dll.parent.mkdir(parents=True)
    dll.write_bytes(b"theirs")

    lines = install(source, game, "x")

    assert dll.read_bytes() == b"theirs"
    assert any("già installato" in line for line in lines)
    assert not (dll.parent / "rF2autocam_x64.dll.bak-x").exists()


def test_old_layout_and_plugin_folder_argument_still_work(tmp_path):
    source, game = tmp_path / "pkg", tmp_path / "rF2"
    plugin = source / "plugin-rF2autocam"
    plugin.mkdir(parents=True)
    (plugin / "rF2autocam_x64.dll").write_bytes(b"dll")
    (plugin / "rF2autocam.ini").write_text("old layout")

    install(plugin, game, "x")

    assert (game / "Bin64" / "Plugins" / "rF2autocam_x64.dll").read_bytes() == b"dll"
    assert (game / "UserData" / "player" / "rF2autocam.ini").read_text() == "old layout"


def test_player_json_gets_the_broadcast_options_and_nothing_else(tmp_path):
    from regia_live.plugin import tune_player

    player = tmp_path / "UserData" / "player" / "player.json"
    player.parent.mkdir(parents=True)
    original = (
        '{\n  "Game Options":{\n    "Active Sleep Time":0,\n'
        '    "Active Sleep Time#":"ms to sleep (-1 to disable)",\n'
        '    "Pause If Focus Lost":true,\n    "Pause If Focus Lost#":"pause",\n'
        '    "Max Framerate":0\n  }\n}\n'
    )
    player.write_text(original)

    lines = tune_player(tmp_path, "20261218-0900")

    text = player.read_text()
    assert '"Active Sleep Time":-1,' in text and '"Pause If Focus Lost":false,' in text
    assert (
        '"Max Framerate":0' in text and '"Active Sleep Time#":"ms to sleep (-1 to disable)"' in text
    )
    assert (player.parent / "player.json.bak-20261218-0900").read_text() == original
    assert len(lines) == 3
    assert tune_player(tmp_path, "later") == ["player.json era già a posto."]
    assert not (player.parent / "player.json.bak-later").exists()


def test_player_json_bytes_outside_the_values_are_kept(tmp_path):
    from regia_live.plugin import tune_player

    player = tmp_path / "UserData" / "player" / "player.json"
    player.parent.mkdir(parents=True)
    raw = '{"Player Name":"Niccol\u00f2 \u00c0ccento","Active Sleep Time":0}'.encode("cp1252")
    player.write_bytes(raw)
    tune_player(tmp_path, "x")
    assert player.read_bytes() == raw.replace(b'Time":0', b'Time":-1')


def test_mds_graphics_are_installed_and_chosen_keeping_copies(tmp_path):
    from regia_live.plugin import install_graphics

    source, game = tmp_path / "overlay-MDS", tmp_path / "rF2"
    (source / "images").mkdir(parents=True)
    (source / "config.json").write_text('{"seriesName": "MDS"}', "utf-8")
    (source / "images" / "logo-mds.png").write_bytes(b"png")
    chooser = game / "UserData" / "player" / "overlays-config.json"
    chooser.parent.mkdir(parents=True)
    chooser.write_text('{"customConfig": "default", "clients": ["http://altro:5397"]}', "utf-8")
    old = game / "overlays" / "MDS"
    old.mkdir(parents=True)
    (old / "config.json").write_text("vecchio", "utf-8")

    install_graphics(source, game, "s1")
    assert (game / "overlays" / "MDS" / "images" / "logo-mds.png").read_bytes() == b"png"
    assert (game / "overlays" / "MDS.bak-s1" / "config.json").read_text("utf-8") == "vecchio"
    chosen = json.loads(chooser.read_text("utf-8"))
    assert chosen == {"customConfig": "MDS", "clients": ["http://altro:5397"]}
    assert "default" in chooser.with_name("overlays-config.json.bak-s1").read_text("utf-8")
    assert "già" in install_graphics(source, game, "s2")[-1]
