# 基于 Modbus RTU 的 8 工位温度巡检与控制系统

课程设计。STM32F103C8T6 下位机：8 个 DS18B20 防水探头并联在一条 1-Wire 总线上，按 ROM 码绑定到工位，带回差的上下限报警，传感器故障单独报警，Modbus RTU 从机，参数与绑定掉电保存。PySide6 上位机：实时显示、曲线、参数设置、探头绑定（手捂辨认、逐个插入向导）、CSV 导出，并附带 Modbus 从机模拟器，没有硬件也能联调。

当前为 **v2（DS18B20 版）**。v1（TMP117 版，满足 ±0.3 °C 精度）完整保存在 git 标签 `v1-tmp117`。

## 指标

| 指标 | 要求 | v2 实现 |
|---|---|---|
| 测温 | 8 工位同时巡检，−20~150 °C，精度 ≤ ±0.3 °C，周期 ≤ 1 s | 8 × DS18B20，一条 1-Wire 总线，1 s 巡检；**量程 −20~125 °C，精度以 DS18B20 手册为准（−10~85 °C ±0.5 °C），不满足 ±0.3 °C**，见 [精度限制与升级方案](docs/06_精度限制与升级方案.md) |
| 报警 | 每路独立上下限，超限点灯并触发蜂鸣器 | 带回差，按键消音；探头掉线、CRC 错误、总线短路等作为传感器故障单独报警 |
| 通信 | Modbus RTU，上位机远程修改参数 | RS485，功能码 03/04/06/16，参数与工位绑定存 Flash |

## 目录

| 目录 | 内容 | 说明文档 |
|---|---|---|
| `hardware/` | 嘉立创EDA 工程导出文件、BOM（含 LCSC C 编号）、Gerber、原理图与 PCB 截图 | [hardware/README.md](hardware/README.md) |
| `firmware/` | PlatformIO + STM32Cube HAL 固件、主机单元测试（含位级 1-Wire 总线模拟） | [firmware/README.md](firmware/README.md) |
| `host/` | 上位机、从机模拟器、精度统计工具、pytest 测试 | [host/README.md](host/README.md) |
| `docs/` | 接线说明、寄存器表、实物测试步骤、课设报告素材、采购清单、精度限制与升级方案 | 见下 |
| `tools/eda/` | 嘉立创EDA 自动化脚本（`rev2/` 为 DS18B20 改版脚本） | [tools/eda/README.md](tools/eda/README.md) |

## 文档

1. [接线说明](docs/01_接线说明.md)：底板接口、核心板方向、DS18B20 探头接线与绑定、线长与拓扑、RS485、ST-Link
2. [寄存器表](docs/02_寄存器表.md)：通信参数、输入/保持寄存器、读取结果码、绑定表、异常码、报文示例
3. [实物测试步骤](docs/03_实物测试步骤.md)：上电、下载、探头绑定与故障、通信、报警回差、掉电保存、巡检周期、1-Wire 波形、**精度验证与仿品筛选**
4. [课设报告素材](docs/04_课设报告素材.md)：方案、电路计算、软件流程图与状态机、测试结果、误差分析、问题与改进
5. [采购清单](docs/05_采购清单.md)：板上元件、板外物料、**探头挑选建议**
6. [精度限制与升级方案](docs/06_精度限制与升级方案.md)：DS18B20 的精度、仿品、线材耐温；改用 TMP117 或 PT1000 的方案

## 快速开始（PowerShell 7）

**没有硬件，先联调**：

```powershell
cd host
python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt
python -m tempmon.simulator                         # 终端 1：启动模拟器（8 个探头已绑定）
python -m tempmon.gui --tcp 127.0.0.1:5020          # 终端 2：启动上位机
python -m tempmon.simulator --unbound --plug-demo   # 或者：演示"逐个插入向导"
```

**编译与下载固件**：

```powershell
cd firmware
pio run
pio run -t upload       # ST-Link 接核心板 SWD 排针
```

**测试**：

```powershell
cd host; python -m pytest -q          # 上位机 101 项（含固件 C 代码与模拟器逐帧比对、界面端到端，需要 ziglang）
```

固件主机单元测试（210 项）见 `firmware/README.md`。

## 当前状态

| 阶段 | v2 状态 |
|---|---|
| 1 原理图 | 完成，ERC 0 错误 |
| 2 PCB | 完成，DRC 0 错误，37/37 网络布通，已导出 Gerber（**未下单**） |
| 3 固件 | 完成，`pio run` 0 警告，主机单元测试 210 项通过 |
| 4 上位机 | 完成，pytest 101 项通过 |
| 5 文档 | 完成 |
| 实物验证 | **未进行**：待打板、购件后按《实物测试步骤》进行。1-Wire 实际波形、周期时间、精度都还没有实测 |

**下单打板前请注意**：

- 核心板排母两排间距 15.24 mm 是根据照片换算的，买到核心板后请用卡尺复核；
- 3D 视图中 XH 3P 端子的朝向尚未人工确认（在嘉立创EDA 中打开 PCB 按 3 查看）；
- 探头线色因卖家而异，第一次接线前用万用表核对 VCC / DQ / GND。
