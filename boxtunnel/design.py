"""配筋檢核。依交通部公路橋梁設計規範（98 年版，104、109 年修訂），強度設計法或容許應力法。kgf、cm，每公尺寬。"""
import itertools
import math
from types import SimpleNamespace as NS
from .model import COMBOS
from .params import BARS, column

SPACING = (20, 15, 12.5, 10)
MAIN = ("D13", "D16", "D19", "D22", "D25", "D29", "D32")

# 鋼筋編號依公司範本斷面圖：雙孔（多孔）與單孔不同
MARKS = {
    "multi": {"out": 1, "sup": 2, "in": 3, "cor": 4, "wo": 5, "wi": 6, "mw": 7, "lw": 8, "ls": 9, "hn": 10},
    "single": {"in": 1, "out": 2, "cor": 3, "wi": 4, "wo": 5, "ls": 6, "lw": 7, "hn": 8},
}
ROLE = {"out": "頂底版外側主筋", "sup": "中隔牆處外側加強筋", "in": "頂底版內側主筋", "cor": "角隅外側筋", "wo": "邊牆外側筋", "wi": "邊牆內側筋",
        "mw": "中隔牆立筋（雙面）", "lw": "牆縱向筋（雙面）", "ls": "頂底版縱向筋（雙面）", "hn": "填角斜筋"}


def fsa(bar, p):
    return 1400 if int(bar[1:]) <= p.DL else 1680


def fya(bar, p):
    return 2800 if int(bar[1:]) <= p.DL else 4200


def area(bars):
    return sum(BARS[b][1] * 100 / s for b, s in bars)


OUTER = {"out", "sup", "cor", "wo"}
# 強度設計法第 VIII 組（涵洞）：1.3[D + 1.67(L+I) + 1.0E]，規範表 3.3。內水壓力視同靜載重。
FACTOR = {"a": 1.3, "b": 1.3, "d": 1.3, "c": 1.3 * 1.67, "e": 1.3 * 1.67}
SERVICE = dict.fromkeys(FACTOR, 1.0)


def cover_rule(p):
    """規範最小保護層（外、內）與最低 f'c。一般環境：表 7.2、12.4.2 節；臨海：表 12.4、12.5（取柱、牆值）。"""
    if p.EXPO == "general":
        return 7.5, 5.0, 280 if p.LIFE == 100 else 245
    c = 10.0 if p.EXPO == "salt1" and p.LIFE == 100 else 7.5
    return c, c, 350 if p.EXPO == "salt1" else 280


