if (globalThis.__ar && globalThis.__ar.state === 'running') return {already: true, since: Date.now() - globalThis.__ar.t0};
globalThis.__ar = {state: 'running', t0: Date.now()};
eda.pcb_Document.autoRouting({layers: [1, 2], cornerStyle: 0, optimization: 1, existingPrimitiveMode: 'keep'})
  .then(r => { globalThis.__ar = Object.assign(globalThis.__ar, {state: 'done', result: r, t1: Date.now()}); })
  .catch(e => { globalThis.__ar = Object.assign(globalThis.__ar, {state: 'error', error: String(e && e.message || e), t1: Date.now()}); });
return {started: true};
