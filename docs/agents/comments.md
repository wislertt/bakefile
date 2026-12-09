<!-- managed by bakefile; run "bake mc blocks" to see what you may edit -->

# Comments

The rules a review applies to one comment at a time. `CODING_STANDARDS.md` tells a review to check every comment a diff adds against this file and to report each one that fails. The review reports and does not delete: the review-fix run removes what the review reports.

## The comments worth keeping

- A license or legal header.
- Behaviour forced by a dependency, a platform, a vendor or a protocol, when nothing in the repo can reshape it.
- A doc comment that states a public API contract.
- A link to an issue or RFC, for a constraint the code cannot express.

A comment that claims a rule of something outside the repo (a dependency, a platform, a vendor, a protocol) stays until someone checks the claim. Quote the rule word for word and name its source, so the check has a place to start. The comment goes when the source shows the rule is false or not ours.

## The rest go

- A comment says why, not what: the code already says what.
- A comment is one line.
- A surprise in the repo's own code gets a rename, an extraction, a type or a restructure that makes the behaviour obvious, not a comment.
- No comment tells the story of the change or of the session that made it.
- No comment puts work off. "For now", "do not remove" and "too risky" are claims, not reasons: read the nearby code, and when it does not make the claim obvious, fix the code and drop the comment.
- A lint suppression stays only when the rule is faulty, pedantic or style-only. When the rule catches real bugs, fix the code and drop the suppression.
- A long justification is not a keep. When none of the keeps above applies, the comment goes whole; do not shorten it.
- When unsure whether a keep applies, the comment goes.
