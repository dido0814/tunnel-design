"""網頁與計算程式的介面：輸入 JSON 文字，回傳 JSON 文字。瀏覽器版與本機版共用。"""
import json
import math
from . import params, pipeline
from .design import ROLE
from .model import CASES

LAST = {}   # 最近一次分析。改鋼筋或數量參數時沿用，不重新分析


def clean(v):
    if isinstance(v, float):
        return round(v, 4) if math.isfinite(v) else None
    if isinstance(v, dict):
        return {str(k): clean(x) for k, x in v.items()}
    return [clean(x) for x in v] if isinstance(v, (list, tuple)) else v


def current(raw):
    a = LAST.get("a")
    if a is None or a.key != pipeline.key(params.parse(raw)):
        a = LAST["a"] = pipeline.analyse(raw, log=lambda s: None)
    return a


def summary(a, raw):
    e = pipeline.evaluate(a, raw)
    m, r, I, p = e.m, e.r, e.m.info, e.m.p
    F = a.res["uniform"]["frames"]
    load = {"a": (I.Wst + I.We, I.Ha), "b": (I.Wst + I.We, I.Hb), "c": (None, None), "d": (0, (0, -I.Hw)), "e": (0, (I.HL, I.HL))}
    cases = [dict(id=c, name=CASES[c], top=load[c][0], side=load[c][1], bot=m.react.get(c, 0), live=dict(kind=m.live.kind, PL=m.live.PL, w=m.live.w, a=m.live.a) if c == "c" else None,
                  p={k: [[x.start + s, *(F[c][f.name][q][i] for i in (2, 1, 0))] for f in x.els for q, s in ((0, f.s0), (1, f.s1))] for k, x in m.members.items()}) for c in m.cases]
    return clean(dict(
        sap=a.sap, h=m.h, xs=m.xs, cut=[m.cuts.slab, m.cuts.wall, m.cuts.sup], members=[dict(id=k, v=x.vertical, f=x.fixed) for k, x in m.members.items()], cases=cases,
        env={k: [[m.members[k].start + x.s, x.hi, x.lo, x.V, x.P] for x in v] for k, v in r.env.items()},
        balance=[x[-1] for x in a.bal], compare=[x[-1] for x in a.comp], judge=e.judge[0], suggest=e.judge[1], fail=r.failures, warn=r.warnings,
        bars=[dict(no=n, key=k, role=ROLE[k], bar=list(r.bars[k]) if k in r.bars else None) for k, n in sorted(r.marks.items(), key=lambda v: v[1]) if k != "hn" or p.F > 0],
        checks=[dict(label=c.label, no=[r.marks[x] for x in c.roles], Ms=c.M, Mu=c.Mu, need=c.chk.need, As=c.chk.As, why=c.chk.why, r=c.chk.r) for c in r.checks.values()],
        shear=[dict(label=k, v=s.v, va=s.va, r=s.v / s.va) for k, s in r.shear.items()],
        q=max(r.qmax, r.qs.max if r.qs else 0), qty=e.qty))


def reply(f):
    def g(text, *a):
        try:
            out = f(json.loads(text), *a)
        except params.InputError as e:
            out = {"error": str(e)}
        return json.dumps(out, ensure_ascii=False, allow_nan=False)
    return g


@reply
def calc(raw):
    return summary(current(raw), raw)


@reply
def size(raw):
    """由薄到厚試算，直到初步判斷沒有加厚建議。只改厚度，不改淨空。"""
    p = params.parse({**raw, **dict.fromkeys(("TT", "TB", "TW", "TM"), 1.0), "BARSET": ""})
    up = lambda v: max(math.ceil(v * 20 - 1e-9) / 20, 0.25, math.ceil((p.COVO + p.COVI + 4) / 5) / 20)
    t = {"TT": up(p.S / 12), "TB": up(p.S / 12), "TW": up(max(p.S / 14, p.H / 12)), "TM": up(p.H / 14)}
    for n in range(1, 21):
        q = {**raw, **t, "BARSET": ""}
        rows, sug = pipeline.evaluate(pipeline.analyse(q, log=lambda s: None), q).judge
        if not sug:
            break
        t.update(sug)
    return {"t": t, "n": n, "ok": not sug and all(x[3] != "bad" for x in rows), "bad": [f"{x[0]}：{x[2]}" for x in rows if x[3] == "bad"]}


@reply
def make(raw, folder, log):
    """產生計算書、數量表與設計圖。"""
    return pipeline.run(raw, folder, log=log, a=current(raw))


def fonts(folder):
    """網頁版沒有系統字型，載入隨網頁附的字型。"""
    from ezdxf.fonts import fonts as F
    from matplotlib import font_manager
    font_manager.fontManager.addfont(f"{folder}/font.ttf")
    F.font_manager.build([folder])
