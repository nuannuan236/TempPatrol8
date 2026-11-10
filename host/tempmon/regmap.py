"""Modbus 寄存器映射，与固件 firmware/include/regmap.h、app.h 保持一致（地址从 0 开始）。

v2（DS18B20 版）：地址 0~19（输入）与 0~28（保持）与 v1 含义相同，其后为新增寄存器。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .crc import crc8_maxim

CH_NUM = 8
SCAN_MAX = 10
ROM_REGS = 4                # 一个 ROM 码占 4 个寄存器

# ---------------- 输入寄存器（功能码 04） ----------------
IR_TEMP_BASE = 0        # 0~7   温度，int16，0.01 °C，故障或未绑定为 -32768
IR_STATUS_BASE = 8      # 8~15  状态位
IR_ALARM_MAP = 16       # 报警汇总位图
IR_FAULT_MAP = 17       # 故障汇总位图
IR_FW_VERSION = 18      # 固件版本
IR_SCAN_COUNT = 19      # 巡检计数
IR_BUS_STATUS = 20      # 1-Wire 总线状态
IR_REASON_BASE = 21     # 21~28 每路最近一次读取结果
IR_SCAN_SEQ = 29        # 扫描序号
IR_SCAN_INFO = 30       # 扫描结果：低 8 位数量 + 标志位
IR_SCAN_ROM_BASE = 31   # 31~70 扫描到的 ROM 码（10 个 × 4 寄存器）
IR_SCAN_TEMP_BASE = 71  # 71~80 扫描到的探头温度
IR_COUNT = 81

# ---------------- 保持寄存器（功能码 03/06/16） ----------------
HR_HIGH_BASE = 0        # 0~7   上限
HR_LOW_BASE = 8         # 8~15  下限
HR_EN_BASE = 16         # 16~23 使能
HR_HYST = 24
HR_SLAVE_ADDR = 25
HR_BAUD = 26
HR_MUTE = 27
HR_COMMAND = 28
HR_BIND_BASE = 29       # 29~60 工位 1~8 绑定的 ROM 码
HR_COUNT = 61
HR_PARAM_COUNT = 27     # 0~26 为可保存参数

CMD_RESTORE_DEFAULTS = 0xA55A
CMD_SCAN_BUS = 0x5343
CMD_CLEAR_BIND = 0x4342

# 状态位
ST_HIGH = 1 << 0
ST_LOW = 1 << 1
ST_FAULT = 1 << 2
ST_ENABLED = 1 << 3
ST_UNBOUND = 1 << 4

# 读取结果（输入寄存器 21~28）
RSN_OK = 0
RSN_UNBOUND = 1
RSN_BUS_SHORT = 2
RSN_NO_PRESENCE = 3
RSN_NO_RESPONSE = 4
RSN_CRC = 5
RSN_POR85 = 6
RSN_RANGE = 7
REASON_TEXT = {
    RSN_OK: "正常",
    RSN_UNBOUND: "未绑定",
    RSN_BUS_SHORT: "总线短路",
    RSN_NO_PRESENCE: "总线无应答",
    RSN_NO_RESPONSE: "探头无应答",
    RSN_CRC: "CRC 错误",
    RSN_POR85: "疑似上电默认值 85 °C",
    RSN_RANGE: "数据超出 -55~125 °C",
}

# 总线状态（输入寄存器 20）
BUS_OK = 0
BUS_SHORT = 1
BUS_NO_PRESENCE = 2
BUS_TEXT = {BUS_OK: "正常", BUS_SHORT: "短路（DQ 被拉低）", BUS_NO_PRESENCE: "无存在脉冲（没有探头 / DQ 断开 / 缺上拉）"}

# 扫描结果标志（输入寄存器 30）
SCAN_INFO_BUSY = 1 << 13
SCAN_INFO_ERR = 1 << 14
SCAN_INFO_TRUNC = 1 << 15

DS18B20_FAMILY = 0x28

TEMP_INVALID_RAW = 0x8000       # -32768
TEMP_LIMIT_MIN = -2000          # 本系统测温范围按 -20~125 °C 实现
TEMP_LIMIT_MAX = 12500
HYST_MAX = 1000

BAUD_RATES = (9600, 19200, 38400, 57600, 115200)

EXCEPTION_TEXT = {
    1: "不支持的功能码",
    2: "寄存器地址越界",
    3: "数据非法（超出范围、下限不小于上限、ROM 不合法或重复、数量错误）",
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


# ---------------------------------------------------------------- ROM 码
def rom_to_regs(rom: bytes | None) -> list[int]:
    """8 字节 ROM（总线发送顺序）→ 4 个寄存器（高字节在前）；None 表示未绑定（全 0）。"""
    rom = rom or bytes(8)
    return [(rom[2 * k] << 8) | rom[2 * k + 1] for k in range(ROM_REGS)]


def rom_from_regs(regs: list[int]) -> bytes | None:
    """4 个寄存器 → 8 字节 ROM；全 0 返回 None。"""
    b = b"".join((r & 0xFFFF).to_bytes(2, "big") for r in regs[:ROM_REGS])
    return None if b == bytes(8) else b


def rom_valid(rom: bytes) -> bool:
    """家族码 0x28 且 CRC8 正确（与固件 bind_rom_valid 相同，非空时）。"""
    return len(rom) == 8 and rom[0] == DS18B20_FAMILY and crc8_maxim(rom[:7]) == rom[7]


def rom_text(rom: bytes | None) -> str:
    """显示格式：家族码-序列号-CRC，例如 28-FF641E0F1603-C1。"""
    if rom is None:
        return "—"
    return f"{rom[0]:02X}-{rom[1:7].hex().upper()}-{rom[7]:02X}"


def rom_parse(text: str) -> bytes:
    """解析 rom_text 的格式，或 16 位十六进制（可带空格、短横线）。"""
    h = "".join(c for c in text if c not in " -:")
    b = bytes.fromhex(h)
    if len(b) != 8:
        raise ValueError("ROM 码应为 8 字节")
    return b


def search_order_key(rom: bytes) -> int:
    """ROM 搜索（AN187）先走 0 分支、从第 0 位开始比较，找到的顺序等于按"位倒序"后的 64 位整数升序。"""
    return int(format(int.from_bytes(rom, "little"), "064b")[::-1], 2)


@dataclass
class ChannelStatus:
    high: bool
    low: bool
    fault: bool
    enabled: bool
    unbound: bool = False

    @classmethod
    def from_word(cls, w: int) -> "ChannelStatus":
        return cls(bool(w & ST_HIGH), bool(w & ST_LOW), bool(w & ST_FAULT), bool(w & ST_ENABLED), bool(w & ST_UNBOUND))

    @property
    def text(self) -> str:
        if self.unbound:
            return "未绑定"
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
class ScanEntry:
    rom: bytes
    temp: float | None


@dataclass
class Snapshot:
    """一次读取输入寄存器 0~80 的结果。"""
    temps: list[float | None]
    status: list[ChannelStatus]
    alarm_map: int
    fault_map: int
    fw_version: int
    scan_count: int
    bus_status: int = BUS_OK
    reasons: list[int] = field(default_factory=lambda: [RSN_OK] * CH_NUM)
    scan_seq: int = 0
    scan_info: int = 0
    scanned: list[ScanEntry] = field(default_factory=list)

    @classmethod
    def from_registers(cls, regs: list[int]) -> "Snapshot":
        if len(regs) < IR_COUNT:
            raise ValueError(f"输入寄存器数量不足：{len(regs)} < {IR_COUNT}")
        temps = [decode_temp(regs[IR_TEMP_BASE + i]) for i in range(CH_NUM)]
        status = [ChannelStatus.from_word(regs[IR_STATUS_BASE + i]) for i in range(CH_NUM)]
        info = regs[IR_SCAN_INFO]
        n = min(info & 0xFF, SCAN_MAX)
        scanned = []
        for k in range(n):
            rom = rom_from_regs(regs[IR_SCAN_ROM_BASE + k * ROM_REGS:IR_SCAN_ROM_BASE + (k + 1) * ROM_REGS])
            if rom is not None:
                scanned.append(ScanEntry(rom, decode_temp(regs[IR_SCAN_TEMP_BASE + k])))
        return cls(temps, status, regs[IR_ALARM_MAP], regs[IR_FAULT_MAP], regs[IR_FW_VERSION], regs[IR_SCAN_COUNT],
                   bus_status=regs[IR_BUS_STATUS],
                   reasons=[regs[IR_REASON_BASE + i] for i in range(CH_NUM)],
                   scan_seq=regs[IR_SCAN_SEQ], scan_info=info, scanned=scanned)

    @property
    def fw_text(self) -> str:
        return f"v{self.fw_version >> 8}.{self.fw_version & 0xFF}"

    @property
    def scan_found(self) -> int:
        return self.scan_info & 0xFF

    @property
    def scan_busy(self) -> bool:
        return bool(self.scan_info & SCAN_INFO_BUSY)

    @property
    def scan_error(self) -> bool:
        return bool(self.scan_info & SCAN_INFO_ERR)

    @property
    def scan_truncated(self) -> bool:
        return bool(self.scan_info & SCAN_INFO_TRUNC)

    def reason_text(self, ch: int) -> str:
        return REASON_TEXT.get(self.reasons[ch], f"未知({self.reasons[ch]})")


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
        lo_txt, hi_txt = f"{TEMP_LIMIT_MIN / 100:.2f}", f"{TEMP_LIMIT_MAX / 100:.2f}"
        for i in range(CH_NUM):
            for name, v in (("上限", self.high[i]), ("下限", self.low[i])):
                if not TEMP_LIMIT_MIN <= v <= TEMP_LIMIT_MAX:
                    errs.append(f"CH{i + 1} {name} {v / 100:.2f} °C 超出 {lo_txt}~{hi_txt} °C")
            if self.low[i] >= self.high[i]:
                errs.append(f"CH{i + 1} 下限 {self.low[i] / 100:.2f} °C 必须小于上限 {self.high[i] / 100:.2f} °C")
        if not 0 <= self.hyst <= HYST_MAX:
            errs.append(f"回差 {self.hyst / 100:.2f} °C 超出 0~10.00 °C")
        if not 1 <= self.slave_addr <= 247:
            errs.append(f"从机地址 {self.slave_addr} 超出 1~247")
        if not 0 <= self.baud_code < len(BAUD_RATES):
            errs.append(f"波特率代码 {self.baud_code} 非法")
        return errs


# ---------------------------------------------------------------- 绑定表
Bindings = list  # list[bytes | None]，长度 CH_NUM


def bindings_to_registers(table: list[bytes | None]) -> list[int]:
    regs: list[int] = []
    for rom in table:
        regs += rom_to_regs(rom)
    return regs


def bindings_from_registers(regs: list[int]) -> list[bytes | None]:
    return [rom_from_regs(regs[i * ROM_REGS:(i + 1) * ROM_REGS]) for i in range(CH_NUM)]


def bindings_validate(table: list[bytes | None]) -> list[str]:
    """与固件 bind_valid 相同：每项为空或合法 DS18B20 ROM，且非空项互不重复。"""
    errs = []
    seen: dict[bytes, int] = {}
    for i, rom in enumerate(table):
        if rom is None:
            continue
        if not rom_valid(rom):
            errs.append(f"工位 {i + 1} 的 ROM {rom_text(rom)} 不合法（家族码须为 28h 且 CRC8 正确）")
        elif rom in seen:
            errs.append(f"ROM {rom_text(rom)} 同时绑定了工位 {seen[rom] + 1} 和工位 {i + 1}")
        else:
            seen[rom] = i
    return errs
