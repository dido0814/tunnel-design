"""python -m pytest -q。數值基準：公司試算表儲存值（只取數字）。"""
import json
import threading
import urllib.error
import urllib.request
import docx
import pytest
from boxtunnel import bridge, design, model, params, pipeline, quantity, sap, solver, web

BASE = dict(S=5.3, H=1.9, D=0, TT=.45, TB=.5, TW=.35, TM=.3, F=.4, GM=1860, DL="19")


def ends(m, F, c):
    g = lambda mid, k, e: F[c][m.members[mid].els[k].name][e][2]
    return g("R1", 0, 0), g("R1", -1, 1), g("B1", 0, 0), g("B1", -1, 1)


def test_template_double_cell():
    m = model.build(params.parse(BASE), legacy=True)
    F = solver.solve(m, rigid=True)["frames"]
    # 頂版外端、頂版內端、底版外端、底版內端；None 表示試算表沒有單獨列出
    ref = {"a": (-.0898, None, 2.7455, 4.4209), "b": (-.2687, -4.8648, 2.9515, 4.3414), "c": (-2.4685, -7.2947, .6311, 5.4573),
           "d": (None, None, -.4078, .1526), "e": (None, None, .1833, -.0812)}
    for c, v in ref.items():
        for x, y in zip(ends(m, F, c), v):
            assert y is None or x == pytest.approx(y, abs=0.0003), c


@pytest.mark.parametrize("n", ["1", "2", "3"])
@pytest.mark.parametrize("d", [0.5, 1.2, 3])
@pytest.mark.parametrize("t", ["bridge", "plain"])
@pytest.mark.parametrize("mode", ["uniform", "spring"])
def test_equilibrium(n, d, t, mode):
    m = model.build(params.parse(dict(N=n, D=d, TYPE=t, Q=0.5)), mode)
    R = solver.solve(m)["react"]
    for c in m.cases:
        assert sum(v[1] for v in R[c].values()) == pytest.approx(-model.total_fz(m, c), abs=1e-6)
    assert t == "bridge" or "e" not in m.cases


@pytest.mark.parametrize("mode", ["uniform", "spring"])
def test_against_opensees(mode):
    ops = pytest.importorskip("openseespy.opensees")
    m = model.build(params.parse(dict(N="3")), mode)
    mine, E = solver.solve(m), solver.modulus(m.p)
    for c in m.cases[:5]:
        ops.wipe()
        ops.model("basic", "-ndm", 2, "-ndf", 3)
        ids = {j: k for k, j in enumerate(m.joints, 1)}
        for j, (x, z) in m.joints.items():
            ops.node(ids[j], x, z)
        ops.geomTransf("Linear", 1)
        for j, s in m.supports.items():
            ops.fix(ids[j], *map(int, s), 0)
        for k, (j, (kx, kz, _)) in enumerate(m.springs.items()):
            ops.node(1000 + k, *m.joints[j])
            ops.fix(1000 + k, 1, 1, 1)
            ops.uniaxialMaterial("Elastic", 2 * k + 1, kx)
            ops.uniaxialMaterial("Elastic", 2 * k + 2, kz)
            ops.element("zeroLength", 5000 + k, 1000 + k, ids[j], "-mat", 2 * k + 1, 2 * k + 2, "-dir", 1, 2)
        ops.timeSeries("Linear", 1)
        ops.pattern("Plain", 1, 1)
        for e, f in enumerate(m.frames, 1):
            ops.element("ElasticTimoshenkoBeam", e, ids[f.i], ids[f.j], E, E / 2.4, f.t, f.t ** 3 / 12, f.t * 5 / 6, 1)
            for d in "XZ":  # 梯形載重取平均，另以細分誤差容許
                a, b = m.dist.get(c, {}).get((f.name, d), (0, 0))
                w = (a + b) / 2
                if w:
                    ops.eleLoad("-ele", e, "-type", "-beamUniform", *((w, 0.0) if not f.vertical else (0.0, w) if d == "Z" else (-w, 0.0)))
        for (k, j), v in m.nodal.items():
            if k == c:
                ops.load(ids[j], *v, 0.0)
        ops.constraints("Plain"); ops.numberer("RCM"); ops.system("BandGeneral"); ops.algorithm("Linear")
        ops.integrator("LoadControl", 1.0); ops.analysis("Static")
        assert ops.analyze(1) == 0
        pk = max(abs(v[0][2]) for v in mine["frames"][c].values())
        for e, f in enumerate(m.frames, 1):
            q = ops.eleForce(e)
            sign = 1 if f.vertical else -1  # OpenSees 直立桿的局部軸相反；本程式定 -X 側受拉為正
            assert sign * q[2] == pytest.approx(mine["frames"][c][f.name][0][2], abs=0.005 * pk + 0.002), (c, f.name)


