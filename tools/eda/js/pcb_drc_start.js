globalThis.__drc = {state: 'running', t0: Date.now()};
eda.pcb_Drc.check(true, false, true).then(r => { globalThis.__drc = Object.assign(globalThis.__drc, {state: 'done', result: r, t1: Date.now()}); }).catch(e => { globalThis.__drc = Object.assign(globalThis.__drc, {state: 'error', error: String(e && e.message || e)}); });
return 'started';
