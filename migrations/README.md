# Database migrations

The canonical SQLite schema API is in `app/database/schema.py`. The root
`database.py` module remains a backward-compatible import shim, and the API is
also re-exported by `app.database.migrations`. The `trades` migration rebuilds the table
transactionally when legacy columns, including `status`, are present.
