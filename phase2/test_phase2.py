"""Run with python -B -m unittest -v phase2.test_phase2."""
import unittest
from dataclasses import replace
import numpy as np
import pandas as pd
from . import experiments as ex
from .simulator import Patient, Shift, Rules, from_counts, run, ROLES
from .policies import late

R0 = from_counts((1,1,1))


def person(i,t=0,doctor=10,ret=False,miss=(),times=None,booked=0):
    return Patient(i,t,booked,times if times is not None else (0,0,0,0,doctor),ret,miss)


def starts(r):
    return [e["sim_id"] for e in r.events if e["event"]=="start" and e["role"]=="doctor"]


class Deterministic(unittest.TestCase):
    def test_one(self):
        d = run([person(1,times=(1,2,3,4,5))],R0)
        np.testing.assert_equal(d.clocks[0],[0,0,1,3,3,6,10,10,15])
        self.assertEqual(d.system_area,15)

    def test_two_and_time_weighting(self):
        d = run([person(1),person(2,3)],R0)
        self.assertEqual(d.waits()[1,2],7)
        self.assertAlmostEqual(d.half_hours()[2,0,0],7/30)
        self.assertEqual(d.queue_max[2],1)

    def test_ties_and_zero(self):
        d = run([person(i,doctor=0) for i in (3,1,2)],R0,trace=True)
        self.assertEqual(starts(d),[1,2,3])
        self.assertEqual(d.clocks.sum(),0)
        self.assertEqual(d.queue_max,[0,0,0])

    def test_late_break(self):
        shifts = R0[:2]+[Shift("dr","doctor",0,600,((240,300),),True)]
        d = run([person(1,235,20),person(2,241)],shifts)
        self.assertEqual(d.staff[-1]["actual_breaks"],((255,315),))
        self.assertEqual(d.staff[-1]["delayed"],15)
        self.assertEqual(d.clocks[1,7],315)
        self.assertEqual(d.staff[-1]["scheduled"],540)

    def test_end_break_lost_minutes(self):
        shifts=R0[:2]+[Shift("dr","doctor",0,600,((570,600),),True)]
        d=run([person(1,560,30),person(2,575)],shifts)
        self.assertEqual(d.staff[-1]["lost_rest"],20)
        self.assertEqual(d.staff[-1]["overtime"],30)
        self.assertEqual(d.clocks[1,7],600)

    def test_clear_and_downstream(self):
        r=run([person(1,599,times=(10,1,5,1,10)),person(2,602)],R0)
        # The second visitor has zero transfers and reaches the doctor before the first.
        self.assertEqual(r.clocks[1,7],609)
        self.assertEqual(r.clocks[0,7],619)
        self.assertEqual(r.clocks[0,8],629)
        self.assertEqual(r.staff[-1]["extension"],29)
        self.assertEqual(r.staff[1]["extension"],15)
        self.assertEqual(r.staff[0]["extension"],9)

    def test_after_hours(self):
        d = run([person(1,-15),person(2,610,booked=None),person(3,611,booked=585)],R0)
        self.assertEqual(d.waits()[0,0],15)
        self.assertEqual(d.reasons,{2:"closed_unbooked"})
        self.assertEqual(d.clocks[2,8],621)
        self.assertTrue(np.isfinite(d.half_hours()).all())

    def test_step_down(self):
        schedule=from_counts([1,1,[2]+[1]*19])
        r=run([person(1,25,40),person(2,26,12),person(3,31)],schedule)
        self.assertEqual(r.clocks[1,8],38)
        self.assertEqual(r.clocks[2,7],65)
        self.assertEqual(r.staff[-1]["overtime"],8)

    def test_release_exactly_at_shift_end(self):
        r=run([person(1,15,30),person(2,20,10),person(3,30)],
              from_counts([1,1,[2]+[1]*19]))
        self.assertEqual(r.clocks[2,7],45)

    def test_upstream_delay_does_not_create_personal_lateness(self):
        a=person(1,0,times=(25,0,20,0,5))
        r=run([a,person(2,1,times=(2,0,2,0,1))],R0,"Q1")
        self.assertFalse(late(a,Rules()))
        self.assertEqual(r.waits()[1].tolist(),[24,18,3])
        self.assertEqual(ex.classify([a,r.people[1]],r)[:,6].tolist(),[True,True])

    def test_all_temporary_zero(self):
        r=run([person(1,2)],from_counts([[0,0]+[1]*18]*3))
        self.assertEqual(r.clocks[0,1],60)
        with self.assertRaises(ValueError):
            run([person(1)],from_counts([1,0,1]))

    def test_cross_break_queue(self):
        s=[Shift(role,role,0,600,((30,60),),True) for role in ROLES]
        r=run([person(1,30),person(2,31)],s)
        np.testing.assert_equal(r.clocks[:,7],[60,70])

    def test_early_and_appointment_priority(self):
        p=[person(1,0,booked=80),person(2,1,booked=5)]
        d=run(p,R0,"Q1",trace=True)
        self.assertEqual(starts(d),[2,1])
        self.assertEqual(d.clocks[0,7],65)
        self.assertEqual(d.queue_area[2],65)

    def test_wrr(self):
        p=[person(i,ret=i>=5) for i in range(1,7)]
        r=run(p,R0,"Q2",trace=True)
        self.assertEqual(starts(r),[1,2,5,3,4,6])

    def test_k_position(self):
        p=[person(1,miss=(True,)),*[person(i) for i in range(2,7)]]
        rules=Rules(delay=5,k=2)
        baseline=run(p,R0,"Q2",rules,True)
        r=run(p,R0,"Q3",rules,True)
        self.assertEqual(starts(baseline),[2,3,4,5,6,1])
        self.assertEqual(starts(r),[2,3,4,1,5,6])
        self.assertEqual([e["minute"] for e in r.events if e["event"]=="recheck"],[5])
        self.assertEqual(r.queue_area[2],r.waits()[:,2].sum())

    def test_cap_calls(self):
        r=run([person(1,miss=(True,True,True))],R0,"Q3")
        self.assertEqual(r.calls[0],3)
        self.assertEqual(r.clocks[0,7],20)

    def test_protection(self):
        p=[person(1,ret=True),person(2),person(3)]
        # Build a waiting pool before the first call. Protection activates at the second call.
        schedule=R0[:2]+[Shift("d","doctor",30,600,(),True)]
        rules=Rules(protection=38)
        self.assertEqual(starts(run(p,schedule,"Q3",rules,True)),[2,3,1])
        self.assertEqual(starts(run(p,schedule,"Q4",rules,True)),[2,1,3])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            person(9,doctor=-1)
        with self.assertRaises(ValueError):
            run([person(1),person(1)],R0)
        with self.assertRaises(ValueError):
            run([],R0+[R0[0]])

    def test_reproduce(self):
        p = [person(1,miss=(True,)),person(2,3)]
        a,b = (run(p,R0,"Q3",trace=True) for _ in range(2))
        self.assertEqual(a.events,b.events)
        np.testing.assert_equal(a.clocks,b.clocks)


class Inputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if ex.PARAM is not None:
            cls.sample,cls.rosters=ex.calendars()

    @unittest.skipUnless(ex.PARAM is not None,"Requires private Phase 1 calibration and source calendar")
    def test_historical_replay(self):
        for roster in self.rosters:
            a = ex.cohort(roster,3,"A")
            np.testing.assert_equal([p.arrival for p in a],roster[4][np.isfinite(roster[4])])

    @unittest.skipUnless(ex.PARAM is not None,"Requires private Phase 1 calibration and source calendar")
    def test_coupling(self):
        a = self.rosters[0]
        d0,d1,d2,d3 = [ex.cohort(a,2,scenario=d) for d in ex.CFG["scenarios"]]
        self.assertEqual(d1[:len(d0)],d0)
        self.assertEqual(d2[:len(d1)],d1)
        self.assertEqual([replace(p,arrival=q.arrival) for p,q in zip(d3,d0)],list(d0))
        for mode in ex.MODES:
            ps=ex.cohort(a,2,mode=mode)
            self.assertEqual(ps,ex.cohort(a,2,mode=mode))
            self.assertEqual([replace(p,times=q.times) for p,q in zip(ps,d0)],list(d0))
        self.assertEqual(len(set(p.pid for p in d2)),len(d2))

    @unittest.skipUnless(ex.PARAM is not None,"Requires private Phase 1 calibration and source calendar")
    def test_mixture(self):
        for mode in ex.MODES:
            x=ex.durations(101,0,50000,mode)
            self.assertTrue((x>=0).all())
            m=ex.PARAM["samples"]["C" if mode=="C" else "B"]["marginals"]
            for i,k in enumerate(ex.ORDER):
                self.assertAlmostEqual((x[:,i]==0).mean(),m[k]["Gamma"]["p_zero"],delta=.009)
        a=ex.durations(101,0,50000,"B")
        marginal=ex.durations(101,0,50000,"independent")
        self.assertGreater(ex.stats.spearmanr(a[:,1],a[:,3]).statistic,.3)
        self.assertLess(abs(ex.stats.spearmanr(marginal[:,1],marginal[:,3]).statistic),.03)

    def test_quantile_resampling(self):
        arrays=[np.array([0.,1.,3.]),np.array([2.]),np.array([2.,10.])]
        weights=ex.resample_dates(3)[:50]
        actual=ex.quantile_by_date(arrays,weights)
        expected=[np.quantile(np.concatenate([np.repeat(x,n) for x,n in zip(arrays,w)]),.95) for w in weights]
        np.testing.assert_allclose(actual,expected)

    def test_reference(self):
        self.assertAlmostEqual(ex.erlang(1,.75,1)["mean_wait"],3)
        self.assertAlmostEqual(ex.erlang(3,2.25,1)["p_wait"],.567757009,places=7)


