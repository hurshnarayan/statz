# Show available commands.
default:
    @just --list

# Install runtimes and the Python dependency.
setup:
    mise install
    mise exec -- bun run setup

# Start the dashboard. macOS asks for access to live clocks. Stop with Ctrl+C.
dev:
    mise exec -- bun run dev

# Run focused Python and page update checks.
test:
    mise exec -- bun run test

# Show the active runtime versions and installed psutil.
doctor:
    mise exec -- python --version
    mise exec -- bun --version
    mise exec -- just --version
    mise exec -- python -c 'import subprocess, sys; from pathlib import Path; p = Path(".venv") / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python"); subprocess.run([str(p), "-m", "pip", "show", "psutil"], check=True)'
