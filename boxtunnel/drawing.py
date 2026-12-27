"""設計圖：S-01 結構尺寸圖、S-02 配筋圖。DXF 以 mm 為單位 1:1 繪製，A3 圖框依比例放大。鋼筋編號依公司範本。"""
import math
from pathlib import Path
try:
    import ezdxf
    from ezdxf.enums import TextEntityAlignment as TA
except ImportError:   # 網頁版先算結果，出圖時才載入 ezdxf
    from types import SimpleNamespace
    TA = SimpleNamespace(LEFT=None, MIDDLE_CENTER=None)
from .design import ROLE, area
from .params import BARS, show

LAYERS = {"CONC": (7, 50), "REBAR": (1, 35), "DIST": (5, 25), "DIM": (3, 13), "TEXT": (7, 18), "GROUND": (8, 18), "FRAME": (7, 70)}
FONTS = {"WenQuanYi Zen Hei": "wqy-zenhei.ttc", "Noto Sans TC": "font.ttf", "Microsoft JhengHei": "msjh.ttc"}
SCALES = (15, 20, 25, 30, 40, 50, 60, 75, 100, 125, 150, 200, 250)


class Sheet:
    def __init__(self, m, no, title, info, S):
        self.S, self.W, self.H = S, 420 * S, 297 * S
        d = self.doc = ezdxf.new("R2010", setup=True)
        d.units = ezdxf.units.MM
        d.styles.new("TC", dxfattribs={"font": "msjh.ttc"})
        for n, (c, w) in LAYERS.items():
            d.layers.add(n, color=c, lineweight=w)
        ds = d.dimstyles.new("BOX", dxfattribs=dict(dimtxt=2.5, dimscale=S, dimasz=1.8, dimexe=1, dimexo=1.5, dimgap=0.8, dimdec=0, dimtad=1, dimtih=0, dimtoh=0, dimclrd=3, dimclre=3, dimclrt=7))
        ds.dxf.dimtxsty = "TC"
        self.ms = d.modelspace()
        self.rect(10 * S, 10 * S, self.W - 10 * S, self.H - 10 * S, "FRAME")
        x0, y0 = self.W - 160 * S, 10 * S
        self.rect(x0, y0, self.W - 10 * S, y0 + 30 * S, "FRAME")
        for k in (10, 20):
            self.line((x0, y0 + k * S), (self.W - 10 * S, y0 + k * S), "TEXT")
        self.line((x0 + 100 * S, y0), (x0 + 100 * S, y0 + 20 * S), "TEXT")
        for s, x, y, h in ((f"工程名稱：{m.p.NAME}", 3, 23, 3.5), (f"圖名：{title}", 3, 13.2, 3.5), (f"圖號：{no}", 103, 13.2, 3.5), (info, 3, 3.6, 2.5), (f"比例：1/{S}（A3）", 103, 3.6, 2.5)):
            self.text(s, x0 + x * S, y0 + y * S, h)

    def line(self, a, b, layer):
        self.ms.add_line(a, b, dxfattribs={"layer": layer})

    def poly(self, pts, layer, close=False):
        self.ms.add_lwpolyline(pts, close=close, dxfattribs={"layer": layer})

    def rect(self, a, b, c, d, layer):
        self.poly([(a, b), (c, b), (c, d), (a, d)], layer, True)

    def text(self, s, x, y, h=2.5, align=TA.LEFT):
        self.ms.add_text(s, height=h * self.S, dxfattribs={"style": "TC", "layer": "TEXT"}).set_placement((x, y), align=align)

    def dim(self, a, b, off, vertical=False):
        base = (off, a[1]) if vertical else (a[0], off)
        self.ms.add_linear_dim(base=base, p1=a, p2=b, angle=90 if vertical else 0, dimstyle="BOX", dxfattribs={"layer": "DIM"}).render()

    def dot(self, x, y, r):
        h = self.ms.add_hatch(color=5, dxfattribs={"layer": "DIST"})
        h.paths.add_edge_path().add_ellipse((x, y), (r, 0), 1)

    def mark(self, n, x, y, right=True):
        """圓圈編號＋「鋼筋」，與公司範本相同。回傳引線接點。"""
        S = self.S
        cx = x + (2.8 if right else -2.8) * S
        self.ms.add_circle((cx, y), 2.6 * S, dxfattribs={"layer": "TEXT"})
        self.text(str(n), cx, y, 2.6, TA.MIDDLE_CENTER)

    def leader(self, n, tip, knee, right=True):
        S = self.S
        end = (knee[0] + (3 if right else -3) * S, knee[1])
        self.poly([tip, knee, end], "DIM")
        self.ms.add_circle(tip, 0.5 * S, dxfattribs={"layer": "DIM"})
        self.mark(n, *end, right)

    def table(self, x, y, widths, rows, rh=6.0, h=2.5):
        S, tot = self.S, sum(widths) * self.S
        for r in range(len(rows) + 1):
            self.line((x, y - r * rh * S), (x + tot, y - r * rh * S), "TEXT")
        cx = x
        for w in [0] + list(widths):
            cx += w * S
            self.line((cx, y), (cx, y - len(rows) * rh * S), "TEXT")
        for r, row in enumerate(rows):
            cx = x
            for w, v in zip(widths, row):
                self.text(str(v), cx + w * S / 2, y - (r + 0.5) * rh * S, h, TA.MIDDLE_CENTER)
                cx += w * S