def test_section_by_hand():
    p = params.parse(dict(METHOD="wsd"))
    c = design.section(10, 10, 0, 45, ("in",), [("D22", 15)], p)
    j = 1 - (c.fc / (c.fc + c.fs / 8)) / 3  # 斷面力矩平衡：As fs j d = M
    assert c.As * c.fs * j * c.d == pytest.approx(10e5, rel=1e-6)
    assert c.d == pytest.approx(45 - 5 - 1.11)
    q = params.parse({})
    u = design.section(10, 15, 6, 45, ("out",), [("D22", 15)], q)
    As = 3.871 * 100 / 15
    a = As * 4200 / (0.85 * 280 * 100)
    assert u.d == pytest.approx(45 - 7.5 - 1.11)
    assert u.phiMn == pytest.approx(0.9 * As * 4200 * (u.d - a / 2) / 1e5)
    # 需要量代回去強度應剛好等於 Mu
    a = u.req * 4200 / (0.85 * 280 * 100)
    assert 0.9 * u.req * 4200 * (u.d - a / 2) == pytest.approx(15e5)
    dc = 5 + 1.11
    assert u.lim == pytest.approx(min(2520, 30300 / (dc * 2 * dc * 15) ** (1 / 3)))
    assert u.ff == pytest.approx(1638 - 0.33 * (u.fs - u.df))


def test_factored_envelope():
    """乘因數包絡應等於各工況乘因數後相加。"""
    m = model.build(params.parse(dict(TYPE="plain", D=2)))
    res = solver.solve(m)
    E, _ = design.envelope(m, res, design.FACTOR)
    f = m.members["R1"].els[0].name
    F = {c: res["frames"][c][f][0][2] for c in "abd"}
    assert E["R1"][0].lo == pytest.approx(1.3 * min(F["a"], F["b"], F["a"] + F["d"], F["b"] + F["d"]))


@pytest.mark.parametrize("d,n,b", [(0.65, 1, 1.1375), (0.9, 2, 2.775), (1.2, 2, 3.3), (2.5, 8, 9.175)])
def test_wheel_overlap(d, n, b):
    v = model.live(params.parse(dict(N="3", S=4, D=d)))
    I = 0.1 if d <= 0.9 else 0
    assert v.n == n and v.b == pytest.approx(b)
    assert v.w * v.a * v.b == pytest.approx(n * 7.3 * 1.3 * (1 + I))


def test_cover_and_shear_rules():
    def run(**k):
        m = model.build(params.parse(k))
        return design.run({"uniform": m}, {"uniform": solver.solve(m)}).failures
    assert not run(TT=.45)
    assert any("外側保護層" in x for x in run(COVO=5))
    assert any("內側保護層" in x for x in run(EXPO="salt2"))
    assert any("f'c" in x for x in run(FC=245, LIFE="100"))
    p, w = params.parse(dict(N="1", D=0.5)), params.parse(dict(N="1", D=0.6, METHOD="wsd"))
    assert design.shear_capacity(p, True, 1, 1e6, 30, 0) == pytest.approx(0.85 * 0.53 * 280 ** 0.5)
    assert design.shear_capacity(w, True, 1, 1e6, 30, 0) == pytest.approx(0.37 * 280 ** 0.5)


def test_underdesign_is_reported():
    p = params.parse(dict(S=5.5, TT=.25, TB=.25, F=.2))
    M = {"uniform": model.build(p)}
    r = design.run(M, {k: solver.solve(m) for k, m in M.items()})
    assert r.failures


@pytest.mark.parametrize("raw", [dict(S="nan"), dict(S=7), dict(N="4"), dict(BARSET="1:D99@15"), dict(X=1), dict(F=.8, H=1.2), dict(TT=.2, COVO=12), dict(SOIL="砂土:x:1900:5"), dict(SOIL=""), dict(NO="a/b")])
def test_bad_input(raw):
    with pytest.raises(params.InputError):
        params.parse(raw)


