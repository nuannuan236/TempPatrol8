# 硬件（阶段 1：原理图）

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

1. **电源与主控**：Type-C 6P 供电（CC 5.1k 下拉）→ 0.5A 自恢复保险丝 → AMS1117-3.3（输出 22µF 钽电容，依数据手册稳定性要求）；+5V 经 SS14 给核心板 5V 脚；Blue Pill 核心板 2×1x20 排母（引脚定义依 stm32-base.org）。
2. **温度传感器**：8 路 XH2.54-5P（1=+3V3 2=GND 3=SCL 4=SDA 5=ADD0），I2C1 接 CH1-4、I2C2 接 CH5-8；ADD0 依次接 GND/+3V3/SDA/SCL 得到 0x48/0x49/0x4A/0x4B（TI TMP117 手册 Table 7-2）；4.7k 上拉；I2C1 扩展口（SHT40/OLED）。
3. **RS485通信**：SP3485EN，RO 10k 上拉、DE/RE 10k 下拉，A/B 20k 偏置，120Ω 终端 + JP1 跳线，PSM712 TVS（pin1/2 接 A/B，pin3 接地，依 ProTek 手册），KF301 3P 端子。
4. **报警与人机**：8 路 GPIO → 1k → 红色 LED；S8050 驱动 5V 有源蜂鸣器 + 1N4148W 续流；按键 10k 上拉 + 100nF 去抖。

## MCU 引脚分配

| 功能 | 引脚 |
|---|---|
| I2C1 SCL/SDA（CH1-4、扩展口） | PB6 / PB7 |
| I2C2 SCL/SDA（CH5-8） | PB10 / PB11 |
| RS485 TX / RX / DE | PA9 / PA10 / PA8（USART1） |
| 报警 LED1-8 | PA0, PA1, PA4, PA5, PA6, PA7, PB0, PB1 |
| 蜂鸣器 | PB8 |
| 按键（低有效） | PB9 |
| 运行指示 | PC13（核心板自带 LED） |

## 检查结果

- DRC：0 错误，1 警告（ATTRMATCHCODE：H1/H2 排母 C50984 的库数据缺制造商字段，不影响连接）。
- 未连接引脚仅为有意标注 NC 的核心板空闲引脚（19 个）和按键内部相连的 2、4 脚。

## 板外物料（不在 BOM 中）

STM32F103C8T6 Blue Pill 核心板、8 个 TMP117 模块（需引出 ADD0）、XH2.54 5P 端子线、2.54 跳线帽、ST-Link V2、USB 转 RS485 模块。
