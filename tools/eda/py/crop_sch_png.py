import sys, glob, os
from PIL import Image
# usage: crop.py <dir> <pageIndex 1-based> <x0> <x1> <y0> <y1>  (EDA units, y up) <out>
d, idx, x0, x1, y0, y1, out = sys.argv[1], int(sys.argv[2]), *map(float, sys.argv[3:7]), sys.argv[7]
f = [p for p in glob.glob(os.path.join(d, '*.png')) if os.path.basename(p).startswith('SCH_Schematic1_%d-' % idx)][0]
im = Image.open(f); W, H = im.size
sx, sy = W / 1170.0, H / 825.0
box = (int(x0 * sx), int((825 - y1) * sy), int(x1 * sx), int((825 - y0) * sy))
im.crop(box).save(out); print(im.size, box)
