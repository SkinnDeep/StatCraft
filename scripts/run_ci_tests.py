"""CI unittest runner with GitHub Actions failure annotations and safe Qt teardown exit."""
from __future__ import annotations

import argparse
import ctypes
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

QUICK_MODULES = [
    "tests.test_version_bump",
    "tests.test_engine",
    "tests.test_io",
    "tests.test_normality",
    "tests.test_regression",
    "tests.test_rsm_and_twoway_workflows",
    "tests.test_phase8_r_and_xlsx_verification",
    "tests.test_phase9_operating_window_workflows",
    "tests.test_operating_window_and_confirmation",
    "tests.test_model_trace",
    "tests.test_model_sensitivity",
    "tests.test_model_replay",
]

_PREV_QT_HANDLER = None


def _install_qt_log_filter() -> None:
    """Suppress harmless Qt offscreen QPA noise while forwarding real warnings/errors."""
    global _PREV_QT_HANDLER
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    except ImportError:
        return

    def _handler(mode, context, message):
        if "propagateSizeHints()" in message:
            return
        if _PREV_QT_HANDLER is not None:
            _PREV_QT_HANDLER(mode, context, message)
        elif mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            print(message, file=sys.stderr, flush=True)

    _PREV_QT_HANDLER = qInstallMessageHandler(_handler)


def _escape_gh(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _terminate(code: int) -> None:
    sys.stdout.flush()
    sys.stderr.flush()
    if os.name == "nt":
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        k32.TerminateProcess(k32.GetCurrentProcess(), code)
    os._exit(code)


def _run_suite(suite: unittest.TestSuite) -> int:
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if os.environ.get("GITHUB_ACTIONS") == "true" and not result.wasSuccessful():
        for test_case, tb_text in (result.errors + result.failures)[:15]:
            title = _escape_gh(test_case.id())
            body = _escape_gh(tb_text.strip()[-1500:])
            print(f"::error title={title}::{body}", flush=True)
    return 0 if result.wasSuccessful() else 1


def _run_modules_isolated(module_names: list[str], timeout_s: int = 300) -> int:
    """Run each test module in a clean subprocess on Windows to prevent single-process Qt/GDI deadlocks."""
    failed: list[str] = []
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env.setdefault("STATCRAFT_TESTING", "1")
    env.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false;qt.core.qobject.connect=false")
    for mod in module_names:
        print(f"=== {mod} ===", flush=True)
        try:
            proc = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--module", mod],
                cwd=str(REPO_ROOT),
                env=env,
                timeout=timeout_s,
            )
            if proc.returncode != 0:
                failed.append(f"{mod} (exit {proc.returncode})")
        except subprocess.TimeoutExpired:
            failed.append(f"{mod} (timed out after {timeout_s}s)")
            print(f"::error title={mod}::Timed out after {timeout_s}s", flush=True)

    if failed:
        print("\nFailed modules:", *failed, sep="\n  - ", flush=True)
        return 1
    print(f"\nAll {len(module_names)} test modules passed.", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("STATCRAFT_TESTING", "1")
    os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false;qt.core.qobject.connect=false")

    parser = argparse.ArgumentParser(description="Run StatCraft CI test suite.")
    parser.add_argument("--module", help="Run a single dotted test module and exit cleanly.")
    parser.add_argument("--quick", action="store_true", help="Run curated fast core and workflow checks.")
    parser.add_argument("--single-process", action="store_true", help="Run all discovered tests in one process.")
    args = parser.parse_args(argv)

    import tests  # noqa: F401 - ensures package path/env initialization

    _install_qt_log_filter()

    if args.module:
        suite = unittest.defaultTestLoader.loadTestsFromName(args.module)
        _terminate(_run_suite(suite))

    if args.quick:
        if os.name == "nt" and not args.single_process:
            return _run_modules_isolated(QUICK_MODULES, timeout_s=120)
        suite = unittest.defaultTestLoader.loadTestsFromNames(QUICK_MODULES)
        _terminate(_run_suite(suite))

    if os.name == "nt" and not args.single_process:
        modules = [
            f"tests.{p.stem}"
            for p in sorted((REPO_ROOT / "tests").glob("test_*.py"))
        ]
        return _run_modules_isolated(modules)

    suite = unittest.defaultTestLoader.discover("tests", top_level_dir=str(REPO_ROOT))
    _terminate(_run_suite(suite))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
