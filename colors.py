import sys, json; sys.path.insert(0, "/tmp/spp-neu")
from spp_zu_tcraft import spp
d = spp.SppDatei(sys.argv[1])
m = d.materialien[0]
items = m.roh["stacks"][0]["stack"]["items"]
def kurz(o, t=0, name="", tief=9):
    p = "  " * t
    if t > tief: return
    if isinstance(o, dict):
        c = o.get("__class", "")
        if c == "DataBlending": 
            if o.get("blendingMode") not in (0,): print(p + "blend %s mode=%s op=%s" % (o.get("channelTypes"), o.get("blendingMode"), o.get("opacity")))
            return
        if c in ("DataStroke", "DataBrush", "DataStrokeKey", "Data2DTransformation"): return
        print(p + name + "<" + c + "> " + str(o.get("label") or ""))
        for k, v in o.items():
            if k in ("__class", "label", "uid", "tags", "selection"): continue
            if isinstance(v, (dict, list)): kurz(v, t + 1, k + ": ", tief)
            elif not isinstance(v, bytes) and k in ("channelTypes","color","mode","opacity","enabled","source","sourceLabel","output","value","identifier","alphaMatte","maskInitial","maskEnabled","urlToSbsRes"):
                print(p + "  ." + k + " = " + str(v)[:100])
    elif isinstance(o, list):
        for i, x in enumerate(o): kurz(x, t, name + "[%d]" % i, tief)
for it in items:
    if it.get("label") in ("Black", "Colors"): kurz(it)
