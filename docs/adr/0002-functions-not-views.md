# The pipeline reads through functions, not views

The pipeline's login may call four functions in the `analytics` schema and read nothing else. Views are the
usual way to do this, but Postgres refuses to drop or retype a column that a view uses. The app's migration
runner (`drizzle-orm/neon-http`) cannot roll back, so a migration stopped halfway by our view would leave
production half-migrated. Postgres does not track what a function's quoted body reads, so the migration
goes through and our extract fails instead, which costs a day of figures and nothing else.

## Consequences

Keep the bodies quoted (`as $$ ... $$`). The newer `begin atomic` form is tracked like a view and brings the
problem back.
