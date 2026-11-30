# Implementation Approach

**Single-line comment insertion in `crm/fcrm/doctype/crm_deal/crm_deal.py`**

- **Where:** Insert one new line directly above `def validate_lost_reason(self):` (currently line 261, after the blank line that follows `validate_forecasting_fields`).
- **What:** `\t# Build check: blocks saving a Lost deal without a lost reason (or notes when reason is "Other").`
- **Formatting:** Indent with a single tab to match the method's class-body indentation (the file uses tabs, Frappe/ruff convention). Keep the existing blank line above it, so the comment sits directly on top of the `def`. Leave the existing docstring and logic unchanged.
- **Scope guard:** No other edits. No whitespace or EOF changes, no formatter run on the file. The diff must be exactly `+1` line.
- **Delivery:** Commit with a message like `chore(crm_deal): add build-check comment above validate_lost_reason`, then push to the destination branch.
- **Rationale:** This is a smoke test of the build pipeline. The locked NFR says changes must be minimal and must not change behaviour, and Python comments have no runtime effect.