class Geo:
    def __init__(self, m):
        p = m.p
        self.TT, self.TB, self.TW, self.TM, self.F = (v * 1000 for v in (p.TT, p.TB, p.TW, p.TM, p.F))
        S, x = p.S * 1000, self.TW
        self.cells = []
        for _ in range(p.N):
            self.cells.append((x, x + S))
            x += S + self.TM
        self.B = self.cells[-1][1] + self.TW
        self.zb, self.zt = self.TB, self.TB + p.H * 1000
        self.Ht = self.zt + self.TT


def _section(sh, g, ox, oy):
    S = sh.S
    sh.rect(ox, oy, ox + g.B, oy + g.Ht, "CONC")
    F = g.F
    for a, b in g.cells:
        pts = [(a + F, g.zb), (b - F, g.zb), (b, g.zb + F), (b, g.zt - F), (b - F, g.zt), (a + F, g.zt), (a, g.zt - F), (a, g.zb + F)]
        pts = [q for k, q in enumerate(pts) if q != pts[k - 1]]
        sh.poly([(ox + u, oy + v) for u, v in pts], "CONC", True)
    sh.rect(ox - 100, oy - 100, ox + g.B + 100, oy, "CONC")
    sh.text("10 cm 厚無筋混凝土（f'c=140 kgf/cm²）", ox + g.B + 100 + 2 * S, oy - 50 - 1.2 * S, 2.2)


def _notes(sh, m, x, y, lines):
    p = m.p
    base = [f"尺寸單位 mm。混凝土 f'c={p.FC:g} kgf/cm²，保護層外側（土）{p.COVO:g} cm、內側（水）{p.COVI:g} cm。",
            f"鋼筋 D{p.DL}（含）以下 fy=2800、其餘 fy=4200 kgf/cm²。"] + lines + ["本圖由程式自動產生，須經負責技師檢核簽認後方可使用。"]
    for i, t in enumerate(base):
        sh.text(f"{i + 1}. {t}", x, y - i * 5 * sh.S, 2.5)


def _pick(w, h, pw, ph):
    return next((s for s in SCALES if w <= pw * s and h <= ph * s), SCALES[-1])


def outline(m, info):
    p, g = m.p, Geo(m)
    show_gl = p.D * 1000 <= 0.8 * g.Ht
    S = max(p.SC, _pick(g.B, g.Ht + (p.D * 1000 if show_gl else 0), 270, 150))
    sh = Sheet(m, (p.NO or "S") + "-01", "結構尺寸圖", info, S)
    ox, oy = (sh.W - g.B) / 2, 78 * S
    _section(sh, g, ox, oy)
    top = oy + g.Ht
    e = [0, g.TW]
    for i, (a, b) in enumerate(g.cells):
        e += [b, g.cells[i + 1][0] if i + 1 < p.N else g.B]
    for a, b in zip(e, e[1:]):
        sh.dim((ox + a, oy - 100), (ox + b, oy - 100), oy - 100 - 11 * S)
    sh.dim((ox, oy - 100), (ox + g.B, oy - 100), oy - 100 - 20 * S)
    for a, b in ((0, g.zb), (g.zb, g.zt), (g.zt, g.Ht)):
        sh.dim((ox - 100, oy + a), (ox - 100, oy + b), ox - 100 - 11 * S, True)
    sh.dim((ox - 100, oy), (ox - 100, top), ox - 100 - 20 * S, True)
    if g.F:
        a = g.cells[0][0]
        sh.dim((ox + a, oy + g.zb + g.F), (ox + a + g.F, oy + g.zb), oy + g.zb + g.F + 8 * S)
        sh.dim((ox + a + g.F, oy + g.zb), (ox + a, oy + g.zb + g.F), ox + a + g.F + 8 * S, True)
        c = g.cells[0]
        sh.text(f"內側填角 {g.F:g}×{g.F:g}（各內角）", ox + (c[0] + c[1]) / 2, oy + (g.zb + g.zt) / 2, 2.8, TA.MIDDLE_CENTER)
    if show_gl:
        z = top + p.D * 1000
        sh.line((ox - 28 * S, z), (ox + g.B + 28 * S, z), "GROUND")
        sh.text("路面／地表" if p.TYPE == "bridge" else "地表", ox + g.B + 14 * S, z + 1.5 * S)
        if p.D:
            sh.dim((ox + g.B, top), (ox + g.B, z), ox + g.B + 11 * S, True)
    sh.text("標準斷面圖", sh.W / 2, sh.H - 22 * S, 5, TA.MIDDLE_CENTER)
    ln = [f"{show(p, 'TYPE')}，覆土深度 {p.D:g} m。" + (f"設計輪重 P={p.P:g} tf，加權 {p.OL:g}%。" if p.vehicle else "")]
    _notes(sh, m, 14 * S, 34 * S, ln)
    return sh


