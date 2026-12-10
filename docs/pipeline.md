```mermaid
flowchart LR
  A[Acquire CSV] --> B[Validate]
  B -->|valid| C[Clean]
  B -->|invalid| X[Error log]
  C --> D[Process certificate data] --> E[(Store in SQLite)] --> F[Serve: REST API and pages]
```

Acquire, Validate, Clean, Process, and Store are the pipeline stages run and logged in order by `python -m pipeline.run`. Acquire counts CSV data rows, excluding the header, as its input records. The existing `ran_at` field groups stage logs for each run; no database column is needed.

Pipeline and delivery timestamps remain stored in UTC for consistent ordering, but the UI displays them in Philippine time (PHT, UTC+8) using a 12-hour clock with AM/PM.

Serve is the REST API and application pages that use stored data, shown as the consumer of the pipeline rather than as another stage class. Email delivery runs separately after storage and is not a pipeline stage.

The admin System Pipeline page shows the latest run in stage order, including status, records in and out, errors, and elapsed time. Older runs appear in a scrollable history with a sticky table header.
