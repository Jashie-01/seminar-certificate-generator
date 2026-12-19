```mermaid
flowchart LR
  A[Acquire CSV] --> B[Validate]
  B -->|valid| C[Clean]
  B -->|invalid| X[Error log]
  C --> D[Process certificate data] --> E[(Store in SQLite)] --> F[Serve: REST API and pages]
```

Acquire, Validate, Clean, Process, Store, and Serve are separate `PipelineStage` subclasses. `python -m pipeline.run` runs them in that order and logs records in, records out, errors, status, and elapsed time. Acquire counts CSV data rows, excluding the header, as its input records. The existing `ran_at` field groups stage logs for each run; no database column is needed.

Participant CSV files require `name` and `email`. `student_member_id` and `organization` are optional; older files using `student_id` or `member_id` are also accepted. Student/member IDs are limited to 100 characters.

Pipeline and delivery timestamps remain stored in UTC for consistent ordering, but the UI displays them in Philippine time (PHT, UTC+8) using a 12-hour clock with AM/PM.

Serve reads back the certificates stored for the current run and returns their public record fields. The REST API and application pages also serve persisted data. Email delivery runs after the pipeline and is not a pipeline stage.

For organization-hosted seminars, a completed seminar can generate requests for approved participants marked present. An administrator creates the requested certificates through this pipeline without sending them; the organization reviews and approves each certificate, and an administrator then sends it by email. Requested certificates stay hidden from participant pages and public verification until email delivery succeeds.

The admin System Pipeline page shows the latest run in stage order, including status, records in and out, errors, and elapsed time. Older runs appear in a scrollable history with a sticky table header.

The pipeline uses `Participant` and `Certificate` domain objects between Clean, Process, and Store. Invalid input raises a pipeline exception and is logged before the exception is returned to the caller.
