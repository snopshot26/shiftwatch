import tempfile
import unittest
from pathlib import Path
from shiftwatch import distance, compare, read, render


class DriftTests(unittest.TestCase):
    def test_ties(self):
        self.assertEqual(distance(["1", "1", "3"], ["1", "2", "3"], True), 1 / 3)
        self.assertEqual(distance(["1", "2"], ["1.0", "2.0"] * 2, True), 0)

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

    def test_bad_inputs(self):
        for x in ("NaN", "inf", "oops"):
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
