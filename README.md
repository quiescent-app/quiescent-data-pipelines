# quiescent-data-pipelines

Copies usage data from Quiescent's production database (Neon Postgres) to a private S3 bucket.
[quiescent-dbt](https://github.com/quiescent-app/quiescent-dbt) turns it into weekly totals, and
[quiescent-dashboard](https://github.com/quiescent-app/quiescent-dashboard) shows them.

Article text, highlights, notes, names and emails are never copied.
[Why](docs/adr/0001-readers-text-never-leaves-production.md).

**New here?** Start with [getting started](docs/getting-started.md), or see
[how the three data repos fit together](https://github.com/quiescent-app/quiescent-dbt/blob/main/docs/how-the-repos-fit-together.md).

## Run it locally

1. `make setup`
2. `make test` runs everything against a throwaway Postgres. It needs Docker, and the
   [app repo](https://github.com/quiescent-app/quiescent) checked out next to this one as `../quiescent`.
3. `make demo` fills a throwaway copy of the app's tables with made-up readers and runs the real extract on it.
   [Follow them to the dashboard](docs/getting-started.md#follow-the-data-to-the-dashboard).
4. To copy real rows from the dev database, `cp .env.example .env`, fill it in, and run `make extract`.
   The files land in `data/raw/`.

**Never point `QUIESCENT_RAW` at the production bucket from a laptop.** The files keep rows that are
missing from the database, so dev rows would stay in the production figures for good.

## What a run does

1. Calls the four functions in [`sql/analytics_schema.sql`](sql/analytics_schema.sql). They are all the
   pipeline's login can read. [Why functions](docs/adr/0002-functions-not-views.md).
2. Merges the result into the previous files:
   - A row the app deleted stays, with the date in `deleted_on`. A save still happened, even if the reader
     tidied it away later.
   - An account that was closed disappears with all its rows, as the privacy page promises.
   - A visit collects the days it was read on in `active_days`. The app only keeps its latest time, and
     changes that when a forgotten tab is closed, so a later day counts only if the reading position moved.
3. Stops without writing if `users` is empty, if more than 20% of the last run's accounts are missing, or if
   one of the previous files is. `--force` overrides it.
4. Writes one Parquet file per table.

## Daily job

[`daily.yml`](.github/workflows/daily.yml) runs this extract, then `dbt build` from quiescent-dbt, which
publishes the totals. A failure posts to Slack.

It starts only by hand for now. Switching the nightly schedule on is the last step of the
[production setup](#production-setup).

Two things to know:

- **The log is public.** It shows table names and never row counts. Keep it that way.
- **GitHub turns a schedule off after 60 days without a commit here.** No alert can fire for a job that
  never starts, so the dashboard shows the age of its data. To turn it back on: Actions, daily, Enable.

## When someone asks for deletion

The privacy page promises that everything is gone within 30 days of their email. The first run after their
account is deleted in Neon drops their rows, and S3 removes the old versions of the files about two weeks
later. So delete the account within two weeks of the email, and do not leave a broken job longer than that.
Until the nightly schedule is on, start that run by hand on the day you delete the account.

## Production setup

Once per environment, in this order.
[Who can do which step](docs/getting-started.md#first-team-project-production-setup).

1. **Database.** As the database owner, run `sql/analytics_schema.sql`, then the two statements in its
   header: one sets the login's password, one lists the team's accounts.
2. **AWS.** As an admin of Quiescent's account, run `terraform init` and `terraform apply` in `infra/`.
   Then create an access key for the `quiescent-dashboard` user in the console and share it privately with
   whoever runs the dashboard.
3. **GitHub.** The `production` environment of this repo must accept deployments from `main` only. Check
   that under Settings, Environments first: any other branch could change the job and read the secrets.
   The job also runs whatever is on `main` of quiescent-dbt, so require a pull request for `main` in both
   repos. Then add the secrets to the environment:

   | Secret | Value |
   | --- | --- |
   | `PGHOST` | Neon's direct host, without `-pooler` |
   | `PGPASSWORD` | The `quiescent_reader` password. Never the owner's |
   | `AWS_ROLE_ARN` | `role_arn` from Terraform |
   | `QUIESCENT_BUCKET` | `bucket` from Terraform |
   | `SLACK_BOT_TOKEN`, `SLACK_CHANNEL_ID` | Same as the app repo |

4. **First run.** Actions, daily, Run workflow. Then compare the dashboard's total users with Neon. The
   dashboard stops at the last finished week, so the query does too:

   ```sql
   select count(*) from public.users
   where created_at < date_trunc('week', now(), 'UTC')
     and id not in (select user_id from analytics.internal_users);
   ```

5. **Nightly schedule.** Once a run by hand has passed, open a pull request that puts the schedule into
   `daily.yml`, so that it reads as below. Before that, the job would fail every night, and so would its Slack
   alert.

   ```yaml
   on:
     schedule:
       - cron: "17 2 * * *" # GitHub delays or drops jobs at the start of an hour
     workflow_dispatch:
       inputs:
         force:
           description: Accept many closed accounts or a new table (README, "When a run fails")
           type: boolean
   ```

   In the same pull request, delete the comment above `on:` and the two sentences under
   [Daily job](#daily-job) that say it starts by hand.

## Add a table or a column

1. Add it to `sql/analytics_schema.sql`. Ids, dates, counts and lengths only.
2. Add it to `TABLES` in `pipelines/__main__.py`, the list of all that may leave the database.
3. `make test`. To try it together with a branch of quiescent-dbt, fill the new column in
   [`tests/demo.py`](tests/demo.py) and
   [follow the data to the dashboard](docs/getting-started.md#follow-the-data-to-the-dashboard).
4. Run the SQL file again on each environment, then merge. Nothing new is copied before the merge.
5. For a table, start the first job by hand with **force** ticked, because it has no previous file yet.
6. Pick it up in quiescent-dbt.

## When a run fails

- **`column ... does not exist`**: the app changed its schema. Fix the function and run the SQL file again.
- **`users is empty, or lacks more than 20%`**: check `PGHOST` and the database first. If the accounts really
  closed, start the job by hand (Actions, daily, Run workflow) with **force** ticked.
- **`The last run left no file for`**: restore that file from its old versions in S3.
- **A `relationships_` test fails**: some rows point at an article or account that is not in the files, so the
  four files come from different runs. Restore all four from one run. On a first run the gap is in the
  database itself: check its foreign keys.
- **The files hold bad rows**: S3 keeps old versions for 14 days. Restore all four files from the same run.
