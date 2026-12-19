"""The regia's panels written into OBS's settings: existing docks kept, a copy made, OBS's own
escaping respected, nothing touched when the file cannot be understood."""

import json

from regia_live import obs

WANTED = obs.docks(8097)
# as OBS writes it: the JSON's own backslash doubled by the ini escaping
MINE = r'[{"title": "Caff\\u00e8", "url": "https://example.test/", "uuid": "abc"}]'
INI = (
    "[General]\r\nName=x\r\n\r\n[BasicWindow]\r\nDockState=AAAA\r\n"
    f"ExtraBrowserDocks={MINE}\r\n"
)


def read_docks(path):
    text = path.read_bytes().decode("utf-8-sig")
    line = next(x for x in text.splitlines() if x.startswith("ExtraBrowserDocks="))
    return json.loads(line.split("=", 1)[1].replace("\\\\", "\\"))


def test_the_panels_are_added_next_to_the_existing_ones(tmp_path):
    path = tmp_path / "user.ini"
    path.write_bytes(b"\xef\xbb\xbf" + INI.encode())
    assert "aggiunti" in obs.add_docks(path, WANTED, "s1")
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"DockState=AAAA\r\n" in raw
    found = read_docks(path)
    assert found[0] == {"title": "Caffè", "url": "https://example.test/", "uuid": "abc"}
    assert [d["url"] for d in found[1:]] == [url for _, url in WANTED]
    assert all(len(d["uuid"]) == 32 for d in found[1:])
    assert (tmp_path / "user.ini.bak-s1").read_bytes() == b"\xef\xbb\xbf" + INI.encode()
    assert "già" in obs.add_docks(path, WANTED, "s2")
    assert not (tmp_path / "user.ini.bak-s2").exists()


def test_a_file_without_docks_gets_the_section(tmp_path):
    path = tmp_path / "user.ini"
    path.write_bytes(b"[General]\r\nName=x\r\n")
    obs.add_docks(path, WANTED, "s1")
    assert len(read_docks(path)) == 3


def test_docks_it_cannot_read_are_left_alone(tmp_path):
    path = tmp_path / "user.ini"
    broken = b"[BasicWindow]\r\nExtraBrowserDocks=[{broken\r\n"
    path.write_bytes(broken)
    assert "non aggiunti" in obs.add_docks(path, WANTED, "s1")
    assert path.read_bytes() == broken


def test_the_settings_file_follows_the_obs_version(tmp_path):
    (tmp_path / "global.ini").write_text(f"[General]\nLastVersion={30 << 24}\n")
    (tmp_path / "user.ini").write_text("")
    assert obs.settings_file(tmp_path).name == "global.ini"
    (tmp_path / "global.ini").write_text(f"[General]\nLastVersion={(32 << 24) | (1 << 16)}\n")
    assert obs.settings_file(tmp_path).name == "user.ini"
