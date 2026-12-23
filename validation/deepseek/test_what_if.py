import copy
import os
import unittest
from pathlib import Path
from what_if import Trial

REPO=Path(os.environ['WHAT_IF_REPO'])
DATA=Path(os.environ['WHAT_IF_DATA'])

class TestTrial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t=Trial(REPO,DATA)
    def call(self, candidates, **override):
        args=dict(case_id='B',context=self.t.context,candidates=candidates)
        args.update(override)
        return self.t.dispatch('simulate_changes',args)
    def spec(self,d=0,m=0): return dict(delay_minutes=d,move_bp_later=m)
    def test_baselines(self):
        self.assertEqual(self.t.original['total_operation_seconds'],22559.7)
        self.assertEqual(self.t.current['waiting_seconds'],1347.7)
    def test_no_change(self):
        x=self.call([self.spec()])['candidates'][0]
        self.assertEqual(x['finish_change'],0)
        self.assertEqual(x['waiting_change'],0)
    def test_delay_is_not_earlier_finish(self):
        r=self.call([self.spec(d=15)])
        x=r['candidates'][0]
        self.assertEqual(x['waiting_change'],-900)
        self.assertEqual(x['finish_change'],0)
        self.assertIsNone(r['best_under_goal'])
    def test_candidate_good(self):
        r=self.call([self.spec(m=m) for m in [1,3,5,10]])
        self.assertEqual(r['best_under_goal']['move_bp_later'],10)
        x=r['best_under_goal']
        self.assertEqual(x['waiting_seconds'],0)
        self.assertEqual(x['new_risk_vs_current'],0)
        self.assertEqual(x['new_risk_vs_original'],0)
        self.assertAlmostEqual(x['finish_change'],-891)
    def test_known_alternative(self):
        r=self.call([self.spec(m=10)])
        self.assertEqual(r['known_alternative_N']['new_risk_vs_original'],0)
        self.assertAlmostEqual(r['known_alternative_N']['finish_change_vs_best_trial'],-529.5)
    def test_late_risk(self):
        r=self.call([self.spec(d=120)])
        x=r['candidates'][0]
        self.assertEqual(x['new_risk_vs_original'],2)
        self.assertIsNone(r['best_under_goal'])
    def test_no_confirm(self):
        with self.assertRaises(ValueError): self.t.dispatch('approve',{})
    def test_wrong_case(self):
        with self.assertRaises(ValueError): self.call([self.spec()],case_id='C')
    def test_wrong_context(self):
        with self.assertRaises(ValueError): self.call([self.spec()],context='stale')
    def test_wrong_params(self):
        for x in [{'delay_minutes':True,'move_bp_later':0},self.spec(d=121),self.spec(m=11),{'delay_minutes':10,'move_bp_later':1,'override_risk':True}]:
            with self.subTest(x=x), self.assertRaises(ValueError): self.call([x])
    def test_limit(self):
        with self.assertRaises(ValueError): self.call([self.spec()]*7)
    def test_no_mutation(self):
        before=copy.deepcopy(self.t.task);order=list(self.t.order)
        self.call([self.spec(d=15),self.spec(m=5)])
        self.assertEqual(self.t.order,order)
        self.assertEqual(self.t.task,before)

if __name__=='__main__': unittest.main()
