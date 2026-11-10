// 改版 DS18B20 —— PCB 丝印：标题改 V2.0，底边加端子定义
const out = {};
const all = await eda.pcb_PrimitiveString.getAll();
const title = all.find(s => /^TempPatrol8 V/.test(s.getState_Text()));
out.title = !!(await eda.pcb_PrimitiveString.modify(title.getState_PrimitiveId(), {text: 'TempPatrol8 V2.0  8CH DS18B20 Modbus Temp Monitor'}));
const LEGEND = 'DS18B20 XH2.54-3P:  1=3V3  2=DQ  3=GND   (1-Wire bus on PB12)';
if (!all.some(s => s.getState_Text() === LEGEND)) {
  const s = await eda.pcb_PrimitiveString.create(3, 1969, 220, LEGEND, title.getState_FontFamily(), 45, 6, title.getState_AlignMode(), 0, false, 0, false, false);
  out.legend = !!s;
}
const s2 = (await eda.pcb_PrimitiveString.getAll());
out.strings = [];
for (const s of s2) out.strings.push([s.getState_Text(), (await eda.pcb_Primitive.getPrimitivesBBox([s.getState_PrimitiveId()]))]);
return out;
