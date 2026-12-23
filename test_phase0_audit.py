"""Only fictional keys and event times. python -B -m unittest -v test_phase0_audit"""
import unittest

import pandas as pd

import phase0_audit as audit


class CleaningTests(unittest.TestCase):
    def setUp(self):
        audit.QUALITY.clear()

    def test_service_eligibility(self):
        data = pd.DataFrame(dict(status=["attended"]*5 + ["cancelled"],
                                 check_in_time=["08:00:00"]*4 + ["08:06:00", "08:00:00"],
                                 start_time=["08:05:00"]*6, end_time=["08:10:00"]*6,
                                 appointment_duration=[5, 0, 5.1, 5.11, 5, 5]))
        self.assertEqual(audit.service_mask(data).tolist(), [True,False,True,False,False,False])

    def test_clock(self):
        times = audit.parse_time(pd.Series(["6/21/2021  12:05AM","6/21/2021 12:05:20PM",
                                            "6/21/2021  1:05 PM","bad"]))
        self.assertEqual(times.dt.hour.iloc[:3].tolist(), [0,12,13])
        self.assertEqual(times.iloc[1].second, 20)
        self.assertTrue(pd.isna(times.iloc[3]))

    def test_decomposition(self):
        t = pd.DataFrame([pd.Timestamp("2020-01-01") + pd.to_timedelta(
            [0,2,7,11,14,20,22,40,58],unit="min")])
        d = audit.times(t)
        self.assertEqual(d.iloc[0].tolist(), [2,5,4,3,6,2,18,18,58])
        self.assertEqual(d.drop(columns="total").sum(axis=1).iloc[0], d.total.iloc[0])

    def test_stepwise_masks(self):
        # two shared trajectories, exact duplicate, zero service, backward, missing,
        # implausibly long, crossing midnight and one independent realistic record
        t = pd.DataFrame([pd.date_range("2020-01-01",periods=9,freq="min")
                          + pd.Timedelta(minutes=i) for i in [0,0,0,3,4,5,6,7,8]])
        t.iloc[3,2] = t.iloc[3,1]
        t.iloc[4,6] = t.iloc[4,5] - pd.Timedelta(minutes=1)
        t.iloc[5,2] = pd.NaT
        t.iloc[6,8] += pd.Timedelta(hours=7)
        t.iloc[7,8] += pd.Timedelta(days=1)
        raw = t.copy()
        raw.insert(0,"key",list("abbcdefgh"))
        masks = audit.rfid_masks(raw,t,audit.times(t))
        self.assertEqual(masks["A"].sum(),9)
        self.assertEqual(t.index[masks["B"]].tolist(),[0,1,3,8])
        self.assertEqual(t.index[masks["C"]].tolist(),[8])

    def test_repeated_keys_never_promoted(self):
        a = pd.Series([1,"1","b","c","c","d","d","e",None])
        b = pd.Series([1,"b","b","c","d","d","e",None])
        common, single, stable = audit.strict_candidates(a,b)
        self.assertEqual(len(common),5)
        self.assertEqual(set(single),{1,"e"})
        self.assertEqual(list(stable),["e"])
        counts = {metric:v for _,sample,metric,v,_ in audit.QUALITY if sample=="A.raw"}
        self.assertEqual([counts[k] for k in ["1:1","1:N","N:1","N:N"]],[2,1,1,1])

    def test_invalid_timestamp_never_in_basic(self):
        t = pd.DataFrame([pd.date_range("2020-01-01",periods=9,freq="min")])
        t.iloc[0,4] = pd.NaT
        raw = t.copy()
        raw.insert(0,"key",["sample"])
        masks = audit.rfid_masks(raw,t,audit.times(t))
        self.assertFalse(masks["B"].any())


class StageMetricTests(unittest.TestCase):
    def test_means_not_individual_ratios(self):
        frame = pd.DataFrame({"doctor_wait":[0, 6], "doctor_service":[1, 3]})
        self.assertEqual(audit.stage_metrics(frame, "doctor"), (3, 2, 1.5, .6))

    def test_zero_service_and_zero_total(self):
        frame = pd.DataFrame({"vitals_wait":[2, 0], "vitals_service":[0, 0]})
        _, _, ratio, share = audit.stage_metrics(frame, "vitals")
        self.assertTrue(pd.isna(ratio))
        self.assertEqual(share, 1)
        self.assertTrue(pd.isna(audit.stage_metrics(frame.iloc[1:], "vitals")[3]))

    def test_invalid_pairs_rejected(self):
        for invalid in (float("nan"), -1):
            frame = pd.DataFrame({"registration_wait":[3, invalid], "registration_service":[4, 3]})
            with self.assertRaises(ValueError):
                audit.stage_metrics(frame, "registration")


if __name__ == "__main__":
    unittest.main()