def section(Ms, Mu, dM, T, roles, bars, p):
    """斷面檢核。Ms 使用載重彎矩、Mu 乘因數彎矩、dM 活載重彎矩幅（tf·m，正值），T cm。
    混用兩種鋼筋時取較低的 fy 與較大的直徑。"""
    cov = p.COVO if roles[0] in OUTER else p.COVI
    Ms, Mu, dM = Ms * 1e5, Mu * 1e5, min(dM, Ms) * 1e5
    root = math.sqrt(p.FC)
    n = max(6, int(2100000 / 15000 / root))
    small = min((b for b, _ in bars), key=lambda b: int(b[1:]))
    big = max((b for b, _ in bars), key=lambda b: int(b[1:]))
    db, Fy, Fs, Fc = BARS[big][0], fya(small, p), fsa(small, p), 0.4 * p.FC
    d, As = T - cov - db / 2, area(bars)
    mm = Fy / 0.85 / p.FC

    def steel(M):
        x = 1 - 2 * mm * M / 0.9 / 100 / d / d / Fy
        return (1 - math.sqrt(x)) / mm * 100 * d if x > 0 else math.inf
    # 使用載重應力
    r = As / 100 / d * n
    k = math.sqrt(2 * r + r * r) - r
    j = 1 - k / 3
    fs, fc = Ms / (As * j * d), 2 * Ms / (k * j * 100 * d * d)
    # 疲勞（規範 7.3.9，r/h=0.3）：兩種設計法都要檢核
    df = dM / (As * j * d)
    ff = 1470 - 0.33 * (fs - df) + 560 * 0.3
    # 最小鋼筋量：1.2 倍開裂彎矩，或需要量的 4/3
    amin = steel(1.2 * 2 * root * 100 * T * T / 6)
    b1 = 0.85 if p.FC <= 280 else max(0.65, 0.85 - 0.05 * (p.FC - 280) / 70)
    As_max = 0.75 * 0.85 * b1 * p.FC / Fy * 6120 / (6120 + Fy) * 100 * d
    if p.METHOD == "wsd":
        kb = 1 / (1 + Fs / n / Fc)
        req, phiMn, lim = Ms / (Fs * (1 - kb / 3) * d), 0.0, Fs
        items = {"鋼筋應力": fs / Fs, "混凝土應力": fc / Fc}
    else:
        req = steel(Mu)
        phiMn = 0.9 * As * Fy * (d - mm * As / 200)
        # 裂縫控制（規範 7.3.10）：fy>2800 才需檢核，淨保護層最多計 5 cm
        dc = min(cov, 5) + db / 2
        z = 30300 if p.EXPO == "general" else 23200
        lim = min(0.6 * fya(big, p), z / (dc * 2 * dc * 100 * BARS[big][1] / As) ** (1 / 3)) if fya(big, p) > 2800 else math.inf
        items = {"彎矩強度": Mu / phiMn, "裂縫控制": fs / lim}
        if As > As_max:
            items["最大鋼筋量"] = As / As_max
    need = max(req, min(amin, 4 / 3 * req))
    items.update({"最小鋼筋量": need / As, "疲勞應力": df / ff})
    why = max(items, key=items.get)
    return NS(Ms=Ms / 1e5, Mu=Mu / 1e5, phiMn=phiMn / 1e5, d=d, As=As, req=req, need=need, fs=fs, lim=lim, fc=fc, Fc=Fc, df=df, ff=ff, As_max=As_max,
              Fs=Fs, amin=amin,
              items=items, why=why, r=items[why], ok=items[why] <= 1 + 1e-9)


def shear_capacity(p, slab, V, M, d, rho):
    """混凝土剪力強度（kgf/cm2）。箱涵版覆土 0.6 m 以上用規範箱涵版公式（7-13、7-48），其餘用一般公式（7-2、7-36）。
    M 取該處彎矩包絡最大值，Vd/M 因此偏小、偏保守。"""
    root = math.sqrt(p.FC)
    vd = min(1.0, V * d / 100 / max(M, 1e-6))
    w = p.METHOD == "wsd"
    if slab and p.D >= 0.6:
        v = min((0.26 if w else 0.567) * root + (155 if w else 323) * rho * vd, (0.48 if w else 1.06) * root)
        v = max(v, (0.37 if w else 0.795) * root) if p.N == 1 else v
    else:
        v = min(max((0.25 if w else 0.53) * root, (0.24 if w else 0.504) * root + (77 if w else 176) * rho * vd), (0.42 if w else 0.928) * root)
    return v if w else 0.85 * v


FLOAT = 1.2   # 抗浮安全係數一般採用值


def flotation(p, B):
    """抗浮：空涵、不計活載與側面摩擦。每公尺 tf。水位在箱涵底以下時回傳 None。"""
    top, Ht = p.D, p.H + p.TT + p.TB
    hw = top + Ht - p.GWL
    if hw <= 0:
        return None
    con = 2.4 * (B * Ht - p.N * (p.S * p.H - 2 * p.F ** 2))
    dry = sum(g / 1000 * (b - a) for _, a, b, g, _ in column(p.soil, 0, top))
    soil = B * (dry - max(0.0, top - p.GWL))
    U = B * min(hw, Ht)
    return NS(hw=hw, con=con, soil=soil, U=U, fs=(con + soil) / U)


# ---------- 內力包絡 ----------
def stations(m):
    """每根構材的 (元素, 端, 位置)。"""
    return {k: [(f.name, e, f.s0 if e == 0 else f.s1) for f in mem.els for e in (0, 1)] for k, mem in m.members.items()}


