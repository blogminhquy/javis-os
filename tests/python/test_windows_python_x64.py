"""Windows Setup must build Javis on a 64-bit x86 Python, never on 32-bit or ARM64.

    python tests/run.py windows_python_x64      (no network, no Windows needed)

Customer report, 30/11/2026: JavisOS-Setup.exe stopped at "Step 4 of 5: installing Python libraries" with
"Failed building wheel for cryptography". cryptography ships Windows wheels only for x64 now (the last 32-bit
wheel was 48.0.1, the last ARM64 one 46.0.3). install.ps1 accepted ANY Python 3.10+, so on a PC whose Python was
32-bit (or an ARM64 build on Windows on ARM) pip took the newest cryptography as source, needed Rust and OpenSSL,
and Setup died there on every run, because the broken .venv was reused.

Locks:
  1. the probe in install.ps1 accepts only win-amd64 with the GIL, and Python 3.10+
  2. a Python of the wrong build is named in a warning, and winget installs Python 3.12 x64
  3. a .venv built on an unusable Python is rebuilt, not reused
  4. every pip install of requirements.txt on Windows (install.ps1, setup.bat, the updater) prefers wheels
"""
import io
import re
import sysconfig
from contextlib import redirect_stdout
from unittest import mock

from _paths import ROOT, SERVER  # noqa: E402,F401

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


INSTALL_PS1 = (ROOT / "install.ps1").read_text(encoding="utf-8")
SETUP_BAT = (ROOT / "setup.bat").read_text(encoding="utf-8")
UPDATER = (SERVER / "updater.py").read_text(encoding="utf-8")

# ---- 1. The probe itself, run against faked interpreters ----
m = re.search(r'^\$PyProbe = "(.+)"\s*$', INSTALL_PS1, re.M)
check("install.ps1 defines one $PyProbe", bool(m))
PROBE = m.group(1) if m else "raise SystemExit(1)"
check("Test-Py runs that probe", "& $exe @pre -c $PyProbe" in INSTALL_PS1)


def probe_accepts(platform, version=(3, 12), gil_disabled=0):
    real_get_config_var = sysconfig.get_config_var

    def fake_config_var(name):
        return gil_disabled if name == "Py_GIL_DISABLED" else real_get_config_var(name)

    with mock.patch("sysconfig.get_platform", return_value=platform), \
            mock.patch("sysconfig.get_config_var", side_effect=fake_config_var), \
            mock.patch("sys.version_info", (*version, 0, "final", 0)):
        try:
            with redirect_stdout(io.StringIO()):
                exec(PROBE, {})
        except SystemExit as e:
            return e.code == 0
    return False


check("64-bit x86 Python 3.12 is accepted", probe_accepts("win-amd64"))
check("64-bit x86 Python 3.15 is accepted", probe_accepts("win-amd64", (3, 15)))
check("32-bit Python is refused (no cryptography wheel)", not probe_accepts("win32"))
check("ARM64 Python is refused (no cryptography wheel)", not probe_accepts("win-arm64"))
check("free-threaded Python is refused", not probe_accepts("win-amd64", gil_disabled=1))
check("Python 3.9 is refused", not probe_accepts("win-amd64", (3, 9)))

# ---- 2. Wrong build: say so, then install the right one ----
check("a Python of the wrong build is remembered for the warning", "$script:PyWrongArch" in INSTALL_PS1
      and "Warn \"Python dang co tren may la ban $($script:PyWrongArch)" in INSTALL_PS1)
check("winget installs Python 3.12 for x64",
      'Winget-Install "Python.Python.3.12" "--scope user --architecture x64"' in INSTALL_PS1)
check("the python.org fallback is the amd64 installer", "python-3.12.10-amd64.exe" in INSTALL_PS1)

# ---- 3. A .venv from an unusable Python is rebuilt ----
step2 = INSTALL_PS1[INSTALL_PS1.index('Step 2 "Cai thu vien Python (venv)"'):]
rebuild = step2.index("Remove-Item -Recurse -Force \".venv\"")
create = step2.index("-m venv .venv")
check("an old .venv is probed with the same Test-Py", "(Test-Py $oldVpy @())" in step2)
check("the broken .venv is removed BEFORE a new one is created", rebuild < create)

# ---- 4. Prefer wheels everywhere requirements.txt is installed on Windows ----
check("install.ps1 installs requirements with --prefer-binary",
      "-m pip install -r requirements.txt --prefer-binary" in INSTALL_PS1)
check("setup.bat installs requirements with --prefer-binary",
      "pip install -r requirements.txt -q --prefer-binary" in SETUP_BAT)
check("the updater installs requirements with --prefer-binary",
      '"requirements.txt", "-q", "--prefer-binary"]' in UPDATER)

for name, text in (("install.ps1", INSTALL_PS1), ("setup.bat", SETUP_BAT)):
    check(f"{name} has no em or en dash", "—" not in text and "–" not in text)

if _fails:
    raise SystemExit(f"\nFAIL - test_windows_python_x64: {len(_fails)}: {_fails}")
print("\nOK - test_windows_python_x64: all pass")
