# A spec lands without its Automated review

Label: Automated checks
Seen: 2026-12-16
Seen: 2026-12-18

PR 221 opened with no code review, and the bugs and comment and prose failures showed only after. The `mise-lock` spec folder was archived with implement and follow-up debriefs but no `<YYYY-MM-DD>-review.md`. `bake lint` refuses a review-fix with no review, but not a finished spec with no review.