def weights(p):
    """範本對輪重彎矩的加權：外端負彎矩、跨中正彎矩、內端負彎矩。只用於集中輪重。"""
    return (1 + 5 / 27, 1.0, 1 + 5 / 27) if p.N == 1 else (1.7, 1.25, 1.1)


def envelope(m, res, fac=SERVICE):
    """fac 是各工況的載重因數。回傳 {構材: [(s, Mmax, Mmin, |V|max, 控制組合, Pmin壓力)]} 與逐組合臨界點表。"""
    p, F = m.p, res["frames"]
    combos = {n: L for n, L in COMBOS.items() if not (set(L) - set("c")) - set(m.cases) and ("c" not in L or m.live.kind)}
    if not p.vehicle:  # 沒有車輛時不計活載側壓
        combos = {n: "".join(x for x in L if x != "e") for n, L in COMBOS.items() if ("d" not in L or p.WATER) and ("c" not in L or m.live.kind)}
    w = weights(p) if m.live.kind == "point" and m.mode == "uniform" else (1, 1, 1)
    # 範本剪力加權：輪重移到支承旁，加上間距 4.25 m 第二軸的部分
    extra = m.live.PL * (0.5 + max(0, p.S + p.TW - 4.25) / (p.S + p.TW)) if m.mode == "uniform" else 0
    cells = [[c for i, c in m.scan if i == k] for k in range(p.N)]
    out, table = {}, {n: {} for n in combos}
    for mid, st in stations(m).items():
        mem, rows = m.members[mid], []
        i = int(mid[1:]) - 1
        wa, wb = (w[0] if i == 0 else w[2]), (w[0] if i == p.N - 1 else w[2])
        for fn, e, s in st:
            best = [-1e9, 1e9, 0.0, "", "", "", 0.0, 0.0]
            for n, L in combos.items():
                stat = [sum(fac[c] * F[c][fn][e][q] for c in L if c != "c") for q in range(3)]
                hi = lo = 0.0
                vp = vn = pn = 0.0
                if "c" in L:
                    if m.mode == "uniform":
                        P, V, M = F["c"][fn][e]
                        if mem.kind == "roof":
                            t = s / mem.L
                            M *= w[1] if M > 0 else wa + (wb - wa) * t
                            V += math.copysign(extra, V) if abs(V) > 1e-9 else 0.0
                        hi = lo = M
                        vp = vn = V
                        pn = P
                    else:
                        for C in cells:
                            v = [F[c][fn][e] for c in C]
                            hi += max(0.0, max(x[2] for x in v))
                            lo += min(0.0, min(x[2] for x in v))
                            vp += max(0.0, max(x[1] for x in v))
                            vn += min(0.0, min(x[1] for x in v))
                            pn += min(0.0, min(x[0] for x in v))
                fl = fac["c"]
                best[7] = max(best[7], hi - lo if m.mode == "spring" else abs(hi))
                hi, lo, vp, vn, pn = (fl * x for x in (hi, lo, vp, vn, pn))
                a, b, v = stat[2] + hi, stat[2] + lo, max(abs(stat[1] + vp), abs(stat[1] + vn))
                if a > best[0]:
                    best[0], best[3] = a, n
                if b < best[1]:
                    best[1], best[4] = b, n
                if v > best[2]:
                    best[2], best[5] = v, n
                best[6] = min(best[6], stat[0] + pn)
                table[n][mid, fn, e] = (a, b, v)
            rows.append(NS(s=s, hi=best[0], lo=best[1], V=best[2], chi=best[3], clo=best[4], cV=best[5], P=best[6], dM=best[7]))
        out[mid] = rows
    return out, table


