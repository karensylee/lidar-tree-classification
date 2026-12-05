import laspy
import numpy as np
import pytest

from oahu_lidar import qc
from oahu_lidar.checkpoint import class_label

QC = {"density_cell_m": 5.0, "ground_cell_m": 1.0, "canopy_height_m": 2.0, "exclude_classes": [7, 9, 18],
      "ql_thresholds": {"QL1": 8, "QL2": 2}}


def test_gps_to_dates_adjusted_and_week():
    t = np.array([357694121.5, 357780521.5])  # adjusted standard GPS time, two consecutive days
    assert qc.gps_to_dates(t, "STANDARD") == ["2023-01-14", "2023-01-15"]
    assert qc.gps_to_dates(t, "WEEK_TIME") == ["2023-01-14", "2023-01-15"]   # value range overrides flag
    assert qc.gps_to_dates(np.array([1000.0, 2000.0]), "WEEK_TIME") == []
    assert qc.gps_to_dates(np.zeros(5), "STANDARD") == []


def test_class_label_versions():
    assert class_label(17, "1.4") == "17 bridge deck"
    assert class_label(17, "1.2") == "17 user-defined (LAS 1.2)"
    assert class_label(5, "1.2") == "5 high veg"


@pytest.fixture
def synthetic_tile(tmp_path):
    rng = np.random.default_rng(0)
    n_ground, n_canopy = 50 * 50 * 4, 25 * 50 * 8     # 50 x 50 m tile; canopy over the west half
    x = np.concatenate([rng.uniform(0, 50, n_ground), rng.uniform(0, 25, n_canopy)])
    y = np.concatenate([rng.uniform(0, 50, n_ground), rng.uniform(0, 50, n_canopy)])
    z = np.concatenate([np.full(n_ground, 100.0), 100 + rng.uniform(10, 15, n_canopy)])
    cls = np.concatenate([np.full(n_ground, 2), np.full(n_canopy, 1)]).astype(np.uint8)
    rn = np.concatenate([np.full(n_ground, 2), np.ones(n_canopy)]).astype(np.uint8)
    nr = np.full(len(x), 2, np.uint8)
    hdr = laspy.LasHeader(point_format=6, version="1.4")
    hdr.scales, hdr.offsets = np.array([0.01] * 3), np.array([0.0, 0.0, 0.0])
    hdr.global_encoding.gps_time_type = laspy.header.GpsTimeType.STANDARD
    las = laspy.LasData(hdr)
    las.x, las.y, las.z = x, y, z
    las.classification, las.return_number, las.number_of_returns = cls, rn, nr
    las.gps_time = np.full(len(x), 357694121.5)
    las.intensity = np.full(len(x), 1000, np.uint16)
    path = tmp_path / "t.laz"
    las.write(path)
    return path


def test_tile_stats(synthetic_tile):
    row, first_d, chm = qc.tile_stats(synthetic_tile, QC, "wu")
    assert row["points"] == 50 * 50 * 4 + 25 * 50 * 8
    assert row["canopy_cover"] == pytest.approx(1.0)          # all first returns are canopy points
    assert 10 <= row["chm_p95"] <= 15
    assert row["dates"] == '["2023-01-14"]'
    assert row["ground_void_frac"] == pytest.approx(0.0)
    assert len(first_d) > 0 and len(chm) > 0


def test_canopy_gate(tmp_path):
    from oahu_lidar.checkpoint import canopy_gate_open
    (tmp_path / "config").mkdir()
    cfg = tmp_path / "config" / "canopy.yaml"
    cfg.write_text("gate:\n  decision_file: config/canopy_decision.yaml\n")
    assert not canopy_gate_open(cfg)[0]
    dec = tmp_path / "config" / "canopy_decision.yaml"
    dec.write_text("approved: true\nh_min: null\n")
    assert not canopy_gate_open(cfg)[0]
    dec.write_text("approved: true\nh_min: 3.0\n")
    assert canopy_gate_open(cfg)[0]
