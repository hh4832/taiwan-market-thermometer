# 2027 calendar extension

Source of truth: TWSE 116 annual opening/closure schedule, reviewed 2026-12-06:
https://www.twse.com.tw/holidaySchedule/holidaySchedule?queryYear=116&response=html

Cross-check: TAIFEX announcement 1150003597, issued 2026-11-10:
https://www.taifex.com.tw/file/taifex/CHINESE/11/attach/%E5%8F%B0%E6%9C%9F%E4%BA%A4%E5%AD%97%E7%AC%AC1150003597%E8%99%9F%E5%87%BD.pdf

TWSE day sessions remain canonical; settlement-only dates February 2–3 are not sessions. TAIFEX night-session attribution is not imported as TWSE trading dates. Existing 2026 closure records are unchanged. Git commits version the CSV.

Coverage warning: fewer than 40 confirmed future sessions; hard failure below the requested horizon (default 20). No extrapolation beyond consecutive configured years. Review and append the next official annual calendar before the warning threshold; preserve emergency closures. Automated discovery and a review-PR generator are follow-up work, not enabled by this patch.

Production recovery: after CI and approval, assess immutable failed-run manifests for December 3 and 4. Reconstruct each as-of its own signal date, truncate all market inputs to that date, compare canonical event keys and target dates to existing ledger, preserve PRODUCTION over BACKFILL, and validate dry-run outputs before approved publication. Do not rerun an old commit or dispatch a current-date production run to represent a historical backfill. Do not overwrite archived runs. No production writes are part of this PR.
