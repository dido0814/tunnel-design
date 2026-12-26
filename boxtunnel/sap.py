"""透過 OAPI 在 SAP2000 建模、分析、讀回內力。需要 Windows、有授權的 SAP2000、comtypes。
函式簽名依 CSI OAPI 文件。所有工況都是線性靜力，載重組合由設計程式疊加。"""
import os
import sys
from .model import COMBOS
from .solver import modulus

TONF_M_C = 12


class SapError(RuntimeError):
    pass


def _ok(ret, what):
    code = ret[-1] if isinstance(ret, (list, tuple)) else ret
    if code != 0:
        raise SapError(f"SAP2000 回報錯誤（{what}），代碼 {code}")
    return ret


def connect(exe=None):
    """一律開新的 SAP2000，不碰使用者正在編輯的模型。exe 可指定版本。"""
    if sys.platform != "win32":
        raise SapError("SAP2000 只能在 Windows 執行；這台電腦請改用「試算」")
    try:
        import comtypes.client
    except ImportError as e:
        raise SapError("缺少 comtypes，請重新執行 start.bat") from e
    try:
        h = comtypes.client.CreateObject("SAP2000v1.Helper")
        h = h.QueryInterface(comtypes.gen.SAP2000v1.cHelper)
        obj = h.CreateObject(exe) if exe else h.CreateObjectProgID("CSI.SAP2000.API.SapObject")
        if obj is None:
            raise SapError("無法啟動 SAP2000，請確認已安裝且授權有效")
        _ok(obj.ApplicationStart(), "啟動")
        return obj
    except SapError:
        raise
    except Exception as e:  # comtypes.COMError 直接繼承 Exception
        raise SapError(f"無法連接 SAP2000：{e}。請先手動開啟一次 SAP2000，確認授權正常") from e


def create(S, m):
    """在 SapModel 物件 S 上建立一個模型。自重以工況 a、b 的載重明確施加，材料單位重設 0 避免重複。"""
    p = m.p
    _ok(S.InitializeNewModel(TONF_M_C), "初始化")
    _ok(S.File.NewBlank(), "新模型")
    _ok(S.SetPresentUnits(TONF_M_C), "單位")
    _ok(S.Analyze.SetActiveDOF([True, False, True, False, True, False]), "平面構架自由度")
    _ok(S.PropMaterial.SetMaterial("CONC", 2), "材料")
    _ok(S.PropMaterial.SetMPIsotropic("CONC", modulus(p), 0.2, 9.9e-6), "材料")
    _ok(S.PropMaterial.SetWeightAndMass("CONC", 1, 0.0), "材料")
    for t in sorted({f.t for f in m.frames}):
        _ok(S.PropFrame.SetRectangle(f"T{t*100:g}", "CONC", t, 1.0), "斷面")
    for j, (x, z) in m.joints.items():
        r = _ok(S.PointObj.AddCartesian(x, 0.0, z, "", j), j)
        if r[0] != j:
            raise SapError(f"節點 {j} 被命名成 {r[0]}")
    for f in m.frames:
        r = _ok(S.FrameObj.AddByPoint(f.i, f.j, "", f"T{f.t*100:g}", f.name), f.name)
        if r[0] != f.name:
            raise SapError(f"桿件 {f.name} 被命名成 {r[0]}")
    for j, (kx, kz, _) in m.springs.items():
        _ok(S.PointObj.SetSpring(j, [kx, 0.0, kz, 0.0, 0.0, 0.0]), "土彈簧")
    for j, (ux, uz) in m.supports.items():
        _ok(S.PointObj.SetRestraint(j, [ux, False, uz, False, False, False]), "支承")
    for c in m.cases:
        _ok(S.LoadPatterns.Add(c, 8, 0.0, True), c)   # 同時建立同名線性靜力工況
        for (f, d), (a, b) in m.dist.get(c, {}).items():
            _ok(S.FrameObj.SetLoadDistributed(f, c, 1, 4 if d == "X" else 6, 0.0, 1.0, a, b, "Global", True, False), f"{c} {f}")
    for (c, j), (fx, fz) in m.nodal.items():
        _ok(S.PointObj.SetLoadForce(j, c, [fx, 0.0, fz, 0.0, 0.0, 0.0]), f"{c} {j}")
    if m.mode == "uniform":  # 組合只供在 SAP2000 內查看，未含範本的輪重加權
        for n, L in COMBOS.items():
            if set(L) <= set(m.cases):
                _ok(S.RespCombo.Add(n, 0), n)
                for c in L:
                    _ok(S.RespCombo.SetCaseList(n, 0, c, 1.0), n)


