import { test, expect } from 'bun:test';

test('Bun pipes the native reader format into the unprivileged Python collector', async () => {
  const python = process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python';
  const producer = Bun.spawn([python, '-c',
    "import sys,plistlib; sys.stdout.buffer.write(plistlib.dumps({'processor':{'clusters':[{'name':'P-Cluster','freq_hz':3200000000}]}})+b'\\0')"],
    { stdout: 'pipe', stderr: 'inherit' });
  const consumer = Bun.spawn([python, '-c',
    'import sys,json; from clocks import read_stream,live_clocks; read_stream(sys.stdin.buffer); print(json.dumps(live_clocks()))'],
    { stdin: producer.stdout, stdout: 'pipe', stderr: 'inherit' });
  const result = JSON.parse(await new Response(consumer.stdout).text());
  expect(await producer.exited).toBe(0);
  expect(await consumer.exited).toBe(0);
  expect(result).toEqual([{ name: 'P-Cluster', mhz: 3200 }]);
});
