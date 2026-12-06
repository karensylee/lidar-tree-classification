import numpy as np
import pytest

from oahu_lidar.canopy import method

MCFG = {"max_hag_m": 60, "min_ground_per_m2": 0.25, "multi_min": 0.3, "spread_min": 1.0,
        "ndvi_min": 0.2, "ndvi_calibration": {"bounds": [-0.15, 0.25], "fallback": 0.0, "min_cells": 50}, "roof_min_m2": 10, "min_patch_m2": 2.0, "keep_small_if_taller_m": 5.0,
        "fill_hole_m2": 2.0, "roof_buffer_m": 1.0, "thin_halfwidth_m": 1.0, "thin_elongation": 4.0,
        "cover_min": 0.5}
H = [2.0, 3.0]


def _scene(seed=0):
    """40 x 40 m: roof (x 5-15, y 5-15, 6 m), tree on open ground (r 4 m at 28,28, 10 m tall) and a tree
    overhanging the roof's east edge (r 3 m at 15,10, 9 m), pole at 30,8 (8 m), hedge 1.5 m (x 20-30, y 34-35)."""
    rng = np.random.default_rng(seed)
    n = 40 * 40 * 14
    x, y = rng.uniform(0, 40, n), rng.uniform(0, 40, n)
    z = np.zeros(n)
    cls = np.full(n, 2)
    rn, nr = np.ones(n, int), np.ones(n, int)
    roof = (x >= 5) & (x < 15) & (y >= 5) & (y < 15)
    z[roof], cls[roof] = 6.0, 1
    pts = {"x": [], "y": [], "z": [], "classification": [], "return_number": [], "number_of_returns": []}

    def add(xx, yy, zz, c, r, k):
        for key, v in zip(pts, (xx, yy, zz, c, r, k)):
            pts[key].append(np.atleast_1d(v))

    for cx, cy, rad, top in [(28, 28, 4, 10.0), (15, 10, 3, 9.0)]:
        inside = (x - cx) ** 2 + (y - cy) ** 2 < rad ** 2
        d = np.sqrt((x[inside] - cx) ** 2 + (y[inside] - cy) ** 2)
        top_z = top - 2 * (d / rad) ** 2 + rng.normal(0, 0.3, inside.sum())
        mid_z = top_z - rng.uniform(1.5, 4, inside.sum())
        base = z[inside]
        m = inside.sum()
        add(x[inside], y[inside], top_z, np.ones(m), np.ones(m), np.full(m, 3))
        add(x[inside], y[inside], mid_z, np.ones(m), np.full(m, 2), np.full(m, 3))
        add(x[inside], y[inside], base, np.where(base > 0, 1, 2), np.full(m, 3), np.full(m, 3))
        x, y, z, cls, rn, nr = (a[~inside] for a in (x, y, z, cls, rn, nr))
    pole = (np.abs(x - 30) < 0.25) & (np.abs(y - 8) < 0.25)
    z[pole], cls[pole] = 8.0, 1
    hedge = (x >= 20) & (x < 30) & (y >= 34) & (y < 35)
    z[hedge], cls[hedge] = 1.5, 1
    # two utility wires 0.4 m apart at 7 and 8.5 m along y = 20-20.4, pulses also reach the ground
    # about 15% of pulses in the wire strip hit a wire first, then reach the ground
    wire = (np.abs(y - 20.2) < 0.3) & (x > 0.5) & (x < 39.5) & (rng.random(len(x)) < 0.15)
    m = wire.sum()
    add(x[wire], y[wire], np.where(rng.random(m) < 0.5, 7.0, 8.5), np.ones(m), np.ones(m), np.full(m, 2))
    rn[wire], nr[wire] = 2, 2
    add(x, y, z, cls, rn, nr)
    out = {k: np.concatenate(v) for k, v in pts.items()}
    out["classification"] = out["classification"].astype(int)
    out["withheld"] = np.zeros(len(out["x"]), bool)
    return out


def _ndvi(grid):
    cx, cy = grid.centers()
    v = np.full(cx.shape, 0.05, np.float32)
    for x0, y0, r in [(28, 28, 4), (15, 10, 3)]:
        v[(cx - x0) ** 2 + (cy - y0) ** 2 < r ** 2] = 0.6
    v[(cx >= 20) & (cx < 30) & (cy >= 34) & (cy < 35)] = 0.5
    return v


@pytest.fixture(scope="module")
def result():
    grid = method.Grid.from_bounds((0, 0, 40, 40), 0.5)
    s = method.surfaces(grid, _scene(), MCFG, ground_classes=[2], exclude=[7, 18], h_list=H)
    roof = np.zeros((grid.ny, grid.nx), bool)
    cx, cy = grid.centers()
    roof[(cx >= 5) & (cx < 15) & (cy >= 5) & (cy < 15)] = True
    masks, ev = method.canopy_masks(s, MCFG, H, grid.cell, _ndvi(grid), roof)
    return grid, s, masks, ev


