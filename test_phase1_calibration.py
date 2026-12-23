"""Small fixtures plus cross-checks of the delivered calibration files."""
from pathlib import Path
import json
import unittest

import numpy as np
import pandas as pd
from scipy import stats

import phase1_calibration as p

OUT = Path(__file__).resolve().parent / "phase1"


class CapacityTests(unittest.TestCase):
    def setUp(self):
        self.slots = pd.DataFrame({
            "slot_id":["a","b","c","d"],"appointment_date":["2020-01-02"]*4,
            "appointment_time":["08:00","08:15","08:30","08:45"],
            "is_available":[False,True,True,False]})
        self.a = pd.DataFrame({"slot_id":["a","a","b","d"],"appointment_date":["2020-01-02"]*4,
                "appointment_time":["08:00","08:00","08:15","08:45"],
                "scheduling_date":["2019-12-01","2019-12-20","2019-12-02","2019-12-03"],
                "status":["cancelled","attended","cancelled","did not attend"]})

    def test_cancelled_reused_and_empty_slots(self):
        t = p.slot_table(self.slots,self.a)
        self.assertEqual(t.records.sum(),4)
        self.assertEqual(t.ever_booked.sum(),3)
        self.assertEqual(t.occupied.sum(),2)
        self.assertEqual(t.attended.sum(),1)
        self.assertTrue(t.at["a","later_booking_date"])
        self.assertTrue(t.at["b","cancel_only"])
        self.assertEqual(t.at["c","records"],0)
        self.assertFalse(t.flag_mismatch.any())

    def test_collision_and_parallel_clock(self):
        self.a.loc[0,"status"]="attended"
        self.slots.loc[2,"appointment_time"]="08:00"
        t = p.slot_table(self.slots,self.a)
        self.assertTrue(t.at["a","multiple_active"])
        self.assertEqual(t.parallel_clock.sum(),2)

    def test_dangling_appointment_rejected(self):
        with self.assertRaises(ValueError):
            p.slot_table(self.slots.iloc[1:],self.a)


class StatisticalTests(unittest.TestCase):
    def test_top_includes_ties(self):
        self.assertEqual(p.tail_mask(np.array([1]*8+[3,3])).sum(),2)

    def test_whole_date_folds(self):
        dates = pd.to_datetime(["2019-01-01","2019-01-01","2019-01-02","2021-01-01"])
        seen = np.zeros(len(dates))
        for _,train,test in p.validation_splits(dates):
            self.assertFalse(set(dates[train]) & set(dates[test]))
            seen += test
        np.testing.assert_array_equal(seen,np.ones(4))

    def test_cluster_resampling(self):
        dates = ["2019-01-01","2019-01-01","2019-05-02","2021-01-01"]
        w = p.date_weights(dates,100,9)
        np.testing.assert_array_equal(w,p.date_weights(dates,100,9))
        np.testing.assert_array_equal(w[:,0],w[:,1])
        self.assertTrue((w[:,0]+w[:,2]==2).all())
        self.assertTrue((w[:,3]==1).all())
        self.assertGreater(np.std(w.sum(axis=1)),0)

    def test_mixed_models(self):
        fit = p.fit_models([0,0,1,2,5,8])
        for model,params in fit.items():
            cdf = p.grid_cdf(model,params)
            self.assertAlmostEqual(cdf[0],1/3)
            self.assertTrue((np.diff(cdf)>=-1e-12).all())
            self.assertLessEqual(cdf[-1],1+1e-12)
        self.assertAlmostEqual(fit["Exponential"]["scale"],4)
        self.assertAlmostEqual(p.grid_cdf("Empirical",fit["Empirical"])[2],4/6)

    def test_equal_day_vs_visit_weighting(self):
        common = dict(sample="B",metric="x",model="Empirical",ks_grid=.2,mae_cdf_sum=1,
                      pred_mean_capped=1,obs_mean_capped=1,p95_abs_error=1)
        row = p.aggregate_scores([dict(common,test_n=1,rps=1),dict(common,test_n=3,rps=3)]).iloc[0]
        self.assertEqual((row.day_rps,row.visit_rps),(2,2.5))


@unittest.skipUnless((OUT/"phase2_parameters.json").is_file(), "Requires local Phase 0 and 1 outputs")
class DeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads((OUT/"phase2_parameters.json").read_text("utf8"))

    def test_calendar_balance(self):
        d = pd.read_csv(OUT/"calendar_daily.csv")
        self.assertTrue((d.slots==d.available_flag+d.occupied).all())
        self.assertTrue((d.occupied==d.resolved+d.unknown+d.scheduled).all())
        self.assertTrue((d.records==d.cancelled+d.noncancelled).all())
        self.assertEqual(d.loc[d.historical,"attended"].sum(),85380)
        self.assertEqual(d.multiple_active.sum()+d.flag_mismatch.sum()+d.parallel_clock.sum(),0)
        cells = self.config["demand"]["cells"]
        self.assertEqual(sum(c["n"] for c in cells),d.loc[d.historical,"resolved"].sum())
        for c in cells:
            self.assertAlmostEqual(c["p_show"]*c["n"],sum(n for _,n in c["offset_seconds_counts"]))

    def test_json_round_trip(self):
        for s,expected in [("B",473),("C",376)]:
            config = self.config["samples"][s]
            joint = np.asarray(config["joint_values_and_frequency"])
            matrix = np.repeat(joint[:,:-1],joint[:,-1],axis=0)
            self.assertEqual(matrix.shape,(expected,5))
            orig = pd.read_csv(OUT.parent/"phase0/private"/f"RFID_{s}.csv")[p.INPUTS]
            self.assertEqual(self.config["columns"],p.INPUTS)
            np.testing.assert_allclose(stats.spearmanr(matrix).statistic,orig.corr(method="spearman"))
            for j,key in enumerate(p.INPUTS):
                self.assertEqual(p.counts(matrix[:,j]),config["marginals"][key]["Empirical"]["minute_counts"])

    def test_date_coverage_and_intervals(self):
        folds = pd.read_csv(OUT/"date_folds.csv")
        groups = folds.groupby(["sample","metric","model"])
        self.assertEqual(len(groups),40)
        for (s,_,_),g in groups:
            self.assertEqual(g.date.nunique(),29)
            self.assertEqual(g.test_n.sum(),self.config["samples"][s]["n"])
            self.assertTrue((g.train_n+g.test_n==g.test_n.sum()).all())
        ci = pd.read_csv(OUT/"cluster_intervals.csv")
        self.assertTrue((ci.lower95<=ci.upper95).all())
        self.assertTrue((ci.valid_draws>0).all())

    def test_time_conservation(self):
        flow = pd.read_csv(OUT/"flow.csv")
        for _,g in flow.groupby(["sample","year","group"]):
            means = g.set_index("metric")["mean"]
            self.assertAlmostEqual(means[p.STEPS].sum(),means.total,places=5)


if __name__=="__main__":
    unittest.main()
