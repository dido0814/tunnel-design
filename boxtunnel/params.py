"""輸入參數（依公司箱涵試算表）。網頁表單、輸入檢查、計算書參數表都由 SPEC 產生。"""
import math
import re
from types import SimpleNamespace


class InputError(ValueError):
    pass


BARS = {"D10": (0.953, 0.713, 0.56), "D13": (1.27, 1.267, 0.994), "D16": (1.59, 1.986, 1.56), "D19": (1.91, 2.865, 2.25), "D22": (2.22, 3.871, 3.04),
        "D25": (2.54, 5.067, 3.98), "D29": (2.87, 6.469, 5.08), "D32": (3.22, 8.143, 6.39)}  # 直徑 cm, 面積 cm2, kg/m

# key, 分組, 名稱, 單位, 預設值, 選項或(最小,最大), 說明
SPEC = [
    ("TYPE", "類型", "箱涵類型", "", "bridge", {"bridge": "箱涵橋（有車行載重）", "plain": "一般箱涵（無車行載重）"}, ""),
    ("N", "類型", "孔數", "孔", "2", {str(i): t for i, t in enumerate(("單孔", "雙孔", "三孔"), 1)}, "各孔同寬"),
    ("S", "尺寸", "淨寬 S", "m", 3.0, (0.8, 6.0), "每孔，範本適用 S<6 m"),
    ("H", "尺寸", "淨高 H", "m", 2.0, (0.6, 6.0), ""),
    ("D", "尺寸", "覆土深度 D", "m", 0.5, (0, 15), "地表到頂版頂面"),
    ("TT", "尺寸", "頂版厚 Tt", "m", 0.40, (0.2, 1.5), ""),
    ("TB", "尺寸", "底版厚 Tb", "m", 0.40, (0.2, 1.5), ""),
    ("TW", "尺寸", "邊牆厚 Tw", "m", 0.35, (0.2, 1.5), ""),
    ("TM", "尺寸", "中隔牆厚 Tm", "m", 0.30, (0.2, 1.5), "單孔時不使用"),
    ("F", "尺寸", "內側填角 F", "m", 0.30, (0, 0.8), "每個內角都有，含中隔牆兩側"),
    ("SOIL", "土壤", "地層（由上而下）", "", "回填土:1.5:1900:8;砂土:4:1950:15;礫石:6:2050:40", None, "名稱:厚度m:單位重kgf/m³:N值，以分號隔開"),
    ("GWL", "土壤", "地下水位深度", "m", 10, (0, 100), "自地表起算；用於抗浮檢核"),
    ("GM", "土壤", "土壤單位重", "kgf/m³", 1920, (1200, 2500), "規範 3.3 節等值流體重 1920"),
    ("KV", "土壤", "垂直地盤反力係數", "tf/m³", 2000, (50, 100000), "只用於土彈簧模型"),
    ("QA", "土壤", "容許承載力", "tf/m²", 15, (1, 500), ""),
    ("P", "載重", "輪重 P", "tf", 7.3, (0, 30), "HS20 7.3、HS15 5.5、H10 3.65；一般箱涵不使用"),
    ("OL", "載重", "輪重加權 OL", "%", 30, (0, 100), "一般箱涵不使用"),
    ("Q", "載重", "頂版均佈活載重", "tf/m²", 0, (0, 10), "一般箱涵才使用，例如維修或人群"),
    ("WATER", "載重", "箱涵內水重與內水壓", "", "1", {"1": "計入", "0": "不計"}, ""),
    ("FC", "材料", "混凝土 f'c", "kgf/cm²", 280, (175, 560), ""),
    ("DL", "材料", "低強度鋼筋適用至", "", "16", {"16": "D16（含）以下", "19": "D19（含）以下"}, "以下 fy 2800，以上 fy 4200 kgf/cm²"),
    ("COVO", "保護層", "外側保護層（土）", "cm", 7.5, (4, 12), "規範表 7.2：直接澆置且永久埋於土中 7.5"),
    ("COVI", "保護層", "內側保護層（水）", "cm", 5.0, (4, 12), "規範表 7.2：露置於大氣或土中之主筋 5.0；中隔牆兩面相同"),
    ("EXPO", "保護層", "環境", "", "general", {"general": "一般", "salt2": "離海岸 300 m～3 km", "salt1": "離海岸 300 m 內"}, "臨海時規範 12.4 節要求較厚的保護層"),
    ("LIFE", "保護層", "設計年限", "", "50", {"50": "50 年", "100": "100 年（重要公路）"}, ""),
    ("RT", "材料", "縱向溫度鋼筋比", "", 0.002, (0.001, 0.01), "雙面合計"),
    ("METHOD", "分析", "設計方法", "", "lfd", {"lfd": "強度設計法（載重因數）", "wsd": "容許應力法（同公司範本）"}, "現行規範兩種都可用"),
    ("ENV", "分析", "設計內力", "", "both", {"both": "範本＋補強工況包絡", "template": "只用範本工況"}, "補強：土彈簧、移動輪重、單孔載重"),
    ("BARSET", "分析", "指定鋼筋（留白自動）", "", "", None, "例：1:D25@15, 3:D22@15"),
    ("LEN", "數量", "箱涵長度", "m", 10, (1, 2000), "全長數量用"),
    ("WW", "數量", "開挖工作寬", "m", 0.6, (0, 3), "墊底混凝土外緣到坑底邊，每側"),
    ("SL", "數量", "開挖邊坡", "水平/垂直", 0.5, (0, 3), "0 表示垂直開挖加擋土"),
    ("LOSS", "數量", "鋼筋搭接與損耗", "%", 10, (0, 30), "估算值，鋼筋表不含搭接"),
    ("ORG", "計算書", "設計單位", "", "", None, ""),
    ("BY", "計算書", "設計者", "", "", None, ""),
    ("NO", "設計圖", "圖號字首", "", "S", None, "例如 S，圖號為 S-01、S-02"),
    ("SC", "設計圖", "比例", "", "0", {"0": "自動", **{str(i): f"1/{i}" for i in (20, 25, 30, 40, 50, 75, 100, 150, 200)}}, "放不下時會自動改用較小的比例"),
]
KEYS = [s[0] for s in SPEC]
DEFAULTS = {s[0]: s[4] for s in SPEC}


