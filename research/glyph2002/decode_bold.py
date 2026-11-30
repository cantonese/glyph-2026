"""Second pass for the bold headings: candidates are MingLiU 3.21 overstruck right by k px (Windows simulated bold),
k ≈ ppem / 30 in stage 1 (half resolution, whole pool), k = 1..6 in stage 2 (full resolution, top 10)."""
import sys, json
here = sys.argv[0].rsplit("/", 1)[0]
src = open(here + "/decode_all.py").read().split("# glyphs to decode")[0]
PDF, GLYPHS, PROSE, BOLD_OUT = sys.argv[1:5]
sys.argv = ["x", PDF, GLYPHS, "/dev/null"]
exec(src)
r = json.load(open(PROSE, encoding="utf-8"))
low = {k: v for k, v in r.items() if v["iou"] < 0.8 and v["font"] != "Times New Roman"}
face = freetype.Face("data/external/winxp-sp3-tw/I386/mingliu.ttc", 0)
allow = FONTS["MingLiU 3.21"][1]
pool = sorted(cp for cp, _ in face.get_chars() if allow(cp))
def overstrike(c, k):
    out = c.copy()
    for d in range(1, k + 1): out |= np.roll(c, d, 1)
    return out
def corr_best(Fq, nq, FR, nR, shape, rr):
    corr = np.fft.irfft2(Fq[None] * np.conj(FR), s=shape)
    win = np.concatenate([corr[:, :, :rr + 1], corr[:, :, -rr:]], 2); win = np.concatenate([win[:, :rr + 1], win[:, -rr:]], 1)
    inter = win.reshape(win.shape[0], -1).max(1); return inter / (nq + nR - inter)
by_ppem = collections.defaultdict(list)
for k, v in low.items(): by_ppem[v["ppem"]].append(k)
out = {}
for ppem, keys in sorted(by_ppem.items()):
    N, BY, OX = frame(ppem); rr = max(4, ppem // 12); k1 = max(1, round(ppem / 30))
    half = lambda a: a.reshape(N // 2, 2, N // 2, 2).any(axis=(1, 3)).astype(np.float32)
    cps, R = [], []
    for cp in pool:
        c = render(face, cp, ppem)
        if c is not None and c.any(): cps.append(cp); R.append(c)
    Rh = np.stack([half(overstrike(c, k1)) for c in R]); FRh = np.fft.rfft2(Rh); nRh = Rh.sum((1, 2))
    for key in keys:
        q = bitmap(r[key]["xref"], ppem); qh = half(q); Fq = np.fft.rfft2(qh); s = np.zeros(len(cps), np.float32)
        for i in range(0, len(cps), 1500):
            s[i:i + 1500] = corr_best(Fq, qh.sum(), FRh[i:i + 1500], nRh[i:i + 1500], qh.shape, max(2, rr // 2))
        top = np.argsort(-s)[:10]; qf = q.astype(np.float32); Fqf = np.fft.rfft2(qf); best = []
        for i in top:
            for kk in range(0, 7):
                c = overstrike(R[i], kk).astype(np.float32)
                best.append((float(corr_best(Fqf, qf.sum(), np.fft.rfft2(c[None]), np.array([c.sum()]), q.shape, rr)[0]), chr(cps[i]), kk))
        best.sort(reverse=True)
        nxt = next(b for b in best if b[1] != best[0][1])
        out[key] = {"char": best[0][1], "font": "MingLiU 3.21 bold", "overstrike": best[0][2], "iou": round(best[0][0], 3),
                    "next": [nxt[1], round(nxt[0], 3)], "ppem": ppem, "xref": r[key]["xref"], "plain": [r[key]["char"], r[key]["iou"]]}
    print(ppem, len(keys), "done", flush=True)
json.dump(out, open(BOLD_OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
sc = sorted(v["iou"] for v in out.values())
print(len(out), "re-decoded; IoU min", sc[0], "median", sc[len(sc) // 2], "| changed from plain:", sum(v["char"] != v["plain"][0] for v in out.values()))
