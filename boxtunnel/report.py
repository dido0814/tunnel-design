"""計算書（Word）。章節順序依公司範本：斷面尺寸、材料規格、載重計算、結構分析、剪應力檢核、配筋設計、成果彙整。"""
import math
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from .design import FLOAT, cover_rule, fya, weights
from .drawing import concrete
from .model import CASES, COMBOS
from .params import SPEC, column, show

FONT = "Microsoft JhengHei"


def _font(style, size, color=None, bold=None):
    f = style.font
    f.name, f.size = FONT, Pt(size)
    rf = style.element.get_or_add_rPr().get_or_add_rFonts()
    for k in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rf.set(qn(k), FONT)
    for k in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rf.get(qn(k)) is not None:
            del rf.attrib[qn(k)]
    if color:
        f.color.rgb = RGBColor.from_string(color)
    if bold is not None:
        f.bold = bold


class Doc:
    def __init__(self, title):
        d = self.d = Document()
        s = d.sections[0]
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin = s.right_margin = Cm(2)
        s.top_margin = s.bottom_margin = Cm(2)
        _font(d.styles["Normal"], 10)
        d.styles["Normal"].paragraph_format.space_after = Pt(4)
        _font(d.styles["Title"], 20, "1F3A5F", True)
        _font(d.styles["Heading 1"], 14, "1F3A5F", True)
        _font(d.styles["Heading 2"], 11, "1F3A5F", True)
        d.core_properties.title = title
        d.core_properties.author = ""
        self.heads = []

    def field(self, p, code):
        for t, x in (("begin", None), (None, code), ("end", None)):
            r = p.add_run()
            e = OxmlElement("w:fldChar" if t else "w:instrText")
            if t:
                e.set(qn("w:fldCharType"), t)
            else:
                e.set(qn("xml:space"), "preserve")
                e.text = x
            r._r.append(e)

    def cover(self, name, lines, note, who):
        d = self.d
        for text, size, before in ((name, 24, 150), ("結構計算書", 30, 24)):
            q = d.add_paragraph()
            q.alignment, q.paragraph_format.space_before = AL.CENTER, Pt(before)
            r = q.add_run(text)
            r.bold, r.font.size, r.font.color.rgb = True, Pt(size), RGBColor(0x1F, 0x3A, 0x5F)
        for i, t in enumerate(lines):
            q = d.add_paragraph()
            q.alignment, q.paragraph_format.space_before = AL.CENTER, Pt(36 if i == 0 else 2)
            q.add_run(t).font.size = Pt(13)
        q = d.add_paragraph()
        q.alignment, q.paragraph_format.space_before, q.paragraph_format.space_after = AL.CENTER, Pt(24), Pt(90)
        r = q.add_run(note)
        r.bold, r.font.size = True, Pt(13)
        r.font.color.rgb = RGBColor(0xB0, 0x20, 0x20)
        t = d.add_table(rows=2, cols=4, style="Table Grid")
        for c, x in zip(t.rows[0].cells, ("設計單位", "設計", "校核", "核定／技師簽證")):
            c.paragraphs[0].alignment = AL.CENTER
            c.paragraphs[0].add_run(x)
        for c, x in zip(t.rows[1].cells, who):
            c.paragraphs[0].alignment = AL.CENTER
            c.paragraphs[0].add_run(x)
        t.rows[1].height = Cm(2.4)
        d.add_page_break()

    def toc(self):
        """目錄位置。內容在 finish 填入，因為要等章節都寫完。之後另起新節，頁碼從 1 開始。"""
        q = self.d.add_paragraph()
        q.alignment, q.paragraph_format.space_after = AL.CENTER, Pt(12)
        r = q.add_run("目　錄")
        r.bold, r.font.size, r.font.color.rgb = True, Pt(18), RGBColor(0x1F, 0x3A, 0x5F)
        self.mark = q
        s = self.d.add_section(WD_SECTION.NEW_PAGE)
        s.footer.is_linked_to_previous = False
        e = OxmlElement("w:pgNumType")
        e.set(qn("w:start"), "1")
        s._sectPr.append(e)
        f = s.footer.paragraphs[0]
        f.alignment = AL.CENTER
        self.field(f, "PAGE")

    def finish(self, fn):
        """寫入 Word 目錄功能變數。頁碼由 Word 開檔時更新（會詢問是否更新，按「是」）。"""
        d, prev, runs = self.d, self.mark, []
        for lv in (1, 2):
            st = d.styles.add_style(f"toc {lv}", WD_STYLE_TYPE.PARAGRAPH)
            st.base_style = d.styles["Normal"]
            _font(st, 12 - lv, bold=lv == 1)
            st.paragraph_format.left_indent = Cm(0.8 * (lv - 1))
            st.paragraph_format.space_after = Pt(3)
            st.paragraph_format.tab_stops.add_tab_stop(Cm(17), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        for lv, text, mark in self.heads:
            q = d.add_paragraph(style=f"toc {lv}")
            prev._p.addnext(q._p)
            prev = q
            runs.append(q)
            q.add_run(text + "\t")
            self.field(q, f" PAGEREF {mark} \\h ")

        def fld(t, code=None):
            r = OxmlElement("w:r")
            e = OxmlElement("w:instrText" if code else "w:fldChar")
            if code:
                e.set(qn("xml:space"), "preserve")
                e.text = code
            else:
                e.set(qn("w:fldCharType"), t)
            r.append(e)
            return r
        first, last = runs[0]._p, runs[-1]._p
        pos = 1 if first.pPr is not None else 0
        for k, r in enumerate((fld("begin"), fld("", ' TOC \\o "1-2" \\h \\z \\u '), fld("separate"))):
            first.insert(pos + k, r)
        last.append(fld("end"))
        u = OxmlElement("w:updateFields")
        u.set(qn("w:val"), "true")
        d.settings.element.append(u)
        d.save(fn)

    def h(self, t, n=1):
        q, i = self.d.add_heading(t, n), len(self.heads) + 1
        name = f"_Toc{1000 + i}"
        for tag, at in (("w:bookmarkStart", 1), ("w:bookmarkEnd", len(q._p) + 1)):
            e = OxmlElement(tag)
            e.set(qn("w:id"), str(i))
            if at == 1:
                e.set(qn("w:name"), name)
            q._p.insert(at, e)
        self.heads.append((n, t, name))

    def p(self, t, bad=False, style=None, head=False):
        q = self.d.add_paragraph(style=style)
        r = q.add_run(t)
        if head:
            r.bold = q.paragraph_format.keep_with_next = True
            q.paragraph_format.space_before = Pt(8)
        if bad:
            r.bold, r.font.color.rgb = True, RGBColor(0xB0, 0x20, 0x20)

    def table(self, head, rows, widths):
        t = self.d.add_table(rows=1, cols=len(head), style="Table Grid")
        t.autofit = False
        k = 17 / sum(widths)
        for col, w in zip(t.columns, widths):
            col.width = Cm(w * k)
        tr = t.rows[0]._tr.get_or_add_trPr()
        tr.append(OxmlElement("w:tblHeader"))
        for row in [head] + rows:
            cells = t.rows[0].cells if row is head else t.add_row().cells
            for i, (c, v) in enumerate(zip(cells, row)):
                c.width = Cm(widths[i] * k)
                q = c.paragraphs[0]
                q.paragraph_format.space_after = Pt(0)
                q.alignment = AL.LEFT if i == 0 or len(str(v)) > 14 or widths[i] >= 8 else AL.CENTER
                r = q.add_run(str(v))
                r.font.size = Pt(8.5)
                if row is head:
                    r.bold = True
                    sh = OxmlElement("w:shd")
                    sh.set(qn("w:val"), "clear")
                    sh.set(qn("w:fill"), "E3EAF3")
                    c._tc.get_or_add_tcPr().append(sh)
                elif str(v).startswith("NG"):
                    r.bold, r.font.color.rgb = True, RGBColor(0xB0, 0x20, 0x20)
            t.rows[-1]._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        self.d.add_paragraph().paragraph_format.space_after = Pt(2)

    def pic(self, fn, w=16):
        self.d.add_picture(str(fn), width=Cm(w))
        self.d.paragraphs[-1].alignment = AL.CENTER


def write(fn, ctx):
    m, r, p = ctx.m, ctx.r, ctx.m.p
    I, lv = m.info, m.live
    d = Doc(f"{p.NAME} 結構計算書")
    ok = lambda b: "O.K." if b else "NG"
    lfd = p.METHOD == "lfd"
    co, ci, fcm = cover_rule(p)
    d.cover(p.NAME, [show(p, "TYPE") + "　" + show(p, "N"), f"淨寬 {p.S:g} m × 淨高 {p.H:g} m，覆土 {p.D:g} m", ctx.date],
            "檢核不符，不可採用" if r.failures else "試算本，未經 SAP2000 分析" if not ctx.sap else "", (p.ORG[:30], p.BY[:20]))
    d.toc()
    d.h("設計摘要")
    d.p(f"{show(p, 'TYPE')}，{show(p, 'N')}，淨寬 {p.S:g} m × 淨高 {p.H:g} m，覆土 {p.D:g} m。計算日期 {ctx.date}。")
    d.p(f"內力來源：{ctx.source}")
    if not ctx.sap:
        d.p("本份為試算：尚未經 SAP2000 分析。", bad=True)
    if r.failures:
        d.p("檢核結果：不符合。需修改尺寸或鋼筋後重算：", bad=True)
        for t in r.failures:
            d.p(t, bad=True, style="List Bullet")
    else:
        d.p("檢核結果：本計算書涵蓋的項目全部符合。")
    for t in r.warnings:
        d.p("注意：" + t, style="List Bullet")
    d.p("適用條件：淨寬小於 6 m、兩側覆土高度與側壓對稱、車行方向與箱涵斜交 60°～120°。載重工況與配筋編號依公司箱涵試算表；檢核依交通部「公路橋梁設計規範」（98 年版，含 104.4.13 第七、十二章修訂與 109.1.3 第一章修訂），採"
        + ("強度設計法（載重因數設計）。" if lfd else "容許應力法。"))
    d.p("未涵蓋：外水壓引起的側壓與底版內力、地震、不對稱側壓、溫度與乾縮內力、差異沉陷、縱向分析，以及國道適用的雙軸替代軍用載重（3.6 節）。遇有這些情況須另行計算。")

    d.h("一、斷面尺寸")
    B = m.xs[-1] + p.TW
    rows = [["淨寬 S", f"{p.S:.2f}", "淨高 H", f"{p.H:.2f}"], ["頂版厚 Tt", f"{p.TT:.2f}", "底版厚 Tb", f"{p.TB:.2f}"],
            ["邊牆厚 Tw", f"{p.TW:.2f}", "中隔牆厚 Tm", f"{p.TM:.2f}" if p.N > 1 else "－"], ["內側填角 F", f"{p.F:.2f}", "覆土深度 D", f"{p.D:.2f}"],
            ["總寬", f"{B:.2f}", "總高", f"{p.H + p.TT + p.TB:.2f}"], ["構架寬（中心線）", f"{m.xs[-1]:.3f}", "構架高（中心線）", f"{m.h:.3f}"],
            ["混凝土量（m³/m）", f"{concrete(m):.2f}", "孔數", str(p.N)]]
    d.table(["項目（m）", "數值", "項目（m）", "數值"], rows, [4, 3, 4, 3])
    d.p("填角設於每個內角，中隔牆兩側也有。填角計入自重；構件剛度、彎矩斷面與剪力臨界斷面都不計填角的有利作用（偏保守）。")

    d.h("二、材料規格")
    d.table(["項目", "採用", "規範要求"], [
        ["混凝土 f'c", f"{p.FC:g} kgf/cm²", f"設計年限 {p.LIFE} 年，至少 {fcm} kgf/cm²（12.4 節）"],
        [f"鋼筋 D{p.DL}（含）以下", "fy=2800 kgf/cm²", "" if lfd else "容許拉應力 1400 kgf/cm²（7.2.2 節）"], [f"鋼筋大於 D{p.DL}", "fy=4200 kgf/cm²", "" if lfd else "容許拉應力 1680 kgf/cm²（7.2.2 節）"],
        ["外側保護層（與土接觸）", f"{p.COVO:g} cm", f"至少 {co:g} cm"], ["內側保護層（與水接觸）", f"{p.COVI:g} cm", f"至少 {ci:g} cm"],
        ["環境", show(p, "EXPO"), "一般環境依表 7.2；臨海依表 12.4、12.5"],
        ["土壤單位重 γ", f"{p.GM:g} kgf/m³", "等值流體重 1920 kgf/m³（3.3 節）"], ["容許承載力 qa", f"{p.QA:g} tf/m²", ""]], [4.5, 4, 8])
    d.p("保護層依規範表 7.2：直接澆置且永久埋於土中者 7.5 cm；露置於土中或大氣中之主鋼筋 5.0 cm。內側以模板澆置，過水面採 5.0 cm。長期滿水、流速大或含砂磨損時宜再加厚。")
    d.h("地層", 2)
    d.table(["土層", "深度（m）", "單位重（kgf/m³）", "N 值"], [[n, f"{a:.2f}～{b:.2f}" if b < 1e6 else f"{a:.2f} 以下", f"{g:g}", f"{k:g}"] for n, a, b, g, k in column(p.soil, 0, math.inf)], [5, 4, 4, 3])
    base = column(p.soil, p.D + p.H + p.TT + p.TB, 1e9)[0]
    d.p(f"箱涵底面深 {p.D + p.H + p.TT + p.TB:.2f} m，落在{base[0]}層（N={base[4]:g}）。地下水位深 {p.GWL:g} m。載重計算的土壤單位重採 {p.GM:g} kgf/m³。")
    d.pic(ctx.dir / "strata.png", 11)
    un = [s for s in SPEC if s[0] not in p.confirmed and s[0] in ("GM", "KV", "QA", "P", "OL", "FC", "DL", "WATER") and not (s[0] in ("P", "OL") and p.TYPE == "plain")]
    if un:
        d.p("下列參數沿用程式預設值，請確認是否適用本工程：" + "、".join(f"{s[2]}={show(p, s[0])}{s[3]}" for s in un) + "。", bad=True)

    d.h("三、載重計算")
    d.h("(1) 箱涵自重", 2)
    d.p(f"頂版 Wst=2.4×{p.TT:g}={I.Wst:.3f} tf/m²；底版 Wsb=2.4×{p.TB:g}={I.Wsb:.3f} tf/m²")
    d.p(f"邊牆 P1=2.4×[Tw(H+Tt/2+Tb/2)+F²]=2.4×[{p.TW:g}×{m.h:.3f}+{p.F:g}²]={I.P1:.3f} tf/m" + (f"；中隔牆 P2=2.4×[Tm(H+Tt/2+Tb/2)+2F²]={I.P2:.3f} tf/m" if p.N > 1 else ""))
    d.h("(2) 覆土重與側向土壓", 2)
    d.p(f"覆土重 We=γD={I.We:.3f} tf/m²。側壓依規範 3.3 節分兩種情況，type 1（0.25γh）：頂 {I.Ha[0]:.3f}、底 {I.Ha[1]:.3f} tf/m²；type 2（0.5γh）：頂 {I.Hb[0]:.3f}、底 {I.Hb[1]:.3f} tf/m²。深度取至版中心線。")
    d.p(f"底版均佈反力＝(自重＋覆土重)／構架寬＝{m.react['a']:.3f} tf/m²")
    d.h("(3) 活載重", 2)
    if p.TYPE == "plain":
        d.p("一般箱涵，不計車行載重、衝擊與活載引致側壓。" + (f"頂版均佈活載重 {p.Q:g} tf/m²。" if p.Q else ""))
    elif not p.vehicle:
        d.p("輪重設為 0，不計車行載重。")
    elif lv.kind == "point":
        eff = p.S if p.N > 1 else p.S + p.TW
        d.p(f"輪重 P={p.P:g} tf、加權 {p.OL:g}%、衝擊 I={lv.I:.1f}。覆土 D={p.D:g}≤0.6 m，以集中載重計：PL=P(1+OL)(1+I)/(1.2+0.06S)={p.P:g}×{1 + p.OL/100:g}×{1 + lv.I:g}/{1.2 + 0.06 * eff:.3f}={lv.PL:.3f} tf/m，每孔一處。")
    elif lv.kind == "patch":
        d.p(f"輪重 P={p.P:g} tf、加權 {p.OL:g}%、衝擊 I={lv.I:.1f}。覆土 D={p.D:g}>0.6 m，輪重分佈於 1.75D={lv.a:.3f} m 見方：w={lv.w:.3f} tf/m²。" if lv.n == 1 else
            f"輪重 P={p.P:g} tf、加權 {p.OL:g}%、衝擊 I={lv.I:.1f}。覆土 D={p.D:g} m，各輪分佈寬 1.75D={1.75 * p.D:.3f} m，已互相重疊。依規範 4.4 節，{lv.n} 個輪重均佈於 {lv.b:.3f}（橫向）×{lv.a:.3f} m（行車方向）：w={lv.w:.3f} tf/m²。")
    else:
        d.p(f"覆土 D={p.D:g} m 大於箱涵跨度，依規範不計輪重。")
    if p.WATER:
        d.p(f"(4) 內水：以滿水計，內水壓底部 {I.Hw:.3f} tf/m²（計至頂版中心線）；底版上的水重與地盤反力相抵。")
    if p.vehicle:
        d.p(f"(5) 活載引致側土壓：0.5γ×0.6={I.HL:.3f} tf/m²，均佈。")
    d.pic(ctx.dir / "loads.png", 15.5)

    d.h("四、結構分析")
    d.p("取箱涵縱向 1 m 寬，以版、牆中心線為軸線的平面構架。分兩個模型：")
    d.p("範本工況：底版反力均佈，各孔同時載重，輪重置於跨中，端部彎矩再依範本係數加權。", style="List Bullet")
    if ctx.spring:
        d.p(f"補強工況：底版為土彈簧（Kv={p.KV:g} tf/m³，水平取 0.3Kv），" + ("輪重沿頂版逐點移動，各孔可分別有載或無載，取最不利。" if m.live.kind else "載重與範本工況相同。"), style="List Bullet")
    d.p("構件剛度以全斷面計，計入軸向與剪切變形，E=15000√f'c。")
    d.h("載重工況與組合", 2)
    d.table(["工況", "內容"], [[c, CASES[c]] for c in m.cases], [2, 14])
    names = [n for n in COMBOS if n in r.tables["uniform"]]
    d.table(["組合", *names], [["工況", *["+".join(c for c in COMBOS[n] if c in m.cases) for n in names]]], [2] + [2.4] * len(names))
    if lfd:
        d.p("強度檢核採規範表 3.3 第 VIII 組（涵洞）：1.3[D＋1.67(L+I)＋1.0E]。自重、土壓、內水的因數為 1.30，活載重與活載側壓為 2.17。基礎反力、裂縫與疲勞用未乘因數的使用載重。")
    else:
        d.p("容許應力法各載重因數均為 1.0（規範表 3.3 第 VIII 組，涵洞，容許應力不提高）。")
    d.h("臨界斷面彎矩（tf·m/m，不計車輪加權）", 2)
    F = ctx.res["uniform"]["frames"]
    pts = [("頂版外端", "R1", 0, 0), ("頂版跨中", "R1", "m", 1), ("頂版內端", "R1", -1, 1), ("底版外端", "B1", 0, 0), ("底版跨中", "B1", "m", 1), ("底版內端", "B1", -1, 1), ("邊牆底端", "W1", 0, 0), ("邊牆中點", "W1", "m", 1), ("邊牆頂端", "W1", -1, 1)]

    def at(c, mid, k, e):
        els = m.members[mid].els
        if k == "m":
            k = min(range(len(els)), key=lambda i: abs(els[i].s1 - m.members[mid].L / 2))
        return F[c][els[k].name][e][2]
    d.table(["位置", *m.cases], [[t if p.N > 1 else t.replace("內端", "另一端"), *[f"{at(c, a, k, e):.3f}" for c in m.cases]] for t, a, k, e in pts], [3] + [2] * len(m.cases))
    d.p("正負號：版以下緣受拉為正，邊牆以左側（左牆外側）受拉為正。")
    d.h("各組合設計彎矩" + ("（乘因數，tf·m/m）" if lfd else "（tf·m/m）"), 2)
    if lfd:
        d.p("各組合 Mu＝1.30×(自重＋土壓＋內水)＋2.17×(活載重＋活載側壓)。")
    if lv.kind == "point":
        w = weights(p)
        d.p(f"輪重彎矩先乘範本加權：外端負彎矩 {w[0]:.3f}、跨中正彎矩 {w[1]:.2f}、內端負彎矩 {w[2]:.3f}。")

    def comb(n, mid, k, e):
        els = m.members[mid].els
        if k == "m":
            k = min(range(len(els)), key=lambda i: abs(els[i].s1 - m.members[mid].L / 2))
        return f"{r.tabu['uniform'][n][mid, els[k].name, e][0]:.2f}"
    d.table(["位置", *names], [[t if p.N > 1 else t.replace("內端", "另一端"), *[comb(n, a, k, e) for n in names]] for t, a, k, e in pts], [2.4] + [2] * len(names))
    if ctx.spring:
        d.p("上表為範本工況。補強工況的控制值列於第六章，組合後加 * 者。")
    if ctx.compare:
        d.h("SAP2000 與程式內建求解器核對", 2)
        d.p("兩者讀同一份模型。各工況取全部桿件兩端彎矩最大差值，容許 2% 峰值＋0.01 tf·m/m。" + ("補強工況的輪重位置很多，只列差值最大的五個。" if ctx.spring else ""))
        d.table(["模型", "工況", "最大差（tf·m/m）", "彎矩峰值", "判定"], [[a, c, f"{x:.4f}", f"{y:.3f}", ok(o)] for a, c, x, y, o in ctx.compare], [3, 3, 4, 3, 2])
    d.h("力平衡", 2)
    d.table(["模型", "工況", "支承或土彈簧反力合計（tf/m）", "應為（tf/m）", "判定"], [[a, c, f"{x:.3f}".replace("-0.000", "0.000"), f"{y:.3f}".replace("-0.000", "0.000"), ok(o)] for a, c, x, y, o in ctx.balance], [3, 2, 5, 4, 2])
    d.p("範本工況的載重（含均佈地盤反力）自相平衡，支承反力應為 0。")
    d.h("內力包絡（使用載重，全部組合）", 2)
    d.pic(ctx.dir / "envelope.png", 14.5)

    f = r.flotation
    if f:
        d.h("抗浮檢核", 2)
        d.p(f"空涵、不計活載與側面摩擦。箱涵自重 {f.con:.2f} tf/m，頂版上方土重（水位下取浮單位重）{f.soil:.2f} tf/m，浮力 {f.U:.2f} tf/m。安全係數＝({f.con:.2f}＋{f.soil:.2f})/{f.U:.2f}＝{f.fs:.2f}，要求 {FLOAT:g}（一般採用值）。" + ok(f.fs >= FLOAT), bad=f.fs < FLOAT)
    d.h("分析結果初步判斷", 2)
    d.table(["項目", "結果", "判斷"], [list(x[:3]) for x in ctx.judge], [4, 6, 7])
    d.p("剪力為使用率；鋼筋比為需要鋼筋量與最大鋼筋量（0.75ρb）的比值，超過 0.5 時建議加厚，此為經驗值，非規範規定。")

    d.h("五、剪應力檢核")
    d.p("臨界斷面取距牆面（或版面）有效深 d 處，不計填角的有利作用。v=V/(b·d)。")
    if p.D >= 0.6:
        d.p("覆土 0.6 m 以上，頂底版混凝土剪力強度採規範箱涵版公式（" + ("7-48" if lfd else "7-13") + "）；牆採一般公式。")
    else:
        d.p("覆土小於 0.6 m，不適用箱涵版的較高剪力值，混凝土剪力強度採一般公式（" + ("7-36、7-37" if lfd else "7-2") + "）。")
    if lfd:
        d.p("V 為乘因數剪力，可承受值已乘 φ=0.85。")
    d.table(["構件", "V（tf/m）", "控制組合", "d（cm）", "v（kgf/cm²）", "可承受 v", "判定"], [[k, f"{s.V:.2f}", s.c, f"{s.d:.1f}", f"{s.v:.2f}", f"{s.va:.2f}", ok(s.ok)] for k, s in r.shear.items()], [3, 2, 2, 2, 3, 2, 2])
    d.p("組合後加 * 表示由補強工況控制。")
    d.h("基礎反力", 2)
    rows = [[f"組合 {n}（均佈）", f"{q:.2f}", f"{p.QA:g}", ok(q <= p.QA)] for n, q in r.react.items()]
    if r.qs:
        rows.append(["土彈簧局部最大", f"{r.qs.max:.2f}", f"{p.QA:g}", ok(r.qs.max <= p.QA)])
    d.table(["項目", "反力（tf/m²）", "容許", "判定"], rows, [5, 3, 3, 2])

    d.h("六、配筋設計")
    if lfd:
        d.p("φMn=0.9·As·fy·(d－a/2)，a=As·fy/(0.85f'c·b)，須大於乘因數彎矩 Mu。端部彎矩取中心線交點值，軸壓力有利，不計。")
        d.p(f"另檢核：最大鋼筋量 0.75ρb（7.3.3）、最小鋼筋量 1.2Mcr 或需要量的 4/3（7.1.6）、裂縫控制 fs≤z/(dc·A)^(1/3)，z={30300 if p.EXPO == 'general' else 23200} kgf/cm，用於 fy>2800 的鋼筋（7.3.10）、疲勞應力幅（7.3.9）。")
    else:
        d.p("As=M/(fs·j·d)，k=1/(1+fs/(n·fc))，j=1－k/3。最小鋼筋量取 1.2Mcr 所需量與 4/3 倍需要量的較小者（7.1.6）。端部彎矩取中心線交點值，軸壓力有利，不計。")

    for i, (g, nm) in enumerate((("roof", "頂版"), ("base", "底版"), ("wall", "邊牆"), ("mid", "中隔牆")), 1):
        cs = [c for c in r.checks.values() if c.group == g]
        if not cs:
            continue
        d.h(f"({i}) {nm}　厚 {cs[0].T:.0f} cm", 2)
        K = [c.chk for c in cs]
        rows = [["控制組合", *[c.c for c in cs]], ["使用載重 M（tf·m）", *[f"{c.M:.2f}" for c in cs]]]
        if lfd:
            rows.append(["乘因數 Mu（tf·m）", *[f"{c.Mu:.2f}" for c in cs]])
        rows += [["有效深 d（cm）", *[f"{k.d:.1f}" for k in K]], ["需要 As（cm²）", *[f"{k.req:.2f}" if k.req < 1e6 else "斷面不足" for k in K]], ["最小 As（cm²）", *[f"{min(k.amin, k.req * 4 / 3):.2f}" for k in K]],
                 ["採用鋼筋", *["＋".join(f"{r.bars[x][0]}@{r.bars[x][1]:g}" for x in c.roles) for c in cs]], ["鋼筋編號", *["＋".join(str(r.marks[x]) for x in c.roles) for c in cs]], ["使用 As（cm²）", *[f"{k.As:.2f}" for k in K]]]
        if lfd:
            rows += [["φMn（tf·m）", *[f"{k.phiMn:.2f}" for k in K]], ["fs／裂縫限值", *[f"{k.fs:.0f}／{k.lim:.0f}" if k.lim < 1e6 else f"{k.fs:.0f}／－" for k in K]]]
        else:
            rows += [["fs／容許", *[f"{k.fs:.0f}／{k.Fs}" for k in K]], ["fc／容許", *[f"{k.fc:.0f}／{k.Fc:.0f}" for k in K]]]
        rows += [["疲勞幅／限值", *[f"{k.df:.0f}／{k.ff:.0f}" for k in K]], ["控制項與使用率", *[f"{k.why.removesuffix('應力').removesuffix('控制')} {k.r:.2f}" for k in K]], ["判定", *[ok(k.ok) for k in K]]]
        d.table(["項目", *[c.label.removeprefix(nm) or nm for c in cs]], rows, [3.4] + [3.3] * len(cs))
    d.p("每 1 m 寬計，應力單位 kgf/cm²。最小 As 取 1.2Mcr 需要量與 4/3 倍需要量的較小者。")
    if ctx.spring:
        d.h("範本工況與補強工況比較", 2)
        d.table(["位置", "範本 M", "設計採用 M", "倍數"], [[c.label, f"{c.Mt:.2f}", f"{c.Mu:.2f}", f"{c.Mu / c.Mt:.2f}" if c.Mt > 0.4 else "－"] for c in r.checks.values()], [5, 3, 3, 3])
        d.p("倍數大於 1 的位置，只用範本工況會低估彎矩。彎矩很小的位置不列倍數。")
    d.h("縱向鋼筋", 2)
    t = f"溫度鋼筋採斷面積 {p.RT:g}（雙面合計），且不少於規範 7.1.11 節的 2.7 cm²/m，每面需 {r.long[0]:.2f}（版）、{r.long[1]:.2f}（牆）cm²/m。"
    if r.dist_need:
        t += f"頂版分佈鋼筋取跨中需要量的 min(55/√S, 50)%＝{r.dist_need:.2f} cm²/m，已計入。"
    d.p(t)

    d.h("七、設計成果彙整")
    d.table(["編號", "位置", "鋼筋", "As（cm²/m）", "fy", "每公尺重（kg）"], [[str(q[0]), q[1], f"{q[2]}@{q[3]}" if q[7] else "不需設置", q[4], str(fya(q[2], p)) if q[7] else "－", f"{q[7]:.1f}" if q[7] else "－"] for q in ctx.rows], [1.5, 5.5, 3, 3, 2, 3])
    tot = sum(q[7] for q in ctx.rows)
    d.p(f"每公尺箱涵：混凝土 {concrete(m):.2f} m³、鋼筋 {tot:.0f} kg（不含搭接與損耗），含筋量 {tot / concrete(m):.0f} kg/m³。鋼筋編號與設計圖 {p.NO or 'S'}-02 相同。")
    d.pic(ctx.dir / "drawing-2.png", 14.5)
    d.h("八、數量計算")
    d.p(f"箱涵長度 {p.LEN:g} m。開挖每側工作寬 {p.WW:g} m、邊坡 {p.SL:g}（水平/垂直）；鋼筋搭接與損耗以 {p.LOSS:g}% 估算。")
    d.table(["項目", "單位", "每公尺", "全長", "算式"], [[a, u, f"{x:.2f}", f"{y:,.1f}", h] for a, u, x, y, h in ctx.qty], [3.6, 1.2, 1.8, 2, 8.4])
    d.p("未計：擋土支撐、抽排水、路面修復、伸縮縫與止水帶、翼牆。")
    d.p("本計算書由程式自動產生，須經負責技師檢核簽認後方可使用。")
    d.finish(fn)
