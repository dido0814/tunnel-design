"""中性模型：取 1 m 寬平面構架，單位 tf、m。SAP2000 與獨立求解器讀同一份，才能互相核對。
原點在左邊牆中心線與底版中心線交點，X 向右、Z 向上。桿件局部 1 軸：版 +X、牆 +Z。M>0 表示版下緣、牆 -X 側受拉。

兩種模型：
  uniform 依公司範本：底版反力均佈，各孔同時載重，工況 a～e。
  spring  補強工況：底版為垂直土彈簧，輪重沿頂版移動、各孔分別載重。"""
import math
from collections import defaultdict
from types import SimpleNamespace as NS

GC = 2.4
CASES = {"a": "箱涵自重＋覆土重＋側向土壓 type 1（0.25γh）", "b": "箱涵自重＋覆土重＋側向土壓 type 2（0.5γh）",
         "c": "活載重", "d": "箱涵內水重與內水壓", "e": "活載重引致之側土壓（相當 60 cm 覆土）"}
COMBOS = {"I": "a", "II": "b", "III": "ac", "IV": "bce", "V": "ad", "VI": "bd", "VII": "acd", "VIII": "bcde"}


def live(p, legacy=False):
    """輪重：回傳 kind(point/patch/area/None)、集中力 PL (tf/m)、分佈載重 w (tf/m2)、分佈寬 a (m)、衝擊 I。"""
    if not p.vehicle:
        return NS(kind="area" if p.TYPE == "plain" and p.Q > 0 else None, PL=0.0, w=p.Q if p.TYPE == "plain" else 0.0, a=0.0, I=0.0)
    I = 0.3 if p.D <= 0.3 else 0.2 if p.D <= 0.6 else 0.1 if p.D <= 0.9 else 0.0
    W = p.P * (1 + p.OL / 100) * (1 + I)
    if p.D <= 0.6:
        return NS(kind="point", PL=W / (1.2 + 0.06 * (p.S if p.N > 1 else p.S + p.TW)), w=0.0, a=0.0, I=I)
    if p.D > (p.N * p.S + (p.N - 1) * p.TM if p.N > 1 else max(p.S, 2.4)):
        return NS(kind=None, PL=0.0, w=0.0, a=0.0, I=I)
    b = 1.75 * p.D
    # 規範 4.4 節：相鄰輪重的分佈面積重疊時，全部輪重均佈於外圍面積。
    # 橫向：兩車並排，輪距 1.8、相鄰車輪 1.2 m；行車方向：後兩軸相距 4.25 m。取強度最大的一組。
    n, sx = max(((n, s) for n, s, gap in ((1, 0.0, 0.0), (2, 1.2, 1.2), (4, 4.8, 1.8)) if b >= gap), key=lambda v: v[0] / (b + v[1]))
    k, sy = max(((k, s) for k, s in ((1, 0.0), (2, 4.25)) if b >= s), key=lambda v: v[0] / (b + v[1]))
    if legacy:
        n, sx, k, sy = 1, 0.0, 1, 0.0
    return NS(kind="patch", PL=0.0, w=n * k * W / ((b + sx) * (b + sy)), a=b + sy, I=I, n=n * k, b=b + sx)


def _mesh(L, ha, hb, d, step):
    pts = []
    for x in sorted({0.0, L, ha, L - hb, L / 2}) + [x for x in (ha + d, L - hb - d) if ha < x < L - hb]:
        if all(abs(x - y) > 0.02 for y in pts):
            pts.append(x)
    pts.sort()
    out = [0.0]
    for x, y in zip(pts, pts[1:]):
        n = max(1, math.ceil((y - x) / step - 1e-9))
        out += [x + (y - x) * i / n for i in range(1, n + 1)]
    return out