def _at(grid, arr, x, y):
    r, c, _ = grid.index(np.array([x]), np.array([y]))
    return arr[r[0], c[0]]


def test_trees_are_canopy(result):
    grid, _, masks, _ = result
    for h in H:
        assert _at(grid, masks[h], 28, 28)
        assert _at(grid, masks[h], 16.5, 10)      # overhanging part, outside the roof
        assert _at(grid, masks[h], 14, 10)        # overhanging part, above the roof


def test_non_canopy(result):
    grid, _, masks, _ = result
    for h in H:
        assert not _at(grid, masks[h], 10, 20.2)  # utility wires
        assert not _at(grid, masks[h], 8, 8)      # roof
        assert not _at(grid, masks[h], 30, 8)     # pole
        assert not _at(grid, masks[h], 25, 34.5)  # hedge below threshold
        assert not _at(grid, masks[h], 2, 38)     # open ground


def test_chm_heights(result):
    grid, s, _, _ = result
    assert 9 < _at(grid, s["chm"], 28, 28) < 11
    assert abs(_at(grid, s["chm"], 8, 8) - 6) < 0.01


def test_tree_area(result):
    grid, _, masks, _ = result
    area = masks[2.0].sum() * grid.cell ** 2
    expected = np.pi * 4 ** 2 + np.pi * 3 ** 2
    assert 0.8 * expected < area < 1.15 * expected


def test_pack_roundtrip(result):
    _, _, masks, _ = result
    packed = method.pack(masks, H)
    for h in H:
        assert (method.unpack(packed, H, h) == masks[h]).all()


def test_window_clip():
    grid = method.Grid.from_bounds((0, 0, 40, 40), 0.5)
    rs, cs = grid.window((10, 10, 30, 30))
    assert (rs.stop - rs.start, cs.stop - cs.start) == (40, 40)


def test_thin_pulses():
    rng = np.random.default_rng(1)
    n = 100_000
    pts = {"return_number": np.ones(n, int), "gps_time": np.arange(n) * 1e-5, "point_source_id": np.zeros(n, int),
           "x": rng.uniform(0, 100, n)}
    out, before, after = method.thin_pulses(pts, 1.6, 100 * 100, seed=0)
    assert abs(before - 10) < 1e-9
    assert abs(after - 1.6) < 0.1


def test_wires_removed_without_imagery():
    grid = method.Grid.from_bounds((0, 0, 40, 40), 0.5)
    s = method.surfaces(grid, _scene(), MCFG, ground_classes=[2], exclude=[7, 18], h_list=H)
    masks, _ = method.canopy_masks(s, MCFG, H, grid.cell, None, None)
    for h in H:
        assert not _at(grid, masks[h], 10, 20.2)
        assert not _at(grid, masks[h], 36, 20.2)
        assert _at(grid, masks[h], 28, 28)


def test_ndvi_calibration_separates_trees_and_roofs(result):
    grid, s, _, _ = result
    roof = np.zeros((grid.ny, grid.nx), bool)
    cx, cy = grid.centers()
    roof[(cx >= 5) & (cx < 15) & (cy >= 5) & (cy < 15)] = True
    th, info = method.calibrate_ndvi(s, _ndvi(grid), roof, MCFG)
    assert info["method"] == "youden"
    assert 0.05 < th <= 0.6


def test_height_rule_for_bridge():
    grid = method.Grid.from_bounds((0, 0, 40, 40), 1.0)
    s = method.surfaces(grid, _scene(), MCFG, ground_classes=[2], exclude=[7, 18], h_list=H)
    roof = np.zeros((grid.ny, grid.nx), bool)
    cx, cy = grid.centers()
    roof[(cx >= 5) & (cx < 15) & (cy >= 5) & (cy < 15)] = True
    masks, _ = method.canopy_masks(s, MCFG, H, grid.cell, None, roof, evidence="height")
    for h in H:
        assert _at(grid, masks[h], 28, 28)
        assert not _at(grid, masks[h], 8, 8)      # roof
        assert not _at(grid, masks[h], 10, 20.2)  # wire fails first-return cover


def test_stratified_estimator():
    import pandas as pd
    from oahu_lidar.canopy import accuracy
    df = pd.DataFrame({"key": ["a"] * 4 + ["b"] * 4, "y": [1, 1, 1, 0, 0, 0, 0, 1]})
    W = pd.Series({"a": 0.2, "b": 0.8})
    est, se = accuracy._est(df, W, df["y"] == 1)
    assert abs(est - (0.2 * 0.75 + 0.8 * 0.25)) < 1e-12
    expected = (0.2 ** 2 * df[df.key == "a"].y.var(ddof=1) / 4 + 0.8 ** 2 * df[df.key == "b"].y.var(ddof=1) / 4) ** 0.5
    assert abs(se - expected) < 1e-12
