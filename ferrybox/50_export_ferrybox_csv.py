"""Export ferrybox observations inside a latitude band to CSV.

The dataset is read from a THREDDS/OPeNDAP server in contiguous blocks along
the time dimension. Each block is filtered on latitude and appended to the CSV
right away, so memory stays flat and partial output survives an interruption.

Examples
--------
Full export for MS Color Fantasy::

    uv run python ferrybox/export_ferrybox_csv.py --fantasy \
        --output ferrybox/color_fantasy_oslofjord.csv

Small test over a few days::

    uv run python ferrybox/export_ferrybox_csv.py --fantasy \
        --output /tmp/test.csv --time-start 2024-06-20 --time-end 2024-06-23
"""

import argparse
import logging
import time
from pathlib import Path

import pandas as pd
import xarray as xr

logger = logging.getLogger("export_ferrybox_csv")

SOURCES: dict[str, str] = {
    "fantasy": "https://thredds.niva.no/thredds/dodsC/datasets/nrt/color_fantasy.nc",
}

COLUMNS: list[str] = [
    "latitude",
    "longitude",
    "time",
    "temperature",
    "salinity",
    "oxygen_sat",
    "chlorophyll",
    "turbidity",
    "fdom",
    "temperature_qc",
    "salinity_qc",
    "oxygen_sat_qc",
    "chlorophyll_qc",
    "turbidity_qc",
    "fdom_qc",
]

MAX_RETRIES = 3
RETRY_WAIT_SECONDS = 10.0


def parse_args() -> argparse.Namespace:
    """Parse command line arguments.

    Returns
    -------
    argparse.Namespace
        Parsed arguments, with ``source`` set to a key of ``SOURCES``.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--fantasy",
        dest="source",
        action="store_const",
        const="fantasy",
        help="MS Color Fantasy (Oslo-Kiel), NIVA THREDDS.",
    )
    parser.add_argument("--output", type=Path, required=True, help="CSV file to write.")
    parser.add_argument(
        "--lat-min", type=float, default=59.4, help="Exclusive lower latitude bound."
    )
    parser.add_argument(
        "--lat-max", type=float, default=59.95, help="Exclusive upper latitude bound."
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=50_000,
        help="Number of time steps fetched per OPeNDAP request.",
    )
    parser.add_argument(
        "--time-start", type=str, default=None, help="Optional start time (ISO 8601)."
    )
    parser.add_argument(
        "--time-end", type=str, default=None, help="Optional end time (ISO 8601)."
    )
    return parser.parse_args()


def fmt_seconds(seconds: float) -> str:
    """Format a duration as ``HH:MM:SS``.

    Parameters
    ----------
    seconds : float
        Duration in seconds.

    Returns
    -------
    str
        Formatted duration.
    """
    secs = round(seconds)
    return f"{secs // 3600:02d}:{secs % 3600 // 60:02d}:{secs % 60:02d}"


def index_range(
    ds: xr.Dataset, time_start: str | None, time_end: str | None
) -> tuple[int, int]:
    """Translate an optional time window into positional indices.

    Parameters
    ----------
    ds : xr.Dataset
        Dataset with a sorted ``time`` index.
    time_start, time_end : str or None
        Inclusive window bounds. ``None`` means open-ended.

    Returns
    -------
    tuple of int
        Start (inclusive) and stop (exclusive) index along ``time``.
    """
    times = ds.indexes["time"]
    start = (
        0
        if time_start is None
        else int(times.searchsorted(pd.Timestamp(time_start), side="left"))
    )
    stop = (
        len(times)
        if time_end is None
        else int(times.searchsorted(pd.Timestamp(time_end), side="right"))
    )
    return start, stop


def fetch_block(ds: xr.Dataset, start: int, stop: int) -> pd.DataFrame:
    """Download one block of observations, retrying on transient errors.

    Parameters
    ----------
    ds : xr.Dataset
        Lazily opened remote dataset.
    start, stop : int
        Positional slice along ``time``.

    Returns
    -------
    pd.DataFrame
        Block with one row per time step and the columns in ``COLUMNS``.
    """
    variables = [c for c in COLUMNS if c != "time"]
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            block = ds[variables].isel(time=slice(start, stop)).load()
            return block.to_dataframe().reset_index()[COLUMNS]
        except (OSError, RuntimeError) as err:
            if attempt == MAX_RETRIES:
                raise
            logger.warning(
                "Fetch [%d:%d] failed (attempt %d/%d): %s. Retrying in %.0fs.",
                start,
                stop,
                attempt,
                MAX_RETRIES,
                err,
                RETRY_WAIT_SECONDS,
            )
            time.sleep(RETRY_WAIT_SECONDS)
    raise AssertionError("unreachable")


def main() -> None:
    """Run the export."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    args = parse_args()
    url = SOURCES[args.source]

    logger.info("Opening %s", url)
    ds = xr.open_dataset(url, engine="netcdf4")
    start, stop = index_range(ds, args.time_start, args.time_end)
    total = stop - start
    if total <= 0:
        logger.warning("No time steps in the requested window. Nothing to do.")
        return
    logger.info(
        "Exporting %d time steps (%s to %s), %.4f < latitude < %.4f, chunk size %d",
        total,
        ds.time.values[start],
        ds.time.values[stop - 1],
        args.lat_min,
        args.lat_max,
        args.chunk_size,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    rows_written = 0
    t0 = time.monotonic()
    with args.output.open("w", newline="") as fh:
        for i, lo in enumerate(range(start, stop, args.chunk_size)):
            hi = min(lo + args.chunk_size, stop)
            df = fetch_block(ds, lo, hi)
            mask = (df["latitude"] > args.lat_min) & (df["latitude"] < args.lat_max)
            df = df[mask]
            df.to_csv(fh, index=False, header=(i == 0), date_format="%Y-%m-%dT%H:%M:%S")
            fh.flush()
            rows_written += len(df)

            done = hi - start
            elapsed = time.monotonic() - t0
            estimated_total = elapsed * total / done
            logger.info(
                "Steps %d/%d (%.1f%%), kept %d in block, %d written | "
                "elapsed %s, remaining %s, total ~%s",
                done,
                total,
                100.0 * done / total,
                len(df),
                rows_written,
                fmt_seconds(elapsed),
                fmt_seconds(estimated_total - elapsed),
                fmt_seconds(estimated_total),
            )

    logger.info(
        "Done. Wrote %d rows to %s in %s",
        rows_written,
        args.output,
        fmt_seconds(time.monotonic() - t0),
    )
    if rows_written == 0:
        logger.warning("No observations matched the latitude band.")


if __name__ == "__main__":
    main()
