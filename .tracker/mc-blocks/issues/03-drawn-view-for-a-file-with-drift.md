# 03: Drawn view for a file with Drift

**What to build:** When the file on disk does not match its Template, `bake mc blocks <path>` still shows where the blocks are: it draws the file as bake last wrote it (the Template with the block contents stored in `bake.lock`), under a warning that says the file has changes outside its Editable blocks and names the first line out of place.

The Drift error of `bake lint` and `bake mc sync` stays a few text lines naming the nearest blocks. Its last sentence, which says the command "lists every editable block", is reworded to fit a view.

**Blocked by:** 02

**Status:** ready-for-agent

- [ ] A file with an edit outside its Editable blocks is drawn as bake last wrote it, with the warning above the legend
- [ ] The warning names the first line out of place
- [ ] A file with Drift that was never locked is drawn with the Template defaults
- [ ] The Drift error of lint and sync keeps its three nearest blocks and points to the view with the new wording
- [ ] The managed-content page shows the new error text