def merge(E):
    """多個包絡取大。E: [(名稱, 包絡)]。各模型網格相同。"""
    out = {}
    for mid in E[0][1]:
        out[mid] = []
        for rs in zip(*(e[mid] for _, e in E)):
            g = lambda key: max(zip(rs, E), key=lambda x: key(x[0]))
            (a, na), (b, nb), (c, nc) = g(lambda r: r.hi), g(lambda r: -r.lo), g(lambda r: r.V)
            out[mid].append(NS(s=a.s, hi=a.hi, lo=b.lo, V=c.V, chi=f"{a.chi}{na[0]}", clo=f"{b.clo}{nb[0]}", cV=f"{c.cV}{nc[0]}", P=min(r.P for r in rs), dM=max(r.dM for r in rs)))
    return out


# ---------- 臨界斷面 ----------
def demands(m, env, envu):
    """各臨界斷面彎矩：M 使用載重、Mu 乘因數、dM 活載重幅。端部取中心線彎矩（同範本，偏保守）。sign=+1 表示下緣／-X 側受拉。"""
    p, Z = m.p, {}

    def put(key, rows, sign, label, group, T):
        g = lambda r: max(0.0, sign * (r.hi if sign > 0 else r.lo))
        z = Z.setdefault(key, NS(key=key, M=0.0, Mu=0.0, dM=0.0, c="-", label=label, group=group, T=T * 100))
        for r, u in rows:
            z.M, z.dM = max(z.M, g(r)), max(z.dM, r.dM)
            if g(u) > z.Mu:
                z.Mu, z.c = g(u), u.chi if sign > 0 else u.clo
    cuts = m.cuts = NS(slab=0.25 * p.S, wall=0.30 * p.H, sup=0.30 * p.S)   # ④、②自支承面起的長度
    for mid, mem in m.members.items():
        R, i = list(zip(env[mid], envu[mid])), int(mid[1:]) - 1
        at0, at1 = R[:1], R[-1:]
        if mem.kind in ("roof", "base"):
            o = -1 if mem.kind == "roof" else 1            # 外側受拉的符號
            nm, k = ("頂版", "T") if mem.kind == "roof" else ("底版", "B")
            for end, ext in ((at0, i == 0), (at1, i == p.N - 1)):
                put(k + ("O" if ext else "I"), end, o, f"{nm}{'外端' if ext else '中隔牆處'}外側", mem.kind, mem.t)
            put(k + "M", R, -o, f"{nm}跨中內側", mem.kind, mem.t)
            a = mem.ha + (cuts.slab if i == 0 else cuts.sup) - mem.d
            b = mem.L - mem.hb - (cuts.slab if i == p.N - 1 else cuts.sup) + mem.d
            put(k + "C", [r for r in R if a <= r[0].s <= b], o, f"{nm}截斷點外側", mem.kind, mem.t)
        elif mem.kind == "wall":
            o = 1 if i == 0 else -1
            put("WT", at1, o, "邊牆頂端外側", "wall", mem.t)
            put("WB", at0, o, "邊牆底端外側", "wall", mem.t)
            put("WM", R, -o, "邊牆內側", "wall", mem.t)
            a, b = mem.ha + cuts.wall - mem.d, mem.L - mem.hb - cuts.wall + mem.d
            put("WC", [r for r in R if a <= r[0].s <= b], o, "邊牆中段外側", "wall", mem.t)
        else:
            put("MW", R, 1, "中隔牆", "mid", mem.t)
            put("MW", R, -1, "中隔牆", "mid", mem.t)
    return Z


LAYOUT = {"TO": ("out", "cor"), "BO": ("out", "cor"), "TI": ("out", "sup"), "BI": ("out", "sup"), "TM": ("in",), "BM": ("in",), "TC": ("out",), "BC": ("out",),
          "WT": ("cor", "wo"), "WB": ("cor", "wo"), "WC": ("wo",), "WM": ("wi",), "MW": ("mw",)}


