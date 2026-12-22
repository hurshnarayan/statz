// This small DOM stand-in checks update logic. It is not a browser layout test.
import { test, expect } from 'bun:test';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

class Element {
  constructor(tag = '') {
    this.tag = tag; this.children = []; this.textContent = ''; this.value = 0;
    this.clientWidth = 400; this.clientHeight = 100; this.draws = 0; this.curves = [];
    this.scrollHeight = 100; this.scrollTop = 0; this.listeners = {}; this.attributes = {};
    const classes = new Set();
    this.classList = { toggle: (c, on) => on ? classes.add(c) : classes.delete(c),
      add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c) };
  }
  append(...children) { this.children.push(...children.filter(x => typeof x !== 'string')); }
  replaceChildren(...children) { this.children = children; }
  get lastChild() { return this.children.at(-1); }
  querySelector(tag) { return this.children.find(child => child.tag === tag); }
  addEventListener(type, callback) { (this.listeners[type] ||= []).push(callback); }
  dispatch(type, event = {}) { (this.listeners[type] || []).forEach(callback => callback(event)); }
  setAttribute(name, value) { this.attributes[name] = value; }
  getAttribute(name) { return this.attributes[name]; }
  focus() { this.focused = true; }
  scrollBy(options) {
    this.lastScroll = options;
    this.scrollTop = Math.max(0, Math.min(this.scrollHeight - this.clientHeight, this.scrollTop + options.top));
    this.dispatch('scroll');
  }
  getContext() {
    return { scale() {}, beginPath() {}, moveTo() {}, lineTo() {}, setLineDash() {}, closePath() {}, fill() {},
      createLinearGradient: () => ({ addColorStop() {} }),
      bezierCurveTo: (...points) => this.curves.push(points),
      stroke: () => this.draws++ };
  }
}

const sample = (value = 20) => ({
  timestamp: Date.now() / 1000, host: 'test computer', platform: 'Linux', uptime: 5000,
  cpu: { percent: value, cores: [value, value + 10], clock_mhz: 3000 },
  hardware: { cpu_model: 'Test processor', memory: [{ name: 'Micron', type: 'DDR5', speed: '5600 MHz (reported)' }] },
  memory: { used: value * 1024 ** 3, total: 100 * 1024 ** 3, percent: value },
  disk: { used: value * 1024 ** 3, total: 200 * 1024 ** 3, free: (200-value) * 1024 ** 3, percent: value / 2, path: '/' },
  temperature: { value: value + 30, simulated: true, source: 'No readable sensor' },
  network: { download: value * 1024, upload: value * 512, connected: true },
  health: { ok: true, message: 'Everything looks good' }
});

async function page(fetchMetrics = async () => ({ ok: true, json: async () => sample() })) {
  const html = readFileSync(new URL('../static/index.html', import.meta.url), 'utf8');
  const elements = Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(m => [m[1], new Element()]));
  Object.entries(elements).forEach(([id, element]) => {
    const tag = html.match(new RegExp(`<[^>]+id="${id}"[^>]*>`))[0];
    for (const match of tag.matchAll(/([\w-]+)="([^"]*)"/g)) element.setAttribute(match[1], match[2]);
    element.hidden = /\shidden[\s>]/.test(tag);
    element.tabIndex = Number(element.getAttribute('tabindex') || 0);
  });
  const timers = [];
  const scrolling = new Element();
  const browser = new Element();
  browser.devicePixelRatio = 1;
  browser.matchMedia = () => ({ matches: false });
  const context = vm.createContext({
    document: { scrollingElement: scrolling, getElementById: id => {
      if (!elements[id]) throw new Error(`Missing element ${id}`);
      return elements[id];
    }, createElement: tag => new Element(tag) },
    window: browser, performance, Date, AbortSignal,
    fetch: fetchMetrics,
    setTimeout: (callback, delay) => timers.push({ callback, delay })
  });
  vm.runInContext(readFileSync(new URL('../static/dashboard.js', import.meta.url), 'utf8'), context);
  await new Promise(resolve => setImmediate(resolve));
  return { elements, timers, context, scrolling, browser };
}

