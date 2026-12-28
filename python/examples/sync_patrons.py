"""Keep your own list of patrons up to date: run it each hour, and it reads only what changed."""

from datetime import datetime, timedelta, timezone

from kohasolutions import Client

# In your program, keep the time of the last run.
# Go back a few minutes, so that nothing falls between two runs.
last_run = datetime.now(timezone.utc) - timedelta(hours=1, minutes=5)

with Client() as library:
    for patron in library.patrons.list(updated_since=last_run, order_by="patron_id"):
        print(patron.patron_id, patron.cardnumber, patron.surname, patron.expiry_date)
