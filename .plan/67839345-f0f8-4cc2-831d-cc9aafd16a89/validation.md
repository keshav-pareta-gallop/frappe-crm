# Validation

**Verification of a comment-only change (no new business rules)**

- `git diff --stat` shows **1 file changed, 1 insertion(+), 0 deletions**, and the file is `crm/fcrm/doctype/crm_deal/crm_deal.py` (AC2).
- The line directly above `def validate_lost_reason` is the new `#` comment, and it mentions blocking a Lost deal without a reason (AC1).
- `python -m py_compile crm/fcrm/doctype/crm_deal/crm_deal.py` succeeds, which confirms the indentation is valid.
- Existing test suites still pass as they are. No new tests, per the locked testing strategy.
- The commit is on the remote destination branch (`git log origin/<branch> -1`) (AC3).
- The existing lost-reason behaviour does not change: it still throws `ValidationError` when the reason is missing, or when the reason is "Other" and there are no notes.
