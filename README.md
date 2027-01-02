# Simorgh performance

A one-page list of performance pull requests in [bbc/simorgh](https://github.com/bbc/simorgh), with before and after figures and whether each one was merged.

`index.html` is the page and `data.json` is the list. When the site is deployed, `build.mjs` puts the list and the font into the page, so nothing appears late or moves. The page then checks `data.json` on this repo's `main` branch and updates itself if that's newer, so new data shows up within about five minutes without a deployment.

To run it locally, run `python3 -m http.server` and open http://localhost:8000, which reads `data.json` directly. To see it as it's deployed, run `node build.mjs` and serve `public/`.

## Sharing a view

The filters, sort order and search are kept in the URL, so you can copy it to share what you're looking at. For example, `?state=merged&area=developer-experience&sort=gain`. Add `figures` to only show the ones with before and after figures.

## Updating it

Once a day, a Claude scheduled task starts the "Daily update" workflow in `.github/workflows/update.yml`, which runs `update.py`. It:

- updates pull requests on the list that have been merged, closed, reopened or taken out of draft
- marks merged ones as reverted when the revert was made with GitHub's Revert button
- puts every new pull request, apart from ones by bots, and any other possible reverts, in the `review` list in `data.json`
- does the same for open ones already on the list when their description or comments change, and once more when they're merged or closed, so that new benchmark results are picked up. Comments by bots are ignored, apart from Simorgh's own benchmark. `seen` in `data.json` is how it notices a change

When that finishes, the same task reads the ones in `review`, adds those that belong, updates any figures that changed and pushes to `main`. [REVIEW.md](REVIEW.md) has the rules it follows, so change that file to change what gets on the list. The page shows when the last check was, and says so if it was over three days ago.

To run it by hand, run the "Daily update" workflow. `python3 update.py --dry-run` prints what it would collect without changing anything, and needs a `GITHUB_TOKEN`. `tests/` runs before each update.

Each pull request is one line in `data.json`:

- `n`, `t`, `pr`: PR number, the title shown, and the original PR title (used by search)
- `s`, `d`, `draft`: state (`merged`, `open` or `closed`), its date, and whether it's an open draft
- `reverted`: the number of the pull request that reverted it. Leave it out otherwise. It still counts as merged
- `area`: what it improves (`Page performance`, `Server performance` or `Developer experience`)
- `note`: extra context, or an empty string
- `m`: measurements. Leave it out if the PR doesn't give before and after figures

Each measurement has a label (`l`), context (`c`), before and after numbers (`b`, `a`), the text shown for them (`bl`, `al`) and a kind (`k`): `size`, `time`, `count`, `mem` or `score`.

"Best first" uses the order of the list, so put a new one where it belongs.

Figures come from the authors' own PR descriptions, comments and screenshots, and weren't re-run.

## Deploying

Pushing to `main` doesn't deploy the site. `vercel.json` turns automatic deployments off for every branch except `preview`, to stay within the Vercel deployment limit, so each production deployment is started by hand.

Design changes go on the `preview` branch first. Each push to it deploys to https://simorgh-performance-prs-git-preview-amoores-projects.vercel.app. Once a change is ready, squash it into `main`.
