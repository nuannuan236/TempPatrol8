// 改版 DS18B20 —— 温度传感器页：放置 8 个 XH2.54-3P（JST B3B-XH-A(LF)(SN)，C144394），位置沿用旧 J3~J10
await openPage('温度传感器');
const pos = {J3: [200, 700], J4: [200, 580], J5: [200, 460], J6: [200, 340], J7: [560, 700], J8: [560, 580], J9: [560, 460], J10: [560, 340]};
const ids = [];
for (const [ref, [x, y]] of Object.entries(pos)) {
  const old = await findByRef(ref);
  if (old) await eda.sch_PrimitiveComponent.delete(old.getState_PrimitiveId());   // 重跑时替换本脚本放的器件
  ids.push(await place(ref, 'C144394', x, y, 90));   // rot 90：引脚朝右，1 脚在上（create 时定角度，不要事后 modify）
}
return await describe(ids);
