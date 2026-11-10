// 改版 DS18B20 —— PCB：电源网络走线加宽到 0.4 mm（15.75 mil）。之后跑 DRC，冲突的段用 08 改回 10 mil
const NETS = ['VBUS', '+5V', '+5V_MCU', '+3V3'];
const lines = (await eda.pcb_PrimitiveLine.getAll()).filter(l => [1, 2].includes(l.getState_Layer()) && NETS.includes(l.getState_Net()));
let n = 0;
for (const l of lines) if (await eda.pcb_PrimitiveLine.modify(l.getState_PrimitiveId(), {lineWidth: 15.748})) n++;
return {power: lines.length, widened: n};
