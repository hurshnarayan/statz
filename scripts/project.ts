// Bun is the command runner. Python owns the server and system measurements.
import { existsSync } from "node:fs";
import { join } from "node:path";

process.chdir(join(import.meta.dir, ".."));
const python = process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python";

function run(command: string[]) {
  const result = Bun.spawnSync(command, { stdin: "inherit", stdout: "inherit", stderr: "inherit" });
  if (result.exitCode !== 0) process.exit(result.exitCode || 1);
}

switch (process.argv[2]) {
  case "setup":
    run(["mise", "exec", "--", "python", "-m", "venv", ".venv"]);
    run([python, "-m", "pip", "install", "-r", "requirements.txt"]);
    break;
  case "dev": {
    if (!existsSync(python)) {
      console.error("Run bun run setup first.");
      process.exit(1);
    }
    // Catch a busy or invalid port before asking for a password. Python also
    // checks the actual bind, since another app can claim the port afterward.
    run([python, '-c', 'from app import create_server; server = create_server(); server.server_close()']);
    let collector: ReturnType<typeof Bun.spawn> | undefined;
    if (process.platform === 'darwin') {
      console.log('macOS needs your password to read live CPU clocks. Only Apple powermetrics runs as administrator.');
      const authentication = Bun.spawnSync(['sudo', '-v'], { stdin: 'inherit', stdout: 'inherit', stderr: 'inherit' });
      if (authentication.exitCode === 0) {
        collector = Bun.spawn(['sudo', '-n', '/usr/bin/powermetrics', '--samplers', 'cpu_power',
          '--sample-rate', '1000', '--format', 'plist'], { stdin: 'ignore', stdout: 'pipe', stderr: 'inherit' });
      } else {
        console.error('Live CPU clocks are unavailable. The dashboard will still start.');
      }
    }
    const child = Bun.spawn([python, "app.py"], {
      stdin: collector ? collector.stdout : 'inherit', stdout: "inherit", stderr: "inherit",
      env: { ...process.env, STATZ_CLOCK_STREAM: collector ? '1' : '0' }
    });
    let stopping = false;
    for (const signal of ["SIGINT", "SIGTERM"] as const) {
      process.on(signal, () => {
        if (stopping) return;
        stopping = true;
        if (child.exitCode === null) child.kill(signal);
        if (collector?.exitCode === null) collector.kill(signal);
      });
    }
    const code = await child.exited;
    collector?.kill();
    if (collector) await collector.exited;
    process.exit(code);
  }
  case "test":
    run([python, "-m", "unittest", "discover", "-s", "tests", "-v"]);
    run(["bun", "test", "tests"]);
    break;
  default:
    console.error("Use setup, dev, or test.");
    process.exit(1);
}
