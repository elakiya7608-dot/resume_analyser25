import unittest

from keywords import get_keywords
from scorer import extract_keywords, calculate_score


class TestResumeAnalyzer(unittest.TestCase):

    def test_get_keywords(self):
        keywords = get_keywords()

        self.assertIsInstance(keywords, list)
        self.assertGreater(len(keywords), 0)
        self.assertIn("Python", keywords)

    def test_extract_keywords(self):
        resume = """
        Python AI SQL TensorFlow Machine Learning
        """

        keywords = get_keywords()

        matched, missing = extract_keywords(resume, keywords)

        self.assertIn("Python", matched)
        self.assertIn("AI", matched)
        self.assertIn("SQL", matched)

    def test_calculate_score(self):
        matched = ["Python", "AI", "SQL"]

        total = get_keywords()

        score = calculate_score(matched, total)

        expected = round((3 / len(total)) * 100, 2)

        self.assertEqual(score, expected)


if __name__ == "__main__":
    unittest.main()