"""Collects the results of all tests in one Markdown file, judged against the acceptance criteria.

Per test folder (e.g. perf/results/stress/): the requests per use case, the criteria for the
whole run, the stress steps with N or the load/spike phases, and the containers' highest CPU and RAM.
Only the standard library is used.

    python perf/summarize.py                          # every test folder in perf/results/
    python perf/summarize.py perf/results/stress      # chosen folders
    python perf/summarize.py perf/tests/sample_results --output summary_sample.md
"""

import argparse
import csv
import math
import re
import time
from pathlib import Path

from criteria import CRITERIA, meets_all, results_per_criterion

PERF = Path(__file__).resolve().parent
DEFAULT_RESULTS = PERF / "results"
TEST_ORDER = ["baseline", "stress", "load-low", "load-average", "load-high", "spike"]
USE_CASES = ["UC01", "UC02", "UC03"]
CONTAINERS = ["api", "embed"]
CRITERION_TEXT = {key: text for key, text, _ in CRITERIA}


# Reading and formatting

def read_csv(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def number_or_none(text):
    """A number from a CSV cell, or None for an empty cell or Locust's "N/A"."""
    if text is None or text.strip() in ("", "N/A"):
        return None
    return float(text)


def nearest_rank_percentile(values, percent):
    """The value that `percent` % of the list is at or below. Same method as phases.py, so the numbers agree."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(percent / 100 * len(ordered)) - 1)]


def format_ms(value):
    return "-" if value is None else f"{value:.0f}"


def format_pct(value):
    return "-" if value is None else f"{value:.2f} %"


def verdict_text(result):
    return {True: "bestået", False: "**ikke bestået**", None: "ikke målt"}[result]


def markdown_table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return lines


# Finding the test folders

def locust_stats_file(folder):
    """Locust's <prefix>_stats.csv. docker_stats.csv also ends in _stats.csv, so it is skipped."""
    for path in sorted(folder.glob("*_stats.csv")):
        if path.name != "docker_stats.csv":
            return path
    return None


def find_test_folders(paths):
    """The given folders that hold a test, or their subfolders that do, in the order the tests are run."""
    found = []
    for path in paths:
        if locust_stats_file(path):
            found.append(path)
        else:
            found += [sub for sub in sorted(path.iterdir()) if sub.is_dir() and locust_stats_file(sub)]

    def order(folder):
        name = folder.name
        return (TEST_ORDER.index(name) if name in TEST_ORDER else len(TEST_ORDER), name)

    return sorted(found, key=order)


# One test

def summarize_test(folder):
    stats_path = locust_stats_file(folder)
    prefix = stats_path.name[: -len("_stats.csv")]

    def own_file(suffix):
        return folder / f"{prefix}_{suffix}.csv"

    # The "Aggregated" row mixes GET and POST, which have different limits.
    stats = [row for row in read_csv(stats_path) if row["Name"] != "Aggregated"]
    history = read_csv(own_file("stats_history"))
    ttft = read_csv(own_file("ttft"))

    lines = [f"## {folder.name}", ""]

    # Only rows with users count: the web UI keeps writing rows with 0 users after the profile ends, until Ctrl+C.
    running = [int(row["Timestamp"]) for row in history if int(row["User Count"]) > 0]
    if running:
        seconds = running[-1] - running[0]
        users = max(int(row["User Count"]) for row in history)
        lines += [f"Varighed: {seconds // 60} min {seconds % 60} s. Højeste antal brugere: {users}.", ""]

    rows = []
    get_p95 = None
    post_p95s = []
    total_requests = total_failures = 0
    for row in stats:
        if row["Type"] not in ("GET", "POST"):
            continue
        requests = int(row["Request Count"])
        failures = int(row["Failure Count"])
        total_requests += requests
        total_failures += failures
        # All three from Locust's percentile columns, which are rounded alike. Its "Median Response
        # Time" can be a decimal (31.7) while "95%" is cut to a whole number (31), so mixing them
        # could show a median above p95.
        median, p95, highest = (number_or_none(row[column]) for column in ("50%", "95%", "100%"))
        if row["Type"] == "GET":
            get_p95 = p95
            result = results_per_criterion({"get_p95_ms": p95})["get_p95_ms"]
        else:
            post_p95s.append(p95)
            result = results_per_criterion({"ask_full_p95_ms": p95})["ask_full_p95_ms"]
        rows.append([
            f"{row['Type']} {row['Name']}", requests, failures,
            format_pct(100 * failures / requests if requests else None),
            format_ms(median), format_ms(p95), format_ms(highest),
            verdict_text(result),
        ])
    all_ttft = []
    for use_case in USE_CASES:
        values = [float(row["ttft_ms"]) for row in ttft if row["use_case"] == use_case]
        if not values:
            continue
        all_ttft += values
        p95 = nearest_rank_percentile(values, 95)
        rows.append([
            f"TTFT {use_case}", len(values), "-", "-",
            format_ms(nearest_rank_percentile(values, 50)), format_ms(p95), format_ms(nearest_rank_percentile(values, 100)),
            verdict_text(results_per_criterion({"ttft_p95_ms": p95})["ttft_p95_ms"]),
        ])
    lines += ["### Requests (hele kørslen)", ""]
    lines += markdown_table(
        ["Request", "Antal", "Fejl", "Fejlrate", "Median (ms)", "p95 (ms)", "Max (ms)", "Kriterie for p95"], rows
    )
    lines += [
        "",
        "TTFT kommer fra `" + own_file("ttft").name + "` og dækker kun lykkede requests.",
        "",
    ]

    # Locust gives p95 per row only, so the full answer is judged on the highest p95 of
    # UC01-UC03: if each use case is below the limit, all /ask together are too.
    measured = {
        "fail_rate_pct": 100 * total_failures / total_requests if total_requests else None,
        "get_p95_ms": get_p95,
        "ttft_p95_ms": nearest_rank_percentile(all_ttft, 95),
        "ask_full_p95_ms": max((p for p in post_p95s if p is not None), default=None),
    }
    results = results_per_criterion(measured)
    shown = {
        "fail_rate_pct": format_pct(measured["fail_rate_pct"]) + " (GET og POST)",
        "get_p95_ms": format_ms(measured["get_p95_ms"]) + " ms",
        "ttft_p95_ms": format_ms(measured["ttft_p95_ms"]) + " ms (UC01 og UC02 samlet)",
        "ask_full_p95_ms": format_ms(measured["ask_full_p95_ms"]) + " ms (højeste p95 af UC01-UC03)",
    }
    lines += ["### Acceptkriterier (hele kørslen)", ""]
    lines += markdown_table(
        ["Kriterie", "Målt", "Resultat"],
        [[text, shown[key], verdict_text(results[key])] for key, text, _ in CRITERIA],
    )
    lines += ["", f"Alle kriterier: {verdict_text(meets_all(results))}.", ""]

    steps = read_csv(own_file("steps"))
    phases = read_csv(own_file("phases"))
    if steps:
        lines += phase_table("Trin (stress test)", steps, "Trin")
        lines += stress_n_and_break_point(steps)
    elif phases:
        lines += phase_table("Faser", phases, "Fase")
        # A load test is judged only on the stable part; the ramps have fewer users.
        stable = [row for row in phases if row["phase"] == "stable"]
        if stable:
            passed = meets_all(results_per_criterion(criteria_values_of(stable[0])))
            lines += [f"**Load testen vurderes på fasen `stable`: {verdict_text(passed)}.**", ""]

    docker = docker_maximums(folder / "docker_stats.csv")
    if docker:
        lines += docker_table(docker)

    return lines


def criteria_values_of(row):
    """The criteria values of a step or phase row, as numbers or None."""
    return {key: number_or_none(row.get(key)) for key, _, _ in CRITERIA}


def phase_table(title, rows, label):
    # Judged again from the measured values, so a change in criteria.py applies without rerunning the tests.
    table_rows = []
    for row in rows:
        results = results_per_criterion(criteria_values_of(row))
        broken = [CRITERION_TEXT[key] for key, result in results.items() if result is False]
        table_rows.append([
            row["phase"], row["users"], row["requests"], format_pct(number_or_none(row["fail_rate_pct"])),
            format_ms(number_or_none(row["get_p95_ms"])), format_ms(number_or_none(row["ttft_p95_ms"])),
            format_ms(number_or_none(row["ask_full_p95_ms"])),
            verdict_text(meets_all(results)), "; ".join(broken) or "-",
        ])
    lines = [f"### {title}", ""]
    lines += markdown_table(
        [label, "Brugere", "Requests", "Fejlrate", "GET p95 (ms)", "TTFT p95 (ms)", "Fuldt svar p95 (ms)",
         "Alle kriterier", "Brudte kriterier"],
        table_rows,
    )
    return lines + [""]


def stress_n_and_break_point(steps):
    """N = the last step that meets all criteria; break point = the first step that does not."""
    limit = None
    break_point = None
    for row in steps:
        if meets_all(results_per_criterion(criteria_values_of(row))):
            limit = int(row["users"])
        else:
            break_point = int(row["users"])
            break
    lines = []
    if limit is None:
        lines.append("**N: intet trin bestod alle kriterier.**")
    else:
        lines.append(f"**N = {limit} brugere** (højeste trin, hvor alle kriterier holder).")
    if break_point is None:
        lines.append("**Brudpunkt: ikke nået.** Alle trin bestod. Øg brugertallet for at finde grænsen.")
    else:
        lines.append(f"**Brudpunkt = {break_point} brugere** (første trin, hvor et kriterie brydes).")
    return lines + [""]


def docker_maximums(path):
    """The highest CPU % and RAM (MiB) per app container in docker_stats.csv (no header line).

    A row looks like: 1796710005,llm-exam-api-1,12.34%,512.3MiB / 7.6GiB
    Other containers, and "--" (shown while a container starts), are skipped.
    """
    if not path.exists():
        return {}
    highest = {}
    with open(path, encoding="utf-8", newline="") as file:
        for row in csv.reader(file):
            if len(row) != 4:
                continue
            _, name, cpu, memory = (cell.strip() for cell in row)
            # Docker Compose names containers <project>-<service>-<number>, e.g. llm-exam-api-1.
            service = next((s for s in CONTAINERS if re.search(rf"(^|[-_]){s}([-_]\d+)?$", name)), None)
            if service is None:
                continue
            values = highest.setdefault(service, {"cpu": None, "mem": None})
            for key, value in (("cpu", parse_percent(cpu)), ("mem", parse_mib(memory.split("/")[0]))):
                if value is not None and (values[key] is None or value > values[key]):
                    values[key] = value
    return highest


def parse_percent(text):
    """'12.34%' -> 12.34, or None for '--'."""
    try:
        return float(text.strip().rstrip("%"))
    except ValueError:
        return None


MEMORY_UNITS = {"B": 1 / 2**20, "KiB": 1 / 2**10, "MiB": 1, "GiB": 2**10, "TiB": 2**20,
                "kB": 1e3 / 2**20, "MB": 1e6 / 2**20, "GB": 1e9 / 2**20, "TB": 1e12 / 2**20}


def parse_mib(text):
    """Docker's memory text in MiB: '512.3MiB' -> 512.3, '1.2GiB' -> 1228.8, or None."""
    match = re.fullmatch(r"\s*([\d.]+)\s*([A-Za-z]+)\s*", text)
    if not match or match.group(2) not in MEMORY_UNITS:
        return None
    return float(match.group(1)) * MEMORY_UNITS[match.group(2)]


def docker_table(highest):
    def format_value(value, unit):
        return "-" if value is None else f"{value:.1f} {unit}"

    lines = ["### Containerne under testen (`docker_stats.csv`)", ""]
    lines += markdown_table(
        ["Container", "Maks CPU", "Maks RAM"],
        [[service, format_value(highest[service]["cpu"], "%"), format_value(highest[service]["mem"], "MiB")]
         for service in CONTAINERS if service in highest],
    )
    lines += ["", "CPU er i procent af én kerne, som `docker stats` viser den, så den kan gå over 100 %.", ""]
    return lines


def main():
    parser = argparse.ArgumentParser(description="Summarise test results in a Markdown file.")
    parser.add_argument("folders", nargs="*", type=Path, default=[DEFAULT_RESULTS],
                        help="test folders, or a folder that holds test folders (default perf/results)")
    parser.add_argument("--output", type=Path, default=DEFAULT_RESULTS / "summary.md",
                        help="the Markdown file to write (default perf/results/summary.md)")
    args = parser.parse_args()

    folders = find_test_folders(args.folders)
    if not folders:
        raise SystemExit(f"No Locust results (*_stats.csv) found in: {', '.join(map(str, args.folders))}")

    lines = [
        "# Resultater af performance-testene",
        "",
        f"Lavet af `perf/summarize.py` {time.strftime('%Y-%m-%d %H:%M')}.",
        "",
        "Acceptkriterier (fra `perf/criteria.py`):",
        "",
    ]
    lines += [f"- {text}" for _, text, _ in CRITERIA]
    lines.append("")
    for folder in folders:
        lines += summarize_test(folder)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {args.output} ({len(folders)} tests: {', '.join(folder.name for folder in folders)})")


if __name__ == "__main__":
    main()
