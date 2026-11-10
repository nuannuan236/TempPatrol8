// 改版 DS18B20 —— 温度传感器页：删除旧内容（用户已批准整批删除）
// 删除 J3~J10（XH 5P）及其引线标签；删除 R7（I2C2_SDA 上拉）及其引线、电源符号；
// 删除 R6 下端 I2C2_SCL 引线（R6 改作 1-Wire DQ 上拉，下一步重新接）
await openPage('温度传感器');
const out = {};
const comps = await eda.sch_PrimitiveComponent.getAll();
const J = comps.filter(c => /^J([3-9]|10)$/.test(c.getState_Designator() || ''));
const R7 = comps.find(c => c.getState_Designator() === 'R7');
const r7flag = comps.find(c => c.getState_ComponentType() === 'netflag' && c.getState_X() === 1020 && c.getState_Y() === 720);
const wires = await eda.sch_PrimitiveWire.getAll();
const inX = (w, a, b) => { const l = w.getState_Line(); return l[0] >= a && l[0] <= b && l[2] >= a && l[2] <= b; };
const jWires = wires.filter(w => { const l = w.getState_Line(); return l[1] === l[3] && l[1] >= 300 && l[1] <= 730 && (inX(w, 155, 175) || inX(w, 515, 535)); });
const r7Wires = wires.filter(w => { const l = w.getState_Line(); return l[0] === 1020 && l[2] === 1020; });
const r6Wire = wires.filter(w => w.getState_Net() === 'I2C2_SCL');
const r7Sda = wires.filter(w => w.getState_Net() === 'I2C2_SDA' && !jWires.includes(w) && !r7Wires.includes(w));
out.counts = {J: J.length, jWires: jWires.length, r7Wires: r7Wires.length, r6Wire: r6Wire.length, r7flag: !!r7flag, other: r7Sda.length};
const delW = [...jWires, ...r7Wires, ...r6Wire.filter(w => !jWires.includes(w))].map(w => w.getState_PrimitiveId());
out.delWires = await eda.sch_PrimitiveWire.delete(delW);
const delC = [...J, R7, r7flag].filter(Boolean).map(c => c.getState_PrimitiveId());
out.delComps = await eda.sch_PrimitiveComponent.delete(delC);
out.left = (await eda.sch_PrimitiveWire.getAll()).filter(w => /I2C2/.test(w.getState_Net())).length;
return out;
