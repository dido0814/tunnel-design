"""更新靜態網頁 docs/ 的計算程式：python build_web.py。改過 boxtunnel 後要重跑。"""
import json
from pathlib import Path
from boxtunnel import params

HERE = Path(__file__).parent
MODULES = ("__init__", "params", "model", "solver", "design", "quantity", "plots", "drawing", "report", "pipeline", "bridge")
src = {f"boxtunnel/{n}.py": (HERE / "boxtunnel" / f"{n}.py").read_text("utf-8") for n in MODULES}
spec = [dict(zip(("key", "group", "label", "unit", "default", "range", "note"), s)) for s in params.SPEC]
for name, d in (("engine.json", src), ("data.json", {"spec": spec})):
    (HERE / "docs" / name).write_text(json.dumps(d, ensure_ascii=False, indent=0), "utf-8")
    print(name, (HERE / "docs" / name).stat().st_size)