def build(p, mode="uniform", legacy=False):
    """legacy=True 重現範本的牆底土壓深度（少算 Tt/2）與單輪分佈，只供回歸測試。"""
    m = NS(p=p, mode=mode, joints={}, frames=[], members={}, dist=defaultdict(dict), nodal=defaultdict(lambda: [0.0, 0.0]), springs={}, live=live(p, legacy))
    h = m.h = p.H + (p.TT + p.TB) / 2
    tw = [p.TW] + [p.TM] * (p.N - 1) + [p.TW]
    m.xs = [0.0]
    for a, b in zip(tw, tw[1:]):
        m.xs.append(m.xs[-1] + a / 2 + p.S + b / 2)
    spans = m.spans = [b - a for a, b in zip(m.xs, m.xs[1:])]
    B = m.xs[-1]
    index = {}

    def joint(x, z):
        k = (round(x, 5), round(z, 5))
        if k not in index:
            index[k] = f"J{len(index) + 1}"
            m.joints[index[k]] = (float(x), float(z))
        return index[k]

    def member(mid, kind, vertical, fixed, start, length, ha, hb, t):
        d = t - p.COVO / 100 - 0.0125
        pts = _mesh(length, ha, hb, d, min(0.25, length / 16))
        els = []
        for k, (u, v) in enumerate(zip(pts, pts[1:]), 1):
            i, j = [joint(fixed, start + s) if vertical else joint(start + s, fixed) for s in (u, v)]
            els.append(NS(name=f"{mid}_{k}", member=mid, i=i, j=j, L=v - u, t=t, vertical=vertical, s0=u, s1=v))
        m.frames += els
        m.members[mid] = NS(id=mid, kind=kind, vertical=vertical, els=els, L=length, ha=ha, hb=hb, t=t, fixed=fixed, start=start, d=d)
    half = [t / 2 for t in tw]
    for i in range(p.N):
        member(f"R{i+1}", "roof", False, h, m.xs[i], spans[i], half[i], half[i + 1], p.TT)
        member(f"B{i+1}", "base", False, 0.0, m.xs[i], spans[i], half[i], half[i + 1], p.TB)
    for i, x in enumerate(m.xs):
        member(f"W{i+1}", "mid" if 0 < i < p.N else "wall", True, x, 0.0, h, p.TB / 2, p.TT / 2, p.TM if 0 < i < p.N else p.TW)

    # ---- 載重 ----
    slabs = {k: [f for i in range(p.N) for f in m.members[f"{k}{i+1}"].els] for k in "RB"}

    def dist(c, f, d, a, b):
        if abs(a) + abs(b) > 1e-12:
            o = m.dist[c].get((f.name, d), (0.0, 0.0))
            m.dist[c][f.name, d] = (o[0] + a, o[1] + b)

    def slab(c, k, q):
        for f in slabs[k]:
            dist(c, f, "Z", q, q)

    def side(c, top, bot):
        """邊牆側壓，正值往箱涵內。"""
        for w, s in (("W1", 1), (f"W{p.N+1}", -1)):
            for f in m.members[w].els:
                a, b = (s * (bot + (top - bot) * z / h) for z in (f.s0, f.s1))
                dist(c, f, "X", a, b)
    P1 = GC * (p.TW * h + p.F ** 2)                                # 邊牆＋上下各一個填角
    P2 = GC * (p.TM * h + 2 * p.F ** 2) if p.N > 1 else 0.0        # 中隔牆＋四個填角
    we = p.GM / 1000 * p.D
    react = {}
    m.info = NS(Wst=GC * p.TT, Wsb=GC * p.TB, P1=P1, P2=P2, We=we, Hw=h, HL=0.5 * p.GM / 1000 * 0.6)
    g = p.GM / 1000
    zt = p.D + p.TT / 2
    zb = h + p.D + (0 if legacy else p.TT / 2)
    for c, k in (("a", 0.25), ("b", 0.5)):
        slab(c, "R", -(GC * p.TT + we))
        slab(c, "B", -GC * p.TB)
        for i in range(p.N + 1):
            w = P2 if 0 < i < p.N else P1
            for f in m.members[f"W{i+1}"].els:
                dist(c, f, "Z", -w / h, -w / h)
        side(c, k * g * zt, k * g * zb)
        react[c] = (GC * (p.TT + p.TB) + we) + (2 * P1 + (p.N - 1) * P2) / B
        setattr(m.info, "H" + c, (k * g * zt, k * g * zb))
    if p.WATER:
        side("d", 0.0, -h)
        slab("d", "B", -h)
        react["d"] = h
    if p.vehicle:
        side("e", m.info.HL, m.info.HL)
        react["e"] = 0.0

    # 活載重：全部以頂版節點力施加
    def wheel(c, i, xc):
        """第 i 孔、中心 xc（孔內座標）。分佈載重超出本孔的部分不計。"""
        mem, tot, L = m.members[f"R{i+1}"], 0.0, spans[i]
        lv = m.live
        if lv.kind == "point":
            j = min((f.j for f in mem.els[:-1]), key=lambda j: abs(m.joints[j][0] - m.xs[i] - xc))
            m.nodal[c, j][1] -= lv.PL
            return lv.PL
        a, b = (0.0, L) if lv.kind == "area" else (max(0.0, xc - lv.a / 2), min(L, xc + lv.a / 2))
        for f in mem.els:
            u, v = max(a, f.s0), min(b, f.s1)
            if v > u:
                w, r = lv.w * (v - u), ((u + v) / 2 - f.s0) / f.L
                m.nodal[c, f.i][1] -= w * (1 - r)
                m.nodal[c, f.j][1] -= w * r
                tot += w
        return tot
    m.scan = []   # (孔, 工況名)
    if m.live.kind and mode == "uniform":
        react["c"] = sum(wheel("c", i, spans[i] / 2) for i in range(p.N)) / B
    elif m.live.kind:
        for i in range(p.N):
            pos = [spans[i] / 2] if m.live.kind == "area" else [f.s1 for f in m.members[f"R{i+1}"].els[:-1]]
            for k, x in enumerate(pos, 1):
                c = f"c{i+1}_{k}"
                wheel(c, i, x)
                m.scan.append((i, c))
    m.react = react
    m.supports = {}
    if mode == "uniform":
        for c, q in react.items():
            if q:
                slab(c, "B", q)
        # 載重自平衡，支承只防止剛體位移，反力應為零
        m.supports = {joint(0, 0): (True, True), joint(B, 0): (False, True)}
    else:
        T = defaultdict(float)
        for f in slabs["B"]:
            T[f.i] += f.L / 2
            T[f.j] += f.L / 2
        T[joint(0, 0)] += p.TW / 2
        T[joint(B, 0)] += p.TW / 2
        m.springs = {j: (0.3 * p.KV * t, p.KV * t, t) for j, t in T.items()}   # 水平取垂直的 0.3 倍（底面摩擦）
    m.cases = [c for c in list(CASES) + [s[1] for s in m.scan] if c in m.dist or any(k == c for k, _ in m.nodal)]
    return m


def total_fz(m, c):
    L = {f.name: f.L for f in m.frames}
    return sum((a + b) / 2 * L[f] for (f, d), (a, b) in m.dist.get(c, {}).items() if d == "Z") + sum(v[1] for (k, _), v in m.nodal.items() if k == c)
