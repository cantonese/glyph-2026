"""Stacked crops: original / rebuild / overlay (red = original only, blue = rebuild only)."""
import sys, pymupdf, numpy as np
from PIL import Image
A = pymupdf.open("inputs/glyph.pdf"); B = pymupdf.open(sys.argv.pop(1))
pno, clip, out = int(sys.argv[1]), tuple(map(float, sys.argv[2].split(","))), sys.argv[3]
dpi = int(sys.argv[4]) if len(sys.argv) > 4 else 300
ims = []
for d in (A, B):
    pm = d[pno - 1].get_pixmap(dpi=dpi, clip=pymupdf.Rect(*clip), colorspace=pymupdf.csGRAY)
    ims.append(np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.stride)[:, :pm.width])
h = min(i.shape[0] for i in ims); w = min(i.shape[1] for i in ims)
a, b = ims[0][:h, :w], ims[1][:h, :w]
ov = np.stack([b, np.maximum(a, b), a], -1)          # dark in both -> dark; only a -> red; only b -> blue
sep = np.full((6, w, 3), 200, np.uint8)
Image.fromarray(np.concatenate([np.stack([a] * 3, -1), sep, np.stack([b] * 3, -1), sep, ov], 0)).save(out)
