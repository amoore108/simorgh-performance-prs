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


def run(rows, *pulls):
    data = {'checked': THEN, 'last': 100, 'review': [], 'rows': rows}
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


class New(unittest.TestCase):
    def test_collects_each_new_one_once(self):
        data, new, _ = run([row(103)], pull(99), pull(101), pull(102, kind='Bot'), pull(103), pull(104))
        self.assertEqual(new, [101, 104])
        self.assertEqual(data['last'], 104)
        data['review'] = []
        update.update(data, {101: pull(101)}, NOW)
        self.assertEqual(data['review'], [])


class Figures(unittest.TestCase):
    def queued(self, data, found, *pulls):
        watched = update.update(data, {p['number']: p for p in pulls}, NOW)
        update.queue_changes(data, watched, found)
        queued, data['review'] = data['review'], []
        return queued

    def test_read_again_only_when_something_changes(self):
        data = {'checked': THEN, 'last': 100, 'review': [], 'seen': {'1': 'a', '2': 'b'},
                'rows': [row(1, 'open', m=[{}]), row(2, 'open'), row(3)]}
        both = pull(1, state='open'), pull(2, state='open'), pull(3)
        self.assertEqual(self.queued(data, {1: 'a', 2: 'b'}, *both), [])
        self.assertEqual(self.queued(data, {1: 'c', 2: 'b'}, *both), [{'n': 1, 'why': 'figures'}])
        self.assertEqual(self.queued(data, {1: 'c', 2: 'b'}, *both), [])

    def test_checked_one_last_time_when_merged_or_closed(self):
        data = {'checked': THEN, 'last': 100, 'review': [], 'seen': {'1': 'a', '2': 'b', '3': 'c'},
                'rows': [row(1, 'open'), row(2, 'open'), row(3, 'open')]}
        done = pull(1, merged='2027-01-01T10:00:00Z'), pull(2), pull(3, merged='2027-01-01T10:00:00Z')
        self.assertEqual([i['n'] for i in self.queued(data, {1: 'x', 2: 'y', 3: 'c'}, *done)], [1, 2])
        self.assertEqual(update.update(data, {p['number']: p for p in done}, NOW), set())

    def test_change_straight_after_being_added_is_noticed(self):
        data = {'checked': THEN, 'last': 100, 'review': [], 'rows': []}
        self.assertEqual(self.queued(data, {101: 'a'}, pull(101, state='open')), [{'n': 101, 'why': 'new'}])
        data['rows'].append(row(101, 'open'))
        self.assertEqual(self.queued(data, {101: 'b'}, pull(101, state='open')), [{'n': 101, 'why': 'figures'}])

    def test_benchmark_comments(self):
        def comment(login, kind, body):
            return {'user': {'login': login, 'type': kind}, 'body': body}
        marked = update.BENCHMARK + '\n# Benchmark results'
        self.assertTrue(update.worth_reading(comment('github-actions[bot]', 'Bot', marked)))
        self.assertTrue(update.worth_reading(comment('someone', 'User', 'Hello')))
        self.assertFalse(update.worth_reading(comment('github-actions[bot]', 'Bot', 'Coverage')))
        self.assertFalse(update.worth_reading(comment('other[bot]', 'Bot', marked)))

    def test_rerun_with_the_same_results_is_not_a_change(self):
        def results(time, commit):
            body = f'12.4 → {time} ms\n\nMeasured at {commit * 40} in [this workflow run](https://x/{commit}). To re-run'
            return update.fingerprint('', [{'body': body}])
        self.assertEqual(results(11.2, 'a'), results(11.2, 'b'))
        self.assertNotEqual(results(11.2, 'a'), results(10.9, 'a'))


class File(unittest.TestCase):
    def test_round_trip(self):
        text = (ROOT / 'data.json').read_text()
        self.assertEqual(update.dump(json.loads(text)), text)


if __name__ == '__main__':
    unittest.main()
