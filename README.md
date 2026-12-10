<div align="center">

<img src="StatCraft.png" width="112" height="112" alt="StatCraft Logo" />

# StatCraft

**Open-source desktop statistics, design of experiments, and quality engineering.**  
100% local execution on Windows, macOS, and Linux — no cloud telemetry, no subscriptions.

[![Release](https://img.shields.io/github/v/release/SkinnDeep/StatCraft?label=release&color=005a9e)](https://github.com/SkinnDeep/StatCraft/releases/latest)
[![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-475569)](https://github.com/SkinnDeep/StatCraft/releases/latest)
[![Python](https://img.shields.io/badge/python-3.10%2B-0891b2)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-16a34a)](LICENSE)

[Website & Screenshots](https://skinndeep.github.io/StatCraft/) · [Download Latest Release](https://github.com/SkinnDeep/StatCraft/releases/latest) · [Run from Source](#run-from-source) · [Provenance](docs/statistical-core-provenance.md)

<br />

<img src="docs/images/doe-factorial.png" width="880" alt="StatCraft Workspace" />

</div>

---

## What StatCraft Does

| Area | Capabilities |
|---|---|
| **Design of Experiments** | Full & fractional factorials, Definitive Screening (DSD), Response Surface (CCD / Box-Behnken), Custom D-Optimal, Mixture designs, Prediction Profiler, **3D Operating Window** (drift-hypercube robustness), and RunID-aligned **Confirmation Experiments**. |
| **Statistical Modeling** | OLS & Multiple Regression, One-Way & Two-Way ANOVA, Logistic & Ordinal Regression, Nonlinear & Orthogonal Regression, CART® Decision Trees, and Principal Components / Multivariate tools. |
| **Decision Workflows** | Observation-level **Model Trace**, one-assumption **Sensitivity Analysis**, and **Batch Model Replay** with column remapping and acceptance criteria across worksheets. |
| **Quality & Reliability** | Control Chart Builder (I-MR, Xbar-R/S, P/NP/C/U/Laney, EWMA/CUSUM), Capability Sixpack with live What-If spec sliders, Crossed Gage R&R, Wheeler EMP, Acceptance Sampling, and Accelerated Life Testing (ALT). |
| **Independent Verification** | One-click **R Workbench** (`Verify_*.R` self-contained Base R scripts) and **Formula-Driven Excel** workbooks with blue editable `Inputs` and live `PASS` / `DIFFERENCES FOUND` checks. |
| **Data & Exports** | Native `.mpx` projects, Minitab `.mtw`, JMP `.jmp`, Excel `.xlsx`/`.xls`, CSV/TSV import, SVG vector charts, and standalone HTML reports. |

> *StatCraft runs 100% offline on your desktop and is not affiliated with or endorsed by Minitab or JMP.*

---

## Downloads

Pre-built binaries are published on [GitHub Releases](https://github.com/SkinnDeep/StatCraft/releases/latest) and on the [StatCraft Website](https://skinndeep.github.io/StatCraft/#install):

| Platform | Package |
|---|---|
| **Windows (x64)** | `StatCraft-Setup-v<ver>-Windows-x64.exe` (wizard / `--silent`) or portable `StatCraft-v<ver>-Windows-x64.exe` |
| **macOS (Apple Silicon)** | `StatCraft-v<ver>-macOS-arm64.dmg` / `.zip` |
| **macOS (Intel)** | `StatCraft-v<ver>-macOS-x86_64.dmg` / `.zip` |
| **Linux (x86-64)** | `StatCraft-v<ver>-Linux-x86_64.tar.gz` |

---

## Run from Source

Requires **Python 3.10+**:

```bash
git clone https://github.com/SkinnDeep/StatCraft.git
cd StatCraft
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m statcraft
```

### Run the Test Suite

```bash
python scripts/run_ci_tests.py
```

---

## Provenance & License

- Numerical core provenance and public mathematical references: [`docs/statistical-core-provenance.md`](docs/statistical-core-provenance.md)
- Licensed under the **MIT License** — see [`LICENSE`](LICENSE).
