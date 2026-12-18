# TempPatrol8 · 基于 Modbus RTU 的 8 工位温度巡检与控制系统

课程设计项目（已结题）。从原理图、PCB、固件、上位机到文档全部开源，按阶段提交，git 历史可以看到完整的设计过程。

- **下位机**：STM32F103C8T6（Blue Pill 核心板）+ 自制底板。8 个 DS18B20 防水探头并联在一条 1-Wire 总线上，按 ROM 码绑定到工位；每路独立上下限报警（带回差）；探头掉线、CRC 错误、总线短路作为"传感器故障"单独报警；Modbus RTU 从机（RS485）；参数和绑定表掉电保存。
- **上位机**：PySide6 + pymodbus。实时显示、温度曲线、参数设置、探头绑定（手捂辨认、逐个插入向导）、CSV 导出。自带 Modbus 从机模拟器，**没有硬件也能跑起来**。

![PCB 顶层](hardware/screenshots/pcb_top_view.png)

## 系统结构

```
 DS18B20 ×8 ──┐
 (XH2.54-3P)  ├─ 1-Wire (PB12, 4.7k 上拉) ─┐
              ┘                             │
                                   ┌────────┴────────┐   RS485 (SP3485)    ┌──────────────┐
  报警 LED ×8 / 蜂鸣器 / 按键 ─────┤ STM32F103C8T6   ├──── Modbus RTU ─────┤ PC 上位机     │
                                   │ 巡检·报警·Flash │                     │ PySide6      │
  I2C1 扩展口 J11 (可选) ──────────┤                 │                     └──────────────┘
                                   └─────────────────┘
```

## 指标

| 指标 | 课题要求 | 实现（v2，DS18B20 版） |
|---|---|---|
| 测温 | 8 工位，−20~150 °C，±0.3 °C，周期 ≤ 1 s | 8 × DS18B20 单总线，巡检周期约 0.86 s；量程 −20~125 °C，精度按手册（−10~85 °C 为 ±0.5 °C），**达不到 ±0.3 °C**，原因和升级方案见 [docs/06](docs/06_精度限制与升级方案.md) |
| 报警 | 每路独立上下限，声光报警 | 带回差，按键消音；传感器故障单独报警 |
| 通信 | Modbus RTU，远程改参数 | 功能码 03/04/06/16，参数与工位绑定存 Flash |

满足 ±0.3 °C 的 **v1（TMP117 版）** 完整保留在标签 [`v1-tmp117`](https://github.com/nuannuan236/TempPatrol8/tree/v1-tmp117)。

## 目录

| 目录 | 内容 |
|---|---|
| [`hardware/`](hardware/) | 嘉立创EDA 工程导出（`.epro2`，可直接导入）、BOM（含 LCSC 编号）、Gerber、原理图与 PCB 截图 |
| [`firmware/`](firmware/) | PlatformIO + STM32Cube HAL 固件；主机单元测试（含位级 1-Wire 总线模拟） |
| [`host/`](host/) | 上位机、从机模拟器、精度统计工具、pytest 测试 |
| [`docs/`](docs/) | 接线、寄存器表、实物测试步骤、报告素材、采购清单、精度与升级方案 |
| [`tools/eda/`](tools/eda/) | 通过 API 驱动嘉立创EDA 画原理图、布 PCB 的脚本 |

## 快速开始（Windows / PowerShell）

**没有硬件：模拟器 + 上位机**

```powershell
cd host
python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt
python -m tempmon.simulator                         # 终端 1：模拟器（TCP 5020，8 个探头已绑定）
python -m tempmon.gui --tcp 127.0.0.1:5020          # 终端 2：上位机
python -m tempmon.simulator --unbound --plug-demo   # 也可以演示"逐个插入向导"
```

**编译、下载固件**（需要 [PlatformIO](https://platformio.org/)）

```powershell
cd firmware
pio run
pio run -t upload       # ST-Link 接核心板 SWD 排针
```

**测试**

```powershell
cd host; python -m pytest -q    # 101 项，含"固件 C 代码 ↔ 模拟器"逐帧比对（需要 pip install ziglang）
```

固件的主机单元测试（210 项）命令见 [firmware/README.md](firmware/README.md)。

## 文档

1. [接线说明](docs/01_接线说明.md)
2. [寄存器表](docs/02_寄存器表.md)
3. [实物测试步骤](docs/03_实物测试步骤.md)
4. [课设报告素材](docs/04_课设报告素材.md)
5. [采购清单](docs/05_采购清单.md)
6. [精度限制与升级方案](docs/06_精度限制与升级方案.md)

## 原理图

| | |
|---|---|
| ![电源与主控](hardware/screenshots/sch_1_电源与主控.png) | ![温度传感器](hardware/screenshots/sch_2_温度传感器.png) |
| ![RS485通信](hardware/screenshots/sch_3_RS485通信.png) | ![报警与人机](hardware/screenshots/sch_4_报警与人机.png) |

## 状态与说明

- 原理图 ERC 0 错误；PCB 100×100 mm 双层，DRC 0 错误；固件 `pio run` 0 警告；单元测试与上位机测试全部通过。
- 本仓库**没有实物测试数据**。如果要自己打板，请先看 [docs/03](docs/03_实物测试步骤.md)，并注意：
  - 核心板两排排母间距 15.24 mm 是按照片换算的，买到核心板后用卡尺复核；
  - 市面上的 DS18B20 防水探头大多是仿品，挑选方法见 [docs/05](docs/05_采购清单.md)；
  - 探头线色因卖家而异，接线前用万用表核对 VCC / DQ / GND。
- `CLAUDE.md` 是开发过程中给 AI 助手的交接笔记，记录了设计决定和嘉立创EDA API 的坑，留作参考。
