"""Stage 1: IoU (max over shifts, FFT) at half resolution against every candidate; stage 2: top 15 at full
resolution over sizes. IoU penalises extra ink, so dense characters no longer win on a heavier bitmap."""
import sys, json, numpy as np, freetype
here = sys.argv[0].rsplit("/", 1)[0]; args = sys.argv[1:]; sys.argv = ["x"]; sys.path.insert(0, here)
import match
from scipy.ndimage import binary_dilation
font_path, index, xref_file, out_file = args[0], int(args[1]), args[2], args[3]
face = freetype.Face(font_path, index)
PUNCT = "：。，、；？！（）｛｝「」『』〔〕【】《》〈〉…—－‧·．,.:;()[]{}<>!?-~/\\'\"*+=_|"
hz = lambda cp: 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF or 0xF900 <= cp <= 0xFAFF
have = {cp for cp, _ in face.get_chars()}
pool = sorted(cp for cp in have if (cp in match.BIG5 and hz(cp)) or chr(cp) in PUNCT)
half = lambda a: a.reshape(64, 2, 64, 2).any(axis=(1, 3)).astype(np.float32)
cands, keep = [], []
for cp in pool:
    cv = match.render(face, cp, 64)
    if cv is None or not cv.any(): continue
    cands.append((half(cv), half(binary_dilation(cv, iterations=1)))); keep.append(cp)
A = np.stack([c[0] for c in cands]); B = np.stack([c[1] for c in cands])
FA, FB = np.fft.rfft2(A), np.fft.rfft2(B); nA, nB = A.sum((1, 2)), B.sum((1, 2))

def iou_full(q, c):
    q = q.astype(np.float32); Fq = np.fft.rfft2(q); best = 0.0
    for cc in (c.astype(np.float32), binary_dilation(c, iterations=1).astype(np.float32)):
        inter = np.fft.irfft2(Fq * np.conj(np.fft.rfft2(cc)), s=q.shape).max()
        best = max(best, float(inter / (q.sum() + cc.sum() - inter + 1e-9)))
    return best

from PIL import Image
def xscale(c, f):
    """Stretch a rendering horizontally by f about its left ink edge (the 2002 font's proportions differ)."""
    if f == 1.0: return c
    ys, xs = np.nonzero(c); x0 = xs.min(); w = c.shape[1]
    a = np.asarray(Image.fromarray(c.astype(np.uint8) * 255).resize((int(round(w * f)), c.shape[0]), Image.BILINEAR)) > 127
    off = int(round(x0 * f)) - x0
    a = a[:, off:] if off >= 0 else np.pad(a, ((0, 0), (-off, 0)))
    out = np.zeros_like(c); out[:, :min(w, a.shape[1])] = a[:, :w]; return out

out = {}
for x in json.load(open(xref_file)):
    q, _ = match.type3_bitmap(x)
    qh = half(q); Fq = np.fft.rfft2(qh); nq = qh.sum()
    s1 = np.zeros(len(keep), np.float32)
    for F, n in ((FA, nA), (FB, nB)):
        for k in range(0, len(keep), 1000):
            inter = np.fft.irfft2(Fq[None] * np.conj(F[k:k + 1000]), s=(64, 64)).reshape(min(1000, len(keep) - k), -1).max(axis=1)
            s1[k:k + 1000] = np.maximum(s1[k:k + 1000], inter / (nq + n[k:k + 1000] - inter + 1e-9))
    top = np.argsort(-s1)[:15]
    scored = sorted(((max(iou_full(q, xscale(match.render(face, keep[i], em), f)) for em in range(58, 76, 2) for f in (0.9, 1.0, 1.1)),
                      chr(keep[i])) for i in top), reverse=True)
    out[x] = [(c, round(v, 3)) for v, c in scored]
json.dump({str(k): v for k, v in out.items()}, open(out_file, "w"), ensure_ascii=False)
print(font_path.split("/")[-1], index, "pool", len(keep), "median best", round(float(np.median([v[0][1] for v in out.values()])), 3))
