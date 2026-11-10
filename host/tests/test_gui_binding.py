"""界面端到端测试：真实的 MainWindow（离屏渲染）+ 通信线程 + TCP 模拟器，操作"探头绑定"页。

覆盖：扫描结果显示、绑定、换工位、替换（确认框）、解绑、清除全部、逐个插入向导（含一次插两个时拒绝绑定）、
手捂升温高亮、卡片显示故障原因。对话框用 monkeypatch 自动回答"是"。
"""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from tempmon import binding_page  # noqa: E402
from tempmon import regmap as rm  # noqa: E402
from tempmon.gui import MainWindow  # noqa: E402
from tempmon.simulator import Simulator  # noqa: E402
from tempmon.slave_model import ProbeSim, SlaveModel, make_rom  # noqa: E402

app = QApplication.instance() or QApplication([])


def wait(cond, timeout=8.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


@pytest.fixture
def ui(monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(binding_page, "WIZARD_SCAN_MS", 300)
    probes = [ProbeSim(make_rom(3000 + i), base=20.0 + i, amplitude=0, noise=0) for i in range(10)]
    model = SlaveModel(slave_addr=1, probes=probes, bind_all=False)
    sim = Simulator(model, period_s=0.1)
    sim.start_patrol()
    port = sim.start_tcp("127.0.0.1", 0)
    w = MainWindow()
    w.timer.setInterval(100)
    w.rb_tcp.setChecked(True)
    w.sp_tcp.setValue(port)
    w._toggle_connect()
    assert wait(lambda: w.is_connected)
    assert wait(lambda: w.binding.snap is not None and len(w.binding.snap.scanned) == 10)
    yield w, model
    w.close()
    sim.stop()


def test_scan_table_and_bind_move_unbind(ui):
    w, model = ui
    page = w.binding
    assert page.tbl_scan.rowCount() == 10
    shown = {page.tbl_scan.item(r, 0).text() for r in range(10)}
    assert shown == {rm.rom_text(p.rom) for p in model.probes}

    rom = model.probes[3].rom
    page._bind(rom, 2)                                       # 探头 4 → 工位 3
    assert wait(lambda: model.bindings[2] == rom and w.cards[2].state.text() == "正常")
    assert wait(lambda: w.cards[2].temp.text().strip() == "23.00 °C")
    assert wait(lambda: page.tbl_st.item(2, 0).text() == rm.rom_text(rom))

    page._bind(rom, 5)                                       # 换到工位 6：原工位 3 自动解绑
    assert wait(lambda: model.bindings[5] == rom and model.bindings[2] is None)
    assert wait(lambda: w.cards[2].state.text() == "未绑定")

    other = model.probes[7].rom
    page._bind(other, 5)                                     # 工位 6 已有探头：确认后替换
    assert wait(lambda: model.bindings[5] == other and rom not in model.bindings)

    page._unbind(5)
    assert wait(lambda: model.bindings == [None] * 8)


def test_clear_all(ui):
    w, model = ui
    for i in range(3):
        w.binding._bind(model.probes[i].rom, i)
        assert wait(lambda i=i: model.bindings[i] == model.probes[i].rom)
    w.binding._clear()
    assert wait(lambda: model.bindings == [None] * 8 and w.binding.bindings == [None] * 8)


def test_fault_reason_on_card(ui):
    w, model = ui
    w.binding._bind(model.probes[0].rom, 0)
    assert wait(lambda: w.cards[0].state.text() == "正常")
    model.probes[0].present = False
    assert wait(lambda: "探头无应答" in w.cards[0].detail.text())          # 第 1 次失败即显示原因
    assert wait(lambda: w.cards[0].state.text() == "传感器故障")          # 连续 3 次后判故障
    assert "传感器故障：探头无应答" in w.log.toPlainText()


def test_hand_warm_highlight(ui):
    w, model = ui
    page = w.binding
    page._reset_baseline()
    model.probes[6].warm = 5.0
    row = lambda: next(r for r in range(page.tbl_scan.rowCount())                     # noqa: E731
                       if page.tbl_scan.item(r, 0).text() == rm.rom_text(model.probes[6].rom))
    assert wait(lambda: page.tbl_scan.item(row(), 2).text() == "+5.00")
    assert page.tbl_scan.item(row(), 0).background().color().name() == "#ffcdd2"


def test_wizard_plug_one_by_one(ui):
    w, model = ui
    page = w.binding
    for p in model.probes:
        p.present = False
    w.binding.req_scan.emit()
    assert wait(lambda: page.snap.scan_found == 0 and not page.snap.scan_busy)
    page._toggle_wizard()
    assert page.wiz_on and page.wiz_next == 0

    order = [4, 0, 9, 2]
    for k, idx in enumerate(order):                          # 按工位顺序逐个插入
        model.probes[idx].present = True
        assert wait(lambda k=k, idx=idx: model.bindings[k] == model.probes[idx].rom), f"第 {k + 1} 个没有绑上"
        assert "工位" in page.wiz_box.text()

    # 一次插两个：不绑定，并提示拔掉多余的
    model.probes[5].present = True
    model.probes[6].present = True
    assert wait(lambda: "2 个新探头" in page.wiz_box.text())
    assert model.bindings[4] is None
    model.probes[6].present = False                          # 拔掉一个后，剩下的那个被绑定
    assert wait(lambda: model.bindings[4] == model.probes[5].rom)

    page._toggle_wizard()                                    # 手动停止
    assert not page.wiz_on and not page.wiz_timer.isActive()
    assert model.bindings[5:] == [None] * 3
