"""精度数据处理工具测试。"""

from datetime import datetime, timedelta

import pytest

from tempmon.accuracy import analyze, load_csv, main, select
from tempmon.gui import export_csv


@pytest.fixture
def log(tmp_path):
    t0 = datetime(2026, 11, 20, 10, 0, 0)
    rows = []
    for k in range(100):
        temps = [0.02 + (0.01 if k % 2 else -0.01), -0.05, 0.31, None] + [0.0] * 4
        rows.append((t0 + timedelta(seconds=k), temps, ["正常"] * 8))
    p = tmp_path / "ice.csv"
    export_csv(str(p), rows)
    return p


def test_load_and_select(log):
    rows = load_csv(str(log))
    assert len(rows) == 100 and rows[0][1][3] is None
    assert len(select(rows, last_s=9)) == 10
    assert len(select(rows, start=datetime(2026, 11, 20, 10, 1, 0))) == 40


def test_analyze_against_ice_point(log):
    stats = {s.ch: s for s in analyze(load_csv(str(log)), ref=0.0, limit=0.3)}
    assert 4 not in stats                                   # 全是故障值的通道不统计
    assert stats[1].mean == pytest.approx(0.02) and stats[1].std == pytest.approx(0.01005, abs=1e-4)
    assert stats[1].passed and stats[2].passed
    assert stats[3].err_mean == pytest.approx(0.31) and not stats[3].passed
    # 参考不确定度计入判定
    s2 = {s.ch: s for s in analyze(load_csv(str(log)), ref=0.0, ref_unc=0.26, limit=0.3)}
    assert not s2[2].passed and s2[1].passed


def test_cli(log, capsys):
    main([str(log), "--ref", "0", "--last", "60", "--limit", "0.3"])
    out = capsys.readouterr().out
    assert "共 61 条记录" in out and "不合格" in out and "通道间一致性" in out


def test_cli_default_limit_is_ds18b20_spec(log, capsys):
    """默认允差 ±0.5 °C（DS18B20 手册 -10~85 °C）：CH3 偏 0.31 °C 判为合格。"""
    main([str(log), "--ref", "0", "--last", "60"])
    out = capsys.readouterr().out
    assert "允差 ±0.50 °C" in out and "不合格" not in out
