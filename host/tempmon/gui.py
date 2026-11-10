"""8 工位温度巡检系统 - 上位机（PySide6）

功能：8 路实时温度与曲线、报警与传感器故障状态（含故障原因）、修改上下限/使能/回差等参数、消音、
恢复默认、导出 CSV；"探头绑定"页：扫描 1-Wire 总线、按 ROM 码把 DS18B20 绑定到工位、手捂辨认、逐个插入向导。
通信在独立线程中进行（pymodbus），界面不会因串口等待而卡顿。

运行（PowerShell）：
  python -m tempmon.gui                          # 手动选择串口或模拟器后点"连接"
  python -m tempmon.gui --tcp 127.0.0.1:5020     # 启动后自动连接本机模拟器
  python -m tempmon.gui --serial COM5 --baud 9600 --addr 1
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import deque
from datetime import datetime

from PySide6.QtCharts import QChart, QChartView, QDateTimeAxis, QLineSeries, QValueAxis
from PySide6.QtCore import QDateTime, QObject, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
    QRadioButton, QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from . import regmap as rm
from .binding_page import BindingPage
from .link import LinkConfig, LinkError, ModbusLink

POLL_MS = 1000
HISTORY_MAX = 24 * 3600                 # 内存中最多保留 24 小时（1 s 一条）
CHART_KEEP_S = 3600                     # 曲线最多保留 1 小时
CH_COLORS = ["#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#42d4f4", "#f032e6", "#9a6324"]

STATE_STYLE = {
    "正常": ("#1b5e20", "#e8f5e9"),
    "超上限": ("#ffffff", "#d32f2f"),
    "超下限": ("#ffffff", "#1565c0"),
    "传感器故障": ("#ffffff", "#ef6c00"),
    "未使能": ("#757575", "#eeeeee"),
    "未绑定": ("#757575", "#f3f0ff"),
    "无数据": ("#757575", "#fafafa"),
}


# ====================================================================== 通信线程
class Worker(QObject):
    connected = Signal(bool, str)
    snapshot = Signal(object)
    params = Signal(object, bool)
    bindings = Signal(object)
    failed = Signal(str)
    done = Signal(str)

    def __init__(self):
        super().__init__()
        self.link: ModbusLink | None = None

    @Slot(object)
    def open(self, cfg: LinkConfig):
        self.close()
        try:
            self.link = ModbusLink(cfg)
            self.link.connect()
            snap = self.link.read_snapshot()        # 读一次确认从机在线
            self.connected.emit(True, f"已连接：{cfg.describe()}，固件 {snap.fw_text}")
            self.snapshot.emit(snap)
            p, mute = self.link.read_params()
            self.params.emit(p, mute)
            self.bindings.emit(self.link.read_bindings())
        except LinkError as e:
            self.close()
            self.connected.emit(False, str(e))

    @Slot()
    def close(self):
        if self.link:
            self.link.close()
            self.link = None

    @Slot()
    def poll(self):
        if not self.link:
            return
        try:
            self.snapshot.emit(self.link.read_snapshot())
        except LinkError as e:
            self.snapshot.emit(None)
            self.failed.emit(str(e))

    @Slot()
    def load_params(self):
        if not self.link:
            return
        try:
            p, mute = self.link.read_params()
            self.params.emit(p, mute)
            self.done.emit("已从下位机读取参数")
        except LinkError as e:
            self.failed.emit(str(e))

    @Slot(object)
    def save_params(self, p: rm.Params):
        if not self.link:
            return
        try:
            self.link.write_params(p)
            p2, mute = self.link.read_params()
            self.params.emit(p2, mute)
            self.done.emit("参数已写入下位机（约 1 s 后自动保存到 Flash）")
        except LinkError as e:
            self.failed.emit(str(e))

    @Slot(bool)
    def set_mute(self, mute: bool):
        if not self.link:
            return
        try:
            self.link.set_mute(mute)
            self.done.emit("已消音" if mute else "已取消消音")
        except LinkError as e:
            self.failed.emit(str(e))

    @Slot()
    def load_bindings(self):
        if not self.link:
            return
        try:
            self.bindings.emit(self.link.read_bindings())
        except LinkError as e:
            self.failed.emit(str(e))

    @Slot(object)
    def save_bindings(self, table):
        if not self.link:
            return
        try:
            self.link.write_bindings(table)
            self.done.emit("绑定已写入下位机（约 1 s 后自动保存到 Flash）")
        except LinkError as e:
            self.failed.emit(str(e))
        self.load_bindings()                        # 无论成败都以下位机为准刷新

    @Slot()
    def scan_bus(self):
        if not self.link:
            return
        try:
            self.link.scan_bus()
        except LinkError as e:
            self.failed.emit(str(e))

    @Slot()
    def clear_bindings(self):
        if not self.link:
            return
        try:
            self.link.clear_bindings()
            self.done.emit("已清除全部绑定")
        except LinkError as e:
            self.failed.emit(str(e))
        self.load_bindings()

    @Slot()
    def restore(self):
        if not self.link:
            return
        try:
            self.link.restore_defaults()
            self.done.emit("已发送恢复默认命令，下位机将重启（工位绑定保留）；请稍后点击“读取参数”")
        except LinkError as e:
            self.failed.emit(str(e))


# ====================================================================== 通道卡片
class ChannelCard(QFrame):
    def __init__(self, ch: int):
        super().__init__()
        self.setFrameShape(QFrame.StyledPanel)
        self.setMinimumWidth(150)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        head = QHBoxLayout()
        dot = QLabel("●")
        dot.setStyleSheet(f"color:{CH_COLORS[ch]};font-size:14px;")
        name = QLabel(f"CH{ch + 1}")
        name.setStyleSheet("font-weight:bold;")
        head.addWidget(dot)
        head.addWidget(name)
        head.addStretch()
        self.state = QLabel("无数据")
        head.addWidget(self.state)
        lay.addLayout(head)
        self.temp = QLabel("--.-- °C")
        f = QFont()
        f.setPointSize(20)
        f.setBold(True)
        self.temp.setFont(f)
        self.temp.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.temp)
        self.limits = QLabel("上限 -- / 下限 --")
        self.limits.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.limits)
        self.detail = QLabel("")
        self.detail.setAlignment(Qt.AlignCenter)
        self.detail.setStyleSheet("font-size:11px;")
        lay.addWidget(self.detail)
        self.rom: bytes | None = None
        self.set_state("无数据")

    def set_state(self, text: str):
        fg, bg = STATE_STYLE[text]
        self.setStyleSheet(f"ChannelCard{{background:{bg};border-radius:6px;}} QLabel{{color:{fg};}}")
        self.state.setText(text)

    def update(self, temp: float | None, status: rm.ChannelStatus | None, reason: str = ""):
        if status is None:
            self.temp.setText("--.-- °C")
            self.set_state("无数据")
            self.detail.setText("")
            return
        self.temp.setText("----- °C" if temp is None else f"{temp:6.2f} °C")
        self.set_state(status.text)
        rom = "探头 " + rm.rom_text(self.rom)[3:] if self.rom else "未绑定探头"
        # 读取结果不正常时（含尚未达到 3 次的偶发失败）在卡片上直接显示原因
        self.detail.setText(rom if reason in ("", "正常", "未绑定") else f"{rom}｜{reason}")

    def set_limits(self, high: int, low: int):
        self.limits.setText(f"上限 {high / 100:.2f} / 下限 {low / 100:.2f}")


# ====================================================================== 主窗口
class MainWindow(QMainWindow):
    req_open = Signal(object)
    req_close = Signal()
    req_poll = Signal()
    req_load = Signal()
    req_save = Signal(object)
    req_mute = Signal(bool)
    req_restore = Signal()
    req_load_bind = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("8 工位温度巡检系统（DS18B20）- 上位机")
        self.resize(1360, 860)
        self.history: deque = deque(maxlen=HISTORY_MAX)
        self.prev_status: list[rm.ChannelStatus | None] = [None] * rm.CH_NUM
        self.loaded_params: rm.Params | None = None
        self.muted = False
        self.is_connected = False
        self.poll_pending = False
        self.comm_errors = 0
        self.prev_bus: int | None = None

        self._build_ui()
        self._build_worker()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(POLL_MS)

    # ------------------------------------------------------------------ 界面
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.addWidget(self._build_conn())

        cards = QGroupBox("实时温度")
        g = QGridLayout(cards)
        self.cards = [ChannelCard(i) for i in range(rm.CH_NUM)]
        for i, c in enumerate(self.cards):
            g.addWidget(c, i // 4, i % 4)
        v.addWidget(cards)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self._build_chart())
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.addWidget(self._build_params())
        rv.addWidget(self._build_log())
        split.addWidget(right)
        split.setSizes([820, 520])
        self.tabs = QTabWidget()
        self.tabs.addTab(split, "曲线与参数")
        self.binding = BindingPage()
        self.tabs.addTab(self.binding, "探头绑定")
        v.addWidget(self.tabs, 1)
        self.statusBar().showMessage("未连接")

    def _build_conn(self) -> QGroupBox:
        box = QGroupBox("通信设置")
        h = QHBoxLayout(box)
        self.rb_serial = QRadioButton("串口")
        self.rb_tcp = QRadioButton("TCP 模拟器")
        self.rb_serial.setChecked(True)
        h.addWidget(self.rb_serial)
        self.cb_port = QComboBox()
        self.cb_port.setMinimumWidth(110)
        self.cb_port.setEditable(True)
        h.addWidget(self.cb_port)
        btn_refresh = QPushButton("刷新")
        btn_refresh.clicked.connect(self._refresh_ports)
        h.addWidget(btn_refresh)
        self.cb_baud = QComboBox()
        self.cb_baud.addItems([str(b) for b in rm.BAUD_RATES])
        h.addWidget(QLabel("波特率"))
        h.addWidget(self.cb_baud)
        h.addSpacing(16)
        h.addWidget(self.rb_tcp)
        self.ed_host = QLineEdit("127.0.0.1")
        self.ed_host.setMaximumWidth(110)
        h.addWidget(self.ed_host)
        self.sp_tcp = QSpinBox()
        self.sp_tcp.setRange(1, 65535)
        self.sp_tcp.setValue(5020)
        h.addWidget(self.sp_tcp)
        h.addSpacing(16)
        h.addWidget(QLabel("从机地址"))
        self.sp_addr = QSpinBox()
        self.sp_addr.setRange(1, 247)
        h.addWidget(self.sp_addr)
        h.addStretch()
        self.btn_conn = QPushButton("连接")
        self.btn_conn.setMinimumWidth(90)
        self.btn_conn.clicked.connect(self._toggle_connect)
        h.addWidget(self.btn_conn)
        self.lb_conn = QLabel("● 未连接")
        self.lb_conn.setStyleSheet("color:#9e9e9e;font-weight:bold;")
        h.addWidget(self.lb_conn)
        self._refresh_ports()
        return box

    def _build_chart(self) -> QGroupBox:
        box = QGroupBox("温度曲线")
        v = QVBoxLayout(box)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("时间窗"))
        self.cb_window = QComboBox()
        for label, sec in (("1 分钟", 60), ("5 分钟", 300), ("10 分钟", 600), ("30 分钟", 1800), ("60 分钟", 3600)):
            self.cb_window.addItem(label, sec)
        self.cb_window.setCurrentIndex(1)
        self.cb_window.currentIndexChanged.connect(self._rescale_chart)
        bar.addWidget(self.cb_window)
        self.chk_ch = []
        for i in range(rm.CH_NUM):
            cb = QCheckBox(f"CH{i + 1}")
            cb.setChecked(True)
            cb.setStyleSheet(f"color:{CH_COLORS[i]};font-weight:bold;")
            cb.toggled.connect(lambda on, i=i: self.series[i].setVisible(on))
            bar.addWidget(cb)
            self.chk_ch.append(cb)
        bar.addStretch()
        btn_csv = QPushButton("导出 CSV")
        btn_csv.clicked.connect(self._export_csv)
        bar.addWidget(btn_csv)
        btn_clear = QPushButton("清空")
        btn_clear.clicked.connect(self._clear_history)
        bar.addWidget(btn_clear)
        v.addLayout(bar)

        self.chart = QChart()
        self.chart.legend().hide()
        self.chart.setMargins(self.chart.margins())
        self.ax_t = QDateTimeAxis()
        self.ax_t.setFormat("HH:mm:ss")
        self.ax_t.setTitleText("时间")
        self.ax_y = QValueAxis()
        self.ax_y.setTitleText("温度 (°C)")
        self.ax_y.setLabelFormat("%.1f")
        self.chart.addAxis(self.ax_t, Qt.AlignBottom)
        self.chart.addAxis(self.ax_y, Qt.AlignLeft)
        self.series = []
        for i in range(rm.CH_NUM):
            s = QLineSeries()
            s.setName(f"CH{i + 1}")
            s.setPen(QPen(QColor(CH_COLORS[i]), 2))
            self.chart.addSeries(s)
            s.attachAxis(self.ax_t)
            s.attachAxis(self.ax_y)
            self.series.append(s)
        view = QChartView(self.chart)
        view.setRenderHint(QPainter.Antialiasing)
        v.addWidget(view, 1)
        self._rescale_chart()
        return box

    def _build_params(self) -> QGroupBox:
        box = QGroupBox("控制参数")
        v = QVBoxLayout(box)
        self.tbl = QTableWidget(rm.CH_NUM, 3)
        self.tbl.setHorizontalHeaderLabels(["使能", "上限 (°C)", "下限 (°C)"])
        self.tbl.setVerticalHeaderLabels([f"CH{i + 1}" for i in range(rm.CH_NUM)])
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tbl.verticalHeader().setDefaultSectionSize(26)
        self.en_boxes, self.hi_boxes, self.lo_boxes = [], [], []
        for i in range(rm.CH_NUM):
            cb = QCheckBox()
            w = QWidget()
            hl = QHBoxLayout(w)
            hl.addWidget(cb)
            hl.setAlignment(Qt.AlignCenter)
            hl.setContentsMargins(0, 0, 0, 0)
            self.tbl.setCellWidget(i, 0, w)
            hi, lo = self._temp_spin(), self._temp_spin()
            self.tbl.setCellWidget(i, 1, hi)
            self.tbl.setCellWidget(i, 2, lo)
            self.en_boxes.append(cb)
            self.hi_boxes.append(hi)
            self.lo_boxes.append(lo)
        self.tbl.setMinimumHeight(26 * rm.CH_NUM + 30)
        v.addWidget(self.tbl)

        g = QGridLayout()
        g.addWidget(QLabel("报警回差 (°C)"), 0, 0)
        self.sp_hyst = QDoubleSpinBox()
        self.sp_hyst.setRange(0, 10)
        self.sp_hyst.setDecimals(2)
        self.sp_hyst.setSingleStep(0.1)
        g.addWidget(self.sp_hyst, 0, 1)
        g.addWidget(QLabel("从机地址*"), 0, 2)
        self.sp_new_addr = QSpinBox()
        self.sp_new_addr.setRange(1, 247)
        g.addWidget(self.sp_new_addr, 0, 3)
        g.addWidget(QLabel("波特率*"), 1, 2)
        self.cb_new_baud = QComboBox()
        self.cb_new_baud.addItems([str(b) for b in rm.BAUD_RATES])
        g.addWidget(self.cb_new_baud, 1, 3)
        g.addWidget(QLabel("统一设置"), 1, 0)
        btn_all = QPushButton("CH1 的上下限应用到全部")
        btn_all.clicked.connect(self._apply_ch1_to_all)
        g.addWidget(btn_all, 1, 1)
        v.addLayout(g)
        note = QLabel("* 从机地址与波特率写入后需下位机重启才生效")
        note.setStyleSheet("color:#777;")
        v.addWidget(note)

        h = QHBoxLayout()
        self.btn_read = QPushButton("读取参数")
        self.btn_read.clicked.connect(lambda: self.req_load.emit())
        self.btn_write = QPushButton("写入参数")
        self.btn_write.clicked.connect(self._write_params)
        self.btn_mute = QPushButton("消音")
        self.btn_mute.clicked.connect(lambda: self.req_mute.emit(not self.muted))
        self.btn_restore = QPushButton("恢复默认")
        self.btn_restore.clicked.connect(self._restore)
        for b in (self.btn_read, self.btn_write, self.btn_mute, self.btn_restore):
            h.addWidget(b)
        v.addLayout(h)
        self._set_param_enabled(False)
        return box

    def _build_log(self) -> QGroupBox:
        box = QGroupBox("报警与事件记录")
        v = QVBoxLayout(box)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(2000)
        v.addWidget(self.log)
        return box

    @staticmethod
    def _temp_spin() -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setRange(rm.TEMP_LIMIT_MIN / 100, rm.TEMP_LIMIT_MAX / 100)
        s.setDecimals(2)
        s.setSingleStep(0.5)
        return s

    # ------------------------------------------------------------------ 线程
    def _build_worker(self):
        self.thread = QThread(self)
        self.worker = Worker()
        self.worker.moveToThread(self.thread)
        self.req_open.connect(self.worker.open)
        self.req_close.connect(self.worker.close)
        self.req_poll.connect(self.worker.poll)
        self.req_load.connect(self.worker.load_params)
        self.req_save.connect(self.worker.save_params)
        self.req_mute.connect(self.worker.set_mute)
        self.req_restore.connect(self.worker.restore)
        self.req_load_bind.connect(self.worker.load_bindings)
        self.binding.req_scan.connect(self.worker.scan_bus)
        self.binding.req_save.connect(self.worker.save_bindings)
        self.binding.req_clear.connect(self.worker.clear_bindings)
        self.binding.message.connect(lambda m, err: self._event(m, error=err))
        self.worker.bindings.connect(self._on_bindings)
        self.worker.connected.connect(self._on_connected)
        self.worker.snapshot.connect(self._on_snapshot)
        self.worker.params.connect(self._on_params)
        self.worker.failed.connect(lambda m: self._event(m, error=True))
        self.worker.done.connect(lambda m: self._event(m))
        self.thread.start()

    def closeEvent(self, ev):
        self.timer.stop()
        self.req_close.emit()
        self.thread.quit()
        self.thread.wait(2000)
        super().closeEvent(ev)

    # ------------------------------------------------------------------ 连接
    def _refresh_ports(self):
        try:
            from serial.tools import list_ports
            ports = [p.device for p in list_ports.comports()]
        except Exception:
            ports = []
        cur = self.cb_port.currentText()
        self.cb_port.clear()
        self.cb_port.addItems(ports or ["COM3"])
        if cur:
            self.cb_port.setCurrentText(cur)

    def current_config(self) -> LinkConfig:
        return LinkConfig(
            mode="tcp" if self.rb_tcp.isChecked() else "serial",
            port=self.cb_port.currentText().strip(),
            baud=int(self.cb_baud.currentText()),
            host=self.ed_host.text().strip(),
            tcp_port=self.sp_tcp.value(),
            slave=self.sp_addr.value(),
        )

    def _toggle_connect(self):
        if self.is_connected:
            self.req_close.emit()
            self._on_connected(False, "已断开")
        else:
            self.btn_conn.setEnabled(False)
            self.lb_conn.setText("● 连接中…")
            self.req_open.emit(self.current_config())

    @Slot(bool, str)
    def _on_connected(self, ok: bool, msg: str):
        self.is_connected = ok
        self.poll_pending = False
        self.btn_conn.setEnabled(True)
        self.btn_conn.setText("断开" if ok else "连接")
        self.lb_conn.setText("● 已连接" if ok else "● 未连接")
        self.lb_conn.setStyleSheet(f"color:{'#2e7d32' if ok else '#9e9e9e'};font-weight:bold;")
        self._set_param_enabled(ok)
        self.binding.set_enabled(ok)
        self.statusBar().showMessage(msg)
        self._event(msg, error=not ok and msg != "已断开")
        if not ok:
            for c in self.cards:
                c.update(None, None)

    def _tick(self):
        if self.is_connected and not self.poll_pending:
            self.poll_pending = True
            self.req_poll.emit()

    # ------------------------------------------------------------------ 数据
    @Slot(object)
    def _on_snapshot(self, snap: rm.Snapshot | None):
        self.poll_pending = False
        if snap is None:
            self.comm_errors += 1
            if self.comm_errors == 3:
                self._event("连续 3 次通信失败，请检查接线、地址和波特率", error=True)
            self.lb_conn.setText("● 通信异常")
            self.lb_conn.setStyleSheet("color:#c62828;font-weight:bold;")
            for c in self.cards:
                c.update(None, None)
            return
        if self.comm_errors >= 3:
            self._event("通信已恢复")
        self.comm_errors = 0
        if self.is_connected:
            self.lb_conn.setText("● 已连接")
            self.lb_conn.setStyleSheet("color:#2e7d32;font-weight:bold;")

        now = datetime.now()
        self.history.append((now, snap.temps, [s.text for s in snap.status]))
        ms = QDateTime.currentMSecsSinceEpoch()
        self.binding.on_snapshot(snap)
        if self.prev_bus is not None and snap.bus_status != self.prev_bus:
            if snap.bus_status == rm.BUS_OK:
                self._event("1-Wire 总线恢复正常")
            else:
                self._event(f"1-Wire 总线{rm.BUS_TEXT.get(snap.bus_status, '')}", error=True)
        self.prev_bus = snap.bus_status
        for i in range(rm.CH_NUM):
            self.cards[i].update(snap.temps[i], snap.status[i], snap.reason_text(i))
            if snap.temps[i] is not None:
                self.series[i].append(ms, snap.temps[i])
            if self.series[i].count() > CHART_KEEP_S + 60:
                self.series[i].removePoints(0, self.series[i].count() - CHART_KEEP_S)
            self._log_transition(i, snap.status[i], snap.temps[i], snap.reason_text(i))
        self._rescale_chart()
        alarms = [f"CH{i + 1}" for i in range(rm.CH_NUM) if snap.alarm_map & (1 << i)]
        faults = [f"CH{i + 1}" for i in range(rm.CH_NUM) if snap.fault_map & (1 << i)]
        msg = f"固件 {snap.fw_text}  巡检计数 {snap.scan_count}  已记录 {len(self.history)} 条"
        if alarms:
            msg += "  报警：" + "、".join(alarms)
        if faults:
            msg += "  故障：" + "、".join(faults)
        if snap.bus_status != rm.BUS_OK:
            msg += f"  总线{rm.BUS_TEXT.get(snap.bus_status, '')}"
        self.statusBar().showMessage(msg)

    def _log_transition(self, i: int, st: rm.ChannelStatus, temp: float | None, reason: str = ""):
        prev = self.prev_status[i]
        self.prev_status[i] = st
        if prev is None or prev.text == st.text:
            return
        t = "" if temp is None else f"（{temp:.2f} °C）"
        if st.text == "正常":
            self._event(f"CH{i + 1} 恢复正常{t}")
        elif st.text == "传感器故障":
            self._event(f"CH{i + 1} 传感器故障：{reason}", error=True)
        elif st.text not in ("未使能", "未绑定"):
            self._event(f"CH{i + 1} {st.text}{t}", error=True)

    def _rescale_chart(self):
        win = self.cb_window.currentData() or 300
        now = QDateTime.currentDateTime()
        self.ax_t.setRange(now.addSecs(-win), now)
        t0 = now.addSecs(-win).toMSecsSinceEpoch()
        ys = []
        for i, s in enumerate(self.series):
            if not s.isVisible():
                continue
            pts = s.points()
            ys += [p.y() for p in pts[-(win + 5):] if p.x() >= t0]
        if ys:
            lo, hi = min(ys), max(ys)
            pad = max(1.0, (hi - lo) * 0.1)
            self.ax_y.setRange(lo - pad, hi + pad)
        else:
            self.ax_y.setRange(0, 100)

    def _clear_history(self):
        self.history.clear()
        for s in self.series:
            s.clear()
        self._event("已清空曲线与记录")

    def _export_csv(self):
        if not self.history:
            QMessageBox.information(self, "导出 CSV", "还没有数据。")
            return
        name = f"temp_log_{datetime.now():%Y%m%d_%H%M%S}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "导出 CSV", name, "CSV 文件 (*.csv)")
        if not path:
            return
        n = export_csv(path, list(self.history))
        self._event(f"已导出 {n} 条记录到 {path}")

    @Slot(object)
    def _on_bindings(self, table):
        self.binding.set_bindings(table)
        for i, c in enumerate(self.cards):
            c.rom = table[i]

    # ------------------------------------------------------------------ 参数
    def _set_param_enabled(self, on: bool):
        for b in (self.btn_read, self.btn_write, self.btn_mute, self.btn_restore):
            b.setEnabled(on)

    @Slot(object, bool)
    def _on_params(self, p: rm.Params, mute: bool):
        self.loaded_params = p
        for i in range(rm.CH_NUM):
            self.en_boxes[i].setChecked(p.enable[i])
            self.hi_boxes[i].setValue(p.high[i] / 100)
            self.lo_boxes[i].setValue(p.low[i] / 100)
            self.cards[i].set_limits(p.high[i], p.low[i])
        self.sp_hyst.setValue(p.hyst / 100)
        self.sp_new_addr.setValue(p.slave_addr)
        self.cb_new_baud.setCurrentIndex(p.baud_code)
        self.muted = mute
        self.btn_mute.setText("取消消音" if mute else "消音")

    def params_from_ui(self) -> rm.Params:
        return rm.Params(
            high=[int(round(b.value() * 100)) for b in self.hi_boxes],
            low=[int(round(b.value() * 100)) for b in self.lo_boxes],
            enable=[b.isChecked() for b in self.en_boxes],
            hyst=int(round(self.sp_hyst.value() * 100)),
            slave_addr=self.sp_new_addr.value(),
            baud_code=self.cb_new_baud.currentIndex(),
        )

    def _apply_ch1_to_all(self):
        for i in range(1, rm.CH_NUM):
            self.hi_boxes[i].setValue(self.hi_boxes[0].value())
            self.lo_boxes[i].setValue(self.lo_boxes[0].value())

    def _write_params(self):
        p = self.params_from_ui()
        errs = p.validate()
        if errs:
            QMessageBox.warning(self, "参数不合法", "\n".join(errs))
            return
        old = self.loaded_params
        if old and (p.slave_addr != old.slave_addr or p.baud_code != old.baud_code):
            r = QMessageBox.question(self, "确认", "从机地址或波特率已修改，下位机重启后生效，"
                                     "届时需在“通信设置”中改成新值才能连接。是否继续？")
            if r != QMessageBox.Yes:
                return
        self.req_save.emit(p)

    def _restore(self):
        r = QMessageBox.question(self, "恢复默认", "确定把下位机所有参数恢复为默认值并重启吗？（工位绑定保留）")
        if r == QMessageBox.Yes:
            self.req_restore.emit()

    # ------------------------------------------------------------------ 日志
    def _event(self, msg: str, error: bool = False):
        ts = datetime.now().strftime("%H:%M:%S")
        color = "#c62828" if error else "#333333"
        self.log.appendHtml(f'<span style="color:#888">{ts}</span> <span style="color:{color}">{msg}</span>')


def export_csv(path: str, rows: list) -> int:
    """把历史记录写成 CSV（UTF-8 带 BOM，Excel 可直接打开）。返回写入行数。"""
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["时间"] + [f"CH{i + 1}(°C)" for i in range(rm.CH_NUM)] + [f"CH{i + 1}状态" for i in range(rm.CH_NUM)])
        for ts, temps, states in rows:
            w.writerow([ts.strftime("%Y-%m-%d %H:%M:%S")]
                       + ["" if t is None else f"{t:.2f}" for t in temps] + list(states))
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="8 工位温度巡检系统上位机")
    ap.add_argument("--tcp", metavar="HOST:PORT", help="启动后自动连接模拟器，例如 127.0.0.1:5020")
    ap.add_argument("--serial", metavar="COMx", help="启动后自动连接串口")
    ap.add_argument("--baud", type=int, default=9600, choices=rm.BAUD_RATES)
    ap.add_argument("--addr", type=int, default=1)
    ap.add_argument("--screenshot", metavar="PNG", help="（调试用）运行若干秒后截图保存并退出")
    ap.add_argument("--seconds", type=float, default=8.0, help="配合 --screenshot 的等待时间")
    ap.add_argument("--tab", choices=["main", "binding"], default="main", help="（调试用）启动后显示的页")
    args = ap.parse_args(argv)

    app = QApplication(sys.argv[:1])
    w = MainWindow()
    w.sp_addr.setValue(args.addr)
    if args.tcp:
        host, _, port = args.tcp.rpartition(":")
        w.rb_tcp.setChecked(True)
        w.ed_host.setText(host or "127.0.0.1")
        w.sp_tcp.setValue(int(port))
        QTimer.singleShot(200, w._toggle_connect)
    elif args.serial:
        w.cb_port.setCurrentText(args.serial)
        w.cb_baud.setCurrentText(str(args.baud))
        QTimer.singleShot(200, w._toggle_connect)
    if args.tab == "binding":
        w.tabs.setCurrentWidget(w.binding)
    w.show()
    if args.screenshot:
        def shot():
            w.grab().save(args.screenshot)
            w.close()
            app.quit()
        QTimer.singleShot(int(args.seconds * 1000), shot)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
