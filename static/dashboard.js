const $ = id => document.getElementById(id);
const histories = { cpu: [], temp: [], download: [], upload: [] };
let lastTimestamp = null;
let lastTemperatureSimulated = null;
const gib = bytes => (bytes / 1024 ** 3).toFixed(1);

function updatePageScroll() {
  const target = document.scrollingElement;
  $('page-down').hidden = target.scrollHeight - target.clientHeight - target.scrollTop <= 2;
}
$('page-down').addEventListener('click', () => {
  document.scrollingElement.scrollBy({ top: document.scrollingElement.scrollHeight,
    behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
});
window.addEventListener('scroll', updatePageScroll, { passive: true });
window.addEventListener('resize', updatePageScroll);
updatePageScroll();

window.addEventListener('resize', drawCharts);

function chart(id, series, maximum, minimum = 0, color = '#249d82') {
  const canvas = $(id), ratio = window.devicePixelRatio || 1;
  const width = canvas.clientWidth, height = canvas.clientHeight;
  if (!width || !height) return;
  canvas.width = width * ratio;
  canvas.height = height * ratio;
  const ctx = canvas.getContext('2d');
  ctx.scale(ratio, ratio);
  ctx.strokeStyle = '#e4e5e6';
  ctx.lineWidth = 0.6;
  for (let i = 1; i <= 2; i++) {
    ctx.beginPath(); ctx.moveTo(0, height * i / 3); ctx.lineTo(width, height * i / 3); ctx.stroke();
  }
  series.forEach((values, index) => {
    ctx.beginPath();
    const points = values.map((value, i) => ({
      x: width * (60 - values.length + i) / 59,
      y: height - 6 - Math.max(0, Math.min((value - minimum) / (maximum - minimum), 1)) * (height - 12)
    }));
    // Smooth joins pass through each sample without overshooting its neighbours.
    const slopes = points.slice(1).map((p, i) => (p.y - points[i].y) / (p.x - points[i].x));
    const tangent = i => {
      if (i === 0) return slopes[0] || 0;
      if (i === points.length - 1) return slopes[i - 1] || 0;
      const a = slopes[i - 1], b = slopes[i];
      return a * b <= 0 ? 0 : 2 * a * b / (a + b);
    };
    points.forEach((p, i) => {
      if (i === 0) { ctx.moveTo(p.x, p.y); return; }
      const previous = points[i - 1], third = (p.x - previous.x) / 3;
      ctx.bezierCurveTo(previous.x + third, previous.y + third * tangent(i - 1),
        p.x - third, p.y - third * tangent(i), p.x, p.y);
    });
    ctx.strokeStyle = index ? '#969b9f' : color;
    ctx.lineWidth = index ? 1 : 2; ctx.lineJoin = 'round'; ctx.lineCap = 'round';
    ctx.setLineDash(index ? [3, 5] : []); ctx.stroke(); ctx.setLineDash([]);
    if (index === 0 && values.length > 1) {
      ctx.lineTo(width, height);
      ctx.lineTo(width * (60 - values.length) / 59, height);
      ctx.closePath();
      const fill = ctx.createLinearGradient(0, 0, 0, height);
      fill.addColorStop(0, `${color}30`);
      fill.addColorStop(0.6, `${color}12`);
      fill.addColorStop(1, `${color}00`);
      ctx.fillStyle = fill;
      ctx.fill();
    }
  });
}

function render(data) {
  $('health-text').textContent = data.health.message;
  $('health').classList.toggle('warning', !data.health.ok);
  const loadingHardware = data.hardware?.status === 'loading';
  const clockMissing = data.hardware?.platform === 'macOS' ? 'Live clock reader unavailable. Start with just dev.' : 'Clock not reported';
  $('cpu-model').textContent = data.hardware?.cpu_model || (loadingHardware ? 'Reading processor model…' : 'Processor model not reported');
  const clusters = data.cpu.clock_clusters || [];
  const clocks = clusters.map(cluster => cluster.mhz).filter(value => Number.isFinite(value) && value >= 0);
  const highest = Math.max(...clocks) / 1000;
  $('cpu-clock').textContent = clocks.length
    ? `CPU speed ${highest.toFixed(2)} GHz`
    : data.cpu.clock_mhz ? `CPU speed ${(data.cpu.clock_mhz / 1000).toFixed(2)} GHz` : loadingHardware ? 'Reading clock…' : clockMissing;
  $('cpu-model').classList.toggle('loading-field', loadingHardware && !data.hardware?.cpu_model);
  $('cpu-clock').classList.toggle('loading-field', loadingHardware && !clocks.length && !data.cpu.clock_mhz);
  const modules = data.hardware?.memory || [];
  const names = [...new Set(modules.map(item => [item.name, item.type].filter(Boolean).join(' ')).filter(Boolean))];
  const speeds = [...new Set(modules.map(item => item.speed).filter(Boolean))];
  $('ram-model').textContent = names.join(', ') || (loadingHardware ? 'Reading RAM details…' : 'RAM details not reported');
  $('ram-model').classList.toggle('loading-field', loadingHardware && !names.length);
  $('ram-speed').hidden = !speeds.length;
  $('ram-speed').textContent = speeds.join(', ');
  $('cpu').textContent = data.cpu.percent.toFixed(0);
  $('core-count').textContent = `${data.cpu.cores.length} logical cores`;
  if ($('cores').children.length !== data.cpu.cores.length) {
    $('cores').replaceChildren(...data.cpu.cores.map((_, i) => {
      const reading = document.createElement('dl'); reading.className = 'core';
      const name = document.createElement('dt'), value = document.createElement('dd');
      name.textContent = `Core ${i + 1}`;
      reading.append(name, value);
      return reading;
    }));
  }
  data.cpu.cores.forEach((value, i) => {
    $('cores').children[i].querySelector('dd').textContent = `${value.toFixed(0)}%`;
  });
  ['memory', 'disk'].forEach(key => {
    $(key).textContent = gib(data[key].used);
    $(`${key}-total`).textContent = `used of ${gib(data[key].total)} GiB`;
    $(`${key}-percent`).textContent = `${data[key].percent.toFixed(0)}% used`;
    $(`${key}-meter`).value = data[key].percent;
  });
  $('disk-free').hidden = !Number.isFinite(data.disk.free);
  $('disk-free').textContent = Number.isFinite(data.disk.free) ? `${gib(data.disk.free)} GiB free` : '';
  $('temperature').textContent = data.temperature.value.toFixed(1);
  $('temp-source').textContent = data.temperature.simulated ? 'Simulated' : 'Real sensor';
  $('temp-source').classList.toggle('simulated', data.temperature.simulated);
  $('internet').textContent = data.network.connected === null ? 'Checking…' : data.network.connected ? 'Internet reachable' : 'Internet check failed';
  ['download', 'upload'].forEach(key => {
    const value = data.network[key];
    $(key).textContent = (value / (value >= 1024 ** 2 ? 1024 ** 2 : 1024)).toFixed(1);
    $(`${key}-unit`).textContent = value >= 1024 ** 2 ? 'MiB/s' : 'KiB/s';
  });
  if (lastTemperatureSimulated !== data.temperature.simulated) {
    histories.temp = [];
    lastTemperatureSimulated = data.temperature.simulated;
  }
  if (data.timestamp !== lastTimestamp) {
    const values = { cpu: data.cpu.percent, temp: data.temperature.value,
      download: data.network.download, upload: data.network.upload };
    Object.keys(histories).forEach(key => {
      histories[key].push(values[key]);
      if (histories[key].length > 60) histories[key].shift();
    });
    lastTimestamp = data.timestamp;
  }
  const peak = Math.max(data.temperature.value, ...histories.temp);
  $('temp-peak-label').textContent = data.temperature.simulated ? 'Demo high' : 'Recent high';
  $('temp-high').textContent = `${peak.toFixed(1)} °C`;
  drawCharts();
  $('dashboard').setAttribute('aria-busy', 'false');
  updatePageScroll();
}

function drawCharts() {
  const cpuMax = Math.max(20, Math.ceil(Math.max(0, ...histories.cpu) / 10) * 10);
  const tempMin = histories.temp.length ? Math.floor(Math.min(...histories.temp) - 2) : 0;
  const tempMax = histories.temp.length ? Math.ceil(Math.max(...histories.temp) + 2) : 100;
  $('cpu-scale').textContent = `0 to ${cpuMax}% / last 60 readings`;
  $('temp-scale').textContent = `${tempMin} to ${tempMax}°C / last 60 readings`;
  chart('cpu-chart', [histories.cpu], cpuMax);
  chart('temp-chart', [histories.temp], tempMax, tempMin, '#cb727b');
  chart('network-chart', [histories.download, histories.upload], Math.max(1024, ...histories.download, ...histories.upload));
}

async function refresh() {
  const started = performance.now();
  try {
    const response = await fetch('/api/metrics', { signal: AbortSignal.timeout(3000) });
    if (!response.ok) throw new Error('No sample');
    const data = await response.json();
    if (Date.now() / 1000 - data.timestamp > 5) throw new Error('Stale sample');
    render(data);
  } catch (error) {
    $('health-text').textContent = 'Live data unavailable. Reconnecting automatically.';
    $('health').classList.add('warning');
  }
  setTimeout(refresh, Math.max(0, 1000 - (performance.now() - started)));
}
refresh();
