# Draft Live Calculation

Pinned MIT dependencies are bundled locally; no workbook is sent to another service.
Rebuild with `pnpm install --frozen-lockfile` then `pnpm run build` in this directory.
Commit the bundle, lockfile and patch together. The deployment needs no Node build.

The graph includes every active formula, with shared formulas expanded by openpyxl.
At editor startup, every locally calculated value is checked against the saved
server cache (absolute numeric tolerance 1e-8). A mismatch retains server calculation.
Spreadsheet errors remain pending; error labels may differ between engines.
Save, submit and exports still use the authoritative server calculation unchanged.

Compatibility adjustments:
- Pinned RefValue patch: a blank scalar reference is zero; range blanks stay blank.
- Formula.js ROUND (negative ties), SUM and VLOOKUP; blank lookup keys are ignored.
- Raw IF propagates errors; legacy repeated unary + and the MT suffix are normalized.
- CONCATENATE follows the es-CR decimal convention of the server calculation.
- Source formulas, original XLSX packages and desktop calculation are never rewritten.

Tests: `test_draft_browser_model.py`, `draft_local_calculation.cjs`,
`draft_local_browser.cjs`, and the existing server/preview regression tests.
