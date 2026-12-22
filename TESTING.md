# Verification

## Passed

The skeleton update passes nine focused dashboard tests. Checks cover the initial
busy state, seven placeholders, the first successful sample, hardware details
arriving later, and keeping existing readings during a later request failure.
Chrome browser checks with a delayed metrics response verified the desktop and
390 pixel mobile loading layout, visible logo and wordmark, no mobile horizontal
overflow, and replacement of all seven skeletons when data arrives. Emulated
reduced motion changed the shimmer animation to none.

After the repeated interrupt fix, `mise exec -- just test` passes twenty eight
Python tests and nine Bun tests.

A subprocess regression check sends real repeated SIGINT and SIGTERM signals
during cleanup while the clock reader has an idle pipe. It exits with code zero
without a traceback or fatal Python error. Python ignores duplicate stop signals
once cleanup begins, and Bun forwards only the first stop request.

The Linux sampling check runs the actual collection loop with controlled psutil
readings for CPU, changing clock speed, memory, disk, temperature, and network.
It also confirms the macOS sensor reader is never invoked on Linux.

`tests/test_linux_live.py` runs only on Linux. It starts the real server, checks
that native metrics update, fetches the page assets, and checks clean shutdown.
It uses no mocked readings or sudo. `.github/workflows/test.yml` runs the suite
on Ubuntu for pushes and pull requests using the mise tool versions. This live
Linux test is skipped on the current Mac; the workflow has not been run here.

Startup checks confirm a busy port exits before workers start, invalid ports
are rejected, and normal shutdown stops and joins the clock reader. A real idle
pipe test confirms the reader stops promptly without input, avoiding the buffered
stdin lock that caused the shutdown crash. The Bun launcher checks the port
before attempting sudo authentication. Actual occupied socket startup remains
covered by a controlled bind error because localhost binding is restricted here.

Python checks cover two sampling intervals, CPU core averages, memory totals,
download and upload rates, and the absence of program data in the API.
They also cover alert thresholds, real sensor selection, and the Simulated label.
HTTP handlers return the page, style, script, icons, and JSON correctly. Unknown
paths return 404. An initial missing sample returns 503. Responses disable caching.
The HTTP checks use an in memory connection because localhost binding is blocked.

Bun checks execute the actual dashboard script against a small DOM stand in.
Two readings change every measurement, core values, and
all graphs. Checks cover the one second refresh timer, 60 reading history limit,
real and simulated labels, internet status, alerts, stale samples, and recovery
after a failed request. These checks do not prove browser layout or rendering.
Scroll checks cover one down arrow appearing when content is below, scrolling
to the bottom, disappearing there, resizing, and reduced motion preferences.
They also confirm the up arrow, inner core arrows, and update footer are absent.
Page checks confirm navigation and program controls are absent and the decorative
Statz wordmark is hidden from screen readers.
Curve checks confirm smoothing retains sample values and keeps control points
within neighbouring values so peaks are not exaggerated.
Hardware checks cover native macOS clock units, missing clocks, nested macOS
memory reports, Windows memory modules, Linux CPU names and optional lshw output,
command timeouts, and missing details. Page checks cover model, clock, RAM type,
RAM speed, and honest fallback labels.
Clock tests cover conversion from Hz to MHz, separate Apple Silicon clusters,
Intel frequency records, idle values, invalid records, split pipe reads, newest
sample selection, and expiry after five seconds. A Bun integration test starts
two real Python processes and proves that the reader format reaches the Python
collector through the same pipe mechanism used by the launcher. It uses controlled
frequency records and does not claim to measure this Mac's live clock.
Native sensor checks cover the IOKit message structure size, temperature byte
formats, invalid readings, selecting the hottest CPU sensor, denied access,
and the dashboard choosing a real native reading before its simulated fallback.
RAM checks cover a native memory speed property and preserving its units.
Storage checks cover selecting the macOS data volume, falling back on other
systems, and returning free space. Page checks cover one CPU speed value, hiding
unavailable RAM speed, showing disk free space, and temperature peaks excluding
old simulated readings when real sensor readings begin.

Real psutil calls on the available macOS host returned CPU, memory, disk, and
network counters. Python 3.12.13, Bun 1.4.5, and just 1.59.0 are available through
mise. The local virtual environment contains psutil 7.2.2.

`just doctor` passes. `just setup` passes with existing runtimes and the locally
available psutil. Sandbox checks redirected mise cache, state, and shim writes
to temporary folders. A fresh dependency download could not be verified.
`just dev` reaches the Python server through Bun, then fails at the blocked
localhost bind. The HTML parses, local Material icon references resolve,
and the page contains no div elements.

## Blocked

Earlier server checks were blocked by `PermissionError: [Errno 1] Operation not permitted`.
Chrome was also blocked at that stage. Current skeleton states have since been
checked in Chrome on desktop and emulated mobile with workspace access enabled.
Actual elevated clock sampling is blocked here. Running `sudo -n` was rejected
with `operation not permitted: sudo`. No password or approval was requested by
the host. The installed powermetrics executable includes the freq_hz and clusters
plist keys consumed by the parser, but a live elevated record could not be captured.
The sudo prompt, actual privileged sampling, and privileged process shutdown still
need verification in a normal macOS terminal.
The AppleSMC service was found, but opening it returned 0xe00002e2, which denies
access. This prevented an actual temperature reading in this sandbox. The direct
reader needs checking in the user's normal terminal. Native memory and memory
controller reports on this Mac supplied no readable speed field. The app leaves
RAM speed unavailable instead of decoding undocumented bytes or guessing a rating.
The summary cards use the existing measurement elements, so the same update checks
cover the new placement without adding duplicate readings.

Package downloads were blocked by DNS restrictions. An existing local psutil
installation was copied into the local virtual environment for checks. The normal
setup uses pip through the mise Python environment and needs network access when
psutil is not already installed.

## Needs a real machine

Windows and Raspberry Pi hardware were not available. A real Linux temperature
sensor, an actual internet outage, and live rankings under CPU load still need
hardware checks. Sensor and outage branches were tested with controlled inputs.
The combined native System Information query on this Mac returned Apple M4 Max
and Hynix LPDDR5. No CPU clock or RAM speed was supplied. The older sysctl CPU
identity query was denied, so the successful native report proves the new lookup
works without that query. Checks cover Apple Silicon identity, an Intel report
with a GHz clock, a failed lookup ending its loading state, and the page showing
Reading before real hardware details arrive. Windows and Linux hardware report
formats were tested with controlled inputs, not hardware.
The Linux psutil clock path was tested with controlled changing and unavailable
values. A real Linux runtime was not available. Docker is installed, but its
daemon socket is absent, so a container check could not be run.

Run `just dev` outside this sandbox. Keep the browser tab in the foreground for
at least ten seconds. Check CPU and network graphs grow and every section has
readings. Storage may stay constant without
file changes. Start a busy program to check overall CPU use. Transfer a file to
check network speeds. Check Simulated appears whenever no sensor is readable.
Disconnect the internet and allow up to seven seconds for its status to change.
Stop and restart the server to check the reconnect message clears.
