"""Unit and analytical tests for infinite-server offered load estimation.

Run with:
    python -B -m unittest queueing_analysis.test_infinite_server
"""
from pathlib import Path
import sys
import unittest
import numpy as np

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from phase2.simulator import Patient
from phase3.optimizer import workload as phase3_workload
from queueing_analysis.infinite_server import (
    ROOT,
    uncongested_intervals,
    offered_load,
    pointwise_occupancy,
    mm_inf_analytic,
    mm_inf_interval_analytic,
    md_inf_analytic,
    md_inf_interval_analytic,
    verify_analytical,
    build_dates,
)


class TestInfiniteServerSmallSamples(unittest.TestCase):
    """Hand-crafted deterministic small-sample verifications."""

    def test_single_patient_single_interval(self):
        p = Patient(1, 5.0, 10.0, (10.0, 5.0, 10.0, 10.0, 15.0))
        _, info = offered_load([[(p,)]], grid_step=1.0)
        self.assertAlmostEqual(info["work_minutes"][0, 0], 10.0)
        self.assertAlmostEqual(info["m_interval"][0, 0], 10.0 / 30.0)
        self.assertAlmostEqual(info["work_minutes"][0, 1:].sum(), 0.0)
        self.assertAlmostEqual(info["work_minutes"][1, 0], 10.0)
        self.assertAlmostEqual(info["work_minutes"][1, 1:].sum(), 0.0)
        self.assertAlmostEqual(info["work_minutes"][2, 1], 15.0)
        self.assertAlmostEqual(info["m_interval"][2, 1], 0.5)
        self.assertAlmostEqual(info["postclose_work"].sum(), 0.0)
        self.assertLess(info["conservation_max_error"], 1e-12)

    def test_single_patient_multi_interval_vs_phase3(self):
        p = Patient(1, 20.0, 15.0, (10.0, 10.0, 30.0, 30.0, 55.0))
        _, is_info = offered_load([[(p,)]])
        _, p3_info = phase3_workload([[(p,)]])

        self.assertAlmostEqual(p3_info["work"][2, 3], 55.0)
        self.assertAlmostEqual(p3_info["work"][2, 4], 0.0)
        self.assertAlmostEqual(p3_info["work"][2, 5], 0.0)

        self.assertAlmostEqual(is_info["work_minutes"][0, 0], 10.0)
        self.assertAlmostEqual(is_info["work_minutes"][1, 1], 20.0)
        self.assertAlmostEqual(is_info["work_minutes"][1, 2], 10.0)
        self.assertAlmostEqual(is_info["work_minutes"][2, 3], 20.0)
        self.assertAlmostEqual(is_info["work_minutes"][2, 4], 30.0)
        self.assertAlmostEqual(is_info["work_minutes"][2, 5], 5.0)
        self.assertAlmostEqual(is_info["work_minutes"][2].sum(), 55.0)
        self.assertLess(is_info["conservation_max_error"], 1e-12)

    def test_two_concurrent_patients(self):
        p1 = Patient(1, 10.0, 10.0, (0.0, 0.0, 0.0, 0.0, 15.0))
        p2 = Patient(2, 15.0, 15.0, (0.0, 0.0, 0.0, 0.0, 20.0))
        _, info = offered_load([[(p1, p2)]], grid_step=1.0)
        self.assertAlmostEqual(info["work_minutes"][2, 0], 30.0)
        self.assertAlmostEqual(info["m_interval"][2, 0], 1.0)
        self.assertAlmostEqual(info["work_minutes"][2, 1], 5.0)
        self.assertAlmostEqual(info["m_interval"][2, 1], 5.0 / 30.0)
        m_doc = info["m_pointwise"][2]
        self.assertAlmostEqual(m_doc[12], 1.0)
        self.assertAlmostEqual(m_doc[20], 2.0)
        self.assertAlmostEqual(m_doc[25], 1.0)
        self.assertAlmostEqual(m_doc[34], 1.0)
        self.assertAlmostEqual(m_doc[35], 0.0)

    def test_zero_service_duration(self):
        p = Patient(1, 12.0, 15.0, (0.0, 8.0, 20.0, 5.0, 0.0))
        iv = uncongested_intervals([p])
        np.testing.assert_allclose(iv[0, 0], [12.0, 12.0])
        np.testing.assert_allclose(iv[0, 1], [20.0, 40.0])
        np.testing.assert_allclose(iv[0, 2], [45.0, 45.0])
        _, info = offered_load([[(p,)]], grid_step=1.0)
        self.assertAlmostEqual(info["work_minutes"][0].sum(), 0.0)
        self.assertAlmostEqual(info["m_pointwise"][0].max(), 0.0)
        self.assertAlmostEqual(info["work_minutes"][1, 0], 10.0)
        self.assertAlmostEqual(info["work_minutes"][1, 1], 10.0)
        self.assertAlmostEqual(info["work_minutes"][2].sum(), 0.0)
        self.assertAlmostEqual(info["m_pointwise"][2].max(), 0.0)

    def test_crossing_closing_time_and_postclose_arrival(self):
        p1 = Patient(1, 570.0, 570.0, (5.0, 5.0, 5.0, 0.0, 40.0))
        p2 = Patient(2, 590.0, 585.0, (10.0, 5.0, 5.0, 0.0, 20.0))
        _, info = offered_load([[(p1, p2)]])
        self.assertAlmostEqual(info["work_minutes"][2, 19], 15.0)
        self.assertAlmostEqual(info["postclose_work"][2], 45.0)
        self.assertAlmostEqual(info["total_service"][2], 60.0)
        self.assertAlmostEqual(info["work_minutes"][2].sum() + info["postclose_work"][2], 60.0)
        self.assertAlmostEqual(info["postclose_arrivals"][2], 1.0)
        self.assertLess(info["conservation_max_error"], 1e-12)

    def test_preopening_arrival_and_three_node_propagation(self):
        p = Patient(1, -20.0, 0.0, (6.0, 4.0, 12.0, 8.0, 25.0))
        iv = uncongested_intervals([p], clinic_open=0.0)
        np.testing.assert_allclose(iv[0, 0], [0.0, 6.0])
        np.testing.assert_allclose(iv[0, 1], [10.0, 22.0])
        np.testing.assert_allclose(iv[0, 2], [30.0, 55.0])
        _, info = offered_load([[(p,)]])
        self.assertAlmostEqual(info["preopen_work"].sum(), 0.0)
        self.assertAlmostEqual(info["work_minutes"][0, 0], 6.0)
        self.assertAlmostEqual(info["work_minutes"][1, 0], 12.0)
        self.assertAlmostEqual(info["work_minutes"][2, 1], 25.0)

    def test_time_unit_consistency_and_capacity_rule(self):
        p1 = Patient(1, 0.0, 0.0, (0.0, 0.0, 0.0, 0.0, 30.0))
        p2 = Patient(2, 0.0, 0.0, (0.0, 0.0, 0.0, 0.0, 30.0))
        d, info = offered_load([[(p1, p2)]], targets=[0.85, 0.85, 0.85], role_limits=[2, 2, 4])
        self.assertAlmostEqual(info["work_minutes"][2, 0], 60.0)
        self.assertAlmostEqual(info["m_interval"][2, 0], 2.0)
        self.assertEqual(d[2, 0], 3)
        fine_grid = np.linspace(0.0, 30.0, 3001)[:-1]
        nt = pointwise_occupancy(np.array([0.0, 0.0]), np.array([30.0, 30.0]), fine_grid)
        self.assertAlmostEqual(float(nt.mean()), info["m_interval"][2, 0], places=6)


