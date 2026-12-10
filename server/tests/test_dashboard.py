import json
import re
from pathlib import Path

from bwr_server.demo import build_demo


def test_demo_dashboard_renders_from_sample_data(tmp_path):
    out = tmp_path / "demo"
    build_demo(out)
    html = (out / "index.html").read_text(encoding="utf-8")
    for element_id in (
        "panel-pressure",
        "panel-tendency",
        "panel-timeline",
        "panel-direction",
        "panel-ring",
        "attribution",
    ):
        assert f'id="{element_id}"' in html
    assert "Pressure" in html
    assert "dP/dt" in html
    assert "Recordings" in html
    assert "Direction" in html
    assert "Open-Meteo.com" in html
    assert "CC BY 4.0" in html
    assert "non-commercial" in html
    match = re.search(r'data-audio="([^"]+)"', html)
    assert match, "timeline needs a marker that points at an audio file"
    assert (out / match.group(1)).is_file()
    assert 'data-azimuth="' in html
    data = json.loads((out / "data.json").read_text(encoding="utf-8"))
    for key in ("pressure", "tendency", "clips", "events", "ring", "attribution"):
        assert key in data
    assert data["pressure"]["t"]
    assert data["tendency"]["bme_1h"]
    assert any(not clip["flagged"] for clip in data["clips"])
    assert any(clip["flagged"] for clip in data["clips"])
    assert data["arrows"], "the sample burst should produce a direction arrow"
    # Vendor files are copied so the page works with no network.
    assert (out / "vendor" / "uPlot.iife.min.js").is_file()
    assert (out / "vendor" / "uPlot.min.css").is_file()
