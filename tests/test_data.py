"""Checks data.json, so a mistake in an entry can't reach the page."""
import json
import pathlib
import re
import unittest

DATA = json.loads((pathlib.Path(__file__).parent.parent / 'data.json').read_text())
FIELDS = {'n', 'area', 't', 'note', 's', 'd', 'pr', 'draft'}
DATE = re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ')


class Data(unittest.TestCase):
    def test_rows(self):
        for row in DATA['rows']:
            with self.subTest(row['n']):
                self.assertLessEqual(FIELDS, set(row))
                self.assertLessEqual(set(row), FIELDS | {'m', 'reverted'})
                self.assertIs(type(row['n']), int)
                self.assertIn(row['area'], ('Page performance', 'Server performance', 'Developer experience'))
                self.assertIn(row['s'], ('merged', 'open', 'closed'))
                self.assertIs(type(row['draft']), bool)
                self.assertFalse(row['draft'] and row['s'] != 'open')
                self.assertRegex(row['d'], DATE)
                self.assertTrue(0 < len(row['t']) < 60)
                self.assertTrue(all(isinstance(row[key], str) for key in ('note', 'pr')))
                if 'reverted' in row:
                    self.assertEqual((row['s'], type(row['reverted'])), ('merged', int))

    def test_measurements(self):
        for row in DATA['rows']:
            if 'm' not in row:
                continue
            self.assertTrue(row['m'], row['n'])
            for m in row['m']:
                with self.subTest(row['n'], label=m['l']):
                    self.assertEqual(set(m), {'l', 'c', 'b', 'a', 'k', 'bl', 'al'})
                    self.assertIn(m['k'], ('size', 'time', 'count', 'mem', 'score'))
                    self.assertTrue(all(type(m[key]) in (int, float) and m[key] > 0 for key in 'ba'))
                    self.assertTrue(all(isinstance(m[key], str) and m[key] for key in ('l', 'bl', 'al')))

    def test_no_repeats(self):
        numbers = [row['n'] for row in DATA['rows']]
        self.assertEqual(len(numbers), len(set(numbers)))

    def test_review(self):
        for item in DATA['review']:
            self.assertIs(type(item['n']), int)
            self.assertIn(item['why'], ('new', 'figures', 'revert'))
        self.assertTrue(all(re.fullmatch('[0-9a-f]{12}', value) for value in DATA.get('seen', {}).values()))


if __name__ == '__main__':
    unittest.main()
