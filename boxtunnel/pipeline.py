"""一次跑完：尺寸 → 模型 → 分析 → 檢核配筋 → 計算書＋設計圖。

  python -m boxtunnel.pipeline 輸入.json 輸出資料夾 [--sap]"""
import argparse
import json
import os
import shutil
import zipfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS
from . import design, drawing, model, params, quantity, solver

LABEL = {"uniform": "範本工況", "spring": "補強工況"}


# 只影響配筋或數量、不影響內力的參數：改了不必重新分析
AFTER = {"BARSET", "METHOD", "QA", "RT", "LIFE", "EXPO", "DL", "LEN", "WW", "SL", "LOSS", "SOIL", "GWL", "ORG", "BY", "NO", "SC"}


def key(p):
    return tuple(str(getattr(p, k)) for k in params.KEYS if k not in AFTER)


def analyse(raw, folder=None, sap=False, log=print):
    """尺寸與載重 → 內力。folder 只在 SAP2000 存模型時需要。"""
    p = params.parse(raw)
    models = {k: model.build(p, k) for k in (("uniform", "spring") if p.ENV == "both" else ("uniform",))}
    log("內建求解器分析…")
    own = {k: solver.solve(m) for k, m in models.items()}
    res, comp = own, []
    if sap:
        from . import sap as SAP
        Path(folder).mkdir(parents=True, exist_ok=True)
        res = SAP.run(models, Path(folder), os.environ.get("SAP2000_EXE"), log)
        for k, m in models.items():
            rows = sorted(solver.compare(res[k], own[k], m.cases), key=lambda x: -x[1])
            comp += [(LABEL[k], *x) for x in (rows[:5] if k == "spring" else sorted(rows))]
    bal = []
    for k, m in models.items():
        for c in [c for c in m.cases if len(c) == 1]:
            x = sum(v[1] for v in res[k]["react"][c].values())
            y = -model.total_fz(m, c)
            bal.append((LABEL[k], c, x, y, abs(x - y) <= 0.005 * abs(y) + 0.01))
    return NS(key=key(p), models=models, res=res, comp=comp, bal=bal, sap=sap, folder=folder)


def evaluate(a, raw):
    """用同一次分析的內力，依目前的配筋與材料檢核。回傳 (範本模型, 檢核結果, 鋼筋表, 數量, 初步判斷, 建議厚度)。"""
    p = params.parse(raw)
    if key(p) != a.key:
        raise params.InputError("尺寸或載重已改，請重新分析")
    models = {k: NS(**{**vars(m), "p": p}) for k, m in a.models.items()}
    m = models["uniform"]
    r = design.run(models, a.res)
    if any(not x[-1] for x in a.bal):
        r.failures.insert(0, "反力合計與載重不符，分析結果不可採用")
    if any(not x[-1] for x in a.comp):
        r.failures.insert(0, "SAP2000 與內建求解器的彎矩差異超過容許值，請先查明原因")
    rows = drawing.schedule(m, r)
    return NS(m=m, r=r, rows=rows, qty=quantity.items(m, rows), judge=design.judge(m, r))


def run(raw, folder, sap=False, log=print, a=None):
    """a 是先前的分析結果；沒給或尺寸不同就重新分析。"""
    from . import plots, report
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    if a is None or a.key != key(params.parse(raw)):
        a = analyse(raw, out, sap, log)
    log("檢核與配筋…")
    e = evaluate(a, raw)
    m, r, rows = e.m, e.r, e.rows
    log("繪製設計圖…")
    today = date.today().isoformat()
    note = f"{today}　{'SAP2000 分析' if a.sap else '試算，未經 SAP2000'}" + ("　檢核不符" if r.failures else "")
    plots.strata(m, out / "strata.png")
    plots.loads(m, out / "loads.png")
    plots.envelope(m, r.env, out / "envelope.png")
    k = (m.p.NO or "S") + "-0"
    sheets = [(f"{k}1_結構尺寸圖", drawing.outline(m, note)), (f"{k}2_配筋圖", drawing.rebar(m, r, note, rows))]
    dxf = drawing.save(sheets, out, out / "設計圖.pdf", png=out / "drawing-{}.png")
    log("撰寫計算書…")
    source = "SAP2000 分析結果，並以內建求解器核對。" if a.sap else "程式內建平面構架求解器（矩陣法，與公司試算表同法）。"
    report.write(out / "結構計算書.docx", NS(m=m, r=r, res=a.res, sap=a.sap, source=source, compare=a.comp, balance=a.bal, spring="spring" in a.models, rows=rows, qty=e.qty, judge=e.judge[0], dir=out, date=today))
    quantity.save(out / "數量計算表.csv", m, e.qty)
    (out / "輸入.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
    sdb = []
    for f in [Path(a.folder) / f"model_{k}.sdb" for k in a.models] if a.sap else []:
        if f.exists():
            sdb.append(out / f.name)
            if f.parent != out:
                shutil.copy(f, out / f.name)
    files = [out / "結構計算書.docx", out / "數量計算表.csv", out / "設計圖.pdf", *dxf, *sdb, out / "輸入.json"]
    with zipfile.ZipFile(out / "全部成果.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f.name)
    log("完成")
    return dict(sap=a.sap, failures=r.failures, warnings=r.warnings, files=["全部成果.zip"] + [f.name for f in files])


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
