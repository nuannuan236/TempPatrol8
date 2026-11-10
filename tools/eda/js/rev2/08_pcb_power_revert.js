// 改版 DS18B20 —— PCB：把 DRC 冲突里的电源走线改回 10 mil。
// 需要先拼接一个定义 IDS 的文件：echo "const IDS = $(python tools/eda/py/drc_conflict_ids.py drc.json);" > ids.js
// python tools/eda/eda_run.py ids.js tools/eda/js/rev2/08_pcb_power_revert.js
const NETS = ['VBUS', '+5V', '+5V_MCU', '+3V3'];
const set = new Set(IDS);
const out = [];
for (const l of await eda.pcb_PrimitiveLine.getAll()) {
  if (set.has(l.getState_PrimitiveId()) && NETS.includes(l.getState_Net()) && l.getState_LineWidth() > 10) {
    await eda.pcb_PrimitiveLine.modify(l.getState_PrimitiveId(), {lineWidth: 10});
    out.push(l.getState_Net());
  }
}
return {reverted: out.length, nets: out};