def parse_bars(text, n):
    out = {}
    for item in filter(None, re.split(r"[,，、;\s]+", str(text or "").strip())):
        g = re.fullmatch(r"(\d+)[:：][Dd](\d+)@(\d+(?:\.\d+)?)", item)
        if not g or f"D{g[2]}" not in BARS or not 1 <= int(g[1]) <= (10 if n > 1 else 8) or not 7.5 <= float(g[3]) <= 30:
            raise InputError(f"指定鋼筋看不懂「{item}」，格式為 編號:D號數@間距cm，間距 7.5～30")
        out[int(g[1])] = (f"D{g[2]}", float(g[3]))
    return out


def parse_soil(text):
    """回傳 [(名稱, 厚度 m, 單位重 kgf/m3, N 值)]。"""
    out = []
    for item in filter(None, (x.strip() for x in re.split(r"[;；\n]", text))):
        v = [x.strip() for x in re.split(r"[:：]", item)]
        try:
            name, h, g, n = v[0][:12], float(v[1]), float(v[2]), float(v[3])
        except (IndexError, ValueError):
            raise InputError(f"地層看不懂「{item}」，格式為 名稱:厚度:單位重:N值")
        if not (name and 0.1 <= h <= 100 and 1200 <= g <= 2700 and 0 <= n <= 200):
            raise InputError(f"地層「{name}」超出範圍：厚度 0.1～100 m、單位重 1200～2700、N 值 0～200")
        out.append((name, h, g, n))
    if not 1 <= len(out) <= 10:
        raise InputError("地層需 1～10 層")
    return out


def column(soil, a, b):
    """深度 a～b 的 [(名稱, 上, 下, 單位重, N)]。最下層視為無限延伸。"""
    out, z = [], 0.0
    for i, (name, h, g, n) in enumerate(soil):
        e = z + h if i < len(soil) - 1 else math.inf
        if min(e, b) > max(z, a):
            out.append((name, max(z, a), min(e, b), g, n))
        z = e
    return out


def parse(raw):
    """回傳 namespace。缺少的用預設值；_confirmed 是使用者已確認的 key。"""
    bad = [k for k in raw if k not in KEYS and k not in ("NAME", "_confirmed")]
    if bad:
        raise InputError("不認得的參數：" + "、".join(bad))
    out, err = {}, []
    for key, _, label, unit, default, rng, _ in SPEC:
        v = raw.get(key, default)
        if isinstance(rng, dict):
            if str(v) not in rng:
                err.append(f"{label}：選項不正確")
            out[key] = str(v)
        elif rng is None:
            out[key] = str(v or "")
        else:
            try:
                v = float(v)
            except (TypeError, ValueError):
                err.append(f"{label}：不是數字")
                continue
            if not rng[0] <= v <= rng[1]:  # NaN 也會落在這裡
                err.append(f"{label}：{v:g} 超出 {rng[0]:g}～{rng[1]:g} {unit}")
            out[key] = v
    if err:
        raise InputError("；".join(err))
    p = SimpleNamespace(NAME=str(raw.get("NAME") or "箱涵").strip()[:60], confirmed=set(raw.get("_confirmed") or []) & set(KEYS), **out)
    p.N, p.WATER, p.DL, p.LIFE = int(p.N), p.WATER == "1", int(p.DL), int(p.LIFE)
    if 2 * p.F >= min(p.S, p.H):
        raise InputError("填角 F 太大，兩側填角會相碰")
    if min(p.TT, p.TB, p.TW, p.TM if p.N > 1 else 9) * 100 < p.COVO + p.COVI + 4:
        raise InputError("版厚或牆厚太薄，放不下雙層鋼筋與保護層")
    if p.N > 2:
        p.ENV = "both"  # 範本只有單孔、雙孔的輪重加權係數，三孔以上一律取包絡
    p.soil = parse_soil(p.SOIL)
    if not re.fullmatch(r"[\w-]{0,12}", p.NO):
        raise InputError("圖號字首只能用文字、數字與連字號，最多 12 字")
    p.SC = int(p.SC)
    p.bars = parse_bars(p.BARSET, p.N)
    p.vehicle = p.TYPE == "bridge" and p.P > 0
    return p


def show(p, key):
    rng, v = next(s[5] for s in SPEC if s[0] == key), getattr(p, key)
    if isinstance(rng, dict):
        return rng[str(int(v)) if isinstance(v, bool) else str(v)]
    return (v or "自動") if rng is None else f"{v:g}"
