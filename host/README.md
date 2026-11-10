# 上位机与模拟器（阶段 4）

Python 3.12 + PySide6 + pymodbus 3.16 + pyserial。

![上位机连接模拟器](docs/gui_simulator.png)

## 安装（PowerShell 7）

```powershell
cd host
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 没有硬件时联调

开两个终端窗口，先启动模拟器，再启动上位机：

```powershell
python -m tempmon.simulator                 # TCP 127.0.0.1:5020，RTU 帧格式，从机地址 1
python -m tempmon.gui --tcp 127.0.0.1:5020  # 也可以直接运行 python -m tempmon.gui，在界面里选"TCP 模拟器"后点"连接"
```

模拟器的默认场景：

- CH3 在 50~70 °C 之间慢速摆动，用来演示超上限报警和回差；
- CH5 在 −2~4 °C 之间摆动，用来演示超下限；
- 其余通道在 22~40 °C 附近小幅波动。

模拟器常用参数：

- `--fault 6`：模拟 CH6 传感器掉线（可重复写多次）；
- `--addr 3`：设置从机地址；
- `--verbose`：打印每一帧的收发内容；
- `--serial COM5 --baud 9600`：改走串口。可以配合虚拟串口对（如 com0com），也可以经 USB-485 转换器与另一台电脑上的上位机对接。

模拟器的协议逻辑与固件一致。`tests/test_firmware_equivalence.py` 把固件 C 代码编译成 DLL，与模拟器逐帧比对 3000 个随机请求，两边的应答字节和参数状态完全相同。

## 连接真实下位机

USB 转 RS485 模块的 A、B 分别接底板 J2 的 A、B，GND 接 GND。然后：

```powershell
python -m tempmon.gui --serial COM5 --baud 9600 --addr 1
```

也可以在界面里选择串口号、波特率、从机地址后点"连接"。

## 界面功能

| 区域 | 功能 |
|---|---|
| 通信设置 | 串口或 TCP 模拟器、波特率、从机地址；连接、断开 |
| 实时温度 | 8 张通道卡片：温度、状态、当前上下限。颜色：绿色正常，红色超上限，蓝色超下限，橙色传感器故障，灰色未使能 |
| 温度曲线 | 8 路曲线，时间窗可选 1~60 分钟，可勾选显示哪些通道；"导出 CSV"把内存中的记录（最多 24 小时）导出为 UTF-8 带 BOM 的 CSV，Excel 可直接打开 |
| 控制参数 | 每路使能和上下限、回差、从机地址、波特率。"读取参数"和"写入参数"写入前先在本地校验（下限必须小于上限、范围合法），下位机返回的异常码会翻译成中文提示 |
| 按钮 | 消音或取消消音、恢复默认（需确认）、把 CH1 的上下限复制到全部通道 |
| 报警与事件记录 | 报警发生和恢复、通信中断和恢复、参数写入结果，带时间戳 |

每秒轮询一次（读输入寄存器 0~19）。通信放在独立线程，串口超时不会让界面卡住。连续 3 次通信失败时提示检查接线、地址和波特率。

## 测试

```powershell
cd host
python -m pytest -q          # 75 项
```

| 文件 | 内容 |
|---|---|
| `tests/test_crc.py` | CRC16：标准校验值 0x4B37、规范中的示例帧、随机单比特错误全部检出 |
| `tests/test_regmap.py` | 寄存器地址与默认值和固件源码自动比对、温度编解码、状态位、参数打包与校验 |
| `tests/test_slave_model.py` | 模拟器协议：03/04/06/16、各异常码、整体校验后原子生效、广播、丢弃坏帧、故障判定、报警回差 |
| `tests/test_integration.py` | 模拟器 + pymodbus 通信层端到端：读快照、写读参数、异常码上报、消音与恢复默认、CSV 导出 |
| `tests/test_firmware_equivalence.py` | 固件 C 代码与模拟器逐帧比对（需要 `pip install ziglang`，未安装时自动跳过） |
| `tests/test_accuracy.py` | 精度统计工具：读 CSV、选时间段、误差与合格判定 |

## 精度验证数据处理

把上位机导出的 CSV 交给 `tempmon.accuracy`，统计每路的平均值、标准差、对参考温度的误差和合格判定。具体用法见 `docs/03_实物测试步骤.md` 第 10 步：

```powershell
python -m tempmon.accuracy ice.csv --ref 0 --ref-unc 0.02 --last 120
```

## 代码结构

| 文件 | 内容 |
|---|---|
| `tempmon/crc.py` | CRC16 |
| `tempmon/regmap.py` | 寄存器地址、编解码、`Snapshot`、`Params`（与固件 regmap.h 一致） |
| `tempmon/alarm.py` | 带回差报警判断（与固件 alarm.c 一致） |
| `tempmon/slave_model.py` | 从机模型：协议处理与 8 路温度模拟 |
| `tempmon/simulator.py` | 模拟器入口：TCP / 串口 |
| `tempmon/link.py` | pymodbus 主站封装 |
| `tempmon/gui.py` | PySide6 界面 |
