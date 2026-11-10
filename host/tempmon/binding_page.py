"""探头绑定页：扫描总线、按 ROM 码把探头绑定到工位 1~8、手捂辨认、逐个插入自动绑定向导。

与下位机的交互（经 MainWindow → Worker 线程）：
  - 扫描：写保持寄存器 28 = 0x5343；下位机在下一个巡检周期开始时扫描，完成后输入寄存器 29（扫描序号）加 1，
    扫描结果与每个探头的实时温度在输入寄存器 30~80；
  - 绑定：整表写保持寄存器 29~60（功能码 16，下位机整体校验后原子生效，可同时完成"换工位"）；
  - 清除全部绑定：写 28 = 0x4342。
"""

from __future__ import annotations

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QSplitter, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import regmap as rm

WARM_HIGHLIGHT = 2.0        # 比基准高出这么多 °C 才高亮（手捂 10~20 s 通常能升 5~8 °C，环境波动一般 < 2 °C）
WIZARD_SCAN_MS = 2500       # 向导期间每 2.5 s 请求一次扫描


def _item(text: str, align=Qt.AlignCenter) -> QTableWidgetItem:
    it = QTableWidgetItem(text)
    it.setTextAlignment(align)
    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
    return it


class BindingPage(QWidget):
    req_scan = Signal()
    req_save = Signal(object)       # list[bytes | None]
    req_clear = Signal()
    req_load = Signal()
    message = Signal(str, bool)     # 文本, 是否错误

    def __init__(self):
        super().__init__()
        self.bindings: list[bytes | None] = [None] * rm.CH_NUM
        self.snap: rm.Snapshot | None = None
        self.baseline: dict[bytes, float] = {}
        self.last_seq: int | None = None
        self._rows: list[bytes] = []
        # 向导状态
        self.wiz_on = False
        self.wiz_known: set[bytes] = set()
        self.wiz_next: int | None = None
        self.wiz_seq: int | None = None
        self.wiz_timer = QTimer(self)
        self.wiz_timer.timeout.connect(lambda: self.req_scan.emit())
        self._build()
        self.set_enabled(False)

    # ------------------------------------------------------------------ 界面
    def _build(self):
        v = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.lb_bus = QLabel("总线：--")
        self.lb_bus.setStyleSheet("font-weight:bold;")
        bar.addWidget(self.lb_bus)
        bar.addSpacing(20)
        self.lb_scan = QLabel("扫描：--")
        bar.addWidget(self.lb_scan)
        bar.addStretch()
        self.btn_scan = QPushButton("扫描总线")
        self.btn_scan.clicked.connect(self._scan)
        self.btn_wizard = QPushButton("逐个插入向导…")
        self.btn_wizard.clicked.connect(self._toggle_wizard)
        self.btn_clear = QPushButton("清除全部绑定")
        self.btn_clear.clicked.connect(self._clear)
        for b in (self.btn_scan, self.btn_wizard, self.btn_clear):
            bar.addWidget(b)
        v.addLayout(bar)

        self.wiz_box = QLabel()
        self.wiz_box.setWordWrap(True)
        self.wiz_box.setStyleSheet("background:#fff8e1;border:1px solid #ffb300;border-radius:4px;padding:6px;")
        self.wiz_box.hide()
        v.addWidget(self.wiz_box)

        split = QSplitter(Qt.Horizontal)

        left = QGroupBox("总线上的探头（扫描结果）")
        lv = QVBoxLayout(left)
        tip = QLabel("辨认方法：用手握住一个探头 10~20 s，比基准升温最多的一行会高亮（升温 ≥ 2 °C）。"
                     "选好工位后点“绑定”。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#555;")
        lv.addWidget(tip)
        self.tbl_scan = QTableWidget(0, 6)
        self.tbl_scan.setHorizontalHeaderLabels(["ROM 码", "温度 (°C)", "比基准", "当前工位", "绑定到", ""])
        hh = self.tbl_scan.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        self.tbl_scan.verticalHeader().setDefaultSectionSize(28)
        lv.addWidget(self.tbl_scan, 1)
        h = QHBoxLayout()
        btn_base = QPushButton("当前温度设为基准")
        btn_base.clicked.connect(self._reset_baseline)
        h.addWidget(btn_base)
        h.addStretch()
        lv.addLayout(h)
        split.addWidget(left)

        right = QGroupBox("工位绑定")
        rv = QVBoxLayout(right)
        self.tbl_st = QTableWidget(rm.CH_NUM, 5)
        self.tbl_st.setHorizontalHeaderLabels(["ROM 码", "温度 (°C)", "读取结果", "状态", ""])
        self.tbl_st.setVerticalHeaderLabels([f"工位 {i + 1}" for i in range(rm.CH_NUM)])
        hh = self.tbl_st.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        self.tbl_st.verticalHeader().setDefaultSectionSize(28)
        self.unbind_btns = []
        for i in range(rm.CH_NUM):
            b = QPushButton("解绑")
            b.clicked.connect(lambda _=False, i=i: self._unbind(i))
            self.tbl_st.setCellWidget(i, 4, b)
            self.unbind_btns.append(b)
        rv.addWidget(self.tbl_st, 1)
        note = QLabel("绑定关系保存在下位机 Flash 中（修改后约 1 s 写入）；“恢复默认”不会清除绑定。"
                      "探头与工位的对应只看 ROM 码，与插在底板哪个端子上无关。")
        note.setWordWrap(True)
        note.setStyleSheet("color:#555;")
        rv.addWidget(note)
        split.addWidget(right)
        split.setSizes([640, 640])
        v.addWidget(split, 1)

    def set_enabled(self, on: bool):
        for b in (self.btn_scan, self.btn_wizard, self.btn_clear, *self.unbind_btns):
            b.setEnabled(on)
        if not on and self.wiz_on:
            self._stop_wizard("连接已断开，向导停止")

    # ------------------------------------------------------------------ 数据
    def set_bindings(self, table: list[bytes | None]):
        self.bindings = list(table)
        self._refresh()

    def on_snapshot(self, snap: rm.Snapshot | None):
        if snap is None:
            return
        self.snap = snap
        new_scan = snap.scan_seq != self.last_seq and not snap.scan_busy
        if new_scan:
            self.last_seq = snap.scan_seq
        for e in snap.scanned:
            if e.temp is not None and e.rom not in self.baseline:
                self.baseline[e.rom] = e.temp
        if new_scan and self.wiz_on:
            self._wizard_step(snap)
        self._refresh()

    def _station_of(self, rom: bytes) -> int | None:
        return next((i for i, r in enumerate(self.bindings) if r == rom), None)

    def _refresh(self):
        snap = self.snap
        if snap is not None:
            bus = rm.BUS_TEXT.get(snap.bus_status, str(snap.bus_status))
            self.lb_bus.setText(f"总线：{bus}")
            self.lb_bus.setStyleSheet(f"font-weight:bold;color:{'#2e7d32' if snap.bus_status == rm.BUS_OK else '#c62828'};")
            txt = f"扫描：第 {snap.scan_seq} 次，找到 {snap.scan_found} 个"
            if snap.scan_busy:
                txt += "（扫描中…）"
            if snap.scan_truncated:
                txt += f"（超过 {rm.SCAN_MAX} 个，只列出前 {rm.SCAN_MAX} 个）"
            if snap.scan_error:
                txt += "（扫描出错，列表可能不全）"
            self.lb_scan.setText(txt)

        # ---- 扫描结果表 ----
        entries = snap.scanned if snap else []
        deltas = {e.rom: (e.temp - self.baseline[e.rom]) for e in entries
                  if e.temp is not None and e.rom in self.baseline}
        hot = max(deltas, key=deltas.get) if deltas and max(deltas.values()) >= WARM_HIGHLIGHT else None
        roms = [e.rom for e in entries]
        if roms != self._rows:                      # 探头列表变了才重建下拉框，避免每秒刷新打断用户选择
            self._rows = roms
            self.tbl_scan.setRowCount(len(entries))
            for r, e in enumerate(entries):
                st = self._station_of(e.rom)
                cb = QComboBox()
                cb.addItems([f"工位 {i + 1}" for i in range(rm.CH_NUM)])
                default = st if st is not None else self._first_unbound(0)
                cb.setCurrentIndex(default if default is not None else 0)
                self.tbl_scan.setCellWidget(r, 4, cb)
                b = QPushButton("绑定")
                b.clicked.connect(lambda _=False, rom=e.rom, cb=cb: self._bind(rom, cb.currentIndex()))
                self.tbl_scan.setCellWidget(r, 5, b)
        for r, e in enumerate(entries):
            it = _item(rm.rom_text(e.rom), Qt.AlignLeft | Qt.AlignVCenter)
            it.setData(Qt.UserRole, e.rom)
            self.tbl_scan.setItem(r, 0, it)
            self.tbl_scan.setItem(r, 1, _item("读取失败" if e.temp is None else f"{e.temp:.2f}"))
            d = deltas.get(e.rom)
            self.tbl_scan.setItem(r, 2, _item("" if d is None else f"{d:+.2f}"))
            st = self._station_of(e.rom)
            self.tbl_scan.setItem(r, 3, _item("—" if st is None else f"工位 {st + 1}"))
            self.tbl_scan.cellWidget(r, 5).setEnabled(self.btn_scan.isEnabled())
            color = QColor("#ffcdd2") if e.rom == hot else (QColor("#f1f8e9") if st is not None else QColor("white"))
            for c in range(4):
                self.tbl_scan.item(r, c).setBackground(color)

        # ---- 工位表 ----
        for i in range(rm.CH_NUM):
            rom = self.bindings[i]
            self.tbl_st.setItem(i, 0, _item(rm.rom_text(rom), Qt.AlignLeft | Qt.AlignVCenter))
            if snap is not None:
                t = snap.temps[i]
                self.tbl_st.setItem(i, 1, _item("--" if t is None else f"{t:.2f}"))
                self.tbl_st.setItem(i, 2, _item(snap.reason_text(i)))
                self.tbl_st.setItem(i, 3, _item(snap.status[i].text))
                on_bus = rom is None or any(e.rom == rom for e in entries)
                if rom is not None and not on_bus and snap.scan_found:
                    self.tbl_st.item(i, 0).setForeground(QColor("#c62828"))
                    self.tbl_st.item(i, 0).setToolTip("最近一次扫描没有找到这个探头")
            self.unbind_btns[i].setEnabled(self.btn_scan.isEnabled() and rom is not None)

    def _first_unbound(self, start: int) -> int | None:
        for i in range(start, rm.CH_NUM):
            if self.bindings[i] is None:
                return i
        return None

    # ------------------------------------------------------------------ 操作
    def _scan(self):
        self.req_scan.emit()
        self.message.emit("已请求扫描总线（下一个巡检周期开始时进行）", False)

    def _reset_baseline(self):
        if self.snap:
            self.baseline = {e.rom: e.temp for e in self.snap.scanned if e.temp is not None}
            self._refresh()

    def _bind(self, rom: bytes, station: int):
        table = list(self.bindings)
        old = self._station_of(rom)
        if table[station] is not None and table[station] != rom:
            r = QMessageBox.question(self, "替换绑定", f"工位 {station + 1} 已绑定 {rm.rom_text(table[station])}，替换为 "
                                     f"{rm.rom_text(rom)} 吗？（原探头变为未绑定）")
            if r != QMessageBox.Yes:
                return
        if old is not None:
            table[old] = None
        table[station] = rom
        self.req_save.emit(table)
        where = f"（从工位 {old + 1} 移过来）" if old is not None and old != station else ""
        self.message.emit(f"绑定 {rm.rom_text(rom)} → 工位 {station + 1}{where}", False)

    def _unbind(self, station: int):
        table = list(self.bindings)
        table[station] = None
        self.req_save.emit(table)
        self.message.emit(f"工位 {station + 1} 已解绑", False)

    def _clear(self):
        r = QMessageBox.question(self, "清除全部绑定", "确定清除 8 个工位的全部绑定吗？清除后各工位显示“未绑定”，不再报警。")
        if r == QMessageBox.Yes:
            self.req_clear.emit()

    # ------------------------------------------------------------------ 向导
    def _toggle_wizard(self):
        if self.wiz_on:
            self._stop_wizard("向导已停止")
            return
        nxt = self._first_unbound(0)
        if nxt is None:
            QMessageBox.information(self, "逐个插入向导", "8 个工位都已绑定。要重新绑定，请先“清除全部绑定”或解绑相应工位。")
            return
        r = QMessageBox.question(
            self, "逐个插入向导",
            "向导会每隔几秒扫描一次总线，把新出现的探头依次绑定到尚未绑定的工位（从工位 "
            f"{nxt + 1} 开始）。\n\n请先拔掉所有尚未绑定的探头，然后按工位顺序每次只插一个，"
            "看到提示后再插下一个。\n\n开始吗？")
        if r != QMessageBox.Yes:
            return
        known = {e.rom for e in self.snap.scanned} if self.snap else set()
        self.wiz_known = known | {r for r in self.bindings if r}
        self.wiz_next = nxt
        self.wiz_on = True
        self.btn_wizard.setText("停止向导")
        self._wizard_prompt()
        self.req_scan.emit()
        self.wiz_timer.start(WIZARD_SCAN_MS)

    def _wizard_prompt(self, extra: str = ""):
        self.wiz_box.setText(f"<b>向导进行中</b>：请插入 <b>工位 {self.wiz_next + 1}</b> 的探头（每次只插一个）。{extra}")
        self.wiz_box.show()

    def _wizard_step(self, snap: rm.Snapshot):
        new = [e.rom for e in snap.scanned if e.rom not in self.wiz_known]
        if not new:
            return
        if len(new) > 1:
            self._wizard_prompt(f"<span style='color:#c62828'>检测到 {len(new)} 个新探头，请拔掉多余的，只保留一个。</span>")
            return
        rom = new[0]
        st = self.wiz_next
        table = list(self.bindings)
        table[st] = rom
        self.bindings = table                       # 先更新本地，避免下一轮重复分配
        self.wiz_known.add(rom)
        self.req_save.emit(table)
        self.message.emit(f"向导：{rm.rom_text(rom)} → 工位 {st + 1}", False)
        nxt = self._first_unbound(st + 1)
        if nxt is None:
            nxt = self._first_unbound(0)
        if nxt is None:
            self._stop_wizard("向导完成：8 个工位都已绑定")
        else:
            self.wiz_next = nxt
            self._wizard_prompt(f"上一个已绑定到工位 {st + 1}。")

    def _stop_wizard(self, msg: str):
        self.wiz_on = False
        self.wiz_timer.stop()
        self.btn_wizard.setText("逐个插入向导…")
        self.wiz_box.hide()
        self.message.emit(msg, False)
