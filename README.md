# Simorgh performance

A one-page list of performance pull requests in [bbc/simorgh](https://github.com/bbc/simorgh), with before and after figures and whether each one was merged.

It's a single static file with no build step. Open `index.html` in a browser to view it.

## Sharing a view

The filters, sort order and search are kept in the URL, so you can copy it to share what you're looking at. For example, `?state=merged&area=developer-experience&sort=gain`.

## Updating it

The list is a snapshot from 30 December 2026 and doesn't pick up new pull requests. When the page loads, it asks GitHub whether the open ones have been merged or closed, and shows the answer. If GitHub can't be reached, it shows the state saved in the file.

Each pull request is one line in the `rows` array in `index.html`:

- `n`, `t`, `pr`: PR number, the title shown, and the original PR title (used by search)
- `s`, `d`, `draft`: state (`merged`, `open` or `closed`), its date, and whether it's an open draft
- `reverted`: `true` if it was merged and later backed out. It still counts as merged
- `area`: what it improves (`Page performance`, `Server performance` or `Developer experience`)
- `note`: extra context, or an empty string
- `m`: measurements. Leave it out if the PR doesn't give before and after figures

Each measurement has a label (`l`), context (`c`), before and after numbers (`b`, `a`), the text shown for them (`bl`, `al`) and a kind (`k`): `size`, `time`, `count`, `mem` or `score`.

"Best first" uses the order of the array. The number of pull requests checked and the snapshot date are in the footer.

Figures come from the authors' own PR descriptions, comments and screenshots, and weren't re-run.

## Deploying

Pushing doesn't deploy the site. Automatic deployments are turned off in `vercel.json` to stay within the Vercel deployment limit, so each production deployment is started by hand.