def choose(m, Z):
    """列舉同一間距下的號數組合，取全部檢核通過且鋼筋量最小者。使用者指定的編號固定不動。"""
    p = m.p
    mk = MARKS["multi" if p.N > 1 else "single"]
    fixed = {r: p.bars[k] for r, k in mk.items() if k in p.bars}
    B, H = m.xs[-1] + p.TW, p.H + p.TT + p.TB
    ln = {"out": 2 * B, "in": 2 * B, "sup": 2 * (p.N - 1) * (0.6 * p.S + p.TM), "cor": 4 * (0.25 * p.S + 0.3 * p.H + p.TW + p.TT), "wo": 2 * H, "wi": 2 * H, "mw": 2 * (p.N - 1) * H}

    def cost(sel):
        return sum(area([v]) * ln[r] for r, v in sel.items() if v)

    def tests(keys, sel):
        rs = [section(Z[k].M, Z[k].Mu, Z[k].dM, Z[k].T, LAYOUT[k], [sel[r] for r in LAYOUT[k] if sel.get(r)], p) for k in keys if k in Z]
        return max((x.r for x in rs), default=0.0)
    best = None
    for s in SPACING:
        opt = {r: ([fixed[r]] if r in fixed else [(b, s) for b in MAIN]) for r in ln}
        if "sup" not in fixed:
            opt["sup"] = [None] + opt["sup"]
        sel, bad = {}, 0.0
        singles = [("in", ("TM", "BM")), ("wi", ("WM",))] + ([("mw", ("MW",))] if p.N > 1 else [])
        for r, keys in singles:
            v = next((v for v in opt[r] if tests(keys, {r: v}) <= 1), opt[r][-1])
            sel[r], bad = v, max(bad, tests(keys, {r: v}))
        combo = None
        for o, c, w in itertools.product(opt["out"], opt["cor"], opt["wo"]):
            t = max(tests(("TC", "BC", "TO", "BO"), {"out": o, "cor": c}), tests(("WC", "WT", "WB"), {"cor": c, "wo": w}))
            u = None
            if p.N > 1:
                u = next((x for x in opt["sup"] if tests(("TI", "BI"), {"out": o, "sup": x}) <= 1), opt["sup"][-1])
                t = max(t, tests(("TI", "BI"), {"out": o, "sup": u}))
            e = {"out": o, "cor": c, "wo": w, "sup": u}
            key = (max(t, 1.0), cost(e))
            if combo is None or key < combo[0]:
                combo = (key, e, t)
        sel.update({k: v for k, v in combo[1].items() if v})
        key = (max(bad, combo[2], 1.0), round(cost(sel), 1))
        if best is None or key < best[0]:
            best = (key, sel)
    return best[1], mk


def longitudinal(p, T, need_in=0.0):
    """溫度鋼筋：每面 RT/2；頂版內側另需滿足輪重分佈鋼筋。"""
    need = max(p.RT * 100 * T / 2, 2.7 / 2, need_in)
    for As, n, s in sorted((area([(b, s)]), b, s) for b in ("D13", "D16", "D19") for s in (30, 25, 20, 15, 12.5, 10)):
        if As >= need:
            return (n, s), need
    return (n, s), need


