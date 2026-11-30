import sys, json
here = sys.argv[0].rsplit("/", 1)[0]
src = open(here + "/decode_all.py").read().split("# glyphs to decode")[0]
sys.argv = ["x", "data/ccli/pdf/glyph.pdf", "data/ccli/glyph2002_glyphs.json", "/dev/null"]
exec(src)
from PIL import Image
gm = json.load(open("data/ccli/glyph2002_glyphs.json", encoding="utf-8"))
bold = json.load(open(here + "/bold_glyphs.json", encoding="utf-8"))
fonts = ["data/external/winxp-sp3-tw/I386/mingliu.ttc", "/Library/Fonts/DFT_M5.ttc", "/Library/Fonts/DFT_M7.ttc", "/Library/Fonts/DFT_TM7.ttc", "/Library/Fonts/DFT_N5.ttc"]
faces = [freetype.Face(f, 0) for f in fonts]
items = [(k, v) for k, v in bold.items() if ord(gm[k]["char"][0]) > 0x2E80][:10]
rows = []
for k, v in items:
    ppem = v["ppem"]; frame(ppem); q = bitmap(v["xref"], ppem)
    cells = [q] + [render(f, ord(gm[k]["char"]), ppem) for f in faces]
    N = max(c.shape[0] for c in cells)
    rows.append(np.concatenate([np.pad(c, ((0, N - c.shape[0]), (4, 4 + N - c.shape[1]))) for c in cells], 1))
W = max(r.shape[1] for r in rows)
im = np.concatenate([np.pad(r, ((4, 4), (0, W - r.shape[1]))) for r in rows], 0)
Image.fromarray((~im * 255).astype(np.uint8)).save(here + "/bold_view.png")
print([ (gm[k]["char"], v["ppem"]) for k, v in items])
