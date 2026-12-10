## What's New in StatCraft v123.0.0

### Highlights
- **Top Centered Tool Search & Real-Time Menu Locator:** Search for any statistical tool with typo/fuzzy matching (`Ctrl+K` or top search bar) and see its exact menu path highlighted in real time.
- **Clean Worksheet `Delete` Behavior:** Pressing `Delete` now clears selected cells cleanly without leaving stray `*` missing-value markers.
- **Refined Brand Identity & Redesigned Website:** Updated the StatCraft app icon, installers, and showcase site (`https://skinndeep.github.io/StatCraft/`) with a clean vector-rendered bell-curve logo and modern layout.

### New Statistical & Decision Workflows
- **RSM & Two-Way ANOVA Workflows:** Added row-exclusion (`exclude_rows`), **Model Trace**, **Sensitivity Analysis**, and **Batch Model Replay** with acceptance criteria and `.mpx` persistence.
- **Operating Window & Confirmation Experiments:** Added **Model Trace** and **R Workbench Verification** (`Verify_OperatingWindow.R`, `Verify_Confirmation.R`) for 3D drift-robust operating windows and RunID-aligned confirmation runs.
- **Expanded R Workbench & Excel Verification:** Added self-contained Base R scripts and formula-driven Excel workbooks for Correlation (Pearson/Spearman), Fitted Line Plot (Linear/Quadratic/Cubic), EWMA/CUSUM Time-Weighted Control Charts, and unblocked Response Surface Regression.
- **Statistical Core Provenance:** Replaced legacy statistical core primitives with documented public mathematical formulas and SciPy/LAPACK APIs (`docs/statistical-core-provenance.md`).