def run(models, results):
    """models/results: {模式: ...}。回傳全部檢核結果。"""
    m = models["uniform"]
    p = m.p
    envs, envu, tables, tabu = [], [], {}, {}
    fac = SERVICE if p.METHOD == "wsd" else FACTOR
    for mode, tag in (("uniform", ""), ("spring", "*")):
        if mode in results:
            e, t = envelope(models[mode], results[mode])
            envs.append((tag, e))
            u, tabu[mode] = envelope(models[mode], results[mode], fac)
            envu.append((tag, u))
            tables[mode] = t
    env, eu = merge(envs), merge(envu)
    Z = demands(m, env, eu)
    Zt = demands(m, envs[0][1], envu[0][1])
    sel, mk = choose(m, Z)
    checks = {k: NS(**vars(z), chk=section(z.M, z.Mu, z.dM, z.T, LAYOUT[k], [sel[r] for r in LAYOUT[k] if r in sel], p), roles=[r for r in LAYOUT[k] if r in sel], Mt=Zt[k].Mu) for k, z in Z.items()}
    # 剪力：距支承面 d 以外
    shear = {}
    for mid, mem in m.members.items():
        nm = {"roof": "頂版", "base": "底版", "wall": "邊牆", "mid": "中隔牆"}[mem.kind]
        rows = [r for r in eu[mid] if mem.ha + mem.d - 0.025 <= r.s <= mem.L - mem.hb - mem.d + 0.025]
        d = min(c.chk.d for c in checks.values() if c.group == mem.kind)
        rho = min(area([sel[k]]) for k in {"roof": ("out", "in"), "base": ("out", "in"), "wall": ("wo", "wi"), "mid": ("mw",)}[mem.kind]) / 100 / d
        for r in rows:
            v = r.V * 1000 / 100 / d
            va = shear_capacity(p, mem.kind in ("roof", "base"), r.V, max(abs(r.hi), abs(r.lo)), d, rho)
            if nm not in shear or v / va > shear[nm].v / shear[nm].va:
                shear[nm] = NS(V=r.V, v=v, va=va, d=d, c=r.cV, ok=v <= va)
    # 基礎反力
    q = {}
    for n, L in COMBOS.items():
        if n in tables["uniform"]:
            q[n] = sum(m.react.get(c, 0) for c in L if c in m.cases)
    qmax = max(q.values())
    qs = None
    if "spring" in results:
        ms, R = models["spring"], results["spring"]["react"]
        tab = {j: s[2] for j, s in ms.springs.items()}
        base = {c: {j: R[c].get(j, (0, 0))[1] / t for j, t in tab.items()} for c in ms.cases}
        cells = [[c for i, c in ms.scan if i == k] for k in range(p.N)]
        hi = lambda j, L: sum(base[c][j] for c in L if c in base) + (sum(max([0] + [base[c][j] for c in C]) for C in cells) if "c" in L else 0)
        lo = lambda j, L: sum(base[c][j] for c in L if c in base) + (sum(min([0] + [base[c][j] for c in C]) for C in cells) if "c" in L else 0)
        qs = NS(max=max(hi(j, L) for j in tab for n, L in COMBOS.items() if n in q), min=min(lo(j, L) for j in tab for n, L in COMBOS.items() if n in q))
    dist_need = min(55 / math.sqrt(p.S), 50) / 100 * checks["TM"].chk.req if p.vehicle and p.D <= 0.6 else 0.0
    ls, nls = longitudinal(p, max(p.TT, p.TB) * 100, dist_need)
    lw, nlw = longitudinal(p, max(p.TW, p.TM if p.N > 1 else 0) * 100)
    sel.update(ls=ls, lw=lw, hn=("D13", sel["cor"][1]) if p.F > 0 else None)
    if not p.F:
        sel.pop("hn")
    sel.update({k: p.bars[n] for k, n in mk.items() if k in ("ls", "lw", "hn") and k in sel and n in p.bars})
    fail = [f"{c.label}：{c.chk.why}不符（使用率 {c.chk.r:.2f}），需加厚或加大鋼筋" for c in checks.values() if not c.chk.ok]
    for k, need in (("ls", nls), ("lw", nlw)):
        if area([sel[k]]) < need - 1e-9:
            fail.append(f"{ROLE[k]}：每面 {area([sel[k]]):.2f} < 需要量 {need:.2f} cm²/m")
    co, ci, fcm = cover_rule(p)
    for t, v, lo, u in (("外側保護層", p.COVO, co, "cm"), ("內側保護層", p.COVI, ci, "cm"), ("混凝土 f'c", p.FC, fcm, "kgf/cm²")):
        if v < lo:
            fail.append(f"{t} {v:g} < 規範最小值 {lo:g} {u}")
    for nm, s in shear.items():
        if not s.ok:
            fail.append(f"{nm}剪應力 {s.v:.2f} > 混凝土可承受 {s.va:.2f} kgf/cm²，有效深約需 {s.d * s.v / s.va:.0f} cm")
    if qmax > p.QA:
        fail.append(f"平均基礎反力 {qmax:.2f} > 容許承載力 {p.QA:g} tf/m²")
    if qs and qs.max > p.QA:
        fail.append(f"土彈簧局部接觸壓力 {qs.max:.2f} > 容許承載力 {p.QA:g} tf/m²")
    warn = []
    if qs and qs.min < -0.05:
        warn.append(f"輪重偏載時底版局部接觸壓力為負（{qs.min:.2f} tf/m²），該處會脫離地盤，線性土彈簧為近似")
    fl = flotation(p, m.xs[-1] + p.TW)
    if fl:
        if fl.fs < FLOAT:
            fail.append(f"抗浮安全係數 {fl.fs:.2f} < {FLOAT:g}，需加重、加底版外伸或降低水位")
        warn.append(f"地下水位在箱涵底以上 {fl.hw:.2f} m：抗浮已檢核，但外水壓未計入側壓與底版內力，須另行計算")
    if p.EXPO != "general":
        warn.append("臨海環境：規範表 12.5 的基礎部位保護層為 10 cm，底版若視為基礎請改用 10 cm")
    if p.vehicle and p.P * (1 + p.OL / 100) < 7.3 * 1.25:
        warn.append("重要道路與國道的活載重不得小於 HS20 的 1.25 倍（規範 3.6 節），目前輪重低於此值")
    return NS(env=env, eu=eu, envs=envs, tables=tables, tabu=tabu, checks=checks, shear=shear, flotation=fl, react=q, qmax=qmax, qs=qs, bars=sel, marks=mk, dist_need=dist_need, long=(nls, nlw), failures=fail, warnings=warn)