def analyze(S, m, path):
    _ok(S.File.Save(path), "存檔")
    _ok(S.Analyze.SetRunCaseFlag("", False, True), "工況")
    for c in m.cases:
        _ok(S.Analyze.SetRunCaseFlag(c, True), c)
    _ok(S.Analyze.RunAnalysis(), "分析")
    st = _ok(S.Analyze.GetCaseStatus(0, [], []), "分析狀態")
    status = dict(zip(st[1], st[2]))
    bad = [c for c in m.cases if status.get(c) != 4]
    if bad:
        raise SapError("SAP2000 分析未完成的工況：" + "、".join(bad))


def results(S, m):
    """讀回內力與反力，格式同 solver.solve。"""
    out = {"frames": {c: {} for c in m.cases}, "react": {c: {} for c in m.cases}}
    R = S.Results
    _ok(R.Setup.DeselectAllCasesAndCombosForOutput(), "輸出")
    for c in m.cases:
        _ok(R.Setup.SetCaseSelectedForOutput(c), c)
    for f in m.frames:
        # 回傳 n, Obj, ObjSta, Elm, ElmSta, Case, StepType, StepNum, P, V2, V3, T, M2, M3, ret
        r = _ok(R.FrameForce(f.name, 0, 0, *[[] for _ in range(13)]), f.name)
        rows = {}
        for sta, c, P, V, M in zip(r[2], r[5], r[8], r[9], r[13]):
            rows.setdefault(c, []).append((sta, P, V, M))
        for c in m.cases:
            if not rows.get(c):
                raise SapError(f"{f.name} 在工況 {c} 沒有結果")
            v = sorted(rows[c])
            # SAP2000 的 V2 正向與本程式 dM/dx 相反
            out["frames"][c][f.name] = tuple((x[1], -x[2], x[3]) for x in (v[0], v[-1]))
    for j in list(m.springs) + list(m.supports):
        # n, Obj, Elm, Case, StepType, StepNum, F1, F2, F3, M1, M2, M3, ret
        r = _ok(R.JointReact(j, 0, 0, *[[] for _ in range(11)]), j)
        for c, fx, fz in zip(r[3], r[6], r[8]):
            out["react"][c][j] = (fx, fz)
    return out


def run(models, folder, exe=None, log=print):
    """models: {模式: 模型}。每個模式存成一個 .sdb。回傳 {模式: 結果}。"""
    log("啟動 SAP2000…")
    obj = connect(exe)
    try:
        S, out = obj.SapModel, {}
        for mode, m in models.items():
            nm = {"uniform": "範本工況", "spring": "補強工況"}[mode]
            log(f"SAP2000 建立模型：{nm}（{len(m.frames)} 桿件、{len(m.cases)} 工況）…")
            create(S, m)
            log(f"SAP2000 分析：{nm}…")
            analyze(S, m, os.path.join(os.path.abspath(folder), f"model_{mode}.sdb"))
            out[mode] = results(S, m)
        return out
    finally:
        try:
            obj.ApplicationExit(False)
        except Exception as e:  # 關閉失敗不應蓋掉真正的錯誤
            log(f"SAP2000 沒有正常關閉：{e}")
