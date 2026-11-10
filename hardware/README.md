# 硬件

> **v2（DS18B20 改版）**：原理图、PCB 已改完（2026-11-10）。TMP117 版见标签 `v1-tmp117`。

嘉立创EDA专业版工程：`TempPatrol8`（本地工程目录 `Documents/LCEDA-Pro/projects`），导出副本见 `eda/TempPatrol8.epro2`。

## 文件

| 文件 | 说明 |
|---|---|
| `eda/TempPatrol8.epro2` | 工程导出文件，可在嘉立创EDA中"导入工程"打开 |
| `eda/TempPatrol8_BOM.csv` / `.xlsx` | BOM（UTF-16 编码，Excel 可直接打开），含 LCSC C 编号 |
| `eda/netlist_summary.txt` | 网表摘要：每个网络连接的引脚，及未连接（NC）引脚 |
| `eda/drc_result.json` | 原理图 DRC 结果 |
| `screenshots/sch_*.png` | 4 页原理图导出图 |

## 原理图分页

1. **电源与主控**：Type-C 6P 供电（CC 5.1k 下拉）→ 0.5A 自恢复保险丝 → AMS1117-3.3（输出 22µF 钽电容，依数据手册稳定性要求）；+5V 经 SS14 给核心板 5V 脚；Blue Pill 核心板 2×1x20 排母（引脚定义依 stm32-base.org；料号 HCTL PM254-1-20-Z-8.5，C2897383，原 C50984 缺货）。
2. **温度传感器**：8 路 XH2.54-3P（JST B3B-XH-A(LF)(SN)，C144394；1=+3V3 2=DQ 3=GND），8 个 DS18B20 防水探头全部并联在同一条 1-Wire 总线 OW_DQ → PB12，外部 3.3 V 供电（不用寄生供电，DS18B20 手册 VDD = 3.0~5.5 V）；R6 4.7k 把 DQ 上拉到 +3V3；每个端子旁 100nF 去耦；探头与工位的对应关系由固件按 ROM ID 绑定，与插在哪个端子无关。I2C1 扩展口 J11（SHT40/OLED）及 R4/R5 上拉保留。
3. **RS485通信**：SP3485EN，RO 10k 上拉、DE/RE 10k 下拉，A/B 20k 偏置，120Ω 终端 + JP1 跳线，PSM712 TVS（pin1/2 接 A/B，pin3 接地，依 ProTek 手册），KF301 3P 端子。
4. **报警与人机**：8 路 GPIO → 1k → 红色 LED；S8050 驱动 5V 有源蜂鸣器 + 1N4148W 续流；按键 10k 上拉 + 100nF 去抖。

## MCU 引脚分配

| 功能 | 引脚 |
|---|---|
| 1-Wire DQ（8 个 DS18B20） | PB12（5 V 容忍） |
| I2C1 SCL/SDA（J11 扩展口） | PB6 / PB7 |
| RS485 TX / RX / DE | PA9 / PA10 / PA8（USART1） |
| 报警 LED1-8 | PA0, PA1, PA4, PA5, PA6, PA7, PB0, PB1 |
| 蜂鸣器 | PB8 |
| 按键（低有效） | PB9 |
| 运行指示 | PC13（核心板自带 LED） |

## 检查结果

- DRC：0 错误，1 警告（ATTRMATCHCODE：H1/H2 只改了采购属性，与所用库器件"HDR-F_2.54_1x20P"的属性不一致，不影响连接）。
- 网表：OW_DQ 共 10 个引脚（H2.20 = PB12、J3~J10 的 2 脚、R6.2）；I2C2 网络已全部删除。
- 未连接引脚仅为有意标注 NC 的核心板空闲引脚（20 个，PB10/PB11 新标为 NC，PB12 改为接线）和按键内部相连的 2、4 脚。
- 改版脚本：`tools/eda/js/rev2/01~04_*.js`。

## PCB（阶段 2）

- 双层板 100 × 100 mm，4 个 M3 安装孔（3.2 mm 金属化孔，接 GND，距边 3.5 mm）。
- 设计规则：JLCPCB Capability (Two Layers Board)——默认线宽 0.254 mm、最小间距 0.152 mm、过孔 0.3/0.61 mm。
- 布局：左上电源（Type-C 开口朝上边沿）；左中 RS485（KF301 端子在左边沿，进线口朝板外，已在 3D 视图确认）；右上核心板插座（SWD 端朝右边沿，ST-Link 可直接插）；下半部 8 路 DS18B20 端子（XH2.54-3P）2×4 阵列，每路旁边是对应的报警 LED、限流电阻和 100nF 去耦；底边丝印标注端子定义"1=3V3 2=DQ 3=GND"。
- XH 3P 封装孔径 0.9 mm，与 JST XH 手册 PC board layout（3 针及以上：φ0.9 +0.1/0）一致；H1/H2 排母封装孔 1.2 mm、焊盘 1.8 mm（新料号 C2897383 的库封装是 `-V-F-2`，未换封装，0.64 mm 方针可插入）。
- 核心板排母：两排间距 15.24 mm（600 mil）；俯视时 H1（VB…G）在上、H2（3.3…B12）在下，两排 1 脚都在 SWD 端。间距由 stm32-base.org 顶视/底视照片按 2.54 mm 针距比例测得（5.97 个针距），实物到手后请用卡尺复核。
- 布线（v2 整板重新布线）：嘉立创EDA 自动布线，37/37 网络全部布通（459 段走线、28 个信号过孔）；电源网络（VBUS/+5V/+5V_MCU/+3V3）127 段中 117 段加宽到 0.4 mm，10 段因间距不足保留 0.254 mm（约 0.5 A 以上载流能力，远大于本板约 150 mA 需求）。OW_DQ 由自动布线串接 8 个端子（单总线）。
- 改版脚本：`tools/eda/js/rev2/05~08_*.js`，DRC 冲突对象提取 `tools/eda/py/drc_conflict_ids.py`。
- 铺铜：顶层、底层均铺 GND。
- DRC：0 错误（`eda/pcb_drc_result.json`）。
- 打样文件：`gerber/TempPatrol8_Gerber.zip`（未下单）。

## 板外物料（不在 BOM 中）

STM32F103C8T6 Blue Pill 核心板、8 个 DS18B20 三线防水探头（线长 1~2 m，不超过 3 m；要测到 125 °C 需选硅胶或特氟龙线的高温款）、XH2.54 3P 端子线、2.54 跳线帽、ST-Link V2、USB 转 RS485 模块。挑选建议见 `docs/05_采购清单.md`。
