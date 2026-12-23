"""Run with python -B -m unittest phase3.test_phase3."""
from dataclasses import replace
from itertools import combinations
from pathlib import Path
import json
import sys
import unittest
import numpy as np
import pandas as pd

if not __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from phase2.simulator import Shift, Patient, from_counts, Worker
from phase3 import experiments as exp
from phase3.shifts import (CFG,PRICE,ROLES,templates,legal,vector,eligible,pool,verify,coverage,
                           cost_parts,scheduled,Employee)
from phase3.optimizer import Planner,pareto,workload


class Scheduling(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.options = templates()
        cls.d = exp.ONE.copy()
        cls.d[2] = 2
        cls.b0 = Planner().solve(cls.d,"b0")

    def test_templates(self):
        self.assertEqual(len(self.options),len({(s.role,s.start,s.end,s.breaks) for s in self.options}))
        for s in self.options:
            self.assertTrue(legal(s))
            self.assertEqual(sum(vector(s))*30,s.end-s.start-sum(b-a for a,b in s.breaks))
            for a,b in s.breaks:
                self.assertEqual(sum(vector(s)[a//30:b//30]),0)

    def test_limits(self):
        shift = Shift("D","doctor",0,240)
        self.assertTrue(legal(shift))
        self.assertFalse(legal(replace(shift,end=210)))
        self.assertFalse(legal(replace(shift,end=540,breaks=((240,270),))))
        self.assertTrue(legal(replace(shift,end=510,breaks=((240,270),))))

    def test_pause(self):
        self.assertFalse(legal(Shift("D","doctor",0,360)))
        self.assertFalse(legal(Shift("D","doctor",0,420,((330,360),))))
        cfg = {**CFG,"break_minutes":60}
        self.assertTrue(all(legal(s,cfg) for s in templates(cfg)))
        self.assertTrue(legal(Shift("D","doctor",0,540,((240,300),)),cfg))

    def test_employee(self):
        e = Employee("D","doctor",("doctor",),((270,360),))
        self.assertFalse(eligible(e,Shift("X","doctor",0,300)))
        self.assertTrue(eligible(e,Shift("X","doctor",0,270)))
        self.assertFalse(eligible(replace(e,skills=()),Shift("X","doctor",0,270)))
        self.assertFalse(eligible(e,Shift("X","vitals",0,240)))

    def test_coverage(self):
        verify(self.b0,self.d,pool())
        np.testing.assert_array_equal(coverage(self.b0),self.d)
        with self.assertRaises(ValueError):
            verify(self.b0+(self.b0[0],),self.d,pool())

    def test_clearance(self):
        self.assertIsNone(Planner([replace(e,closer=False) for e in pool()]).solve(self.d,"none"))
        for r in ROLES:
            self.assertEqual(sum(w.clears and w.role==r for w in self.b0),1)

    def test_pool_and_limits(self):
        self.assertIsNone(Planner(pool()[:1]).solve(self.d,"no pool"))
        self.assertIsNone(Planner().solve(exp.ONE*3,"cap"))

    def test_enumeration(self):
        opts = [Shift(str(t),ROLES[0],*t) for t in [(0,300),(300,600),(0,240),(240,540),(360,600)]]
        feasible = [sum(sum(scheduled(s)) for s in part) for n in [1,2,3]
                    for part in combinations(opts,n) if (coverage(part)[0]>=1).all()]
        planner = Planner(options=opts)
        result = planner.solve_role(0,np.ones(20),"tiny",PRICE)
        self.assertEqual(min(feasible),sum(sum(scheduled(s)) for s in result))

    def test_determinism(self):
        self.assertEqual(self.b0,Planner().solve(self.d,"again"))

    @unittest.skipUnless((exp.ex.OUT/"dates.csv").is_file(),"Requires the local Phase 2 experiment panel")
    def test_crn(self):
        dates = exp.split_dates()
        patients = exp.inputs(dates,pilot=True)
        before = repr(patients)
        a = exp.evaluate(self.b0,patients)
        b = exp.evaluate(tuple(from_counts([1,1,1])),patients)
        self.assertEqual(before,repr(patients))
        np.testing.assert_allclose(a["hours"][:,:,8],b["hours"][:,:,8])
        self.assertIs(exp.simulator.Worker,Worker)

    def test_early_shift_overtime(self):
        roster = tuple(from_counts([1,1,1])[:2]+[Shift("E","doctor",0,240),
                                               Shift("L","doctor",240,600,(),True)])
        people = (Patient(1,0,0,(0,0,0,0,270)),)
        res = exp.evaluate(roster,[[people]])
        h = res["hours"][0]
        np.testing.assert_allclose(h[2,[2,5,6,8,12,13,14]],[4,.5,0,4.5,4.5,10.5,.5])
        self.assertEqual(cost_parts(roster,h)[2,1],3)
        np.testing.assert_allclose(h[:,2]+h[:,5],h[:,8])
        np.testing.assert_allclose(h[:,0]+h[:,14],h[:,7])

    def test_idle_clearance(self):
        people = (Patient(1,590,585,(10,30,10,20,10)),)
        s = tuple(from_counts([1,1,1]))
        h = exp.evaluate(s,[[people]])["hours"][0]
        self.assertAlmostEqual(h[2,6],1)
        self.assertAlmostEqual(h[2,5],1/6)
        c = cost_parts(s,h)
        self.assertAlmostEqual(c[2,4],47)
        np.testing.assert_allclose(c[:,:4].sum(1),c[:,4])

    def test_paid_lost_break(self):
        s = tuple(from_counts([1,1,1])[:2]+[Shift("E","doctor",0,360,((180,210),)),
                                          Shift("L","doctor",300,600,(),True)])
        x = exp.evaluate(s,[[(Patient(1,170,165,(0,0,0,0,180)),)]])
        h = x["staff"]["E"]
        self.assertAlmostEqual(h[10],20/60)
        self.assertAlmostEqual(h[5],20/60)
        self.assertAlmostEqual(h[4],10/60)

    def test_prices(self):
        self.assertEqual(scheduled(Shift("D","doctor",0,300),{**PRICE,"premium":.5,"fixed":3}),(20,10,3))

    @unittest.skipUnless((exp.ex.OUT/"dates.csv").is_file(),"Requires the local Phase 2 experiment panel")
    def test_isolation(self):
        x = exp.split_dates()
        self.assertEqual(x.date.nunique(),len(x))
        self.assertLess(x[x.split=="development"].date.max(),x[x.split=="validation"].date.min())
        self.assertFalse(set(x.date)&set(pd.read_csv(exp.ex.OUT/"dates.csv").date))
        self.assertTrue(x.equals(exp.split_dates()))

    def test_stops(self):
        self.assertTrue(exp.stop_reason(8))
        self.assertTrue(exp.stop_reason(2,duplicate=True))
        self.assertFalse(exp.stop_reason(2,no_gain=True,feasible=False))
        self.assertTrue(exp.stop_reason(2,no_gain=True,feasible=True))

    def test_pressure(self):
        z = np.zeros((4,3,20))
        z[3,2,4] = 50
        trial,_ = next(exp.neighbors(exp.ONE,z,False,range(3)))
        self.assertEqual(trial[2,4],2)
        self.assertTrue(np.all(trial[:2]==1))

    def test_workload(self):
        _,load = workload([[(Patient(1,20,15,(10,10,30,30,55)),)]])
        self.assertEqual(load["work"][2,3],55)
        self.assertEqual(load["work"].sum(),95)
        self.assertEqual(load["arrivals"].sum(),3)

    def test_frontier(self):
        np.testing.assert_equal(pareto([[1,2],[1,3],[2,1],[1,2]]),[True,False,True,True])

    def test_repeated_schedule(self):
        class Executor:
            def submit(self,fn,s):
                return s
        bank = exp.Bank(Executor())
        bank.submit(self.b0)
        bank.submit(exp.decode(exp.encode(self.b0)))
        self.assertEqual(len(bank.jobs),1)

    def test_quantiles(self):
        arrays = [np.array([0]),np.arange(10,21)]
        actual = exp.ex.quantile_by_date(arrays,np.array([[1,1],[2,0]]))
        np.testing.assert_allclose(actual,[np.quantile(np.concatenate(arrays),.95),0])

    def test_frozen_recommendation(self):
        path = exp.OUT/"freeze.json"
        if not path.exists():
            self.skipTest("Run development before frozen-roster check")
        frozen = json.loads(path.read_text("utf8"))
        s = exp.decode(frozen["rosters"]["Recommended"])
        self.assertEqual(Planner().solve(frozen["targets"]["Recommended"],"reproduce"),s)
        self.assertEqual(frozen["sources"],exp.hashes())

    def test_locked_validation(self):
        lock = exp.OUT/"validation_lock.txt"
        if not lock.exists():
            self.skipTest("Run validation before lock check")
        self.assertEqual(lock.read_text("utf8").split()[0],exp.digest(exp.OUT/"freeze.json"))
        x = pd.read_csv(exp.OUT/"validation_dates.csv")
        self.assertEqual(x.groupby("date").n.nunique().max(),1)
        totals = x.groupby("label").agg({"n":"sum","sum_wait":"sum","over30":"sum","daily_cost":"mean"})
        summary = pd.read_csv(exp.OUT/"baseline_comparison.csv").set_index("label").loc[totals.index]
        np.testing.assert_allclose(totals.sum_wait/totals.n,summary["mean"])
        np.testing.assert_allclose(totals.over30/totals.n,summary.sla)
        np.testing.assert_allclose(totals.daily_cost,summary.cost)
        staff = pd.read_csv(exp.OUT/"selected_roster.csv").groupby("label").expected_cost.sum()
        np.testing.assert_allclose(staff,summary.loc[staff.index,"cost"])

    def test_symmetric_short_support(self):
        base = Planner().solve(exp.ONE,"R0")
        for j,r in enumerate(ROLES):
            roster = base+(Shift(r[0].upper()+"03",r,120,360),)
            verify(roster,exp.ONE,pool())
            change = coverage(roster)-coverage(base)
            self.assertEqual(change.sum(),8)
            self.assertTrue(np.all(change[j,4:12]==1))


if __name__=="__main__":
    unittest.main()
