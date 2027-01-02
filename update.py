"""Brings data.json up to date with bbc/simorgh, and collects new pull requests and figures to consider.

Run daily by .github/workflows/update.yml. It changes the state of pull requests already on the list,
but never adds one: anything that needs reading goes in `review`, for the task described in REVIEW.md.
"""
import datetime
import hashlib
import json
import os
import pathlib
import re
import sys
import urllib.request

API = 'https://api.github.com/repos/'
SOURCE = 'bbc/simorgh'

# GitHub writes this when someone presses its Revert button.
REVERTS = re.compile(r'^\s*Reverts (?:bbc/simorgh)?#(\d+)', re.M)
MENTIONS = re.compile(r'(?:bbc/simorgh/pull/|#)(\d+)')
# Simorgh's benchmark workflow starts its comment with this, and edits that comment on each run.
BENCHMARK = '<!-- simorgh-benchmark -->'
# Changes on every run, even if the results don't.
RUN_LINK = re.compile(r'^Measured at [0-9a-f]{7,40} in .*$', re.M)
BACKED_OUT = re.compile(r'revert|roll(?:s|ed|ing)?[ -]?back|back(?:s|ed|ing)? out', re.I)


def api(path):
    request = urllib.request.Request(
        API + path,
        headers={
            'accept': 'application/vnd.github+json',
            'authorization': f'Bearer {os.environ["GITHUB_TOKEN"]}',
            'user-agent': 'simorgh-performance-prs',
        })
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def recent(since):
    """Every simorgh pull request that changed after `since`."""
    found = {}
    page = 1
    while True:
        pulls = api(f'{SOURCE}/pulls?state=all&sort=updated&direction=desc&per_page=100&page={page}')
        for pull in pulls:
            if pull['updated_at'] < since:
                return found
            found[pull['number']] = pull
        if len(pulls) < 100:
            return found
        page += 1


def by_person(pull):
    # Deleted accounts have no user.
    return not pull['user'] or pull['user']['type'] != 'Bot'


def text(pull):
    # The pull request template has hidden comments that mention performance.
    return re.sub(r'<!--.*?-->', '', pull['body'] or '', flags=re.S)


def update_state(row, pull):
    state = 'open' if pull['state'] == 'open' else 'merged' if pull['merged_at'] else 'closed'
    draft = state == 'open' and bool(pull['draft'])
    if (row['s'], row['draft']) == (state, draft):
        return
    if row['s'] != state:
        row['d'] = pull['merged_at'] or (pull['closed_at'] if state == 'closed' else pull['created_at'])
    row['s'], row['draft'] = state, draft


def update_reverts(rows, pulls, since):
    """Marks what has been reverted, and returns the ones that need a person to check."""
    unsure = []
    merged = [p for p in pulls.values() if p['merged_at'] and p['merged_at'] >= since]
    for pull in sorted(merged, key=lambda p: p['merged_at']):
        number, body = pull['number'], text(pull)
        exact = {int(n) for n in REVERTS.findall(body)}
        for row in rows.values():
            if row['n'] == number:
                continue
            if row['n'] in exact and row['s'] == 'merged':
                row['reverted'] = number
            elif row.get('reverted') in exact:
                del row['reverted']  # The revert was itself reverted.
        mentioned = {int(n) for n in MENTIONS.findall(body)} - exact
        listed = {r['n'] for r in rows.values() if r['s'] == 'merged' and {r['n'], r.get('reverted')} & mentioned}
        if by_person(pull) and BACKED_OUT.search(f'{pull["title"]}\n{body}') and listed - {number}:
            unsure.append((pull, sorted(listed - {number})))
    return unsure


def dump(data):
    """One pull request per line, so a change to one is a one-line diff."""
    def line(value):
        return json.dumps(value, ensure_ascii=False)
    head = ''.join(f'"{key}": {line(value)},\n' for key, value in data.items() if key != 'rows')
    return '{\n' + head + '"rows": [\n' + ',\n'.join(map(line, data['rows'])) + '\n]\n}\n'


def queue(data, number, why, **more):
    if not any(item['n'] == number and item['why'] == why for item in data['review']):
        data['review'].append({'n': number, 'why': why, **more})


