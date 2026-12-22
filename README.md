# Statz

Statz is a Raspberry Pi System Health Dashboard for an Operating Systems project.
It shows CPU use, individual cores, memory, storage, temperature, and network
traffic in a browser. Readings update every second without refreshing the page.
It monitors the computer running Python, including a Mac, a Linux laptop, or a Pi.

The app uses Python and psutil. Bun starts project commands, and just provides
shortcuts. There are no JavaScript packages to install and no cloud service.

Cards show soft shimmer placeholders until the first live readings arrive.
The S logo and background Statz wordmark stay visible. Hardware details that
take longer to load keep their own small placeholders. Reduced motion settings
disable the shimmer. Later connection failures keep the last readings visible
and show a reconnect message instead of restarting the skeleton.

## First setup on macOS

Install [mise](https://mise.jdx.dev/getting-started.html) first. Open a terminal
in this project folder and run:

```sh
mise trust
mise install
mise exec -- just setup
mise exec -- just dev
```

Open **http://127.0.0.1:8000**. Keep the terminal open while using the dashboard.
Press **Ctrl+C** to stop it.

On macOS, startup asks for your login password to enable live CPU clock readings.
Your typing is hidden. Enter the password and press Enter. Only Apple's
`powermetrics` tool gets administrator access. The dashboard and Python stay
under your normal account. Statz never stores your password. Do not run
`sudo just dev`.

Cancelling the password prompt still starts the dashboard, but live CPU clocks
may be unavailable. Temperature uses a separate native sensor reader and does
not depend on the clock tool.

## First setup on Linux or Raspberry Pi OS

Install mise, open a terminal in this folder, and run:

```sh
mise trust
mise install
mise exec -- just setup
mise exec -- just dev
```

Open **http://127.0.0.1:8000** on that Linux computer or Pi. There is no Mac password
prompt. Linux reads CPU, memory, disk, network, clock, and available temperature
sensors through psutil. No macOS tools are used on Linux.

An older Pi or a 32 bit Linux installation may not support Bun. Python alone can
run the same app. On Debian, Ubuntu, or Raspberry Pi OS, install Python support:

```sh
sudo apt install python3 python3-venv
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

If psutil needs to compile and reports a missing compiler or Python headers:

```sh
sudo apt install build-essential python3-dev
.venv/bin/python -m pip install -r requirements.txt
```

Copy source files to a Pi without copying `.venv`. Each computer needs its own
Python environment. The dashboard code needs no changes.

## What the setup commands mean

`mise trust` allows mise to read this project's configuration. Configuration can
contain commands, so mise asks you to trust unfamiliar folders before using it.
This project's `mise.toml` only selects Python 3.12, Bun 1.4, and just 1.59.
Trusting it does not give the app administrator access.

`mise install` installs missing tools and reuses tools already installed.
It makes just available on a new computer. `just setup` checks those tools,
creates `.venv`, and installs psutil inside it. This keeps the app's Python
packages separate from other projects. Setup needs internet to download anything
missing. No npm or pnpm command is needed.

`mise exec --` runs the command after it using this project's selected tools.
You can omit this prefix when mise is already active in your terminal.

## Daily commands

After setup, start the app from this folder:

```sh
mise exec -- just dev
```

If mise is active, use `just dev`. You can also use `bun run dev`. Both start
the same Python server and enable the Mac clock reader when appropriate.
You do not need to repeat setup for every start.

`just` lists commands. `just setup` installs dependencies. `just test` runs the
Python and browser logic checks. `just doctor` shows tool versions and psutil
installation details. Use `mise exec --` before these commands if needed.

To use another port on macOS or Linux:

```sh
PORT=1717 mise exec -- just dev
```

Then open **http://127.0.0.1:1717**. If a port is already in use, stop the earlier
server with Ctrl+C in its terminal or choose another port. Startup checks the
port before asking for a Mac password.

Running `.venv/bin/python app.py` directly also works. On macOS, this skips the
live clock reader that Bun normally starts.

## Windows

Install mise, then run these commands in PowerShell from the project folder:

```powershell
mise trust
mise install
mise exec -- bun run setup
mise exec -- bun run dev
```

Open **http://127.0.0.1:8000**. To use an existing Python installation instead:

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py
```

Set `$env:PORT=1717` before starting if you need another port.

## How the readings work

Python collects one shared sample about once per second. Its built in web server
serves the page and the latest JSON at `/api/metrics`. Browser JavaScript reads
that JSON and updates the numbers and graphs. Graphs keep the latest 60 readings
in browser memory. Reloading clears them. Statz saves no measurement history.
A busy computer or a background browser tab can update more slowly.

CPU use comes from changes in CPU time. Total use is the average of the logical
cores reported by the OS. The page also shows each core's percentage. On Linux
and Windows, clock speed is the value reported by psutil. On a Mac, the clock
reader measures different processor groups; the card shows the fastest group
as one GHz value. A stopped clock reader's last value expires after five seconds.

Memory used is total minus available memory. Storage shows used, total, and free
space on the system drive. On modern macOS it reads the data volume, which
includes your files. Disk percentages come from the OS and account for reserved
space. GiB means 1024 cubed bytes. Other attached drives are not listed.

Network speeds are changes in received and sent byte counters divided by elapsed
time. They include all interfaces and local traffic. VPN traffic can be counted
twice. KiB/s and MiB/s measure bytes, not bits. This is current traffic, not a test
of your internet plan's maximum speed.

A separate task checks whether TCP port 443 is reachable at 1.1.1.1 or 8.8.8.8
about every five seconds. A firewall can block that check even when websites work.
The check does not delay other measurements.

The top message warns when CPU, memory, or storage reaches 90%, a real
sensor reaches 80 degrees Celsius, or the internet check fails. These project
thresholds are not a hardware fault diagnosis. Missing or stale server data
shows a reconnect message. Program usage is not collected.

## Temperature and hardware details

Linux and Pi OS use real temperature sensors exposed by psutil. CPU sensors are
preferred. A Mac uses Apple's SMC sensor interface through IOKit and displays
the hottest readable CPU sensor. The reader only reads sensor data. It does not
change fans or hardware settings.

If no sensor is readable, temperature is **always marked Simulated**. That value
is a demonstration curve based on CPU use and time. It is not the computer's
actual temperature and cannot trigger a heat alert. Only temperature can be
simulated. The recent high uses the latest 60 temperature readings. Switching
between real and simulated readings clears that temperature history.

Processor identity and RAM details come from native OS reports. On macOS these
use System Information and, when useful, the memory device report. Linux reads
CPU identity from `/proc/cpuinfo`. Optional `lshw` can supply RAM details on Linux
when it is already installed and allowed to read them. Windows uses its registry
and system management service. These identity queries run once in the background
and have time limits.

Hardware support and permissions vary. RAM manufacturer, RAM speed, CPU clock,
and real temperature cannot be guaranteed on every machine. Apple Silicon often
provides no RAM speed. An unavailable RAM speed row stays hidden. The app never
fills missing hardware values from a processor name or an assumed specification.
Memory speed units are preserved as reported by the OS.

## Viewing a headless Pi

The server listens only on its own computer. To view a Pi from your laptop,
open an SSH tunnel on the laptop:

```sh
ssh -L 8000:127.0.0.1:8000 user@pi-address
```

Replace `user` and `pi-address` with your Pi login and address. Keep that tunnel
and the Pi's server running, then open **http://127.0.0.1:8000** on the laptop.

## Files and verification

`app.py` collects and serves metrics. `hardware.py` reads hardware identity.
`clocks.py` reads the Mac clock stream. `mac_temperature.py` reads Apple sensors.
`static/` contains the page, styles, JavaScript, and local Material icons.
`scripts/project.ts` runs setup, startup, and tests through Bun. `justfile`
provides the shortcuts. `requirements.txt` lists the only Python dependency.
Icon attribution is in `NOTICE` and `LICENSE.material-icons`.

Run `mise exec -- just test` after setup. See [TESTING.md](TESTING.md) for proof
and limitations. Linux collection paths are tested with controlled OS readings;
an additional live test starts the real app on Linux and checks fresh metrics
and clean shutdown. GitHub runs both checks on Ubuntu after pushes and pull
requests. The live Linux test is skipped on macOS. These checks do not replace
a Pi hardware test. Missing sensors or
frequency support are reported honestly rather than replaced with real looking
numbers. No runtime needs internet after setup except the connectivity check.
