# 基于 Modbus RTU 的 8 工位温度巡检与控制系统

课程设计。STM32F103C8T6 下位机：8 路 TMP117 测温，带回差的上下限报警，Modbus RTU 从机，参数掉电保存。PySide6 上位机：实时显示、曲线、参数设置、CSV 导出，并附带 Modbus 从机模拟器，没有硬件也能联调。

## 指标

| 指标 | 要求 | 实现 |
|---|---|---|
| 测温 | 8 工位同时巡检，−20~150 °C，精度 ≤ ±0.3 °C，周期 ≤ 1 s | 8 × TMP117，两路 I2C，1 s 巡检 |
| 报警 | 每路独立上下限，超限点灯并触发蜂鸣器 | 带回差，按键消音 |
| 通信 | Modbus RTU，上位机远程修改参数 | RS485，功能码 03/04/06/16，参数存 Flash |

## 目录

| 目录 | 内容 | 说明文档 |
|---|---|---|
| `hardware/` | 嘉立创EDA 工程导出文件、BOM（含 LCSC C 编号）、Gerber、原理图与 PCB 截图 | [hardware/README.md](hardware/README.md) |
| `firmware/` | PlatformIO + STM32Cube HAL 固件、主机单元测试 | [firmware/README.md](firmware/README.md) |
| `host/` | 上位机、从机模拟器、精度统计工具、pytest 测试 | [host/README.md](host/README.md) |
| `docs/` | 接线说明、寄存器表、实物测试步骤、课设报告素材 | 见下 |

## 文档

1. [接线说明](docs/01_接线说明.md)：底板接口、核心板方向、传感器端子与地址、RS485、ST-Link
2. [寄存器表](docs/02_寄存器表.md)：通信参数、输入/保持寄存器、异常码、报文示例
3. [实物测试步骤](docs/03_实物测试步骤.md)：上电、下载、逐路测试、通信、报警回差、掉电保存、巡检周期、**精度验证**
4. [课设报告素材](docs/04_课设报告素材.md)：方案、电路计算、软件流程图、测试结果、误差分析、问题与改进

## 快速开始（PowerShell 7）

**没有硬件，先联调**：

```powershell
cd host
python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt
python -m tempmon.simulator            # 终端 1：启动模拟器
python -m tempmon.gui --tcp 127.0.0.1:5020   # 终端 2：启动上位机
```

**编译与下载固件**：

```powershell
cd firmware
pio run
pio run -t upload       # ST-Link 接核心板 SWD 排针
```

**测试**：

```powershell
cd host; python -m pytest -q          # 上位机 75 项（含固件 C 代码与模拟器逐帧比对，需要 ziglang）
```

固件主机单元测试见 `firmware/README.md`。

## 当前状态

| 阶段 | 状态 |
|---|---|
| 1 原理图 | 完成，ERC 0 错误 |
| 2 PCB | 完成，DRC 0 错误，已导出 Gerber（**未下单**） |
| 3 固件 | 完成，`pio run` 0 警告，单元测试 58 项通过 |
| 4 上位机 | 完成，pytest 75 项通过 |
| 5 文档 | 完成 |
| 实物验证 | 待打板、购件后按《实物测试步骤》进行 |

**下单打板前请注意**：

- 核心板排母两排间距 15.24 mm 是根据照片换算的，买到核心板后请用卡尺复核；
- TMP117 模块必须引出 ADD0，且模块上不能用电阻或焊盘固定 ADD0（见《接线说明》3.3）。
