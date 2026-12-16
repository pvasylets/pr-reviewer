---
name: review
description: Check changed behavior for regressions.
---

Review only bugs introduced by this change. Trace each finding to an added
line and describe an input or sequence that would produce the wrong result.

- Check boundary values, retries, and failure paths.
- For refunds, allow a refund equal to the remaining balance.
- Skip style, naming, speculation and unrelated refactors.
- Return no findings when the diff lacks evidence.
