"""Brings data.json up to date with bbc/simorgh, and finds new pull requests to consider.

Run daily by .github/workflows/update.yml. It changes the state of pull requests already on the list,
but never adds one: anything that needs reading goes in `review`, for the task described in REVIEW.md.
"""
import datetime
import json
import os
import pathlib
import re
import sys
import urllib.request

API = 'https://api.github.com/repos/'
SOURCE = 'bbc/simorgh'

TITLE = re.compile(
    r'\bperf\b|performance|faster|speed|slow|latency|smaller|savings?\b|\bcach(?:e|es|ing)\b|\blazy|\bdefer'
    r'|preload|prefetch|preconnect|bundle|code.?split|tree.?shak|payload|memory|\bcpu\b|\blcp\b|\btbt\b|\bttfb\b|\bfcp\b'
    r'|\binp\b|web vitals|lighthouse|turbopack|compress|parallel|optimi[sz](?!ely)|dedup|minif|\blru\b|\bisr\b'
    r'|\breduc\w+ .*(?:size|time|request|weight|repeat|render|js|css)', re.I)
_NUMBER = r'~?\d[\d,.]*\s?'
_UNIT = r'(?:ms|milliseconds?|secs?|seconds?|mins?|minutes?|kb|kib|mb|mib|bytes|s\b|m\b|%)'
FIGURES = re.compile(
    rf'{_NUMBER}{_UNIT}\W{{0,6}}(?:→|->|=>|⇒|➡️?|-->|to)\W{{0,6}}{_NUMBER}{_UNIT}'
    r'|\|\s*before\s*\|[^\n]*after'
    r'|(?:reduc|sav|faster|smaller|quicker|decreas)\w*[^\n]{0,60}\d[\d.,]*\s?(?:ms|kb|kib|mb|%|seconds?|minutes?)\b'
    r'|\b(?:lcp|tbt|ttfb|fcp)\b[^\n]{0,60}\d', re.I)
# GitHub writes this when someone presses its Revert button.
REVERTS = re.compile(r'^\s*Reverts (?:bbc/simorgh)?#(\d+)', re.M)
MENTIONS = re.compile(r'(?:bbc/simorgh/pull/|#)(\d+)')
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


def candidates(data, rows, pulls):
    return [
        pull for number, pull in sorted(pulls.items())
        if number > data['after'] and number not in rows and number not in data['suggested']
        and by_person(pull)
        and (TITLE.search(pull['title']) or FIGURES.search(text(pull)))
    ]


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
    rows = {row['n']: row for row in data['rows']}
    for number, row in rows.items():
        if number in pulls:
            before = row['s']
            update_state(row, pulls[number])
            # Authors often add their figures before merging.
            if row['s'] == 'merged' != before and 'm' not in row:
                queue(data, number, 'figures')
    for pull, listed in update_reverts(rows, pulls, data['checked']):
        queue(data, pull['number'], 'revert', of=listed)
    new = [pull['number'] for pull in candidates(data, rows, pulls)]
    # One whose title was waiting may have gained figures since.
    data['review'] = [item for item in data['review'] if item['why'] != 'title' or item['n'] not in new]
    for number in new:
        queue(data, number, 'new')
    # The word list misses some, so every other new title gets read too. `titles` is the last one passed on.
    for number, pull in sorted(pulls.items()):
        if number > data['titles'] and number not in rows and number not in new and by_person(pull):
            queue(data, number, 'title', title=pull['title'])
    data['titles'] = max([data['titles'], *pulls])
    # Once it's on the list, there's no need to remember it was suggested.
    data['suggested'] = [n for n in data['suggested'] if n not in rows] + new
    data['checked'] = now


def everything(path):
    found = []
    for page in range(1, 11):
        items = api(f'{path}?per_page=100&page={page}')
        found += items
        if len(items) < 100:
            break
    return found


def save_for_review(data, folder='review'):
    """Saves what's needed to judge each pull request, so the review doesn't need access to simorgh."""
    folder = pathlib.Path(folder)
    folder.mkdir(exist_ok=True)
    waiting = {item['n'] for item in data['review']}
    only_title = {item['n'] for item in data['review'] if item['why'] == 'title'}
    for old in folder.glob('*.json'):
        if int(old.stem) not in waiting:
            old.unlink()
    for number in sorted(waiting):
        pull = api(f'{SOURCE}/pulls/{number}')
        comments = everything(f'{SOURCE}/issues/{number}/comments') + everything(f'{SOURCE}/pulls/{number}/comments')
        details = {key: pull[key] for key in ('number', 'title', 'state', 'draft', 'created_at', 'closed_at', 'merged_at')}
        details['body'] = text(pull)
        details['comments'] = [c['body'] for c in comments if c['user'] and c['user']['type'] != 'Bot']
        details['files'] = [
            {'name': f['filename'], 'added': f['additions'], 'removed': f['deletions'], 'patch': '' if number in only_title else f.get('patch', '')[:4000]}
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
    update(data, pulls, now)
    print(f'{len(pulls)} checked. To review: {data["review"]}')
    if '--dry-run' in sys.argv:
        return
    save_for_review(data)
    with open(path, 'w') as file:
        file.write(dump(data))


if __name__ == '__main__':
    main()
