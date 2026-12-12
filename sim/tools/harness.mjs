// Drive headless Edge (GPU) over the DevTools protocol. Spawns its own server and browser and kills them by PID.
import { spawn, execSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const SIM = path.resolve(HERE, '..');
const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const PY = path.resolve(SIM, '../.venv/Scripts/python.exe');
export const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const pids = new Set();
export function killAll() { for (const pid of pids) { try { execSync(`taskkill /PID ${pid} /T /F`, { stdio: 'ignore' }); } catch { } } pids.clear(); }
process.on('exit', killAll); process.on('SIGINT', () => { killAll(); process.exit(1); });

export async function startServer(port = 8781) {
  const p = spawn(PY, [path.join(SIM, 'serve.py'), '--port', String(port), '-q'], { stdio: 'ignore' }); pids.add(p.pid);
  for (let i = 0; i < 50; i++) { try { const r = await fetch(`http://127.0.0.1:${port}/index.html`); if (r.ok) return { port, pid: p.pid }; } catch { } await sleep(100); }
  throw new Error('server did not start');
}

export async function startEdge({ port = 9333, width = 1920, height = 1080, extra = [] } = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'edge-sim-'));
  const args = ['--headless=new', '--enable-gpu', '--use-angle=d3d11', '--ignore-gpu-blocklist', '--force_high_performance_gpu', `--window-size=${width},${height}`, `--remote-debugging-port=${port}`, `--user-data-dir=${dir}`,
    '--no-first-run', '--no-default-browser-check', '--disable-gpu-vsync', '--disable-frame-rate-limit', '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows', '--enable-unsafe-swiftshader=false', ...extra, 'about:blank'];
  const p = spawn(EDGE, args, { stdio: 'ignore' }); pids.add(p.pid);
  let ws = null;
  for (let i = 0; i < 80 && !ws; i++) { try { const l = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json(); const t = l.find(x => x.type === 'page'); if (t) ws = t.webSocketDebuggerUrl; } catch { } await sleep(150); }
  if (!ws) throw new Error('edge did not start');
  return new Page(ws, p.pid, dir);
}

export class Page {
  constructor(url, pid, dir) {
    this.pid = pid; this.dir = dir; this.id = 0; this.cb = new Map(); this.logs = []; this.errors = [];
    this.ws = new WebSocket(url);
    this.open = new Promise((res, rej) => { this.ws.onopen = res; this.ws.onerror = rej; });
    this.ws.onmessage = (m) => {
      const d = JSON.parse(m.data);
      if (d.id && this.cb.has(d.id)) { const { res, rej } = this.cb.get(d.id); this.cb.delete(d.id); d.error ? rej(new Error(JSON.stringify(d.error))) : res(d.result); }
      else if (d.method === 'Runtime.consoleAPICalled') { const t = d.params.args.map(a => a.value ?? a.description ?? '').join(' '); this.logs.push(`[${d.params.type}] ${t}`); if (d.params.type === 'error') this.errors.push(t); }
      else if (d.method === 'Runtime.exceptionThrown') { const e = d.params.exceptionDetails; this.errors.push('EXC ' + (e.exception?.description || e.text)); }
      else if (d.method === 'Log.entryAdded') { const e = d.params.entry; this.logs.push(`[log ${e.level}] ${e.text} ${e.url || ''}`); if (e.level === 'error') this.errors.push(`${e.text} ${e.url || ''}`); }
    };
  }
  async init() { await this.open; await this.send('Runtime.enable'); await this.send('Log.enable'); await this.send('Page.enable'); return this; }
  send(method, params = {}) { const id = ++this.id; return new Promise((res, rej) => { this.cb.set(id, { res, rej }); this.ws.send(JSON.stringify({ id, method, params })); }); }
  async eval(expr, { awaitPromise = true, timeout = 600000 } = {}) {
    const r = await this.send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise, timeout });
    if (r.exceptionDetails) throw new Error('eval: ' + (r.exceptionDetails.exception?.description || r.exceptionDetails.text));
    return r.result.value;
  }
  async goto(url, readyExpr = 'window.simReady === true', timeout = 120000) {
    await this.send('Page.navigate', { url }); const t0 = Date.now();
    while (Date.now() - t0 < timeout) { try { if (await this.eval(readyExpr, { awaitPromise: false })) return; } catch { } await sleep(250); }
    throw new Error('page not ready: ' + this.errors.slice(0, 5).join(' | '));
  }
  // canvas pixels as a JPEG under maxKB
  async shot(file, maxKB = 480) {
    for (const qv of [0.93, 0.88, 0.82, 0.76, 0.7, 0.64]) {
      const url = await this.eval(`sim.capture('image/jpeg', ${qv})`);
      const buf = Buffer.from(url.split(',')[1], 'base64');
      if (buf.length <= maxKB * 1024 || qv === 0.64) { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, buf); return { file, kb: Math.round(buf.length / 1024), q: qv }; }
    }
  }
  close() { try { this.ws.close(); } catch { } try { execSync(`taskkill /PID ${this.pid} /T /F`, { stdio: 'ignore' }); } catch { } pids.delete(this.pid); }
}
export function gpuInfo() { return null; }
