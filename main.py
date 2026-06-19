#!/usr/bin/env python3
"""Benchmark avalanche effect dan waktu eksekusi MD5 vs SHA-256.

Program ini dibuat untuk mendukung makalah:
"Analisis Perbandingan Avalanche Effect dan Waktu Eksekusi pada Algoritma MD5
dan SHA-256 Berdasarkan Variasi Ukuran File Input".

Semua komponen memakai Python standard library supaya mudah dijalankan ulang
tanpa instalasi paket tambahan. Output utama disimpan di folder results/.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import random
import statistics
import textwrap
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable


ALGORITHMS = ("md5", "sha256")
DEFAULT_FILE_SIZES = (1024, 100 * 1024, 1024 * 1024, 10 * 1024 * 1024)


@dataclass(frozen=True)
class AvalancheRow:
    algorithm: str
    sample_id: int
    message_size_bytes: int
    flipped_bit_index: int
    changed_bits: int
    digest_bits: int
    avalanche_percent: float


@dataclass(frozen=True)
class AvalancheSummary:
    algorithm: str
    message_size_bytes: int
    trials: int
    digest_bits: int
    mean_percent: float
    median_percent: float
    stdev_percent: float
    min_percent: float
    max_percent: float
    mean_changed_bits: float


@dataclass(frozen=True)
class TimingRow:
    algorithm: str
    message_size_bytes: int
    iterations: int
    run_id: int
    total_seconds: float
    ns_per_hash: float
    mb_per_second: float


@dataclass(frozen=True)
class TimingSummary:
    algorithm: str
    message_size_bytes: int
    iterations: int
    runs: int
    mean_ns_per_hash: float
    median_ns_per_hash: float
    stdev_ns_per_hash: float
    mean_mb_per_second: float


def md5_digest(message: bytes) -> bytes:
    """Return MD5 digest, compatible with Python builds that restrict MD5."""
    try:
        return hashlib.md5(message, usedforsecurity=False).digest()
    except TypeError:
        return hashlib.md5(message).digest()


def digest_function(name: str) -> Callable[[bytes], bytes]:
    if name == "md5":
        return md5_digest
    if name == "sha256":
        return lambda message: hashlib.sha256(message).digest()
    raise ValueError(f"Unsupported algorithm: {name}")


def flip_bit(data: bytes, bit_index: int) -> bytes:
    if bit_index < 0 or bit_index >= len(data) * 8:
        raise ValueError("bit_index is outside data range")
    byte_index, offset = divmod(bit_index, 8)
    flipped = bytearray(data)
    flipped[byte_index] ^= 1 << (7 - offset)
    return bytes(flipped)


def bit_distance(left: bytes, right: bytes) -> int:
    if len(left) != len(right):
        raise ValueError("Digest lengths must match")
    return sum(bin(a ^ b).count("1") for a, b in zip(left, right))


def generate_messages(samples: int, size: int, seed: int) -> list[bytes]:
    rng = random.Random(seed)
    return [rng.randbytes(size) for _ in range(samples)]


def generate_message(size: int, seed: int) -> bytes:
    return random.Random(seed).randbytes(size)


def choose_bit_indices(message_bits: int, flips_per_sample: int, rng: random.Random) -> list[int]:
    if flips_per_sample >= message_bits:
        return list(range(message_bits))
    return rng.sample(range(message_bits), flips_per_sample)


def run_avalanche_experiment(
    samples: int,
    sizes: Iterable[int],
    flips_per_sample: int,
    seed: int,
) -> tuple[list[AvalancheRow], list[AvalancheSummary]]:
    rows: list[AvalancheRow] = []

    for algorithm_index, algorithm in enumerate(ALGORITHMS):
        digest = digest_function(algorithm)
        digest_bits = len(digest(b"")) * 8

        for size_index, message_size in enumerate(sizes):
            rng = random.Random(seed + (algorithm_index + 1) * 10_000 + size_index * 1_000)
            for sample_id in range(1, samples + 1):
                message = generate_message(message_size, seed + size_index * 100_000 + sample_id)
                original_digest = digest(message)
                bit_indices = choose_bit_indices(len(message) * 8, flips_per_sample, rng)
                for bit_index in bit_indices:
                    modified_digest = digest(flip_bit(message, bit_index))
                    changed = bit_distance(original_digest, modified_digest)
                    rows.append(
                        AvalancheRow(
                            algorithm=algorithm,
                            sample_id=sample_id,
                            message_size_bytes=message_size,
                            flipped_bit_index=bit_index,
                            changed_bits=changed,
                            digest_bits=digest_bits,
                            avalanche_percent=changed / digest_bits * 100,
                        )
                    )

    return rows, summarize_avalanche(rows)


def summarize_avalanche(rows: Iterable[AvalancheRow]) -> list[AvalancheSummary]:
    summaries: list[AvalancheSummary] = []
    grouped: dict[tuple[str, int], list[AvalancheRow]] = {}
    for row in rows:
        grouped.setdefault((row.algorithm, row.message_size_bytes), []).append(row)

    for (algorithm, message_size), group in sorted(grouped.items(), key=lambda item: (item[0][1], item[0][0])):
        values = [row.avalanche_percent for row in group]
        changed_bits = [row.changed_bits for row in group]
        if not values:
            continue
        summaries.append(
            AvalancheSummary(
                algorithm=algorithm,
                message_size_bytes=message_size,
                trials=len(values),
                digest_bits=group[0].digest_bits,
                mean_percent=statistics.fmean(values),
                median_percent=statistics.median(values),
                stdev_percent=statistics.stdev(values) if len(values) > 1 else 0.0,
                min_percent=min(values),
                max_percent=max(values),
                mean_changed_bits=statistics.fmean(changed_bits),
            )
        )
    return summaries


def calibrate_iterations(message: bytes, digest: Callable[[bytes], bytes], target_seconds: float) -> int:
    loops = 1
    while True:
        start = time.perf_counter()
        for _ in range(loops):
            digest(message)
        elapsed = time.perf_counter() - start
        if elapsed >= 0.015:
            estimated = max(loops, int(loops * target_seconds / max(elapsed, 1e-12)))
            return max(3, min(estimated, 2_000_000))
        loops *= 2


def run_timing_experiment(
    sizes: Iterable[int],
    runs: int,
    target_seconds: float,
    seed: int,
) -> tuple[list[TimingRow], list[TimingSummary]]:
    rows: list[TimingRow] = []
    rng = random.Random(seed)

    for size in sizes:
        message = rng.randbytes(size)
        for algorithm in ALGORITHMS:
            digest = digest_function(algorithm)
            iterations = calibrate_iterations(message, digest, target_seconds)
            digest(message)

            for run_id in range(1, runs + 1):
                start = time.perf_counter_ns()
                for _ in range(iterations):
                    digest(message)
                total_ns = time.perf_counter_ns() - start
                total_seconds = total_ns / 1_000_000_000
                ns_per_hash = total_ns / iterations
                mb_per_second = (size * iterations / (1024 * 1024)) / max(total_seconds, 1e-12)
                rows.append(
                    TimingRow(
                        algorithm=algorithm,
                        message_size_bytes=size,
                        iterations=iterations,
                        run_id=run_id,
                        total_seconds=total_seconds,
                        ns_per_hash=ns_per_hash,
                        mb_per_second=mb_per_second,
                    )
                )

    return rows, summarize_timing(rows)


def summarize_timing(rows: Iterable[TimingRow]) -> list[TimingSummary]:
    grouped: dict[tuple[str, int], list[TimingRow]] = {}
    for row in rows:
        grouped.setdefault((row.algorithm, row.message_size_bytes), []).append(row)

    summaries: list[TimingSummary] = []
    for (algorithm, size), group in sorted(grouped.items(), key=lambda item: (item[0][1], item[0][0])):
        ns_values = [row.ns_per_hash for row in group]
        mbps_values = [row.mb_per_second for row in group]
        summaries.append(
            TimingSummary(
                algorithm=algorithm,
                message_size_bytes=size,
                iterations=group[0].iterations,
                runs=len(group),
                mean_ns_per_hash=statistics.fmean(ns_values),
                median_ns_per_hash=statistics.median(ns_values),
                stdev_ns_per_hash=statistics.stdev(ns_values) if len(ns_values) > 1 else 0.0,
                mean_mb_per_second=statistics.fmean(mbps_values),
            )
        )
    return summaries


def write_csv(path: Path, rows: Iterable[object]) -> None:
    rows = list(rows)
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(asdict(rows[0]).keys()))
        writer.writeheader()
        for row in rows:
            writer.writerow(asdict(row))


def write_json(path: Path, data: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def format_size(size: int) -> str:
    units = [("MB", 1024 * 1024), ("KB", 1024)]
    for unit, factor in units:
        if size >= factor and size % factor == 0:
            return f"{size // factor} {unit}"
    return f"{size} byte"


def format_algorithm(algorithm: str) -> str:
    return "SHA-256" if algorithm == "sha256" else algorithm.upper()


def svg_bar_chart(path: Path, title: str, labels: list[str], values: list[float], suffix: str) -> None:
    width, height = 820, 460
    margin_left, margin_right, margin_top, margin_bottom = 90, 40, 70, 90
    plot_width = width - margin_left - margin_right
    plot_height = height - margin_top - margin_bottom
    max_value = max(values) if values else 1.0
    max_value = max_value * 1.15 if max_value > 0 else 1.0
    bar_gap = 18
    bar_width = max(18, (plot_width - bar_gap * (len(values) - 1)) / max(len(values), 1))
    colors = ["#2563eb", "#dc2626", "#059669", "#7c3aed", "#ca8a04", "#0891b2"]

    def x_at(index: int) -> float:
        return margin_left + index * (bar_width + bar_gap)

    def y_at(value: float) -> float:
        return margin_top + plot_height - (value / max_value * plot_height)

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{width / 2}" y="34" text-anchor="middle" font-family="Arial, sans-serif" font-size="22" font-weight="700">{title}</text>',
        f'<line x1="{margin_left}" y1="{margin_top + plot_height}" x2="{width - margin_right}" y2="{margin_top + plot_height}" stroke="#111827" stroke-width="1.5"/>',
        f'<line x1="{margin_left}" y1="{margin_top}" x2="{margin_left}" y2="{margin_top + plot_height}" stroke="#111827" stroke-width="1.5"/>',
    ]

    tick_count = 5
    for tick in range(tick_count + 1):
        tick_value = max_value * tick / tick_count
        y = y_at(tick_value)
        lines.append(f'<line x1="{margin_left - 5}" y1="{y:.1f}" x2="{width - margin_right}" y2="{y:.1f}" stroke="#e5e7eb"/>')
        lines.append(
            f'<text x="{margin_left - 12}" y="{y + 4:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="12" fill="#374151">{tick_value:.1f}</text>'
        )

    for index, (label, value) in enumerate(zip(labels, values)):
        x = x_at(index)
        y = y_at(value)
        color = colors[index % len(colors)]
        lines.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_width:.1f}" height="{margin_top + plot_height - y:.1f}" fill="{color}"/>')
        lines.append(
            f'<text x="{x + bar_width / 2:.1f}" y="{y - 8:.1f}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#111827">{value:.2f}{suffix}</text>'
        )
        lines.append(
            f'<text x="{x + bar_width / 2:.1f}" y="{margin_top + plot_height + 22}" text-anchor="middle" font-family="Arial, sans-serif" font-size="12" fill="#111827">{label}</text>'
        )

    lines.append("</svg>")
    path.write_text("\n".join(lines), encoding="utf-8")


def svg_line_chart(path: Path, title: str, series: dict[str, list[tuple[int, float]]], y_label: str) -> None:
    width, height = 900, 500
    margin_left, margin_right, margin_top, margin_bottom = 95, 155, 70, 80
    plot_width = width - margin_left - margin_right
    plot_height = height - margin_top - margin_bottom
    colors = {"md5": "#2563eb", "sha256": "#dc2626"}
    all_points = [point for points in series.values() for point in points]
    min_x = min(point[0] for point in all_points)
    max_x = max(point[0] for point in all_points)
    max_y = max(point[1] for point in all_points) * 1.15
    min_log_x = math.log2(min_x)
    max_log_x = math.log2(max_x)

    def x_at(size: int) -> float:
        if min_x == max_x:
            return margin_left + plot_width / 2
        return margin_left + (math.log2(size) - min_log_x) / (max_log_x - min_log_x) * plot_width

    def y_at(value: float) -> float:
        return margin_top + plot_height - value / max(max_y, 1e-12) * plot_height

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{width / 2}" y="34" text-anchor="middle" font-family="Arial, sans-serif" font-size="22" font-weight="700">{title}</text>',
        f'<line x1="{margin_left}" y1="{margin_top + plot_height}" x2="{width - margin_right}" y2="{margin_top + plot_height}" stroke="#111827" stroke-width="1.5"/>',
        f'<line x1="{margin_left}" y1="{margin_top}" x2="{margin_left}" y2="{margin_top + plot_height}" stroke="#111827" stroke-width="1.5"/>',
        f'<text x="24" y="{margin_top + plot_height / 2}" transform="rotate(-90 24 {margin_top + plot_height / 2})" text-anchor="middle" font-family="Arial, sans-serif" font-size="13">{y_label}</text>',
        f'<text x="{margin_left + plot_width / 2}" y="{height - 24}" text-anchor="middle" font-family="Arial, sans-serif" font-size="13">Ukuran file (byte, skala log2)</text>',
    ]

    for tick in range(6):
        tick_value = max_y * tick / 5
        y = y_at(tick_value)
        lines.append(f'<line x1="{margin_left - 5}" y1="{y:.1f}" x2="{width - margin_right}" y2="{y:.1f}" stroke="#e5e7eb"/>')
        lines.append(
            f'<text x="{margin_left - 12}" y="{y + 4:.1f}" text-anchor="end" font-family="Arial, sans-serif" font-size="12" fill="#374151">{tick_value:.1f}</text>'
        )

    x_ticks = sorted({size for points in series.values() for size, _ in points})
    for size in x_ticks:
        x = x_at(size)
        lines.append(f'<line x1="{x:.1f}" y1="{margin_top + plot_height}" x2="{x:.1f}" y2="{margin_top + plot_height + 5}" stroke="#111827"/>')
        lines.append(
            f'<text x="{x:.1f}" y="{margin_top + plot_height + 22}" text-anchor="middle" font-family="Arial, sans-serif" font-size="11" fill="#374151">{size}</text>'
        )

    for index, (algorithm, points) in enumerate(series.items()):
        color = colors.get(algorithm, "#111827")
        point_string = " ".join(f"{x_at(size):.1f},{y_at(value):.1f}" for size, value in points)
        lines.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="{point_string}"/>')
        for size, value in points:
            lines.append(f'<circle cx="{x_at(size):.1f}" cy="{y_at(value):.1f}" r="4" fill="{color}"/>')
        legend_y = margin_top + index * 26
        lines.append(f'<rect x="{width - margin_right + 30}" y="{legend_y - 12}" width="14" height="14" fill="{color}"/>')
        lines.append(
            f'<text x="{width - margin_right + 52}" y="{legend_y}" font-family="Arial, sans-serif" font-size="13" fill="#111827">{format_algorithm(algorithm)}</text>'
        )

    lines.append("</svg>")
    path.write_text("\n".join(lines), encoding="utf-8")


def create_charts(output_dir: Path, avalanche: list[AvalancheSummary], timing: list[TimingSummary]) -> None:
    svg_bar_chart(
        output_dir / "avalanche_mean.svg",
        "Rata-rata Avalanche Effect per Ukuran File",
        [f"{format_size(summary.message_size_bytes)} {format_algorithm(summary.algorithm)}" for summary in avalanche],
        [summary.mean_percent for summary in avalanche],
        "%",
    )

    timing_series: dict[str, list[tuple[int, float]]] = {algorithm: [] for algorithm in ALGORITHMS}
    throughput_series: dict[str, list[tuple[int, float]]] = {algorithm: [] for algorithm in ALGORITHMS}
    for summary in timing:
        timing_series[summary.algorithm].append((summary.message_size_bytes, summary.mean_ns_per_hash))
        throughput_series[summary.algorithm].append((summary.message_size_bytes, summary.mean_mb_per_second))

    svg_line_chart(output_dir / "execution_time.svg", "Waktu Eksekusi per Hash", timing_series, "Nanodetik per hash")
    svg_line_chart(output_dir / "throughput.svg", "Throughput Hashing", throughput_series, "MB per detik")


def parse_sizes(value: str) -> tuple[int, ...]:
    try:
        sizes = tuple(int(part.strip()) for part in value.split(",") if part.strip())
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Sizes must be comma-separated integers") from exc
    if not sizes or any(size <= 0 for size in sizes):
        raise argparse.ArgumentTypeError("Sizes must contain positive integers")
    return sizes


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Benchmark avalanche effect dan waktu eksekusi MD5 vs SHA-256.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--output-dir", type=Path, default=Path("results"), help="Folder output eksperimen")
    parser.add_argument("--seed", type=int, default=4020, help="Seed deterministik untuk file uji")
    parser.add_argument("--samples", type=int, default=5, help="Jumlah sampel file per ukuran untuk uji avalanche")
    parser.add_argument("--file-sizes", type=parse_sizes, default=DEFAULT_FILE_SIZES, help="Ukuran file input, dipisah koma")
    parser.add_argument("--flips-per-sample", type=int, default=8, help="Jumlah posisi bit yang dibalik per sampel")
    parser.add_argument("--timing-runs", type=int, default=5, help="Jumlah run benchmark untuk setiap ukuran")
    parser.add_argument("--target-seconds", type=float, default=0.05, help="Target durasi kalibrasi per run benchmark")
    parser.add_argument("--self-test", action="store_true", help="Jalankan validasi fungsi dasar lalu keluar")
    return parser


def self_test() -> None:
    message = b"abc"
    assert md5_digest(message).hex() == "900150983cd24fb0d6963f7d28e17f72"
    assert hashlib.sha256(message).hexdigest() == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert flip_bit(b"\x00", 0) == b"\x80"
    assert flip_bit(b"\x00", 7) == b"\x01"
    assert bit_distance(b"\x00", b"\xff") == 8
    print("Self-test passed.")


def validate_args(args: argparse.Namespace) -> None:
    if args.samples <= 0:
        raise SystemExit("--samples must be positive")
    if any(size <= 0 for size in args.file_sizes):
        raise SystemExit("--file-sizes must contain positive integers")
    if args.flips_per_sample <= 0:
        raise SystemExit("--flips-per-sample must be positive")
    if args.timing_runs <= 0:
        raise SystemExit("--timing-runs must be positive")
    if args.target_seconds <= 0:
        raise SystemExit("--target-seconds must be positive")


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.self_test:
        self_test()
        return

    validate_args(args)
    output_dir: Path = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    avalanche_rows, avalanche_summary = run_avalanche_experiment(
        samples=args.samples,
        sizes=args.file_sizes,
        flips_per_sample=args.flips_per_sample,
        seed=args.seed,
    )
    timing_rows, timing_summary = run_timing_experiment(
        sizes=args.file_sizes,
        runs=args.timing_runs,
        target_seconds=args.target_seconds,
        seed=args.seed,
    )

    config = {
        "seed": args.seed,
        "samples": args.samples,
        "file_sizes": list(args.file_sizes),
        "flips_per_sample": args.flips_per_sample,
        "timing_runs": args.timing_runs,
        "target_seconds": args.target_seconds,
    }
    metadata = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cwd": os.getcwd(),
    }

    write_csv(output_dir / "avalanche_raw.csv", avalanche_rows)
    write_csv(output_dir / "avalanche_summary.csv", avalanche_summary)
    write_csv(output_dir / "timing_raw.csv", timing_rows)
    write_csv(output_dir / "timing_summary.csv", timing_summary)
    create_charts(output_dir, avalanche_summary, timing_summary)
    write_json(
        output_dir / "summary.json",
        {
            "metadata": metadata,
            "config": config,
            "avalanche_summary": [asdict(row) for row in avalanche_summary],
            "timing_summary": [asdict(row) for row in timing_summary],
        },
    )

    print(
        textwrap.dedent(
            f"""
            Eksperimen selesai.
            Output: {output_dir.resolve()}
            File utama:
            - {output_dir / "avalanche_summary.csv"}
            - {output_dir / "timing_summary.csv"}
            - {output_dir / "avalanche_mean.svg"}
            - {output_dir / "execution_time.svg"}
            - {output_dir / "throughput.svg"}
            """
        ).strip()
    )


if __name__ == "__main__":
    main()
