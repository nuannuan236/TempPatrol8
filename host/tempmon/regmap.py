"""Modbus 寄存器映射，与固件 firmware/include/regmap.h 保持一致（地址从 0 开始）。"""

from __future__ import annotations

from dataclasses import dataclass, field

CH_NUM = 8

# ---------------- 输入寄存器（功能码 04） ----------------
IR_TEMP_BASE = 0        # 0~7   温度，int16，0.01 °C，故障为 -32768
IR_STATUS_BASE = 8      # 8~15  状态位
IR_ALARM_MAP = 16       # 报警汇总位图
IR_FAULT_MAP = 17       # 故障汇总位图
IR_FW_VERSION = 18      # 固件版本
IR_SCAN_COUNT = 19      # 巡检计数
IR_COUNT = 20

# ---------------- 保持寄存器（功能码 03/06/16） ----------------
HR_HIGH_BASE = 0        # 0~7   上限
HR_LOW_BASE = 8         # 8~15  下限
HR_EN_BASE = 16         # 16~23 使能
HR_HYST = 24
HR_SLAVE_ADDR = 25
HR_BAUD = 26
HR_MUTE = 27
HR_COMMAND = 28
HR_COUNT = 29
HR_PARAM_COUNT = 27     # 0~26 为可保存参数

CMD_RESTORE_DEFAULTS = 0xA55A

# 状态位
ST_HIGH = 1 << 0
ST_LOW = 1 << 1
ST_FAULT = 1 << 2
ST_ENABLED = 1 << 3

TEMP_INVALID_RAW = 0x8000       # -32768
TEMP_LIMIT_MIN = -5500
TEMP_LIMIT_MAX = 15000
HYST_MAX = 1000

BAUD_RATES = (9600, 19200, 38400, 57600, 115200)

EXCEPTION_TEXT = {
    1: "不支持的功能码",
    2: "寄存器地址越界",
    3: "数据非法（超出范围、下限不小于上限或数量错误）",
}

# 默认参数（与固件 config.h 一致）
DEF_HIGH = 6000
DEF_LOW = 0
DEF_HYST = 50
DEF_SLAVE_ADDR = 1
DEF_BAUD_CODE = 0


def to_s16(v: int) -> int:
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def to_u16(v: int) -> int:
    return v & 0xFFFF


def decode_temp(raw: int) -> float | None:
    """输入寄存器原始值 → °C；故障值返回 None。"""
    raw &= 0xFFFF
    if raw == TEMP_INVALID_RAW:
        return None
    return to_s16(raw) / 100.0


def encode_centi(celsius: float) -> int:
    """°C → 0.01 °C 的 int16 寄存器值（无符号表示），四舍五入。"""
    return to_u16(int(round(celsius * 100)))


def baud_code(baud: int) -> int:
    return BAUD_RATES.index(baud)


@dataclass
class ChannelStatus:
    high: bool
    low: bool
    fault: bool
    enabled: bool

    @classmethod
    def from_word(cls, w: int) -> "ChannelStatus":
        return cls(bool(w & ST_HIGH), bool(w & ST_LOW), bool(w & ST_FAULT), bool(w & ST_ENABLED))

    @property
    def text(self) -> str:
        if not self.enabled:
            return "未使能"
        if self.fault:
            return "传感器故障"
        if self.high:
            return "超上限"
        if self.low:
            return "超下限"
        return "正常"


@dataclass
class Snapshot:
    """一次读取输入寄存器 0~19 的结果。"""
    temps: list[float | None]
    status: list[ChannelStatus]
    alarm_map: int
    fault_map: int
    fw_version: int
    scan_count: int

    @classmethod
    def from_registers(cls, regs: list[int]) -> "Snapshot":
        if len(regs) < IR_COUNT:
            raise ValueError(f"输入寄存器数量不足：{len(regs)} < {IR_COUNT}")
        temps = [decode_temp(regs[IR_TEMP_BASE + i]) for i in range(CH_NUM)]
        status = [ChannelStatus.from_word(regs[IR_STATUS_BASE + i]) for i in range(CH_NUM)]
        return cls(temps, status, regs[IR_ALARM_MAP], regs[IR_FAULT_MAP], regs[IR_FW_VERSION], regs[IR_SCAN_COUNT])

    @property
    def fw_text(self) -> str:
        return f"v{self.fw_version >> 8}.{self.fw_version & 0xFF}"


@dataclass
class Params:
    """保持寄存器 0~26 对应的可保存参数（温度单位 0.01 °C）。"""
    high: list[int] = field(default_factory=lambda: [DEF_HIGH] * CH_NUM)
    low: list[int] = field(default_factory=lambda: [DEF_LOW] * CH_NUM)
    enable: list[bool] = field(default_factory=lambda: [True] * CH_NUM)
    hyst: int = DEF_HYST
    slave_addr: int = DEF_SLAVE_ADDR
    baud_code: int = DEF_BAUD_CODE

    def to_registers(self) -> list[int]:
        regs = [to_u16(v) for v in self.high] + [to_u16(v) for v in self.low]
        regs += [1 if e else 0 for e in self.enable]
        regs += [self.hyst, self.slave_addr, self.baud_code]
        assert len(regs) == HR_PARAM_COUNT
        return regs

    @classmethod
    def from_registers(cls, regs: list[int]) -> "Params":
        if len(regs) < HR_PARAM_COUNT:
            raise ValueError(f"保持寄存器数量不足：{len(regs)} < {HR_PARAM_COUNT}")
        return cls(
            high=[to_s16(regs[HR_HIGH_BASE + i]) for i in range(CH_NUM)],
            low=[to_s16(regs[HR_LOW_BASE + i]) for i in range(CH_NUM)],
            enable=[bool(regs[HR_EN_BASE + i]) for i in range(CH_NUM)],
            hyst=regs[HR_HYST],
            slave_addr=regs[HR_SLAVE_ADDR],
            baud_code=regs[HR_BAUD],
        )

    def validate(self) -> list[str]:
        """返回错误说明列表；空列表表示合法（规则与固件 params_valid 相同）。"""
        errs = []
        for i in range(CH_NUM):
            for name, v in (("上限", self.high[i]), ("下限", self.low[i])):
                if not TEMP_LIMIT_MIN <= v <= TEMP_LIMIT_MAX:
                    errs.append(f"CH{i + 1} {name} {v / 100:.2f} °C 超出 -55.00~150.00 °C")
            if self.low[i] >= self.high[i]:
                errs.append(f"CH{i + 1} 下限 {self.low[i] / 100:.2f} °C 必须小于上限 {self.high[i] / 100:.2f} °C")
        if not 0 <= self.hyst <= HYST_MAX:
            errs.append(f"回差 {self.hyst / 100:.2f} °C 超出 0~10.00 °C")
        if not 1 <= self.slave_addr <= 247:
            errs.append(f"从机地址 {self.slave_addr} 超出 1~247")
        if not 0 <= self.baud_code < len(BAUD_RATES):
            errs.append(f"波特率代码 {self.baud_code} 非法")
        return errs
