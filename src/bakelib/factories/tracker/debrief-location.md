Name the file by where the work lives (`<task>` is `implement`, `review`, `review-fix` or `follow-up`):

- **A ticket of a spec**: `.tracker/active/<slug>/debriefs/<YYYY-MM-DD>-<NN>-<task>.md`, `<NN>` the ticket's number.
- **A review or follow-up of the whole spec**: `.tracker/active/<slug>/debriefs/<YYYY-MM-DD>-<task>.md`; a later review the same day is `<YYYY-MM-DD>-review-<NN>.md`, from `02`, and its fix `<YYYY-MM-DD>-review-fix-<NN>.md`.
- **A later follow-up the same day**, of a ticket or the whole spec: the same name ending in `-follow-up-<NN>.md`, from `02`.
- **A task with no spec folder**: `.tracker/archive/<YYYY-MM-DD>-<slug>.md`.

The Automated review commits its review debrief before the review-fix run starts. `bake lint` refuses a review-fix debrief in a folder with no review debrief, and a `review-fix-<NN>` in a folder with no `review-<NN>`, whatever their dates.
