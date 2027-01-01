import csv
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import export_local as export


TODAY = date(2027, 1, 20)


def sample(day=TODAY, today=TODAY, batches=1):
    return dict(today=str(today), day=str(day), batches=batches, first=70*batches,
                next4=15*batches, later=5*batches, cancel=10*batches)


class ExportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_idempotent_and_accumulating(self):
        for n in (1, 1, 3):
            export.update(self.root, [sample(batches=n)])
        with (self.root/"daily.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["first"], "210")
        self.assertEqual(json.loads((self.root/"sync.json").read_text())["batches"], 3)
        self.assertNotIn("%", (self.root/"REPORT.md").read_text())

    def test_retention_and_gap(self):
        export.update(self.root, [sample()])
        export.update(self.root, [sample(TODAY+10*export.DAY, TODAY+10*export.DAY)])
        with (self.root/"daily.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["day"], str(TODAY))
        self.assertEqual(len(rows), 9)
        self.assertEqual(sum(int(r["batches"]) for r in rows), 2)

    def test_bad_data_cannot_replace_archive(self):
        export.update(self.root, [sample(batches=2)])
        before = {p.name:p.read_bytes() for p in self.root.iterdir()}
        for bad in [[], [sample()], [sample(batches=501)], [dict(sample(), first=0)],
                    [dict(sample(), extra="forbidden")], [sample(), sample()]]:
            with self.assertRaises(ValueError):
                export.update(self.root,bad)
        self.assertEqual(before, {p.name:p.read_bytes() for p in self.root.iterdir()})

    def test_empty_snapshot_preserves_history(self):
        export.update(self.root, [sample()])
        export.update(self.root, [dict(today=str(TODAY), **dict.fromkeys(export.FIELDS))])
        self.assertEqual(json.loads((self.root/"sync.json").read_text())["batches"],1)

    def test_two_weeks_weighted_and_current_excluded(self):
        days = {TODAY-i*export.DAY:(1,70,15,5,10) for i in range(1,15)}
        days[TODAY]=(500,0,0,0,50000)
        days[TODAY-export.DAY]=(4,310,30,20,40)
        covered, batches, rates = export.window(days, TODAY-export.DAY, 7)
        self.assertEqual((covered,batches),(7,10))
        self.assertAlmostEqual(rates[0],730/900)
        self.assertAlmostEqual(rates[1],850/900)
        self.assertAlmostEqual(rates[3],0.1)
        self.assertIn('+3.33 个百分点',export.report(days,TODAY,"now"))
        del days[TODAY-2*export.DAY]
        self.assertNotIn('较前一周变化',export.report(days,TODAY,"now"))

    def test_remote_failure_preserves_files(self):
        with patch.object(Path,'home',return_value=self.root):
            with patch.object(export,'fetch',return_value=[sample()]):
                export.main()
            f=self.root/'work/hl-ime-log/sync.json'
            prev=f.read_bytes()
            with patch.object(export,'fetch',side_effect=TimeoutError), self.assertRaises(SystemExit):
                export.main()
            self.assertEqual(prev,f.read_bytes())