# ---------- 分析結果初步判斷 ----------
PART = (("TT", "頂版", "roof"), ("TB", "底版", "base"), ("TW", "邊牆", "wall"), ("TM", "中隔牆", "mid"))


def judge(m, r):
    """配筋前先看厚度與基礎是否合理。回傳 ([(項目, 數值, 說明, 等級)], {厚度參數: 建議值 m})。等級 ok／warn／bad。
    鋼筋比以最大鋼筋量的一半為經濟上限，這是經驗值，不是規範規定。"""
    p, rows, sug = m.p, [], {}
    for key, nm, group in PART:
        if nm not in r.shear:
            continue
        s, t = r.shear[nm], getattr(p, key)
        u, g = s.v / s.va, max(c.chk.req / c.chk.As_max for c in r.checks.values() if c.group == group)
        add = max(math.ceil(s.d * (u - 1) / 5) * 5 if u > 1 else 0, 10 if g > 1 else 5 if g > 0.5 else 0)
        if add and t * 100 + add <= 150:
            sug[key] = round(t + add / 100, 2)
        note = ("剪力不足，要加厚" if u > 1 else "彎矩過大，要加厚" if g > 1 else "鋼筋會偏多，建議加厚" if g > 0.5
                else "厚度有餘裕，可試著減 5 cm" if u < 0.6 and g < 0.2 and t >= 0.35 else "厚度合理")
        rows.append((f"{nm}厚 {t * 100:.0f} cm", f"剪力 {u:.2f}，鋼筋比 {min(g, 9.99):.2f}", note, "bad" if max(u, g) > 1 else "warn" if g > 0.5 else "ok"))
    q = max(r.qmax, r.qs.max if r.qs else 0)
    rows.append(("基礎承載力", f"{q:.2f}／{p.QA:g} tf/m²", "承載力不足，要加寬、改良地盤或減輕載重" if q > p.QA else "符合", "bad" if q > p.QA else "ok"))
    if r.qs:
        up = r.qs.min < -0.05
        rows.append(("底版接觸壓力", f"最小 {r.qs.min:.2f} tf/m²", "局部會脫離地盤，土彈簧結果為近似" if up else "全部受壓", "warn" if up else "ok"))
    f = r.flotation
    rows.append(("抗浮", f"安全係數 {f.fs:.2f}／{FLOAT:g}" if f else "地下水位低於箱涵底", "符合" if f and f.fs >= FLOAT else "不足，要加重、底版外伸或降低水位" if f else "不需檢核", "ok" if not f or f.fs >= FLOAT else "bad"))
    return rows, sug
