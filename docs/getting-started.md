# Getting started with quiescent-data-pipelines

For your first day in this repo. It helps to know some Python and SQL. You need no credentials: the tests
build their own database and fill it with made-up rows.

First time in the data repos? Read
[how the three fit together](https://github.com/quiescent-app/quiescent-dbt/blob/main/docs/how-the-repos-fit-together.md).

## Install

- [Git](https://git-scm.com/downloads) and `make`. On a Mac, `xcode-select --install` gives you both.
- [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs Python and everything else.
- [Docker Desktop](https://docs.docker.com/get-started/get-docker/) or another Docker. It must be running
  when you run the tests.

These steps were tried on a Mac. On Windows, use
[WSL](https://learn.microsoft.com/windows/wsl/install), because the Makefile needs a Unix shell. Nobody has
tried that yet, so tell us how it goes.

## Run it

Start in the folder that holds your Quiescent repos. The tests build their database from the app's own
migrations, so the app must sit next to this repo. Skip the first line if it already does.

```bash
git clone https://github.com/quiescent-app/quiescent.git
git clone https://github.com/quiescent-app/quiescent-data-pipelines.git
cd quiescent-data-pipelines
make setup
make test
```

If you see `Cannot connect to the Docker daemon`, start Docker. If you see `The container name
"/quiescent-pipelines-test" is already in use`, run `docker stop quiescent-pipelines-test` and try again.

## Follow the data to the dashboard

Made-up readers can travel the whole way on your laptop, without a password. You need the other two data repos
next to this one. Skip the first two lines if they already are.

```bash
git clone https://github.com/quiescent-app/quiescent-dbt.git ../quiescent-dbt
git clone https://github.com/quiescent-app/quiescent-dashboard.git ../quiescent-dashboard
make demo &&
make -C ../quiescent-dbt build QUIESCENT_RAW=data/sample &&
QUIESCENT_METRICS=../quiescent-dbt/data/metrics.json make -C ../quiescent-dashboard dashboard
```

1. `make demo` fills a throwaway copy of the app's tables with about 500 made-up readers. Then it runs the real
   extract three times, as on three days. On day 3 the app has fewer articles than the day before. The count of
   `reader_resources` stays the same, because the files keep what readers delete.
2. `build` turns those files into weekly totals.
3. `dashboard` opens the page. It says "Sample data, not real figures". Press Ctrl+C in the terminal to stop it.

Change something in one of the repos, and run the last three lines again to see where it shows.

## Four words you will meet

- **Extract**: copying data out of the app's database.
- **Parquet**: a file format for tables. We write one file per table.
- **DuckDB**: a database that runs inside our Python script. It reads Postgres and writes Parquet.
- **Terraform**: a tool that creates cloud resources from a file. Ours is `infra/main.tf`.

## Read these, in this order

1. [Readers' text never leaves production](adr/0001-readers-text-never-leaves-production.md): the rule behind
   the whole repo.
2. [`analytics_schema.sql`](../sql/analytics_schema.sql): the four functions that say what may be read.
3. [`pipelines/__main__.py`](../pipelines/__main__.py): the whole extract. Start at `main()` at the bottom.
   It calls the steps in order.
4. [`test_extract.py`](../tests/test_extract.py): read the test names first. They list what the extract
   promises.
5. [`daily.yml`](../.github/workflows/daily.yml): how the extract and quiescent-dbt run in production.

## First task: break a promise and see what notices

This is practice, so there is nothing to commit.

1. In `pipelines/__main__.py`, find `merge()` and delete the line
   `and user_id in (select id from new_users)`.
2. Run `make test`. `test_closed_account_is_removed_everywhere` fails, because 6 rows are left and not 5.
3. Work out whose row the sixth one is, and which promise to our readers that breaks. The README has the
   answer under "When someone asks for deletion".
4. Undo the change with `git restore pipelines`, and check that `make test` passes again.

## First team project: production setup

The code works on a test database. It has not run on the real one yet, and getting it there is your first
project as a team. The steps are in the README under [Production setup](../README.md#production-setup).

Some steps need access that only a few people have. Prepare those, then do them together on a call.

| Step | Who has to do it | What the team can do |
| --- | --- | --- |
| 1. Database | The owner of the Neon database | Read the SQL file and explain each `grant` and `revoke`. Collect the list of team and tester accounts, privately and never in an issue |
| 2. AWS | An admin of Quiescent's AWS account | Read `infra/main.tf` and write down what it creates and who may read what |
| 3. GitHub | An admin of the two repos | Check the environment and branch rules together. Prepare the list of secret names, never the values |
| 4. First run | Anyone who may run workflows here. The user count needs the Neon owner | Check that the public log shows no counts, open the dashboard, and write down what was unclear |
| 5. Nightly schedule | Anyone, with a pull request | Write it, and check the next morning that the job ran |

You are done when the job has passed two nights in a row, the dashboard's total users match Neon, and the
README describes what you really had to do.

## Next

Pick an [open issue](https://github.com/quiescent-app/quiescent-data-pipelines/issues) and read
[how we work](https://github.com/quiescent-app/.github/blob/main/CONTRIBUTING.md). To copy something new,
follow [Add a table or a column](../README.md#add-a-table-or-a-column). Run `make lint` and `make test` before
you open a pull request.
