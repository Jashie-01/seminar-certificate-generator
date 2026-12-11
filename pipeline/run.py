"""Run all stages and log each one. CLI: python -m pipeline.run"""

import csv, io
import time
from datetime import datetime, timezone
from db import connect
from pipeline.stages import (
    Acquire,
    Validate,
    Clean,
    Process,
    Store,
    Serve,
)


def _records_in(stage, data):
    if isinstance(data, list):
        return len(data)
    if isinstance(stage, Acquire):
        return sum(1 for _ in csv.DictReader(io.StringIO(data)))
    return 1


def run_pipeline(con, text, seminar_id):
    data, log = text, []
    run_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")
    existing_codes = {
        row["code"] for row in con.execute("SELECT code FROM certificates")
    }
    for stage in (
        Acquire(),
        Validate(),
        Clean(),
        Process(seminar_id, existing_codes),
        Store(con, seminar_id),
        Serve(con, seminar_id),
    ):
        name, start = type(stage).__name__, time.perf_counter()
        count_in = _records_in(stage, data)
        try:
            data = stage.run(data)
        except Exception as exc:
            _save(con, name, count_in, 0, str(exc), start, "failed", run_at)
            raise
        else:
            _save(
                con,
                name,
                count_in,
                len(data),
                "; ".join(stage.errors),
                start,
                "done",
                run_at,
            )
            log.append((name, count_in, len(data), stage.errors))
        finally:
            con.commit()
    return log


def _save(con, name, count_in, count_out, errors, start, status, run_at):
    con.execute(
        """INSERT INTO pipeline_runs
        (stage,records_in,records_out,errors,seconds,status,ran_at)
        VALUES(?,?,?,?,?,?,?)""",
        (
            name,
            count_in,
            count_out,
            errors,
            round(time.perf_counter() - start, 4),
            status,
            run_at,
        ),
    )


if __name__ == "__main__":
    from scripts.seed import seed

    con = connect("sertipy.db")
    seed(con)
    with open("data/raw/participants.csv", encoding="utf-8") as f:
        for line in run_pipeline(con, f.read(), 1):
            print(line)