class FakeSap:
    """記錄 OAPI 呼叫，再由內建求解器回答，驗證模型傳遞與回讀的對應與正負號。"""

    def __init__(self, m):
        self.m, self.res, self.n = m, solver.solve(m), {}
        self.joints, self.frames, self.dist, self.nodal, self.springs = {}, {}, {}, {}, {}

    def __getattr__(self, name):
        return Node(self, name)


class Node:
    def __init__(self, s, path):
        self._s, self._p = s, path

    def __getattr__(self, n):
        return Node(self._s, f"{self._p}.{n}")

    def __call__(self, *a):
        s, k = self._s, self._p
        s.n[k] = s.n.get(k, 0) + 1
        if k == "PointObj.AddCartesian":
            s.joints[a[4]] = (a[0], a[2])
            return [a[4], 0]
        if k == "FrameObj.AddByPoint":
            s.frames[a[4]] = (a[0], a[1])
            return [a[4], 0]
        if k == "PointObj.SetSpring":
            s.springs[a[0]] = (a[1][0], a[1][2])
        if k == "FrameObj.SetLoadDistributed":
            s.dist[a[1], a[0], {4: "X", 6: "Z"}[a[3]]] = (a[6], a[7])
        if k == "PointObj.SetLoadForce":
            s.nodal[a[1], a[0]] = [a[2][0], a[2][2]]
        if k == "Analyze.GetCaseStatus":
            c = s.m.cases
            return [len(c), c, [4] * len(c), 0]
        C = s.m.cases
        if k == "Results.FrameForce":
            L = next(f.L for f in s.m.frames if f.name == a[0])
            rows = [(x, c, *s.res["frames"][c][a[0]][e]) for c in C for e, x in ((0, 0.0), (1, L))]
            z = [0.0] * len(rows)
            nm = [a[0]] * len(rows)
            return [len(rows), nm, [r[0] for r in rows], nm, z, [r[1] for r in rows], nm, z, [r[2] for r in rows], [-r[3] for r in rows], z, z, z, [r[4] for r in rows], 0]
        if k == "Results.JointReact":
            R = [s.res["react"][c][a[0]] for c in C]
            z, nm = [0.0] * len(C), [a[0]] * len(C)
            return [len(C), nm, nm, C, nm, z, [r[0] for r in R], z, [r[1] for r in R], z, z, z, 0]
        return 0


@pytest.mark.parametrize("mode", ["uniform", "spring"])
def test_sap_mapping(mode, tmp_path):
    m = model.build(params.parse(dict(N="3")), mode)
    s = FakeSap(m)
    sap.create(s, m)
    sap.analyze(s, m, str(tmp_path / "x.sdb"))
    r = sap.results(s, m)
    assert s.joints == m.joints and s.frames == {f.name: (f.i, f.j) for f in m.frames}
    assert s.dist == {(c, f, d): v for c in m.dist for (f, d), v in m.dist[c].items()}
    assert s.nodal == dict(m.nodal) and s.springs == {j: v[:2] for j, v in m.springs.items()}
    assert all(x[1] == 0 for x in solver.compare(r, s.res, m.cases))


def test_pipeline_with_sap_result(tmp_path, monkeypatch):
    def fake(models, folder, exe=None, log=print):
        return {k: solver.solve(m) for k, m in models.items()}
    monkeypatch.setattr(sap, "run", fake)
    r = pipeline.run({}, tmp_path, sap=True, log=lambda s: None)
    assert not r["failures"] and all((tmp_path / f).stat().st_size for f in r["files"])
    d = docx.Document(tmp_path / "結構計算書.docx")
    heads = [p.text for p in d.paragraphs if p.style.name.startswith("Heading")]
    toc = [p.text.split("\t")[0] for p in d.paragraphs if p.style.name.startswith("toc")]
    assert toc == heads and "七、設計成果彙整" in heads

    def broken(models, folder, exe=None, log=print):
        out = fake(models, folder)
        f = out["uniform"]["frames"]["a"]
        f["R1_1"] = tuple((a, b, c + 1) for a, b, c in f["R1_1"])
        return out
    monkeypatch.setattr(sap, "run", broken)
    assert "差異超過" in pipeline.run({}, tmp_path, sap=True, log=lambda s: None)["failures"][0]


