"""更新靜態網頁 docs/：python build_web.py [計算書.pdf 設計圖.pdf]。改過 boxtunnel 的計算程式後要重跑。"""
import json
import subprocess
import sys
from pathlib import Path
from boxtunnel import bridge, params

HERE = Path(__file__).parent

PRESETS = [("箱涵橋・單孔", dict(N="1", S=4, TT=.45, TB=.45, TW=.4)), ("箱涵橋・雙孔", dict(TT=.45)), ("箱涵橋・三孔", dict(N="3", TT=.45)),
           ("一般箱涵・單孔", dict(TYPE="plain", N="1", D=2)), ("一般箱涵・雙孔", dict(TYPE="plain", D=2)), ("一般箱涵・三孔", dict(TYPE="plain", N="3", D=2))]
out = HERE / "docs"
src = {f"boxtunnel/{n}.py": (HERE / "boxtunnel" / f"{n}.py").read_text("utf-8") for n in ("__init__", "params", "model", "solver", "design", "bridge")}
spec = [dict(zip(("key", "group", "label", "unit", "default", "range", "note"), s)) for s in params.SPEC]
dump = lambda n, d: (out / n).write_text(json.dumps(d, ensure_ascii=False), "utf-8")
dump("engine.json", src)
dump("data.json", {"spec": spec, "presets": [dict(name=n, input=i, result=json.loads(bridge.calc(json.dumps(i)))) for n, i in PRESETS]})
for tag, pdf in zip(("book", "draw"), sys.argv[1:]):
    subprocess.run(["pdftoppm", "-r", "90", "-jpeg", "-jpegopt", "quality=82", pdf, str(out / tag)], check=True)
for f in sorted(out.iterdir()):
    print(f.name, f.stat().st_size)
