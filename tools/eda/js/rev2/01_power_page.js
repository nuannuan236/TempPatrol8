// 改版 DS18B20 —— 电源与主控页（需 --lib tools/eda/js/sch_lib.js）
// 1. 删除 I2C2（PB10/PB11 = H1.15/H1.16）的引线和标签，两脚改为 NC
// 2. PB12（H2.20）去掉 NC，接 1-Wire 网络 OW_DQ
// 3. H1/H2 排母改用有货的 HCTL PM254-1-20-Z-8.5（C2897383），只改采购属性，封装不变
await openPage('电源与主控');
const out = {};

const i2c2 = (await eda.sch_PrimitiveWire.getAll()).filter(w => /^I2C2_/.test(w.getState_Net()));
out.delI2C2Wires = i2c2.map(w => w.getState_Net());
if (i2c2.length) await eda.sch_PrimitiveWire.delete(i2c2.map(w => w.getState_PrimitiveId()));

const h1 = await findByRef('H1'), h2 = await findByRef('H2');
for (const p of await pinsOf(h1.getState_PrimitiveId())) {
  if (p.n === '15' || p.n === '16') { await eda.sch_PrimitivePin.modify(p.p, {noConnected: true}); out['H1.' + p.n] = 'NC'; }
}
const dq = (await pinsOf(h2.getState_PrimitiveId())).find(p => p.n === '20');
await eda.sch_PrimitivePin.modify(dq.p, {noConnected: false});
out['H2.20'] = await hook(dq, 'OW_DQ');

for (const h of [h1, h2]) {
  await eda.sch_PrimitiveComponent.modify(h.getState_PrimitiveId(), {
    supplier: 'LCSC', supplierId: 'C2897383', manufacturer: 'HCTL(华灿天禄)', manufacturerId: 'PM254-1-20-Z-8.5'});
}
out.H = [];
for (const r of ['H1', 'H2']) { const c = await findByRef(r); out.H.push([r, c.getState_SupplierId(), c.getState_Manufacturer(), c.getState_ManufacturerId()]); }
return out;
