// 改版 DS18B20 —— PCB：（先在 EDA 里"从原理图导入变更"，或跑 importChanges）
// 1. J3~J10（XH 3P）放回原 5P 端子的中心位置，rot 0
// 2. 删除全部铜层走线、圆弧走线和信号过孔（用户已批准整板重新布线）；保留四角安装孔（孔径 > 100 mil）和 GND 铺铜框
const pcb = (await eda.dmt_Pcb.getAllPcbsInfo())[0];
await eda.dmt_EditorControl.openDocument(pcb.uuid);
await new Promise(r => setTimeout(r, 1000));
const out = {};
const pos = {J3: [472, 1181], J4: [1260, 1181], J5: [2047, 1181], J6: [2835, 1181],
             J7: [472, 472], J8: [1260, 472], J9: [2047, 472], J10: [2835, 472]};
const comps = await eda.pcb_PrimitiveComponent.getAll();
out.placed = [];
for (const [ref, [x, y]] of Object.entries(pos)) {
  const c = comps.find(c => c.getState_Designator() === ref);
  await eda.pcb_PrimitiveComponent.modify(c.getState_PrimitiveId(), {x, y, rotation: 0});
  const b = await eda.pcb_Primitive.getPrimitivesBBox([c.getState_PrimitiveId()]);
  const pads = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
  out.placed.push([ref, [b.minX, b.maxX, b.minY, b.maxY].map(Math.round), pads.map(p => p.getState_PadNumber() + '@' + Math.round(p.getState_X()) + ',' + Math.round(p.getState_Y()))]);
}
const lines = (await eda.pcb_PrimitiveLine.getAll()).filter(l => [1, 2].includes(l.getState_Layer()));
out.delLines = lines.length;
if (lines.length) await eda.pcb_PrimitiveLine.delete(lines.map(l => l.getState_PrimitiveId()));
const arcs = ((await eda.pcb_PrimitiveArc.getAll()) || []).filter(a => [1, 2].includes(a.getState_Layer()));
out.delArcs = arcs.length;
if (arcs.length) await eda.pcb_PrimitiveArc.delete(arcs.map(a => a.getState_PrimitiveId()));
const vias = await eda.pcb_PrimitiveVia.getAll();
const sig = vias.filter(v => v.getState_HoleDiameter() < 100);
out.delVias = sig.length;
out.keptVias = vias.filter(v => !sig.includes(v)).map(v => [Math.round(v.getState_X()), Math.round(v.getState_Y()), v.getState_HoleDiameter()]);
if (sig.length) await eda.pcb_PrimitiveVia.delete(sig.map(v => v.getState_PrimitiveId()));
return out;
