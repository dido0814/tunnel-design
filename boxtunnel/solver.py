"""獨立求解器（平面構架矩陣法）。用途：核對 SAP2000，或在沒有 SAP2000 的電腦試算。"""
import numpy as np


def modulus(p):
    return 15000 * p.FC ** 0.5 * 10


def solve(m, rigid=False):
    """回傳 {"frames": {工況: {桿件: ((P,V,M)_i, (P,V,M)_j)}}, "react": {工況: {節點: (Fx,Fz)}}}。P 拉為正。
    rigid=True 忽略軸向與剪切變形（同公司範本的假設），供回歸測試。"""
    E = modulus(m.p)
    G = E / 2.4
    ids = {j: k for k, j in enumerate(m.joints)}
    N = 3 * len(ids)
    K = np.zeros((N, N))
    el = {}
    for f in m.frames:
        L, A, I = f.L, f.t * (1e4 if rigid else 1), f.t ** 3 / 12
        ph = 0 if rigid else 12 * E * I / (G * A * 5 / 6 * L * L)
        k = np.zeros((6, 6))
        k[np.ix_([0, 3], [0, 3])] = E * A / L * np.array([[1, -1], [-1, 1]])
        k[np.ix_([1, 2, 4, 5], [1, 2, 4, 5])] = E * I / (L ** 3 * (1 + ph)) * np.array([
            [12, 6*L, -12, 6*L], [6*L, (4+ph)*L*L, -6*L, (2-ph)*L*L],
            [-12, -6*L, 12, -6*L], [6*L, (2-ph)*L*L, -6*L, (4+ph)*L*L]])
        t = np.array([[0, 1, 0], [1, 0, 0], [0, 0, -1.]]) if f.vertical else np.eye(3)
        T = np.zeros((6, 6))
        T[:3, :3] = T[3:, 3:] = t
        d = [3 * ids[f.i] + a for a in range(3)] + [3 * ids[f.j] + a for a in range(3)]
        K[np.ix_(d, d)] += T.T @ k @ T
        el[f.name] = (f, k, T, d)
    for j, (kx, kz, _) in m.springs.items():
        K[3 * ids[j], 3 * ids[j]] += kx
        K[3 * ids[j] + 1, 3 * ids[j] + 1] += kz
    fix = [3 * ids[j] + a for j, s in m.supports.items() for a in (0, 1) if s[a]]
    free = np.setdiff1d(np.arange(N), fix)
    Kinv = np.linalg.inv(K[np.ix_(free, free)])
    out = {"frames": {}, "react": {}}
    for c in m.cases:
        F, fe = np.zeros(N), {}
        for (fn, d), (a, b) in m.dist.get(c, {}).items():
            f, _, T, dof = el[fn]
            h, q = f.L, np.zeros(6)
            if np.argmax(np.abs(T[:2, "XZ".index(d)])) == 0:
                q[0], q[3] = h * (2*a + b) / 6, h * (a + 2*b) / 6
            else:
                q[1], q[4] = h * (7*a + 3*b) / 20, h * (3*a + 7*b) / 20
                q[2], q[5] = h*h * (3*a + 2*b) / 60, -h*h * (2*a + 3*b) / 60
            fe[fn] = fe.get(fn, 0) + q
            F[dof] += T.T @ q
        for (k, j), v in m.nodal.items():
            if k == c:
                F[3 * ids[j]] += v[0]
                F[3 * ids[j] + 1] += v[1]
        U = np.zeros(N)
        U[free] = Kinv @ F[free]
        R = K @ U - F
        res = {}
        for fn, (f, k, T, d) in el.items():
            q = k @ (T @ U[d]) - fe.get(fn, 0)
            res[fn] = ((float(-q[0]), float(q[1]), float(-q[2])), (float(q[3]), float(-q[4]), float(q[5])))
        out["frames"][c] = res
        out["react"][c] = {j: (float(R[3*ids[j]]), float(R[3*ids[j] + 1])) for j in m.supports}
        out["react"][c].update({j: (float(-s[0] * U[3*ids[j]]), float(-s[1] * U[3*ids[j] + 1])) for j, s in m.springs.items()})
    return out


def compare(a, b, cases):
    """逐工況比較：[(工況, M 最大差, M 峰值, 判定)]。"""
    rows = []
    for c in cases:
        pr = [(a["frames"][c][f][e][2], b["frames"][c][f][e][2]) for f in a["frames"][c] for e in (0, 1)]
        d, pk = max(abs(x - y) for x, y in pr), max(abs(y) for _, y in pr)
        rows.append((c, d, pk, d <= 0.02 * pk + 0.01))
    return rows
