"""Where the panels and the game go on the screen."""

import json

from regia_live.desktop import default_layout, game_rect, load_layout

AREA = (0, 0, 1920, 1032)


def test_columns_on_the_sides_and_the_band_below():
    layout = default_layout(AREA)
    mark, drivers, band = layout["mark"], layout["piloti"], layout["comandi"]
    assert mark[0] == 0 and drivers[0] + drivers[2] == 1920
    assert band[1] == mark[3] and band[1] + band[3] == 1032 and band[2] == 1920


def test_the_game_fills_the_middle_in_16_9():
    layout = default_layout(AREA)
    x, y, w, h = game_rect(layout, AREA)
    assert x >= layout["mark"][2] and x + w <= layout["piloti"][0]
    assert y + h <= layout["comandi"][1]
    assert abs(w / h - 16 / 9) < 0.01 and w > 1000


def test_panels_moved_away_leave_the_whole_screen_to_the_game():
    layout = default_layout(AREA)
    layout["piloti"] = (200, 0, 300, 700)  # dragged over the marks
    assert game_rect(layout, AREA)[2] > 1700


def test_the_saved_layout_is_used_and_bad_entries_ignored(tmp_path):
    path = tmp_path / "layout.json"
    path.write_text(json.dumps({"piloti": [1500, 40, 420, 600], "mark": [0, 0, 10, 10]}))
    layout = load_layout(path, AREA)
    assert layout["piloti"] == (1500, 40, 420, 600)
    assert layout["mark"] == default_layout(AREA)["mark"]
    path.write_text("non è json")
    assert load_layout(path, AREA) == default_layout(AREA)