def test_web_guards():
    s = web.server(0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    u = f"http://127.0.0.1:{s.server_address[1]}"

    def code(path, data=None, **h):
        q = urllib.request.Request(u + path, json.dumps(data).encode() if data else None, {"Content-Type": "application/json", **h})
        try:
            return urllib.request.urlopen(q).status
        except urllib.error.HTTPError as e:
            return e.code
    assert code("/") == code("/mode") == code("/lib/three.module.min.js") == 200
    assert code("/mode", Host="evil.example") == 403
    assert code("/calc", {"input": {}}) == 200
    assert code("/run", {"input": {}}, Origin="http://evil.example") == 403
    assert code("/run", {"input": {"S": 99}}) == 400
    assert code("/file/x/..%2f..%2fetc") == 404
    assert code("/..%2fREADME.md") == code("/../README.md") == 404
    s.shutdown()


def test_quantity_by_hand():
    p = params.parse(dict(S=3, H=2, D=1, TT=.4, TB=.4, TW=.3, TM=.3, F=.3, LEN=20, WW=.6, SL=.5, LOSS=10))
    m = model.build(p)
    q = {a: (x, y) for a, _, x, y, _ in quantity.items(m, [[1, "", "D16", 0, 0, 0, 0, 100.0]])}
    con = 6.9 * 2.8 - 2 * (6 - 4 * .3 ** 2 / 2)
    assert q["箱涵混凝土"] == pytest.approx((con, con * 20))
    form = 2 * 2.8 + 2 * (2 * 1.4 + 2.4 + 4 * .3 * 2 ** .5) + .2
    assert q["模板"] == pytest.approx((form, form * 20 + 2 * con))
    assert q["鋼筋合計"] == pytest.approx((110, 2200))
    bot = 6.9 + .2 + 1.2
    dig = (bot + bot + 2 * .5 * 3.9) / 2 * 3.9
    assert q["開挖"][0] == pytest.approx(dig)
    assert q["回填"][0] == pytest.approx(dig - 6.9 * 2.8 - .71)
    assert q["餘土"][0] == pytest.approx(6.9 * 2.8 + .71)


def test_flotation():
    p = params.parse(dict(D=1, GWL=0, SOIL="砂土:9:2000:10"))
    B = 7.0
    f = design.flotation(p, B)
    W = 2.4 * (B * 2.8 - 2 * (6 - 2 * .3 ** 2))
    assert f.fs == pytest.approx((W + B * 1 * (2 - 1)) / (B * 2.8), rel=1e-3)
    assert design.flotation(params.parse(dict(GWL=20)), B) is None


def test_soil_layers():
    ls = params.parse_soil("回填土:1:1800:5;砂土:4:2000:15")
    assert len(ls) == 2 and ls[1][0] == "砂土"


def test_judge_and_size():
    raw = dict(S=5.5, TT=.25, TB=.25, F=.2)
    r = json.loads(bridge.calc(json.dumps(raw)))
    assert any(x[3] == "bad" for x in r["judge"]) and r["suggest"]["TT"] > .25
    z = json.loads(bridge.size(json.dumps(raw)))
    assert z["ok"]
    r = json.loads(bridge.calc(json.dumps({**raw, **z["t"]})))
    assert not any(x[3] == "bad" for x in r["judge"]) and not r["fail"]


def test_manual_bars_and_reuse():
    a = json.loads(bridge.calc("{}"))
    used = bridge.LAST["a"]
    b = json.loads(bridge.calc(json.dumps(dict(BARSET="8:D10@30", LEN=50))))
    assert bridge.LAST["a"] is used and not a["fail"] and b["fail"]
    bridge.calc(json.dumps(dict(S=4)))
    assert bridge.LAST["a"] is not used


def test_static_page_is_current():
    """docs/ 的計算程式要與 boxtunnel 相同；不同時執行 python build_web.py。"""
    import json
    from pathlib import Path
    root = Path(__file__).parent.parent
    for name, text in json.loads((root / "docs/engine.json").read_text("utf-8")).items():
        assert text == (root / name).read_text("utf-8"), name