def schedule(m, r):
    """鋼筋表：(編號, 位置, 號數, 間距cm, As, 長度mm, 每m支數, 重量kg)。長度依外形計，不含搭接。"""
    p, g, rows = m.p, Geo(m), []
    c = p.COVO * 10
    W, H, n = g.B - 2 * c, g.Ht - 2 * c, p.N
    hook = lambda b: 12 * BARS[b][0] * 10
    cut = m.cuts
    for role, no in sorted(r.marks.items(), key=lambda x: x[1]):
        if role not in r.bars:
            rows.append((no, ROLE[role], "－", "－", "－", "－", "－", 0.0))
            continue
        b, s = r.bars[role]
        q = 100 / s
        long = {"ls": 2 * 2 * (math.ceil(W / (s * 10)) + 1), "lw": 2 * (n + 1) * (math.ceil(p.H * 1000 / (s * 10)) + 1)}
        L, k = {"out": (W + 2 * hook(b), 2 * q), "in": (W + 2 * hook(b), 2 * q),
                "sup": (0.6 * p.S * 1000 + g.TM, 2 * (n - 1) * q),
                "cor": ((cut.slab + cut.wall) * 1000 + g.TW + max(g.TT, g.TB) - 2 * c, 4 * q),
                "wo": (H + 2 * hook(b), 2 * q), "wi": (H + 2 * hook(b), 2 * q), "mw": (H + 2 * hook(b), 2 * (n - 1) * q),
                "hn": (1.414 * (g.F + 2 * (g.TW - c)) + 2 * hook(b), 4 * n * q), "ls": (1000, long["ls"]), "lw": (1000, long["lw"])}[role]
        L = round(L / 10) * 10
        rows.append((no, ROLE[role], b, f"{s:g}", f"{area([(b, s)]):.2f}", L, f"{k:.1f}", k * L / 1000 * BARS[b][2]))
    return rows


def concrete(m):
    """每公尺混凝土體積 m3，不含墊層。"""
    p, g = m.p, Geo(m)
    return g.B * g.Ht / 1e6 - p.N * (p.S * p.H - 2 * p.F ** 2)


