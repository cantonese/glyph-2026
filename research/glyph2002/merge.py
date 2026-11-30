import json, sys
S, GL = sys.argv[1], sys.argv[2]
plain = json.load(open(f"{S}/prose_glyphs.json", encoding="utf-8"))
bold = json.load(open(f"{S}/bold_glyphs.json", encoding="utf-8"))
gmap = json.load(open(GL, encoding="utf-8"))
added = 0
for k, v in plain.items():
    b = bold.get(k)
    if b and b["iou"] > v["iou"]:
        src = f"MingLiU 3.21 overstruck +{b['overstrike']} px (simulated bold) at {b['ppem']} px/em, IoU {b['iou']}; next {b['next'][0]} {b['next'][1]}"
        ch = b["char"]
    else:
        src = f"{v['font']} at {v['ppem']} px/em, IoU {v['iou']}; next {v['next'][0]} {v['next'][1]}"
        ch = v["char"]
    gmap[k] = {"char": ch, "source": src, "xref": v["xref"]}
    added += 1
json.dump(gmap, open(GL, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(added, "glyphs added;", len(gmap), "in the map")
