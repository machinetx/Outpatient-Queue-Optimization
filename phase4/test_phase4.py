"""Test synthetic paths only. No source identifiers are printed or saved."""
from dataclasses import replace
from pathlib import Path
import json
import sys
import unittest

import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from phase2.simulator import Patient
from phase4 import adapter as a, experiments as exp


def sample(t=0,duration=20,pid=1):
    return Patient(pid,t,min(t,585),(0,0,0,0,duration))


class Continuity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from demo import published_rosters
        cls.plans = published_rosters()
        if (a.prior.OUT/"validation_lock.txt").is_file():
            locked = a.frozen()
            a.ensure(cls.plans==locked,"Published rosters differ from local replay")
            cls.plans = locked
        cls.staff = cls.plans["B4"]
        cls.am,cls.mid,cls.pm = cls.staff[-3:]

    def test_lock_and_staff(self):
        for key,h in zip(a.PLANS,[20,18,14]):
            a.validate_staff(self.plans[key])
            self.assertEqual(a.coverage(self.plans[key])[2].sum()/2,h)

    def test_absent_cannot_work(self):
        with self.assertRaises(ValueError):
            a.validate_staff(self.staff,"D03")

    def test_zero_coverage(self):
        rows = exp.absence_table(self.plans)
        self.assertEqual(len(rows),11)
        self.assertEqual([r["zero_hours"] for r in rows if r["plan"]=="B4"],[2.5,2,1.5])
        self.assertEqual([r["absent"] for r in rows if r["lost_clearance"]],["D03"]*3)

    def test_triggers_need_consecutive_high(self):
        ticks = [a.Tick(i*15,n,0) for i,n in enumerate([3,1,3,3])]
        self.assertEqual(a.trigger(ticks,3,20),45)
        self.assertIsNone(a.trigger(ticks[:3],3,20))

    def test_age_inclusive_no_future_reads(self):
        def ticks():
            yield a.Tick(15,1,20)
            raise AssertionError("read beyond stopping time")
        self.assertEqual(a.trigger(ticks(),7,20),15)

    def test_sensor_uses_waiting_only(self):
        def line(t,kind):
            return dict(minute=t,role="doctor",event=kind)
        ticks = list(a.snapshots([line(0,"enter"),line(0,"start"),line(3,"enter"),line(16,"start")]))
        self.assertEqual(ticks[0],a.Tick(0,0,0))
        self.assertEqual(ticks[1],a.Tick(15,1,12))
        self.assertEqual(ticks[2].queue,0)

    def test_lag_and_rounding(self):
        call = a.reactive([a.Tick(45,1,21)],self.staff,None,[3,20],30)
        self.assertEqual((call.shift.start,call.shift.end),(90,330))
        self.assertFalse(call.shift.clears)
        with self.assertRaises(ValueError):
            a.reactive([a.Tick(30,1,21)],self.staff,None,[3,20],0)

    def test_last_legal_window(self):
        for now,success in [(330,True),(345,False)]:
            call = a.reactive([a.Tick(now,3,25)],self.staff,None,[3,20],30)
            self.assertEqual(call.shift is not None,success)
            if not success:
                self.assertEqual(call.reason,"too_late")

    def test_reserve_conflict(self):
        self.assertEqual(a.available(self.staff,"D04",0,30,240).reason,"reserve_unavailable")
        self.assertEqual(a.available(self.plans["B0"],None,0,30,240).reason,"reserve_unavailable")

    def test_no_clairvoyance(self):
        calls = []
        for last in (0,120):
            people = tuple(sample(0,50,i) for i in range(1,6))+(sample(100,last,6),)
            baseline = a.execute(people,self.staff)
            call = a.reactive(a.snapshots(baseline.events),self.staff,None,[3,20],30)
            calls.append(call)
            r = a.execute(people,self.staff+(call.shift,))
            a.prefix_check(baseline,r,call.shift.start)
        self.assertEqual(calls[0],calls[1])

    def test_no_free_closer(self):
        people = (sample(580),)
        upstream = a.execute(people,self.staff)
        r = a.execute(people,self.staff[:-1],upstream)
        self.assertEqual(len(r.reasons),1)
        self.assertTrue(np.isnan(r.clocks[0,7]))
        self.assertEqual(r.cutoff,600)
        p,h,d,_ = exp.measures(r,self.staff[:-1],a.Dispatch(),r)
        self.assertEqual(p[0,3],20)
        self.assertEqual(h[2,8],0)
        self.assertEqual(d[exp.DAY.index("observed_wait_failure")],1)

    def test_nonpreemptive_stop(self):
        people = (sample(539,100),sample(540,10,2))
        r = a.execute(people,self.staff[:-1],a.execute(people,self.staff))
        self.assertEqual(r.cutoff,639)
        self.assertEqual(len(r.reasons),1)
        h = a.paid_hours(r,self.staff[:-1])
        self.assertAlmostEqual(h[2,17],99/60)
        self.assertEqual(h[2,16],0)
        self.assertAlmostEqual(h[2,20],9.9)

    def test_past_close_transfer(self):
        people = (Patient(1,590,585,(10,10,10,5,15)),)
        r = a.execute(people,self.staff[:-1],a.execute(people,self.staff))
        h = a.paid_hours(r,self.staff[:-1])
        self.assertEqual(r.cutoff,625)
        np.testing.assert_allclose(h[:,8]*60,[10,10,0])
        np.testing.assert_allclose(h[:,7],h[:,0]+h[:,14])
        np.testing.assert_allclose(h[:,8],h[:,2]+h[:,5])

    def test_finite_replay_equivalence(self):
        staff = tuple(replace(s,clears=False) if s.role=="doctor" else s for s in self.staff)
        for seed in range(12):
            rng = np.random.default_rng(seed)
            people = tuple(Patient(i,i*15,i*15,tuple(rng.integers(0,10,5).tolist())) for i in range(35))
            control = a.execute(people,self.staff)
            r = a.finite_doctor(control,staff)
            np.testing.assert_allclose(control.clocks,r.clocks)
            self.assertFalse(r.reasons)

    def test_late_and_guard(self):
        no_closer = self.staff[:-1]
        self.assertIsNone(a.replacement(no_closer,self.pm,"Late").shift)
        backup = a.replacement(no_closer,self.pm,"Replace").shift
        guard = a.replacement(no_closer,self.pm,"Guard").shift
        self.assertFalse(backup.clears)
        self.assertTrue(guard.clears)
        self.assertEqual((guard.start,guard.end),(360,600))
        call = a.replacement(tuple(s for s in self.staff if s!=self.mid),self.mid,"Late")
        self.assertEqual(call.shift.breaks,((420,450),))
        self.assertEqual(call.shift.end,570)

    def test_irrevocable_payment(self):
        people = (sample(0,5),)
        extra = a.available(self.staff,None,0,60,240).shift
        s = self.staff+(extra,)
        h = a.paid_hours(a.execute(people,s),s,extra)
        self.assertEqual(h[2,18],4)
        self.assertEqual(h[2,19],72)

    @unittest.skipUnless((a.prior.OUT/"validation_lock.txt").is_file(),"Requires a local Phase 3 validation lock")
    def test_date_isolation(self):
        dates = exp.split_dates()
        self.assertEqual(dates.date.nunique(),80)
        self.assertFalse(set(dates.date)&set(pd.read_csv(exp.prior.OUT/"dates.csv").date))
        self.assertLess(dates[dates.split=="development"].date.max(),dates[dates.split=="validation"].date.min())

    @unittest.skipUnless((a.prior.OUT/"validation_lock.txt").is_file(),"Requires a local Phase 3 validation lock")
    def test_input_pairing(self):
        dates = exp.split_dates().tail(1).copy()
        dates.reps = 3
        g = exp.generate(dates,"validation")
        self.assertEqual(g,exp.generate(dates,"validation"))
        for p in g[0]:
            self.assertGreaterEqual(len(p["S1"]),len(p["S0"]))
            self.assertEqual(len(p["S0"]),len(p["S3"]))

    def test_delivery(self):
        lock = a.OUT/"validation_lock.txt"
        if not lock.exists():
            self.skipTest("Run validation to check frozen exports")
        path = a.OUT/"policy_lock.json"
        self.assertEqual(a.prior.digest(path),lock.read_text("utf8").split()[0])
        self.assertEqual(json.loads(path.read_text("utf8"))["hashes"],exp.hashes())
        x = pd.read_csv(a.OUT/"stress_summary.csv")
        self.assertEqual(len(x),45)
        self.assertTrue((x.arrivals==x.completed+x.unfinished).all())
        self.assertFalse((x.loc[x.unfinished>0,["point_pass","upper_pass"]]).any().any())
        b4 = x.query("plan=='B4'")
        base = b4.query("scene=='S0' and action=='A0'").iloc[0]
        guard = b4.query("action=='Guard'").iloc[0]
        for k in ["cost","mean","p95","gt30","completion"]:
            self.assertAlmostEqual(base[k],guard[k])
        self.assertEqual(b4.query("scene=='S3'").arrivals.unique().tolist(),[base.arrivals])


if __name__=="__main__":
    unittest.main()
