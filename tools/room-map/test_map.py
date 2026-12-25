import unittest

from sensing import Experiment, SECONDS, TRIAL, Windows, fit, links, predict, shape
from server import Monitor


def frame(t, step=0):
    nodes = [dict(node_id=k, subcarrier_count=128, rssi_dbm=-45,
                  amplitude=[20 + (n + step + k) % 7 for n in range(56)]) for k in (8, 9)]
    return dict(type="sensing_update", timestamp=t, age_ms=10, source="esp32", nodes=nodes,
                node_features=[dict(node_id=k, last_seen_ms=12, stale=False) for k in (8, 9)])


class TestRoomMap(unittest.TestCase):
    def test_zero_guard_and_malformed_bins(self):
        values = [20] * 56
        values[27:38] = [0] * 11
        self.assertLess(max(map(abs, shape(values))), 1e-12)
        for value in (None, [0]*56, [2]*55, [float("nan")]*56, [-1]*56, [True]*56):
            self.assertIsNone(shape(value))

    def test_only_fresh_hardware(self):
        for fields in [dict(source="simulated"), dict(timestamp=0), dict(age_ms=350),
                       dict(age_ms=-1), dict(type="error"), dict(node_features=None)]:
            self.assertFalse(links({**frame(10), **fields}, 10))
        f = frame(10)
        f["node_features"][1]["stale"] = True
        self.assertEqual(list(links(f, 10)), [8])

    def test_joint_windows_reject_repeated_samples(self):
        w = Windows()
        for i in range(15):
            self.assertIsNone(w.add(frame(i/10), i/10))
        for i in range(15, 27):
            v = w.add(frame(i/10, i), i/10)
        self.assertEqual(len(v), 216)
        self.assertEqual(w.signature, ((8,128),(9,128)))

    def test_no_match_for_drift_or_tie(self):
        model = fit({"empty":[[0.]]*12,"a":[[.01]]*12})
        self.assertIsNone(predict(model,[.005]))
        self.assertIsNone(predict(model,[1.]))

    def test_checks_gate_pairs_and_stale_reset(self):
        exp = Experiment(["empty","a","b","ab"])
        signature = ((8,128),(9,128))
        now = 10
        for phase in range(2):
            for i, label in enumerate(exp.labels):
                self.assertFalse(exp.ready())
                exp.begin(label,signature,now)
                now = exp.capture["start"]
                for _ in range(TRIAL):
                    now += SECONDS
                    exp.update(signature,[i]*108 + [0]*108,now)
                self.assertIsNone(exp.match)
        self.assertTrue(exp.ready())
        self.assertEqual(exp.checks["ab"]["links"],{8:12,9:0})
        exp.update(signature,[3]*108 + [0]*108,now+2)
        self.assertIsNone(exp.match)
        exp.update(signature,[3]*108 + [0]*108,now+4)
        self.assertEqual(exp.match,"ab")
        exp.update(signature[:1],None,now+5)
        self.assertIsNone(exp.match)
        exp.begin("empty", signature, now+6)
        self.assertFalse(exp.ready())
        exp.finish("empty",[[0]*216]*11+[[1]*108+[0]*108])
        self.assertEqual(exp.checks["empty"]["wrong"],1)
        self.assertFalse(exp.ready())

    def test_grid_change_cancels_trial(self):
        exp = Experiment(["empty","a"])
        exp.begin("empty", ((8,128),(9,128)), 0)
        exp.update(((8,56),(9,128)),[1],2)
        self.assertIsNone(exp.capture)
        self.assertEqual(exp.trials,{})

    def test_sparse_timeout(self):
        exp = Experiment(["empty","a"])
        signature = ((8,128),(9,128))
        exp.begin("empty",signature,0)
        exp.update(signature,None,60)
        self.assertIsNone(exp.capture)
        self.assertFalse(exp.trials)

    def test_public_state_and_layout_rules(self):
        m = Monitor()
        with self.assertRaises(ValueError):
            m.action(dict(action="reset",labels=["empty","a","ab"]), 0)
        with self.assertRaises(ValueError):
            m.action(dict(action="begin",label="a"), 0)
        self.assertNotIn("amplitude",str(m.status(1)))
        m.experiment.checks = {s:{"pass":True} for s in m.experiment.labels}
        m.experiment.match = "a"
        self.assertIsNone(m.status(200)["match"])


if __name__ == "__main__":
    unittest.main()
