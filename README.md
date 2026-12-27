![Shiftwatch compares baseline and current feature distributions.](docs/cover.svg)

# Shiftwatch

**Which inputs changed since the model was trained?** Compare two CSV snapshots and get a per-column drift report before labels arrive. Shiftwatch runs locally with the Python standard library and writes aggregate metrics to JSON and a standalone HTML file.

## Reproduce a drift alert

Use Python 3.10+ from the repository root.

```sh
python shiftwatch.py examples/reference.csv examples/current.csv \
  --numeric latency_ms --threshold 0.2 --html report.html
```

Open `report.html` in a browser. The command intentionally returns **1** for this pair of synthetic samples. Each file has 160 rows. Three columns cross the review threshold for different reasons.

| Feature | Distance | Change in missing share | Decision |
| --- | ---: | ---: | --- |
| latency_ms | 0.456 KS | 0.000 | Review the latency distribution |
| region | 0.025 TV | 0.000 | OK |
| device | 0.356 TV | 0.000 | Review the device mix |
| channel | 0.053 TV | 0.338 | Investigate missing values |

The most interesting row is **channel**. Among populated values the category shares barely moved. Looking only at those values would hide the loss of about a third of the observations.

## How to interpret the scores

- **Numeric fields** use the two-sample Kolmogorov–Smirnov distance, the largest gap between empirical cumulative distributions. Repeat `--numeric COLUMN` for each numeric field.
- **Other fields** use total variation, half the sum of absolute differences in category shares. New categories count automatically.
- **Empty cells** are measured separately after trimming whitespace. A field with no usable sample on either side always needs review.

All three metrics range from 0 to 1. A distance or missing-share gap at or above the threshold triggers review. Calibrate the threshold on historical snapshots. Small samples can fluctuate sharply, and input drift alone cannot establish a drop in predictive accuracy.

## Use in a pipeline

Both CSVs need the same unique headers in any order. Numeric fields must contain finite numbers or blanks. Files are read into memory. Reports include column names and aggregate scores, with no raw cell values.

| Exit | Meaning |
| --- | --- |
| 0 | All fields below threshold |
| 1 | Review at least one field |
| 2 | Invalid data, arguments or file access |

Run `python -m unittest -v` for the [tests](test_shiftwatch.py). Inspect the [comparison code](shiftwatch.py) or download the [sample HTML report](examples/report.html) to view locally.