def update(data, pulls, now):
    """Returns the numbers of the listed ones whose figures could still change."""
    rows = {row['n']: row for row in data['rows']}
    watched = set()
    for number, row in rows.items():
        if number in pulls:
            before = row['s']
            update_state(row, pulls[number])
            # Includes ones that have just been merged or closed, as authors often add figures before that.
            if 'open' in (before, row['s']):
                watched.add(number)
    for pull, listed in update_reverts(rows, pulls, data['checked']):
        queue(data, pull['number'], 'revert', of=listed)
    for number, pull in sorted(pulls.items()):
        if number > data['last'] and number not in rows and by_person(pull):
            queue(data, number, 'new')
    data['last'] = max([data['last'], *pulls])
    data['checked'] = now
    return watched


def everything(path):
    found = []
    for page in range(1, 11):
        items = api(f'{path}?per_page=100&page={page}')
        found += items
        if len(items) < 100:
            break
    return found


def read_comments(number):
    comments = everything(f'{SOURCE}/issues/{number}/comments') + everything(f'{SOURCE}/pulls/{number}/comments')
    return [{'updated': c['updated_at'], 'body': c['body']} for c in comments if worth_reading(c)]


def worth_reading(comment):
    user, body = comment['user'], comment['body'] or ''
    if not user:
        return False
    return user['type'] != 'Bot' or user['login'] == 'github-actions[bot]' and body.startswith(BENCHMARK)


def fingerprint(body, comments):
    """Changes when the description or a comment does."""
    words = [body, *(RUN_LINK.sub('', c['body']) for c in comments)]
    return hashlib.sha256(json.dumps(words).encode()).hexdigest()[:12]


def queue_changes(data, watched, found):
    """Queues listed ones that say something new. `found` has the fingerprint of each one just read."""
    seen = data.get('seen', {})
    for number in sorted(watched):
        if seen.get(str(number)) != found[number]:
            queue(data, number, 'figures')
    # New ones are kept too, so a change between being reviewed and the next update isn't missed.
    still_open = {row['n'] for row in data['rows'] if row['s'] == 'open'}
    keep = still_open | {item['n'] for item in data['review']}
    data['seen'] = {str(number): found[number] for number in sorted(found) if number in keep}


def save_for_review(data, comments, folder='review'):
    """Saves what's needed to judge each pull request, so the review doesn't need access to simorgh."""
    folder = pathlib.Path(folder)
    folder.mkdir(exist_ok=True)
    waiting = {item['n'] for item in data['review']}
    reverts = {item['n'] for item in data['review'] if item['why'] == 'revert'}
    for old in folder.glob('*.json'):
        if int(old.stem) not in waiting:
            old.unlink()
    for number in sorted(waiting):
        pull = api(f'{SOURCE}/pulls/{number}')
        details = {key: pull[key] for key in ('number', 'title', 'state', 'draft', 'created_at', 'closed_at', 'merged_at')}
        details['body'] = text(pull)
        details['comments'] = comments[number]
        details['files'] = [
            {'name': f['filename'], 'added': f['additions'], 'removed': f['deletions'],
             # Only a possible revert needs its changes compared.
             **({'patch': f.get('patch', '')[:4000]} if number in reverts else {})}
            for f in everything(f'{SOURCE}/pulls/{number}/files')[:60]]
        (folder / f'{number}.json').write_text(json.dumps(details, ensure_ascii=False, indent=1) + '\n')


def main(path='data.json'):
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    with open(path) as file:
        data = json.load(file)
    pulls = recent(data['checked'])
    # Ask about the open ones directly as well, so a missed day can't leave one stuck.
    for row in data['rows']:
        if row['s'] == 'open' and row['n'] not in pulls:
            pulls[row['n']] = api(f'{SOURCE}/pulls/{row["n"]}')
    watched = update(data, pulls, now)
    for item in data['review']:
        if item['n'] not in pulls:
            pulls[item['n']] = api(f'{SOURCE}/pulls/{item["n"]}')
    comments = {n: read_comments(n) for n in watched | {item['n'] for item in data['review']}}
    queue_changes(data, watched, {n: fingerprint(text(pulls[n]), comments[n]) for n in comments})
    print(f'{len(pulls)} checked. To review: {data["review"]}')
    if '--dry-run' in sys.argv:
        return
    save_for_review(data, comments)
    with open(path, 'w') as file:
        file.write(dump(data))


if __name__ == '__main__':
    main()