test('all readings, core values and graphs update on a second reading', async () => {
  const { elements: e, context, timers } = await page();
  const ids = ['cpu', 'memory', 'disk', 'temperature', 'download', 'upload'];
  const before = ids.map(id => e[id].textContent);
  const graphIds = ['cpu-chart', 'temp-chart', 'network-chart'];
  const previousDraws = graphIds.map(id => e[id].draws);
  context.next = sample(40);
  context.next.timestamp += 1;
  vm.runInContext('render(next)', context);
  ids.forEach((id, i) => expect(e[id].textContent).not.toBe(before[i]));
  expect(e['memory-meter'].value).toBe(40);
  expect(e['disk-meter'].value).toBe(20);
  expect(e.cores.children[0].lastChild.textContent).toBe('40%');
  expect(e['temp-source'].textContent).toBe('Simulated');
  expect(e.internet.textContent).toBe('Internet reachable');
  graphIds.forEach((id, i) => expect(e[id].draws).toBeGreaterThan(previousDraws[i]));
  expect(timers[0].delay).toBeGreaterThan(900);
  expect(timers[0].delay).toBeLessThanOrEqual(1000);
  vm.runInContext('for (let i=0; i<70; i++) { next.timestamp++; render(next); }', context);
  expect(vm.runInContext('histories.cpu.length', context)).toBe(60);
});

test('real sensor label, alert state and automatic recovery', async () => {
  const { elements: e, context } = await page();
  context.next = sample(95);
  context.next.temperature.simulated = false;
  context.next.temperature.source = 'cpu_thermal';
  context.next.health = { ok: false, message: 'CPU is very busy' };
  context.next.network.connected = false;
  vm.runInContext('render(next)', context);
  expect(e['temp-source'].textContent).toBe('Real sensor');
  expect(e.health.classList.contains('warning')).toBe(true);
  expect(e.internet.textContent).toBe('Internet check failed');
  context.fetch = async () => { throw new Error('Offline'); };
  await vm.runInContext('refresh()', context);
  expect(e['health-text'].textContent).toContain('Reconnecting');
  context.fetch = async () => ({ ok: true, json: async () => sample() });
  await vm.runInContext('refresh()', context);
  expect(e.health.classList.contains('warning')).toBe(false);
  expect(e['health-text'].textContent).toBe('Everything looks good');
  context.fetch = async () => ({ ok: true, json: async () => ({ ...sample(), timestamp: 1 }) });
  await vm.runInContext('refresh()', context);
  expect(e['health-text'].textContent).toContain('Live data unavailable');
});

test('card skeletons wait for data, keep branding visible and do not return after a connection failure', async () => {
  let finish;
  const pending = new Promise(resolve => { finish = resolve; });
  const { elements: e, context } = await page(() => pending);
  expect(e.dashboard.getAttribute('aria-busy')).toBe('true');
  const html = readFileSync(new URL('../static/index.html', import.meta.url), 'utf8');
  expect([...html.matchAll(/class="card-skeleton" aria-hidden="true"/g)].length).toBe(7);
  expect(html).toContain('class="brand-mark"');
  expect(html).toContain('<footer class="wordmark"');
  context.fetch = async () => { throw new Error('Unavailable'); };
  await vm.runInContext('refresh()', context);
  expect(e.dashboard.getAttribute('aria-busy')).toBe('true');
  expect(e['health-text'].textContent).toContain('Reconnecting');
  finish({ ok: true, json: async () => sample() });
  await new Promise(resolve => setImmediate(resolve));
  expect(e.dashboard.getAttribute('aria-busy')).toBe('false');
  expect(e.cpu.textContent).toBe('20');
  await vm.runInContext('refresh()', context);
  expect(e.dashboard.getAttribute('aria-busy')).toBe('false');
});

test('single down arrow scrolls to bottom, disappears there and respects reduced motion', async () => {
  const { elements: e, scrolling, browser } = await page();
  expect(e['page-up']).toBeUndefined();
  expect(e['cores-down']).toBeUndefined();
  expect(e.connection).toBeUndefined();
  expect(e['page-down'].hidden).toBe(true);
  scrolling.scrollHeight = 1000;
  scrolling.clientHeight = 300;
  browser.dispatch('resize');
  expect(e['page-down'].hidden).toBe(false);
  e['page-down'].dispatch('click');
  browser.dispatch('scroll');
  expect(scrolling.scrollTop).toBe(700);
  expect(scrolling.lastScroll.behavior).toBe('smooth');
  expect(e['page-down'].hidden).toBe(true);
  scrolling.scrollTop = 200;
  browser.dispatch('scroll');
  expect(e['page-down'].hidden).toBe(false);
  browser.matchMedia = () => ({ matches: true });
  e['page-down'].dispatch('click');
  browser.dispatch('scroll');
  expect(scrolling.lastScroll.behavior).toBe('instant');
  expect(e['page-down'].hidden).toBe(true);
  scrolling.scrollHeight = 300;
  scrolling.scrollTop = 0;
  browser.dispatch('resize');
  expect(e['page-down'].hidden).toBe(true);
});

