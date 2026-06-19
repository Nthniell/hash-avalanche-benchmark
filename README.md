# Hash Avalanche Benchmark

This project supports the paper **Comparative Analysis of the Avalanche Effect and Execution Time of MD5 and SHA-256 Based on Input File Size Variations**.

The main program is `main.py`. The script runs two experiments:

- Avalanche effect: one bit of the input file is flipped, then the number of changed digest bits is counted.
- Execution time: MD5 and SHA-256 are tested on 4 input file sizes: 1 KB, 100 KB, 1 MB, and 10 MB.

Difference from Raga's reference paper: that reference uses one short static string, while this project uses multiple file sizes to simulate a scenario closer to real-world use. In addition to the avalanche effect, this project also measures execution time so the discussion can cover the trade-off between security characteristics and computational cost.

Everything is built with the Python standard library, so no additional package installation is required.

## How to Run

```bash
python3 main.py
```

Output will be created in the `results/` folder.

For a faster experiment:

```bash
python3 main.py --samples 2 --flips-per-sample 4 --timing-runs 3 --target-seconds 0.03
```

For basic function validation:

```bash
python3 main.py --self-test
```

## Important Outputs

- `results/avalanche_raw.csv`: detailed data for each bit flip.
- `results/avalanche_summary.csv`: avalanche statistics for MD5 and SHA-256.
- `results/timing_raw.csv`: detailed execution-time benchmark data.
- `results/timing_summary.csv`: execution-time statistics.
- `results/avalanche_mean.svg`: average avalanche effect chart.
- `results/execution_time.svg`: execution time per hash chart.
- `results/throughput.svg`: throughput chart.

## Main Parameters

```bash
python3 main.py \
  --seed 4020 \
  --samples 5 \
  --file-sizes 1024,102400,1048576,10485760 \
  --flips-per-sample 8 \
  --timing-runs 5
```

The seed makes the test files deterministic, so the results can be reproduced. Timing benchmark numbers may still vary slightly between machines and runs because of CPU conditions, the operating system, and other running processes.

## Discussion Notes

An avalanche value close to 50% indicates good diffusion of bit changes. However, the avalanche effect is not the only measure of hash-function security. MD5 is still not recommended for modern security use because of collision weaknesses, even if its avalanche result in a simple experiment looks good. SHA-256 is more relevant for cryptographic applications that require security.