class TestAnalyticalModels(unittest.TestCase):
    """M/M/inf, M/D/inf, and workload conservation verifications."""

    def test_closed_form_identities(self):
        self.assertAlmostEqual(float(mm_inf_analytic(0.0, 0.2, 0.05)), 0.0)
        self.assertAlmostEqual(float(mm_inf_analytic(1e6, 0.2, 0.05)), 4.0)
        t_quad = np.linspace(30.0, 60.0, 10001)
        num_avg = np.trapezoid(mm_inf_analytic(t_quad, 0.2, 0.05), t_quad) / 30.0
        self.assertAlmostEqual(mm_inf_interval_analytic(30.0, 60.0, 0.2, 0.05), num_avg, places=6)

        self.assertAlmostEqual(float(md_inf_analytic(20.0, 0.1, 45.0)), 2.0)
        self.assertAlmostEqual(float(md_inf_analytic(60.0, 0.1, 45.0)), 4.5)
        num_md = np.trapezoid(md_inf_analytic(t_quad, 0.1, 45.0), t_quad) / 30.0
        self.assertAlmostEqual(md_inf_interval_analytic(30.0, 60.0, 0.1, 45.0), num_md, places=6)

    def test_mm_inf_and_md_inf_simulation_match(self):
        detail, summary = verify_analytical(n_reps=2000, seed=20261225, save=False)
        for row in summary.itertuples():
            self.assertLess(row.steady_rel_error, 0.03, f"{row.model} steady-state error too high")
            self.assertLess(row.max_pointwise_rel_error, 0.05, f"{row.model} pointwise error too high")
            self.assertLess(row.max_interval_rel_error, 0.04, f"{row.model} interval error too high")
            self.assertLess(row.conservation_max_error, 1e-10, f"{row.model} conservation failed")
            self.assertGreater(row.mean_dispersion_ratio, 0.90)
            self.assertLess(row.mean_dispersion_ratio, 1.10)
        self.assertGreater(len(detail), 30)

    @unittest.skipUnless(
        (ROOT / "phase3/results/dates.csv").is_file()
        and (ROOT / "phase4/results/dates.csv").is_file()
        and (ROOT / "phase1/calendar_daily.csv").is_file(),
        "Requires local Phase 1-4 experiment panels",
    )
    def test_date_split_isolation(self):
        dates = build_dates()
        dev = dates[dates.split == "development"]
        ev = dates[dates.split == "evaluation"]
        self.assertEqual(len(dev), 40)
        self.assertEqual(len(ev), 50)
        self.assertEqual(dates.date.nunique(), 90)
        self.assertLess(dev.date.max(), ev.date.min())


if __name__ == "__main__":
    unittest.main()
