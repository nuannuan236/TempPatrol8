import json, sys
from PIL import Image, ImageDraw, ImageFont
d = json.load(open(sys.argv[1], encoding='utf-8'))['result']
out = sys.argv[2]
W = 3937.0
S = 0.3  # px per mil
M = 40
img = Image.new('RGB', (int(W * S) + 2 * M, int(W * S) + 2 * M), 'white')
g = ImageDraw.Draw(img)
try:
    font = ImageFont.truetype('arial.ttf', 11)
except Exception:
    font = ImageFont.load_default()
P = lambda x, y: (M + x * S, M + (W - y) * S)
g.rectangle([P(0, W), P(W, 0)], outline='black', width=2)
for t in d['tracks']:
    col = (200, 0, 0) if t[1] == 1 else (0, 0, 220)
    g.line([P(t[2], t[3]), P(t[4], t[5])], fill=col, width=max(1, int(t[6] * S)))
for v in d['vias']:
    x, y = P(v[1], v[2]); g.ellipse([x - 3, y - 3, x + 3, y + 3], outline='green', width=2)
issues = []
boxes = []
for c in d['comps']:
    b = c['b']
    g.rectangle([P(b['minX'], b['maxY']), P(b['maxX'], b['minY'])], outline=(120, 120, 120))
    for p in c['pads']:
        x, y = P(p[1], p[2]); col = (255, 140, 0) if p[0] == '1' else (60, 60, 60)
        g.rectangle([x - 2, y - 2, x + 2, y + 2], fill=col)
    cx, cy = P((b['minX'] + b['maxX']) / 2, (b['minY'] + b['maxY']) / 2)
    g.text((cx - 10, cy - 6), c['ref'], fill='black', font=font)
    if b['minX'] < 0 or b['minY'] < 0 or b['maxX'] > W or b['maxY'] > W:
        issues.append('EDGE ' + c['ref'] + ' ' + str([round(b[k] / 39.37, 1) for k in ('minX', 'minY', 'maxX', 'maxY')]))
    boxes.append((c['ref'], b))
for i in range(len(boxes)):
    for j in range(i + 1, len(boxes)):
        a, A = boxes[i]; bb, B = boxes[j]
        ox = min(A['maxX'], B['maxX']) - max(A['minX'], B['minX'])
        oy = min(A['maxY'], B['maxY']) - max(A['minY'], B['minY'])
        if ox > 0 and oy > 0:
            issues.append('OVERLAP %s-%s %.1fx%.1fmm' % (a, bb, ox / 39.37, oy / 39.37))
img.save(out)
print('\n'.join(issues) if issues else 'no overlaps / edge issues')
