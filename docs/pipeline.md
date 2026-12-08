```mermaid
flowchart LR
  A[Acquire CSV] --> B[Validate]
  B -->|valid| C[Clean]
  B -->|invalid| X[Error log]
  C --> D[Process codes] --> E[(Store in SQLite)] --> F[Web pages and PDF]
```
