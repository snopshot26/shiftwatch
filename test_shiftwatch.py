import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from shiftwatch import distance, compare, main, read, render


class DriftTests(unittest.TestCase):
    def test_ties(self):
        self.assertEqual(distance(["1", "1", "3"], ["1", "2", "3"], True), 1 / 3)
        self.assertEqual(distance(["1", "2"], ["1.0", "2.0"] * 2, True), 0)

    def test_numeric_precision(self):
        for left, right in (
            ("9007199254740992", "9007199254740993"),
            ("1", "1.000000000000000000000000000001"),
            ("1e-400", "2e-400"),
        ):
            with self.subTest(left=left, right=right):
                self.assertEqual(distance([left], [right], True), 1)

    def test_invalid_numeric_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.csv"
            path.write_text("x\noops\n")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(path), str(path), "--numeric", "x"]), 2)

    def test_category_change(self):
        self.assertEqual(distance(["x", "y"], ["x", "z"], False), 0.5)
        self.assertEqual(distance(["x"], ["z"], False), 1)

    def test_missing(self):
        result = compare({"x": ["", "a"]}, {"x": ["a", "a"]}, [], 0.5)["features"][0]
        self.assertEqual(
            (result["distance"], result["missing_gap"], result["status"]),
            (0, 0.5, "review"),
        )
        self.assertIsNone(distance([], ["1"], True))
        self.assertEqual(result["missing_direction"], "decreased")

    def test_missing_rates_use_each_snapshot_size(self):
        base = {"x": ["", "a", "a"]}
        current = {"x": ["", "", "", "", "a", "a"]}
        row = compare(base, current, [], 1 / 3)["features"][0]
        self.assertEqual(row["baseline_missing_rate"], 1 / 3)
        self.assertEqual(row["current_missing_rate"], 2 / 3)
        self.assertEqual(row["missing_direction"], "increased")
        self.assertEqual(row["missing_gap"], 1 / 3)
        self.assertEqual(row["status"], "review")

    def test_no_sample(self):
        for old, new, direction, rates in (
            (["1"], [""], "increased", "0.00% → 100.00%"),
            ([""], ["1"], "decreased", "100.00% → 0.00%"),
            ([""], ["", ""], "unchanged", "100.00% → 100.00%"),
        ):
            with self.subTest(direction=direction):
                report = compare({"x": old}, {"x": new}, ["x"], 1)
                row = report["features"][0]
                self.assertIsNone(row["distance"])
                self.assertEqual(row["status"], "review")
                self.assertEqual(row["missing_direction"], direction)
                output = render(report)
                self.assertIn("No sample", output)
                self.assertIn(direction, output)
                self.assertIn(rates, output)

    def test_bad_inputs(self):
        for x in ("NaN", "inf", "oops", "1__2"):
            with self.assertRaises(ValueError):
                distance([x], ["2"], True)
        with self.assertRaises(ValueError):
            compare({"x": ["a"]}, {"y": ["a"]}, [], 0.1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.csv"
            for csv in ("a,a\n1,2", "a\n1,2", "a,b\n", "\n", "a,b\n1"):
                path.write_text(csv)
                with self.assertRaises(ValueError):
                    read(path)

    def test_html(self):
        obj = {"<script>": ["sensitive"]}
        output = render(compare(obj, obj, [], 0.1))
        self.assertNotIn("<script>", output)
        self.assertNotIn("sensitive", output)

    def test_report_rejects_input_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, current = Path(tmp) / "base.csv", Path(tmp) / "current.csv"
            base.write_bytes(b"x\na\n")
            current.write_bytes(b"x\nb\n")
            alias = Path(tmp) / "report.html"
            for source in (base, current):
                for link in (alias.hardlink_to, alias.symlink_to):
                    with self.subTest(source=source, link=link.__name__):
                        link(source)
                        args = [str(base), str(current), "--html", str(alias)]
                        with redirect_stderr(io.StringIO()) as err:
                            self.assertEqual(main(args), 2)
                        self.assertIn("Report path must differ", err.getvalue())
                        self.assertTrue(alias.samefile(source))
                        self.assertEqual(base.read_bytes(), b"x\na\n")
                        self.assertEqual(current.read_bytes(), b"x\nb\n")
                        alias.unlink()

    def test_atomic_report_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.html"
            report.write_bytes(b"previous")
            source = "examples/reference.csv"
            args = [source, source, "--html", str(report)]
            with patch.object(Path, "replace", side_effect=OSError("failed")):
                with redirect_stderr(io.StringIO()):
                    self.assertEqual(main(args), 2)
            self.assertEqual(report.read_bytes(), b"previous")
            self.assertEqual(list(Path(tmp).iterdir()), [report])
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(args), 0)
            self.assertTrue(report.read_bytes().startswith(b"<!doctype html>"))

    def test_demo(self):
        result = compare(
            read("examples/reference.csv"),
            read("examples/current.csv"),
            ["latency_ms"],
            0.2,
        )
        self.assertEqual(
            [x["status"] for x in result["features"]],
            ["review", "ok", "review", "review"],
        )
