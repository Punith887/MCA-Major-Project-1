"""Synthetic fixtures only; no monitoring connections or writes."""
import unittest
from datetime import datetime, timedelta, timezone
from ai_engine.predictive_engine import forecast_metric, InsufficientDataError
from ai_engine.predictive_alerts import evaluate_predictive_alerts

NOW = datetime(2026, 12, 3, tzinfo=timezone.utc)


class EngineTests(unittest.TestCase):
    def forecast(self, values, stamps=None):
        if stamps is None:
            stamps = [NOW-timedelta(minutes=len(values)-1-i) for i in range(len(values))]
        return forecast_metric(stamps, values, now=NOW)

    def test_stable_baseline(self):
        r = self.forecast([40]*60)
        self.assertEqual(r['algorithm'], 'Persistence Baseline')
        self.assertEqual(r['trend'], 'stable')
        self.assertEqual(r['validation']['mae'], 0)

    def test_increasing_regression(self):
        r = self.forecast([20+i*.5 for i in range(60)])
        self.assertEqual(r['algorithm'], 'Linear Regression')
        self.assertEqual(r['trend'], 'increasing')
        self.assertAlmostEqual(r['predictions'][0]['predicted_value'], 52)
        self.assertLess(r['model_comparison']['linear_regression']['mae'], r['model_comparison']['persistence_baseline']['mae'])

    def test_decreasing_regression(self):
        r = self.forecast([80-i*.5 for i in range(60)])
        self.assertEqual(r['trend'], 'decreasing')
        self.assertEqual(r['algorithm'], 'Linear Regression')
        self.assertAlmostEqual(r['predictions'][0]['predicted_value'], 48)

    def test_horizons(self):
        points = self.forecast([40]*60)['predictions']
        self.assertEqual([p['minutes'] for p in points], [5,15,30])
        for p in points:
            self.assertEqual(datetime.fromisoformat(p['timestamp']), NOW+timedelta(minutes=p['minutes']))

    def test_upper_clipping(self):
        self.assertTrue(all(p['predicted_value']==100 and p['clipped'] for p in self.forecast([40+i for i in range(60)])['predictions']))

    def test_lower_clipping(self):
        self.assertTrue(all(p['predicted_value']==0 and p['clipped'] for p in self.forecast([60-i for i in range(60)])['predictions']))

    def test_risk_boundaries(self):
        for value, risk in [(0,'normal'),(59.99,'normal'),(60,'moderate'),(79.99,'moderate'),(80,'high'),(89.99,'high'),(90,'critical'),(100,'critical')]:
            with self.subTest(value=value):
                self.assertEqual(self.forecast([value]*60)['predictions'][0]['risk'],risk)

    def test_alert_thresholds_both_metrics(self):
        for peak,severity in [(79.99,None),(80,'high'),(89.99,'high'),(90,'critical')]:
            r=self.forecast([70]*60)
            for p in r['predictions']: p['predicted_value']=peak
            alerts=evaluate_predictive_alerts({'cpu':r,'memory':r},resource='host')
            self.assertEqual(len(alerts),0 if severity is None else 2)
            for alert in alerts:
                self.assertEqual(alert['severity'],severity)
                self.assertEqual(alert['threshold'],80)
            if alerts: self.assertEqual({a['metric'] for a in alerts},{'cpu','memory'})

    def failure(self,stamps,values,code):
        with self.assertRaises(InsufficientDataError) as caught: self.forecast(values,stamps)
        self.assertEqual(caught.exception.code,code)

    def test_insufficient_samples(self):
        self.failure([NOW-timedelta(minutes=i) for i in range(29)],[40]*29,'insufficient_samples')

    def test_stale(self):
        self.failure([NOW-timedelta(minutes=i+3) for i in range(30)],[40]*30,'stale_data')

    def test_short_history(self):
        self.failure([NOW-timedelta(seconds=i*30) for i in range(30)],[40]*30,'insufficient_history')

    def test_excessive_gap(self):
        self.failure([NOW-timedelta(minutes=i) for i in list(range(15))+list(range(19,34))],[40]*30,'excessive_gaps')

    def test_invalid_samples_filtered(self):
        stamps=[NOW-timedelta(minutes=i) for i in range(35)]
        stamps += [NOW.replace(tzinfo=None),NOW+timedelta(minutes=1),NOW-timedelta(minutes=61)]
        r=self.forecast([40]*30+[float('nan'),float('inf'),-1,101,float('-inf')]+[40]*3,stamps)
        self.assertEqual(r['sample_count'],30)

    def test_duplicates_last_value_wins(self):
        stamps=[NOW-timedelta(minutes=i) for i in range(30)]
        r=self.forecast([40]*30+[42],stamps+[NOW])
        self.assertEqual(r['sample_count'],30)
        self.assertEqual(r['current_value'],42)

    def test_duplicates_not_extra_samples(self):
        self.failure([NOW]*60,[40]*60,'insufficient_samples')

    def test_mismatched_lengths(self):
        with self.assertRaises(ValueError): self.forecast([40]*30,[NOW])
