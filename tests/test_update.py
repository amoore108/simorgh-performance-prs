import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
import update  # noqa: E402

THEN, NOW = '2027-01-01T00:00:00Z', '2027-01-02T00:00:00Z'


def pull(number, title='A change', body='', state='closed', merged=None, draft=False, kind='User'):
    return {'number': number, 'title': title, 'body': body, 'state': state, 'draft': draft, 'merged_at': merged,
            'closed_at': None if state == 'open' else merged or '2027-01-01T09:00:00Z',
            'created_at': '2026-12-20T00:00:00Z', 'user': {'type': kind}}


def row(number, state='merged', draft=False, **more):
    return {'n': number, 's': state, 'd': '2026-12-20T00:00:00Z', 'draft': draft, **more}


def run(rows, *pulls, suggested=()):
    data = {'checked': THEN, 'after': 100, 'titles': 100, 'suggested': list(suggested), 'review': [], 'rows': rows}
    update.update(data, {p['number']: p for p in pulls}, NOW)
    new = [i['n'] for i in data['review'] if i['why'] == 'new']
    return data, new, [(i['n'], i['of']) for i in data['review'] if i['why'] == 'revert']


class States(unittest.TestCase):
    def test_merged_closed_ready_and_reopened(self):
        data, _, _ = run(
            [row(1, 'open', True), row(2, 'open'), row(3, 'open', True), row(4, 'closed')],
            pull(1, merged='2027-01-01T10:00:00Z'), pull(2), pull(3, state='open'), pull(4, state='open'))
        self.assertEqual([(r['s'], r['draft'], r['d']) for r in data['rows']], [
            ('merged', False, '2027-01-01T10:00:00Z'), ('closed', False, '2027-01-01T09:00:00Z'),
            ('open', False, '2026-12-20T00:00:00Z'), ('open', False, '2026-12-20T00:00:00Z')])
        self.assertEqual(data['checked'], NOW)


class Reverts(unittest.TestCase):
    def test_revert_button(self):
        data, _, unsure = run([row(1)], pull(50, 'Revert "A"', 'Reverts bbc/simorgh#1', merged='2027-01-01T10:00:00Z'))
        self.assertEqual(data['rows'][0]['reverted'], 50)
        self.assertEqual(unsure, [])

    def test_restored(self):
        data, _, _ = run([row(1, reverted=50)], pull(51, body='Reverts bbc/simorgh#50', merged='2027-01-01T10:00:00Z'))
        self.assertNotIn('reverted', data['rows'][0])

    def test_reverted_and_restored_the_same_day(self):
        data, _, _ = run([row(1)], pull(51, body='Reverts bbc/simorgh#50', merged='2027-01-01T11:00:00Z'),
                         pull(50, body='Reverts bbc/simorgh#1', merged='2027-01-01T10:00:00Z'))
        self.assertNotIn('reverted', data['rows'][0])

    def test_ignores_unmerged_and_old(self):
        data, _, _ = run([row(1)], pull(50, body='Reverts bbc/simorgh#1', state='open'),
                         pull(49, body='Reverts bbc/simorgh#1', merged='2026-12-01T10:00:00Z'))
        self.assertNotIn('reverted', data['rows'][0])

    def test_written_by_hand_is_left_to_a_person(self):
        data, _, unsure = run([row(1)], pull(50, 'WS-NA-revert-cache', merged='2027-01-01T10:00:00Z',
                                             body='Reverts changes in https://github.com/bbc/simorgh/pull/1'))
        self.assertNotIn('reverted', data['rows'][0])
        self.assertEqual(unsure, [(50, [1])])


class Candidates(unittest.TestCase):
    def test_finds_by_title_or_figures(self):
        _, new, _ = run([], pull(101, 'Cache the menu'), pull(102, body='Build went from 90s to 40s'),
                        pull(103, 'Fix a typo'), pull(104, 'Remove Optimizely'), pull(105, 'Tidy', '<!-- LCP 5 -->'))
        self.assertEqual(new, [101, 102])

    def test_skips_bots_listed_suggested_and_old(self):
        data, new, _ = run([row(101)], pull(99, 'Cache'), pull(101, 'Cache'), pull(102, 'Cache'),
                           pull(103, 'Bump lru-cache', kind='Bot'), pull(104, 'Cache'), suggested=[101, 102])
        self.assertEqual(new, [104])
        self.assertEqual(data['suggested'], [102, 104])

    def test_merged_without_figures_is_read_again_once(self):
        merged = '2027-01-01T10:00:00Z'
        data, _, _ = run([row(1, 'open'), row(2, 'open', m=[{}]), row(3)],
                         pull(1, merged=merged), pull(2, merged=merged), pull(3, merged=merged))
        self.assertEqual(data['review'], [{'n': 1, 'why': 'figures'}])
        update.update(data, {1: pull(1, merged=merged)}, NOW)
        self.assertEqual(len(data['review']), 1)


class Titles(unittest.TestCase):
    def test_passes_on_every_other_new_title_once(self):
        data, new, _ = run([row(104)], pull(99, 'Old'), pull(101, 'Smaller tidy'), pull(102, 'Tidy up'),
                           pull(103, 'Bump x', kind='Bot'), pull(104, 'Listed'))
        self.assertEqual(new, [101])
        self.assertEqual(data['review'][1:], [{'n': 102, 'why': 'title', 'title': 'Tidy up'}])
        self.assertEqual(data['titles'], 104)
        data['review'] = []
        update.update(data, {102: pull(102, 'Tidy up')}, NOW)
        self.assertEqual(data['review'], [])
        # Figures added later still get it read properly.
        update.update(data, {102: pull(102, 'Tidy up', 'Build went from 90s to 40s')}, NOW)
        self.assertEqual(data['review'], [{'n': 102, 'why': 'new'}])

    def test_figures_replace_a_waiting_title(self):
        data, _, _ = run([], pull(102, 'Tidy up'))
        update.update(data, {102: pull(102, 'Tidy up', 'Build went from 90s to 40s')}, NOW)
        self.assertEqual(data['review'], [{'n': 102, 'why': 'new'}])


class File(unittest.TestCase):
    def test_round_trip(self):
        text = (ROOT / 'data.json').read_text()
        self.assertEqual(update.dump(json.loads(text)), text)


if __name__ == '__main__':
    unittest.main()
