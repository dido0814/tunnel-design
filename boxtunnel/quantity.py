"""數量計算：混凝土、模板、鋼筋、開挖與回填。鋼筋依鋼筋表，土方以梯形斷面計。"""
import csv
import math
from . import drawing

LEAN, OUT = 0.10, 0.10   # 墊底混凝土厚、每側外伸 m，與設計圖相同


def items(m, rows):
    """回傳 [(項目, 單位, 每公尺, 全長, 算式)]。"""
    p, L = m.p, m.p.LEN
    B, Ht, f = m.xs[-1] + p.TW, p.H + p.TT + p.TB, math.sqrt(2) * p.F
    con = drawing.concrete(m)
    out = []

    def add(name, unit, per, how, extra=0.0):
        out.append((name, unit, per, per * L + extra, how))
    add("箱涵混凝土", "m³", con, f"總寬 {B:.2f}×總高 {Ht:.2f}－{p.N}×({p.S:g}×{p.H:g}－2×{p.F:g}²)")
    add("墊底混凝土", "m³", (B + 2 * OUT) * LEAN, f"({B:.2f}＋2×{OUT:g})×{LEAN:g}")
    inner = p.N * (2 * (p.H - 2 * p.F) + (p.S - 2 * p.F) + 4 * f)
    add("模板", "m²", 2 * Ht + inner + 2 * LEAN, f"外牆 2×{Ht:.2f}＋內模 {inner:.2f}＋墊底側模 {2 * LEAN:g}；全長另加兩端面 2×{con:.2f}", 2 * con)
    size = {}
    for q in rows:
        if q[7]:
            size[q[2]] = size.get(q[2], 0) + q[7]
    k = 1 + p.LOSS / 100
    for b, w in sorted(size.items()):
        add(f"鋼筋 {b}（fy={2800 if int(b[1:]) <= p.DL else 4200}）", "kg", w * k, f"鋼筋表 {w:.1f}×{k:g}（搭接與損耗 {p.LOSS:g}%）")
    w = sum(size.values())
    add("鋼筋合計", "kg", w * k, f"{w:.1f}×{k:g}")
    h, b = p.D + Ht + LEAN, B + 2 * OUT + 2 * p.WW
    dig = (b + p.SL * h) * h
    add("開挖", "m³", dig, f"底寬 {b:.2f}、深 {h:.2f}、邊坡 {p.SL:g}：({b:.2f}＋{p.SL:g}×{h:.2f})×{h:.2f}")
    fill = dig - B * Ht - (B + 2 * OUT) * LEAN
    add("回填", "m³", fill, "開挖－箱涵外形－墊底混凝土，回填至原地面")
    add("餘土", "m³", dig - fill, "開挖－回填，未計鬆方")
    return out


def save(fn, m, qty):
    with open(fn, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow([m.p.NAME, f"全長 {m.p.LEN:g} m"])
        w.writerow(["項目", "單位", "每公尺", "全長數量", "算式"])
        w.writerows([a, u, f"{x:.2f}", f"{y:.2f}", h] for a, u, x, y, h in qty)
