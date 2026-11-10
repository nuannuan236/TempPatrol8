const out = {comps: [], tracks: [], vias: []};
for (const c of await eda.pcb_PrimitiveComponent.getAll()) {
  const id = c.getState_PrimitiveId();
  const b = await eda.pcb_Primitive.getPrimitivesBBox([id]);
  const pads = (await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id)) || [];
  out.comps.push({ref: c.getState_Designator(), x: c.getState_X(), y: c.getState_Y(), rot: c.getState_Rotation(), b,
    pads: pads.map(p => [p.getState_PadNumber(), Math.round(p.getState_X()), Math.round(p.getState_Y()), p.getState_Net() || ''])});
}
for (const t of await eda.pcb_PrimitiveLine.getAll()) out.tracks.push([t.getState_Net(), t.getState_Layer(), Math.round(t.getState_StartX()), Math.round(t.getState_StartY()), Math.round(t.getState_EndX()), Math.round(t.getState_EndY()), t.getState_LineWidth()]);
for (const v of await eda.pcb_PrimitiveVia.getAll()) out.vias.push([v.getState_Net(), Math.round(v.getState_X()), Math.round(v.getState_Y())]);
return out;