@unittest.skipUnless((ex.OUT/"kpi.csv").exists(),"Run full experiment before auditing outputs")
class ExperimentTests(unittest.TestCase):
    def test_volume_and_crn(self):
        k = pd.read_csv(ex.OUT/"kpi.csv")
        main = k[k.group=="all"]
        self.assertTrue((main.arrived==main.completed+main.unfinished).all())
        self.assertTrue((main.unfinished==0).all())
        cap = main[main.family=="capacity"]
        self.assertEqual(len(cap),24)
        for _,g in cap.groupby("case"):
            self.assertEqual(g.n.nunique(),1)
            self.assertEqual(g.total_service_mean.nunique(),1)
            self.assertEqual(g.total_transfer_mean.nunique(),1)
        self.assertEqual(main[main.family=="policy"].missed_people.nunique(),1)
        self.assertEqual(main[main.family=="policy"].missed_calls.nunique(),1)
        self.assertEqual(main[main.family=="input"].n.nunique(),1)
        self.assertTrue(np.allclose(main.lead_mean,main.total_wait_mean+main.total_service_mean+
                                    main.total_transfer_mean))

    def test_staff_balance(self):
        f = pd.read_csv(ex.OUT/"staff.csv")
        self.assertTrue(np.allclose(f.actual,f.scheduled+f.overtime))
        self.assertTrue(np.allclose(f.actual,f.busy+f.idle))
        self.assertTrue(f.open_util.between(0,1).all() and f.all_util.between(0,1).all())
        self.assertTrue(pd.read_csv(ex.OUT/"theory.csv").passed.all())

    def test_trace_reconstruction(self):
        events = pd.read_csv(ex.OUT/"example_events.csv")
        for _,g in events.groupby(["example","sim_id"]):
            self.assertTrue(g.minute.is_monotonic_increasing)
            self.assertEqual(g[g.event=="start"].role.tolist(),list(ROLES))
            self.assertEqual(g[g.event=="finish"].role.tolist(),list(ROLES))
            self.assertEqual(g.event.iloc[-1],"departure")
            self.assertEqual((g.event=="miss").sum(),(g.event=="recheck").sum())


if __name__=="__main__":
    unittest.main()