def rebar(m, r, info, rows):
    p, g = m.p, Geo(m)
    S = max(p.SC, _pick(g.B, g.Ht, 195, 170))
    sh = Sheet(m, (p.NO or "S") + "-02", "配筋圖", info, S)
    ox, oy = 14 * S + (232 * S - g.B) / 2, 150 * S - g.Ht / 2
    _section(sh, g, ox, oy)
    c, ci, F, cut, mk = p.COVO * 10, p.COVI * 10, g.F, m.cuts, r.marks
    P = lambda *q: [(ox + a, oy + b) for a, b in q]
    B, Ht = g.B, g.Ht
    e = max(20, 0.5 * S)            # 同面不同編號錯開，方便辨識
    hk = min(300, 0.15 * Ht)
    has = lambda k: k in r.bars
    # ①外側主筋、③內側主筋
    sh.poly(P((c, Ht - c - hk), (c, Ht - c), (B - c, Ht - c), (B - c, Ht - c - hk)), "REBAR")
    sh.poly(P((c, c + hk), (c, c), (B - c, c), (B - c, c + hk)), "REBAR")
    for z in (g.zt + ci, g.zb - ci):
        sh.poly(P((c + e, z), (B - c - e, z)), "REBAR")
    # ④角隅筋
    ls, lw = cut.slab * 1000, cut.wall * 1000
    for x, sx in ((c + e, 1), (B - c - e, -1)):
        xe = (g.TW if sx > 0 else B - g.TW) + sx * ls
        sh.poly(P((x, g.zt - lw), (x, Ht - c - e), (xe, Ht - c - e)), "REBAR")
        sh.poly(P((x, g.zb + lw), (x, c + e), (xe, c + e)), "REBAR")
    # ⑤邊牆外側、⑥邊牆內側
    for x, sx in ((c + 2 * e, 1), (B - c - 2 * e, -1)):
        sh.poly(P((x + sx * hk * .6, Ht - c - 2 * e), (x, Ht - c - 2 * e), (x, c + 2 * e), (x + sx * hk * .6, c + 2 * e)), "REBAR")
    for x, sx in ((g.TW - ci, 1), (B - g.TW + ci, -1)):
        sh.poly(P((x + sx * hk * .6, Ht - c - 3 * e), (x, Ht - c - 3 * e), (x, c + 3 * e), (x + sx * hk * .6, c + 3 * e)), "REBAR")
    mids = [(g.cells[i][1], g.cells[i + 1][0]) for i in range(p.N - 1)]
    for a, b in mids:
        for x, sx in ((a + ci, -1), (b - ci, 1)):
            sh.poly(P((x + sx * hk * .6, Ht - c - 3 * e), (x, Ht - c - 3 * e), (x, c + 3 * e), (x + sx * hk * .6, c + 3 * e)), "REBAR")
        if has("sup"):
            for z in (Ht - c - e, c + e):
                sh.poly(P((a - cut.sup * 1000, z), (b + cut.sup * 1000, z)), "REBAR")
    # 填角斜筋：平行填角面，內側保護層，兩端伸入版與牆
    if F:
        o = ci * math.sqrt(2)
        for a, b in g.cells:
            for x, sx, tw in ((a, 1, a if a == g.TW else g.TM), (b, -1, g.TW if b == g.cells[-1][1] else g.TM)):
                for z, sz, t in ((g.zb, 1, g.TB), (g.zt, -1, g.TT)):
                    u, v = tw - (ci if tw == g.TM and p.N > 1 and x not in (g.TW, B - g.TW) else c), t - c     # 伸入牆、版的深度
                    q = F - o
                    sh.poly(P((x - sx * u, z + sz * (q + u)), (x + sx * (q + v), z - sz * v)), "REBAR")
    # 縱向筋
    rad = max(0.45 * S, 8)

    def dots(a, b, sp, fn):
        n = max(1, math.ceil((b - a) / sp))
        for i in range(n + 1):
            sh.dot(*P(fn(a + (b - a) * i / n))[0], rad)
    sl, sw = r.bars["ls"][1] * 10, r.bars["lw"][1] * 10
    k = rad + 8
    for z in (Ht - c - e - k, g.zt + ci + k, c + e + k, g.zb - ci - k):
        dots(c + 3 * e, B - c - 3 * e, sl, lambda u, z=z: (u, z))
    for x in [c + 2 * e + k, g.TW - ci - k, B - c - 2 * e - k, B - g.TW + ci + k] + [v for a, b in mids for v in (a + ci + k, b - ci - k)]:
        dots(g.zb + 40, g.zt - 40, sw, lambda u, x=x: (x, u))

    # 編號引線
    def call(role, tip, knee, right=True):
        if has(role):
            sh.leader(mk[role], P(tip)[0], (ox + knee[0], oy + knee[1]), right)
    a, b = g.cells[-1]
    w = b - a
    up, dn = Ht + 11 * S, -100 - 11 * S
    for z, y, e1 in ((Ht - c, up, -1), (c, dn, 1)):
        call("out", (a + 0.5 * w, z), (a + 0.5 * w + 3 * S, y))
        call("cor", (b - 0.5 * ls, z + e1 * e), (b - 0.5 * ls + 3 * S, y))
        if mids:
            call("sup", (a + 0.15 * w, z + e1 * e), (a + 0.15 * w + 3 * S, y))
    call("in", (a + 0.42 * w, g.zt + ci), (a + 0.42 * w + 3 * S, g.zt - 9 * S))
    call("in", (a + 0.42 * w, g.zb - ci), (a + 0.42 * w + 3 * S, g.zb + 9 * S))
    zm = (g.zb + g.zt) / 2
    call("wo", (B - c - 2 * e, zm + 9 * S), (B + 5 * S, zm + 13 * S))
    call("lw", (B - c - 2 * e - k, zm), (B + 5 * S, zm - 2 * S))
    call("wi", (B - g.TW + ci, zm + 5 * S), (B - g.TW - 6 * S, zm + 9 * S), False)
    a0, b0 = g.cells[0]
    call("ls", (a0 + 0.25 * (b0 - a0), Ht - c - e - k), (a0 + 0.25 * (b0 - a0) + 3 * S, up))
    if mids:
        call("mw", (mids[0][0] + ci, zm + 4 * S), (mids[0][0] - 5 * S, zm + 8 * S), False)
    if F and has("hn"):
        q = F - ci * math.sqrt(2)
        call("hn", (a0 + q / 2, g.zb + q / 2), (a0 + F + 5 * S, g.zb + F + 6 * S))
    # 截斷長度
    y = Ht + 24 * S
    sh.dim(P((g.cells[0][0], Ht))[0], P((g.cells[0][0] + ls, Ht))[0], oy + y - 4 * S)
    if mids and has("sup"):
        ma, mb = mids[0]
        sh.dim(P((ma - cut.sup * 1000, Ht))[0], P((ma, Ht))[0], oy + y - 4 * S)
    sh.dim(P((0, g.zt - lw))[0], P((0, g.zt))[0], ox - 14 * S, True)
    sh.dim(P((0, g.zb))[0], P((0, g.zb + lw))[0], ox - 14 * S, True)
    sh.text("斷面配筋圖", 14 * S + 116 * S, sh.H - 22 * S, 5, TA.MIDDLE_CENTER)
    x, y = sh.W - 160 * S, sh.H - 24 * S
    sh.text("鋼筋表（每公尺箱涵長，不含搭接與損耗）", x, y + 2 * S, 3)
    tb = [("編號", "位置", "號數", "間距cm", "As cm²/m", "長度mm", "支數", "重量kg")] + [(*q[:7], f"{q[7]:.1f}" if q[7] else "－") for q in rows]
    tb.append(("", "合計", "", "", "", "", "", f"{sum(q[7] for q in rows):.1f}"))
    sh.table(x, y, (11, 46, 13, 15, 18, 17, 14, 16), tb, rh=6, h=2.3)
    y -= (len(tb) * 6 + 9) * S
    use = sorted({v[0] for v in r.bars.values()})
    sh.text("受拉搭接長度（mm）", x, y + 2 * S, 3)
    sh.table(x, y, (24,) + (18,) * len(use), [("號數", *use), ("一般", *[lap(b, p) for b in use]), ("頂層筋", *[lap(b, p, True) for b in use])], rh=5.5, h=2.3)
    y -= 26 * S
    _notes(sh, m, x, y, ["同一斷面搭接不超過 50%，搭接避開最大彎矩處。", "角隅筋、加強筋截斷長度自支承面起算。", "施工縫、止水帶、伸縮縫、洩水孔另詳。"])
    return sh