test('smooth curves retain sample values without overshooting peaks', async () => {
  const { elements: e, context } = await page();
  vm.runInContext("chart('cpu-chart', [[10, 90, 20]], 100)", context);
  const curves = e['cpu-chart'].curves.slice(-2);
  const heights = [10, 90, 20].map(value => 94 - value * 0.88);
  curves.forEach((curve, i) => {
    expect(curve[5]).toBeCloseTo(heights[i + 1]);
    for (const control of [curve[1], curve[3]]) {
      expect(control).toBeGreaterThanOrEqual(Math.min(heights[i], heights[i + 1]) - 1e-9);
      expect(control).toBeLessThanOrEqual(Math.max(heights[i], heights[i + 1]) + 1e-9);
    }
  });
});

test('hardware identity, clock and RAM details remain honest when unavailable', async () => {
  const { elements: e, context } = await page();
  expect(e['cpu-model'].textContent).toBe('Test processor');
  expect(e['cpu-clock'].textContent).toBe('CPU speed 3.00 GHz');
  expect(e['ram-model'].textContent).toBe('Micron DDR5');
  expect(e['ram-speed'].textContent).toBe('5600 MHz (reported)');
  context.next = sample();
  delete context.next.hardware;
  context.next.cpu.clock_mhz = null;
  vm.runInContext('render(next)', context);
  expect(e['cpu-model'].textContent).toBe('Processor model not reported');
  expect(e['cpu-clock'].textContent).toBe('Clock not reported');
  expect(e['ram-model'].textContent).toBe('RAM details not reported');
  expect(e['ram-speed'].hidden).toBe(true);
  context.next.hardware = { status: 'loading', memory: [] };
  vm.runInContext('render(next)', context);
  expect(e['cpu-model'].textContent).toBe('Reading processor model…');
  expect(e['ram-model'].textContent).toBe('Reading RAM details…');
  expect(e['cpu-model'].classList.contains('loading-field')).toBe(true);
  expect(e['ram-model'].classList.contains('loading-field')).toBe(true);
  context.next.hardware = { status: 'ready', platform: 'macOS', cpu_model: 'Apple M4 Max',
    memory: [{ name: 'Hynix', type: 'LPDDR5', speed: '' }] };
  vm.runInContext('render(next)', context);
  expect(e['cpu-model'].textContent).toBe('Apple M4 Max');
  expect(e['ram-model'].textContent).toBe('Hynix LPDDR5');
  expect(e['cpu-model'].classList.contains('loading-field')).toBe(false);
  expect(e['ram-model'].classList.contains('loading-field')).toBe(false);
  expect(e['ram-speed'].hidden).toBe(true);
  expect(e['cpu-clock'].textContent).toContain('Start with just dev');
  context.next.cpu.clock_clusters = [{ name: 'E-Cluster', mhz: 972 }, { name: 'P-Cluster', mhz: 3200 }];
  vm.runInContext('render(next)', context);
  expect(e['cpu-clock'].textContent).toBe('CPU speed 3.20 GHz');
});

test('storage free space and real temperature peak have useful details', async () => {
  const { elements: e, context } = await page();
  expect(e['disk-free'].textContent).toBe('180.0 GiB free');
  expect(e['temp-peak-label'].textContent).toBe('Demo high');
  expect(e['temp-high'].textContent).toBe('50.0 °C');
  context.next = sample(40);
  context.next.timestamp += 1;
  context.next.temperature = { value: 39, simulated: false, source: 'CPU' };
  vm.runInContext('render(next)', context);
  expect(e['temp-peak-label'].textContent).toBe('Recent high');
  expect(e['temp-high'].textContent).toBe('39.0 °C');
  context.next.timestamp += 1;
  context.next.temperature.value = 37;
  vm.runInContext('render(next)', context);
  expect(e['temp-high'].textContent).toBe('39.0 °C');
  expect(e['disk-free'].textContent).toBe('160.0 GiB free');
});

test('compact core readings retain every core without bars', async () => {
  const { elements: e, context } = await page();
  context.next = sample();
  context.next.cpu.cores = Array.from({ length: 16 }, (_, i) => i * 5);
  vm.runInContext('render(next)', context);
  expect(e.cores.children.length).toBe(16);
  expect(e.cores.children[15].querySelector('dt').textContent).toBe('Core 16');
  expect(e.cores.children[15].querySelector('dd').textContent).toBe('75%');
  expect(e.cores.children[0].querySelector('meter')).toBeUndefined();
});

test('single dashboard removes program navigation and adds decorative Statz wordmark', async () => {
  const { elements: e } = await page();
  expect(e['tab-system']).toBeUndefined();
  expect(e['tab-programs']).toBeUndefined();
  expect(e['program-list']).toBeUndefined();
  expect(e['process-sort']).toBeUndefined();
  expect(e.cpu.textContent).toBe('20');
  const html = readFileSync(new URL('../static/index.html', import.meta.url), 'utf8');
  expect(html).toContain('<footer class="wordmark" aria-hidden="true">');
  expect(html).not.toContain('role="tablist"');
});
