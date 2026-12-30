# quiescent-data-pipelines

Copies usage data from Quiescent's production database (Neon Postgres) to a private S3 bucket once a day.
[quiescent-dbt](https://github.com/quiescent-app/quiescent-dbt) turns it into weekly totals, and
[quiescent-dashboard](https://github.com/quiescent-app/quiescent-dashboard) shows them.

Article text, highlights, notes, names and emails are never copied.
