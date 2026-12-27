"""本機網頁：python -m boxtunnel.web。只綁 127.0.0.1，外部電腦連不進來。"""
import json
import mimetypes
import threading
import traceback
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote
from . import bridge, params, pipeline

HERE, OUT = Path(__file__).parent.parent / "docs", Path.cwd() / "成果"
JOBS, LOCK = {}, threading.Lock()


def work(job, raw, sap):
    """sap=True：只用 SAP2000 分析，內力留給後續步驟。sap=False：產生計算書、數量與設計圖。"""
    com = None
    try:
        if sap:
            try:
                import comtypes as com
            except ImportError:
                raise RuntimeError("這台電腦沒有 comtypes，無法連 SAP2000。SAP2000 分析只能在裝有 SAP2000 的 Windows 執行")
            com.CoInitialize()
        log = job["log"].append
        if sap:
            bridge.LAST["a"] = pipeline.analyse(raw, job["dir"], True, log)
            job["result"] = {}
        else:
            job["result"] = pipeline.run(raw, job["dir"], log=log, a=bridge.current(raw))
    except Exception as e:
        traceback.print_exc()
        job["error"] = str(e) or type(e).__name__
    finally:
        if com:
            com.CoUninitialize()
        job["done"] = True
        LOCK.release()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8", extra=()):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), *extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        """只接受本機網址，擋其他網站借瀏覽器呼叫。"""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        o = self.headers.get("Origin")
        if self.headers.get("Host") in hosts and (o is None or o in {"http://" + h for h in hosts}):
            return True
        self.send(403, {"error": "只接受本機連線"})
        return False

    def do_GET(self):
        if not self.local():
            return
        parts = [unquote(x) for x in self.path.split("?")[0].strip("/").split("/")]
        if parts == ["mode"]:
            return self.send(200, {"local": True})
        f = HERE.joinpath(*(parts if parts != [""] else ["index.html"])).resolve()
        if f.is_relative_to(HERE.resolve()) and f.is_file():
            t = "text/javascript" if f.suffix == ".js" else mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            return self.send(200, f.read_bytes(), t + ("; charset=utf-8" if t.startswith("text") else ""))
        job = JOBS.get(parts[1]) if len(parts) > 1 else None
        if job and parts[0] == "job" and len(parts) == 2:
            return self.send(200, {k: job[k] for k in ("log", "done", "error", "result")})
        if job and parts[0] == "file" and len(parts) == 3:
            ok = (job["result"] or {}).get("files", []) + ["drawing-1.png", "drawing-2.png", "envelope.png"]
            f = Path(job["dir"]) / parts[2]
            if job["result"] and parts[2] in ok and f.is_file():
                t = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                kind = "inline" if f.suffix in (".png", ".pdf") else "attachment"
                return self.send(200, f.read_bytes(), t, [("Content-Disposition", f"{kind}; filename*=UTF-8''{quote(f.name)}")])
        self.send(404, {"error": "找不到"})

    def do_POST(self):
        if not self.local():
            return
        if self.path not in ("/run", "/calc", "/size") or "json" not in self.headers.get("Content-Type", ""):
            return self.send(404, {"error": "找不到"})
        try:
            q = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 100000)))
            if self.path != "/run":
                return self.send(200, (bridge.calc if self.path == "/calc" else bridge.size)(json.dumps(q["input"])).encode())
            raw, sap = dict(q["input"]), bool(q.get("sap"))
            params.parse(raw)
        except params.InputError as e:
            return self.send(400, {"error": str(e)})
        except (ValueError, KeyError, TypeError):
            return self.send(400, {"error": "輸入格式不正確"})
        if not LOCK.acquire(blocking=False):
            return self.send(409, {"error": "上一個計算還沒結束"})
        jid = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        JOBS[jid] = dict(dir=str(OUT / jid), log=[], done=False, error=None, result=None)
        threading.Thread(target=work, args=(JOBS[jid], raw, sap), daemon=True).start()
        self.send(200, {"id": jid})


def server(port=8765):
    for q in list(range(port, port + 10)) + [0]:
        try:
            return ThreadingHTTPServer(("127.0.0.1", q), Handler)
        except OSError:
            continue


def main():
    s = server()
    url = f"http://127.0.0.1:{s.server_address[1]}/"
    print(f"箱涵設計工具已啟動：{url}\n成果存在：{OUT}\n關閉這個視窗就會結束。")
    threading.Timer(0.5, webbrowser.open, (url,)).start()
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
