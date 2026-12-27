"""計算書用圖：載重示意與彎矩、剪力包絡。"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.patches
from matplotlib import font_manager
from matplotlib.figure import Figure

CJK = ["Microsoft JhengHei", "PingFang TC", "Noto Sans CJK TC", "Noto Sans TC", "WenQuanYi Zen Hei", "PMingLiU", "SimHei"]
INK, BLUE, RED, SOIL = "#222222", "#1f5fa8", "#b3372f", "#8a5a2b"


def cjk_font():
    have = {f.name for f in font_manager.fontManager.ttflist}
    return next((f for f in CJK if f in have), "DejaVu Sans")


def _fig(w, h):
    matplotlib.rcParams["font.family"] = [cjk_font(), "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False
    return Figure(figsize=(w, h), dpi=180, layout="constrained")


def _outline(ax, m):
    for x in m.xs:
        ax.plot([x, x], [0, m.h], color=INK, lw=1.6)
    for z in (0, m.h):
        ax.plot([0, m.xs[-1]], [z, z], color=INK, lw=1.6)
    ax.set_aspect("equal")
    ax.axis("off")


def envelope(m, env, fn):
    fig = _fig(6.8, 6.4)
    for ax, (title, series) in zip(fig.subplots(2, 1), (("彎矩包絡，畫在受拉側（tf·m/m）", (("hi", RED, -1), ("lo", BLUE, -1))), ("剪力絕對值包絡（tf/m）", (("V", RED, 1),)))):
        _outline(ax, m)
        pk = max(abs(getattr(r, k)) for R in env.values() for r in R for k, _, _ in series) or 1
        sc = 0.30 * m.h / pk
        for mid, R in env.items():
            mem = m.members[mid]
            for k, col, sg in series:
                v = [getattr(r, k) for r in R]
                pts = [(mem.start + r.s, mem.fixed + sg * x * sc) for r, x in zip(R, v)]
                if mem.vertical:
                    pts = [(b, a) for a, b in pts]
                ax.plot(*zip(*pts), color=col, lw=1)
                q = max(range(len(v)), key=lambda n: abs(v[n]))
                if abs(v[q]) > 0.12 * pk:
                    ax.annotate(f"{v[q]:.2f}", pts[q], fontsize=6.5, color=col, ha="center", va="center", bbox=dict(fc="white", ec="none", pad=0.4, alpha=0.85))
        ax.set_title(title, fontsize=9, loc="left")
    fig.savefig(fn)


def loads(m, fn):
    """五種載重示意，排列與公司範本一致。"""
    p, I = m.p, m.info
    X, h = m.xs[-1], m.h
    items = [("(1)(2) 自重＋覆土＋側壓 type 1", I.Wst + I.We, m.react["a"], I.Ha), ("(3) 自重＋覆土＋側壓 type 2", I.Wst + I.We, m.react["b"], I.Hb)]
    if m.live.kind:
        items.append(("(4) 活載重", None, m.react["c"], None))
    if p.WATER:
        items.append(("(5) 內水重與內水壓", 0, m.react["d"], (0, -I.Hw)))
    if p.vehicle:
        items.append(("(6) 活載引致側壓", 0, 0, (I.HL, I.HL)))
    n = len(items)
    fig = _fig(7.0, 2.1 * ((n + 1) // 2))
    axs = fig.subplots((n + 1) // 2, 2, squeeze=False).ravel()
    arrow = dict(arrowstyle="-|>", lw=0.7, mutation_scale=6)
    for ax in axs:
        ax.axis("off")
    for ax, (t, top, bot, side) in zip(axs, items):
        _outline(ax, m)
        u = 0.32 * h
        if top:
            for i in range(11):
                ax.annotate("", (X * i / 10, h + 0.05 * h), (X * i / 10, h + u), arrowprops=dict(color=SOIL, **arrow))
            ax.text(X / 2, h + u * 1.08, f"{top:.3f}", ha="center", va="bottom", fontsize=7)
        if top is None:
            lv = m.live
            for i in range(p.N):
                c = (m.xs[i] + m.xs[i + 1]) / 2
                if lv.kind == "point":
                    ax.annotate("", (c, h + 0.03 * h), (c, h + u), arrowprops=dict(arrowstyle="-|>", color=RED, lw=1.5))
                    ax.text(c, h + u * 1.08, f"PL={lv.PL:.3f} tf/m", ha="center", va="bottom", fontsize=7)
                else:
                    a = m.spans[i] if lv.kind == "area" else min(lv.a, m.spans[i])
                    for k in range(5):
                        x = c - a / 2 + a * k / 4
                        ax.annotate("", (x, h + 0.05 * h), (x, h + u), arrowprops=dict(color=RED, **arrow))
                    ax.text(c, h + u * 1.08, f"w={lv.w:.3f}", ha="center", va="bottom", fontsize=7)
        if bot:
            for i in range(11):
                ax.annotate("", (X * i / 10, -0.05 * h), (X * i / 10, -u), arrowprops=dict(color=SOIL, **arrow))
            ax.text(X / 2, -u * 1.08, f"反力 {bot:.3f}", ha="center", va="top", fontsize=7)
        if side:
            mx = max(abs(v) for v in side) or 1
            for s, x0 in ((-1, -0.05 * h), (1, X + 0.05 * h)):
                w = [0.6 * h * abs(v) / mx for v in side]
                ax.fill_betweenx([h, 0], x0, [x0 + s * v for v in w], color=BLUE if side[1] < 0 else SOIL, alpha=0.35, lw=0)
            ax.text(-0.7 * h, h, f"{side[0]:.3f}", ha="right", va="center", fontsize=7)
            ax.text(-0.7 * h, 0, f"{side[1]:.3f}", ha="right", va="center", fontsize=7)
        ax.set_xlim(-1.5 * h, X + 0.9 * h)
        ax.set_ylim(-0.6 * h, 1.95 * h)
        ax.text(-1.4 * h, 1.9 * h, t, fontsize=8, va="top")
    fig.savefig(fn)


SOILS = (("礫", "#c9b48a", "oo"), ("砂", "#ead9a4", ".."), ("黏", "#b9a7a0", "--"), ("粉", "#d3c5b0", "-."), ("岩", "#a9adb3", "xx"), ("", "#d8bfa0", "//"))


def strata(m, fn):
    """地層剖面與箱涵位置。"""
    from .params import column
    p = m.p
    B, Ht = m.xs[-1] + p.TW, p.H + p.TT + p.TB
    bot = p.D + Ht
    deep = max(bot * 1.35, min(sum(x[1] for x in p.soil), bot * 1.8))
    x0, x1 = -0.55 * B, 1.55 * B
    fig = _fig(5.6, 3.4)
    ax = fig.subplots()
    for name, a, b, g, n in column(p.soil, 0, deep):
        col, hat = next((c, h) for k, c, h in SOILS if k in name)
        ax.fill_between([x0, x1], -a, -b, facecolor=col, edgecolor="#8d7a5a", hatch=hat, lw=0.4)
        ax.text(x1 + 0.03 * B, -(a + b) / 2, f"{name}　γ={g:g}　N={n:g}", fontsize=7, va="center")
    ax.add_patch(matplotlib.patches.Rectangle((0, -bot), B, Ht, fc="#e3e6ec", ec=INK, lw=1.2))
    for i in range(p.N):
        ax.add_patch(matplotlib.patches.Rectangle((p.TW + i * (p.S + p.TM), -(p.D + p.TT + p.H)), p.S, p.H, fc="white", ec=INK, lw=1))
    ax.plot([x0, x1], [0, 0], color=INK, lw=1.6)
    if p.GWL < deep:
        ax.plot([x0, x1], [-p.GWL] * 2, color=BLUE, lw=1.3, ls="--")
        ax.text(x0, -p.GWL, "地下水位", fontsize=7, color=BLUE, va="bottom")
    ax.set_xlim(x0, x1 + 0.75 * B)
    ax.set_ylim(-deep, 0.05 * deep)
    ax.set_aspect("equal")
    ax.spines[["top", "right", "bottom"]].set_visible(False)
    ax.set_xticks([])
    ax.set_ylabel("深度（m）", fontsize=7)
    ax.set_yticks(ax.get_yticks(), [f"{abs(v):g}" for v in ax.get_yticks()], fontsize=7)
    ax.set_ylim(-deep, 0.05 * deep)
    fig.savefig(fn)

