import math
import unittest
from review_triage import route

class TestReviewPolicy(unittest.TestCase):
    def test_safety_boundary(self):
        self.assertEqual(route(.5, 1)[0], 'urgent')
    def test_borderline_boundary(self):
        self.assertEqual(route(.4, 1)[0], 'priority_review')
    def test_low_coverage(self):
        self.assertEqual(route(.1, .49)[0], 'priority_review')
    def test_routine_boundary(self):
        self.assertEqual(route(.3999, .5)[0], 'routine_review')
    def test_multiple_reasons(self):
        self.assertEqual(route(.45, .1)[1], 'borderline_score;low_vocabulary_coverage')
    def test_invalid(self):
        for score, cov in [(math.nan, 0),(.5, math.inf),(-.1,.1),(.1,1.1)]:
            with self.assertRaises(ValueError):
                route(score,cov)

if __name__ == '__main__':
    unittest.main(verbosity=2)
