"""一次跑完：尺寸 → 模型 → 分析 → 檢核配筋 → 計算書＋設計圖。

  python -m boxtunnel.pipeline 輸入.json 輸出資料夾 [--sap]"""
import argparse
import json
import os
import zipfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS
from . import design, drawing, model, params, plots, report, solver

LABEL = {"uniform": "範本工況", "spring": "補強工況"}


def run(raw, folder, sap=False, log=print):
    p = params.parse(raw)
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    models = {k: model.build(p, k) for k in (("uniform", "spring") if p.ENV == "both" else ("uniform",))}
    log("內建求解器分析…")
    own = {k: solver.solve(m) for k, m in models.items()}
    res, comp = own, []
    if sap:
        from . import sap as SAP
        res = SAP.run(models, out, os.environ.get("SAP2000_EXE"), log)
        for k, m in models.items():
            rows = sorted(solver.compare(res[k], own[k], m.cases), key=lambda x: -x[1])
            comp += [(LABEL[k], *x) for x in (rows[:5] if k == "spring" else sorted(rows))]
    bal = []
    for k, m in models.items():
        for c in [c for c in m.cases if len(c) == 1]:
            x = sum(v[1] for v in res[k]["react"][c].values())
            y = -model.total_fz(m, c)
            bal.append((LABEL[k], c, x, y, abs(x - y) <= 0.005 * abs(y) + 0.01))
    log("檢核與配筋…")
    m = models["uniform"]
    r = design.run(models, res)
    if any(not x[-1] for x in bal):
        r.failures.insert(0, "反力合計與載重不符，分析結果不可採用")
    if any(not x[-1] for x in comp):
        r.failures.insert(0, "SAP2000 與內建求解器的彎矩差異超過容許值，請先查明原因")
    log("繪製設計圖…")
    today = date.today().isoformat()
    note = f"{today}　{'SAP2000 分析' if sap else '試算，未經 SAP2000'}" + ("　檢核不符" if r.failures else "")
    rows = drawing.schedule(m, r)
    plots.loads(m, out / "loads.png")
    plots.envelope(m, r.env, out / "envelope.png")
    sheets = [("S-01_結構尺寸圖", drawing.outline(m, note)), ("S-02_配筋圖", drawing.rebar(m, r, note, rows))]
    dxf = drawing.save(sheets, out, out / "設計圖.pdf", png=out / "drawing-{}.png")
    log("撰寫計算書…")
    source = "SAP2000 分析結果，並以內建求解器核對。" if sap else "程式內建平面構架求解器（矩陣法，與公司試算表同法）。"
    report.write(out / "結構計算書.docx", NS(m=m, r=r, res=res, sap=sap, source=source, compare=comp, balance=bal, spring="spring" in models, rows=rows, dir=out, date=today))
    (out / "輸入.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
    files = [out / "結構計算書.docx", out / "設計圖.pdf", *dxf, *(out / f"model_{k}.sdb" for k in models if sap), out / "輸入.json"]
    files = [f for f in files if f.exists()]
    with zipfile.ZipFile(out / "全部成果.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f.name)
    log("完成")
    return dict(sap=sap, failures=r.failures, warnings=r.warnings, concrete=round(drawing.concrete(m), 2), steel=round(sum(q[7] for q in rows)),
                bars=[dict(no=q[0], role=q[1], bar=f"{q[2]}@{q[3]}" if q[7] else "不需設置") for q in rows],
                checks=[dict(label=c.label, M=round(c.Mu, 2), Mt=round(c.Mt, 2), use=round(c.chk.r, 2), why=c.chk.why, ok=c.chk.ok) for c in r.checks.values()],
                shear=[dict(label=k, use=round(s.v / s.va, 2), ok=s.ok) for k, s in r.shear.items()],
                files=["全部成果.zip"] + [f.name for f in files])


def main():
    a = argparse.ArgumentParser()
    a.add_argument("input")
    a.add_argument("output")
    a.add_argument("--sap", action="store_true", help="用本機 SAP2000 分析")
    a = a.parse_args()
    r = run(json.loads(Path(a.input).read_text(encoding="utf-8-sig")), a.output, a.sap)
    print("\n".join(["不符合：" + x for x in r["failures"]] + ["注意：" + x for x in r["warnings"]]) or "檢核全部符合")


if __name__ == "__main__":
    main()
