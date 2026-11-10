import json, sys, collections
d = json.load(open(sys.argv[1], encoding='utf-8'))['result']
r = d.get('result') or []
errs = []
def walk(node, path):
    if isinstance(node, dict) and 'errorType' in node:
        errs.append((path, node)); return
    if isinstance(node, dict):
        for x in node.get('list', []): walk(x, path + [node.get('name', '')])
    elif isinstance(node, list):
        for x in node: walk(x, path)
walk(r, [])
c = collections.Counter('/'.join(p) for p, _ in errs)
print('total errors:', len(errs))
for k, v in c.most_common(): print(f'  {v:4d}  {k}')
objs = set()
for p, e in errs:
    objs.update(e.get('objs') or [])
json.dump({'objs': sorted(objs), 'samples': [{'path': '/'.join(p), 'o1': e.get('obj1'), 'o2': e.get('obj2'), 'layer': e.get('layer'), 'pos': e.get('pos'), 'expl': e.get('explanation', {}).get('param')} for p, e in errs[:80]]}, open(sys.argv[2], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
for p, e in errs[:12]:
    print('/'.join(p), '|', (e.get('obj1') or {}).get('suffix'), '<->', (e.get('obj2') or {}).get('suffix'), '|', e.get('layer'), (e.get('explanation') or {}).get('param', {}).get('minDistance'))
