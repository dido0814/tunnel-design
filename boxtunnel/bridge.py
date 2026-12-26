"""靜態網頁用：把一組輸入算成網頁要的 JSON。只需要 numpy，不出計算書與 DXF。"""
import json


def calc(text):
    from . import design, model, params, solver
    try:
        p = params.parse(json.loads(text))
    except params.InputError as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)
    M = {k: model.build(p, k) for k in (("uniform", "spring") if p.ENV == "both" else ("uniform",))}
    r = design.run(M, {k: solver.solve(m) for k, m in M.items()})
    m = M["uniform"]
    env = [dict(v=q.vertical, f=round(q.fixed, 3), p=[[round(q.start + x.s, 3), round(x.hi, 3), round(x.lo, 3)] for x in r.eu[k]]) for k, q in m.members.items()]
    return json.dumps(dict(
        fail=r.failures, warn=r.warnings, h=m.h, xs=m.xs, env=env, cut=[m.cuts.slab, m.cuts.wall, m.cuts.sup],
        bars=[[n, design.ROLE[k], f"{r.bars[k][0]}@{r.bars[k][1]:g}" if k in r.bars else "不需設置", k] for k, n in sorted(r.marks.items(), key=lambda v: v[1])],
        checks=[[c.label, round(c.Mu, 2), c.chk.why, round(c.chk.r, 2)] for c in r.checks.values()],
        shear=[[k, round(s.v, 2), round(s.va, 2), round(s.v / s.va, 2)] for k, s in r.shear.items()],
        q=round(max(r.qmax, r.qs.max if r.qs else 0), 2)), ensure_ascii=False)
