# Readers' text never leaves production

The warehouse gets ids, timestamps, counts, lengths and site domains. Article text, titles, links,
highlights, notes, names and emails stay in Neon, and the pipeline's login has no right to read them.
The Chrome Web Store's Limited Use policy lets people read user data only when it is "aggregated and
anonymized and used for internal operations", and our privacy page says usage data never contains what
someone reads, highlights or writes.

## Considered options

- **Copy the text and restrict who can query it.** Anyone who can change the daily job could still read it.
- **Copy a hashed email.** Anyone who knows an address can recompute the hash, and no metric needs it: the
  user id already joins everything.

## Consequences

Questions about what people highlight or write cannot be answered from the warehouse. Adding a column
later is easy. Removing one that was already copied is not.
