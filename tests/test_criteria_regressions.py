import unittest
from app.core.criteria_engine import evaluate
class CriteriaRegressions(unittest.TestCase):
    def test_range_and_failure(self):
        rule={'type':'range','minimum':4.0,'maximum':4.4,'inclusive':True}
        self.assertEqual(evaluate(4.2,rule),'PASS')
        self.assertEqual(evaluate(4.5,rule),'FAIL')
        self.assertEqual(evaluate(float('nan'),rule),'ERROR')
    def test_missing_is_not_pass(self):
        self.assertEqual(evaluate(4.2,None),'N/A')
if __name__=='__main__':unittest.main()
