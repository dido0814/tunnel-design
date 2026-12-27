// 計算引擎：在背景執行 Python（Pyodide），不會卡住畫面。
const CDN = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const here = f => new URL(f, self.location.href).href;
const say = t => postMessage({ state: t });
let py, heavy = false;

const ready = (async () => {
  say("正在載入計算引擎，第一次約需十幾秒。");
  const { loadPyodide } = await import(CDN + "pyodide.mjs");
  py = await loadPyodide({ indexURL: CDN });
  await py.loadPackage("numpy");
  const src = await (await fetch(here("engine.json"))).json();
  py.FS.mkdirTree("/app/boxtunnel");
  for (const f in src) py.FS.writeFile("/app/" + f, src[f]);
  py.runPython("import sys; sys.path.insert(0, '/app'); from boxtunnel import bridge");
  say("");
})();
ready.catch(e => { console.error(e); postMessage({ dead: true }); });

// 計算書與出圖用的套件較大，要用到才載入
async function office(log) {
  if (heavy) return;
  log("載入計算書與製圖套件（只有第一次需要）…");
  await py.loadPackage(["matplotlib", "lxml", "pyparsing", "typing-extensions", "fonttools", "pillow"]);
  await py.loadPackage(["lib/ezdxf-1.4.5-py3-none-any.whl", "lib/python_docx-1.2.0-py3-none-any.whl"].map(here));
  py.FS.mkdirTree("/fonts");
  py.FS.writeFile("/fonts/font.ttf", new Uint8Array(await (await fetch(here("lib/font.ttf"))).arrayBuffer()));
  py.runPython("import importlib; from boxtunnel import drawing; importlib.reload(drawing); bridge.fonts('/fonts')");
  heavy = true;
}

let n = 0, chain = ready;
onmessage = ({ data: { id, fn, input } }) => {
  chain = chain.catch(() => {}).then(async () => {
    try {
      const log = t => postMessage({ id, log: t }), text = JSON.stringify(input);
      if (fn !== "make") return postMessage({ id, out: JSON.parse(py.runPython(`bridge.${fn}`)(text)) });
      await office(log);
      const dir = `/out${++n}`, out = JSON.parse(py.runPython("bridge.make")(text, dir, log)), files = {};
      if (!out.error) for (const f of [...out.files, "drawing-1.png", "drawing-2.png", "strata.png"]) {
        files[f] = py.FS.readFile(`${dir}/${f}`);
      }
      py.runPython(`import shutil; shutil.rmtree("${dir}", ignore_errors=True)`);
      postMessage({ id, out, files }, Object.values(files).map(b => b.buffer));
    } catch (e) {
      console.error(e);
      postMessage({ id, out: { error: "計算失敗：" + String(e.message || e).trim().split("\n").pop() } });
    }
  });
};