def lap(bar, p, top=False):
    """乙級搭接長度 mm：1.7 倍基本伸展長度（簡化式），取整至 50 mm。"""
    from .design import fya
    db, _, _ = BARS[bar]
    ld = max(30.0, fya(bar, p) * (1.3 if top else 1.0) / ((6.6 if db < 2.1 else 5.3) * math.sqrt(p.FC)) * db)
    return math.ceil(1.7 * ld / 5) * 50


def save(sheets, folder, pdf, png=None):
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from .plots import cjk_font
    out = []
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.BLACK)
    with PdfPages(pdf) as pp:
        for no, (name, sh) in enumerate(sheets, 1):
            fn = Path(folder) / f"{name}.dxf"
            sh.doc.saveas(fn)
            sh.doc.styles.get("TC").dxf.font = FONTS.get(cjk_font(), "msjh.ttc")   # 只影響 PDF、PNG；DXF 一律用微軟正黑體
            out.append(fn)
            fig = Figure(figsize=(420 / 25.4, 297 / 25.4))
            ax = fig.add_axes([0, 0, 1, 1])
            Frontend(RenderContext(sh.doc), MatplotlibBackend(ax, adjust_figure=False), config=cfg).draw_layout(sh.ms)
            ax.set_axis_off()
            ax.set_xlim(0, sh.W)
            ax.set_ylim(0, sh.H)
            pp.savefig(fig)
            if png:
                fig.savefig(str(png).format(no), dpi=170)
    return out
