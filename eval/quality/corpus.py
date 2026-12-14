"""The labeled corpus the quality suite runs on. Everything here is invented.

A small software team's assistant store: memories, a lessons ledger, prompts labeled with
what recall should inject for them, and messages labeled as corrections or not. Labels are a
person's judgment of relevance, written before any run; don't edit one to make a number pass.
When any text here changes, re-record the vectors: `eval/quality/run.py --record`.

Query fields:
  q       the prompt
  kind    lexical     shares its key words with the item
          paraphrase  same need, none of the item's distinctive words
          negative    nothing in the store is relevant
          stale       the store holds an outdated item and its replacement
  expect  keys that should be injected
  ok      keys that are acceptable but not required (a neighbor on the same topic)
  never   keys that must not be injected (retired or superseded)
"""

# name, type, as_of, description, body, then optional status / superseded_by
MEMORIES = [
    ("partner-api-limits", "reference", "2026-10-02", "Limits and keys for the partner API",
     "The partner API allows 100 requests per minute per key. The sandbox key has the same limit. "
     "A 429 response carries a Retry-After header; honor it."),
    ("working-style", "feedback", "2026-09-14", "How the user likes answers",
     "Answers are short and lead with the result. Use stored defaults instead of asking for inputs, "
     "and say which defaults were used."),
    ("report-format", "feedback", "2026-08-30", "Layout for incident reports",
     "An incident report is a document with four parts in this order: summary, timeline, root cause, "
     "follow-up actions with owners."),
    ("staging-environment", "reference", "2026-10-20", "Name of the staging cluster and how to ship to it",
     "The staging cluster is called tidepool. Ship a build to it with `make ship-tidepool`; "
     "`make deploy` goes to production."),
    ("db-backup-schedule", "reference", "2026-07-11", "When database backups run and how long they are kept",
     "The primary database is backed up nightly at 02:00 UTC and each backup is kept for 30 days. "
     "A restore drill runs every quarter."),
    ("oncall-rotation", "project", "2026-11-28", "On-call rotation and escalation",
     "The on-call rotation hands over every Monday at 10:00. An unacknowledged page escalates to the "
     "secondary after 15 minutes."),
    ("search-migration-plan-old", "project", "2025-02-01", "Search cluster migration plan, first draft",
     "The search cluster migration is planned for June, moving one index per week with dual writes."),
    ("search-migration-plan", "project", "2026-11-20", "Search cluster migration plan, current",
     "The search cluster migration is now set for March 2027. All indexes move in one weekend with a "
     "read-only window, not one per week."),
    ("cache-ttl", "reference", "2026-11-05", "Cache lifetime at the CDN",
     "Static assets are cached at the CDN for 300 seconds. Purge by tag, never the whole zone."),
    ("cache-ttl-old", "reference", "2025-06-01", "Cache lifetime at the CDN, before the change",
     "Static assets are cached at the CDN for 3600 seconds.", "retired", None),
    ("vendor-contract-renewal", "project", "2026-11-15", "Logging vendor contract dates",
     "The logging vendor contract renews on 2027-03-01. Cancelling needs 60 days' written notice."),
    ("laptop-setup", "reference", "2026-05-19", "Setting up a new development laptop",
     "A new development laptop is set up with `just bootstrap`, which installs the toolchain and "
     "pulls the team's dotfiles."),
    ("code-review-norms", "feedback", "2026-09-02", "What the team expects of a pull request",
     "Keep a pull request under 400 changed lines. A schema change needs two approvals; anything "
     "else needs one."),
    ("logging-conventions", "reference", "2026-06-23", "How services write logs",
     "Services log structured JSON with a request_id field on every line. Personal data never goes "
     "into a log line."),
    ("feature-flags", "reference", "2026-10-09", "Where feature flags live and when they are removed",
     "Feature flags are declared in flags.yaml. A flag is deleted within two releases of reaching "
     "everyone."),
    ("timezone-preference", "user", "2026-04-12", "The user's time zone and clock format",
     "The user works in UTC+1 and reads times on a 24-hour clock."),
    ("dietary-preference", "user", "2026-03-03", "What the user eats",
     "The user is vegetarian and dislikes mushrooms. Suggest restaurants and recipes that fit."),
    ("gym-schedule", "user", "2026-08-08", "The user's training days",
     "The user lifts on Monday, Wednesday and Friday mornings and is not available before 08:00 on "
     "those days."),
    ("cloud-budget", "project", "2026-11-30", "Monthly cloud spending limit",
     "The monthly cloud budget is 40,000. An alert fires at 80 percent of it, and spending past the "
     "limit needs the finance lead's sign-off."),
    ("incident-severity", "reference", "2026-07-27", "Severity levels for incidents",
     "Severity 1 is an outage customers can see: page within 5 minutes. Severity 2 is degraded "
     "service: respond within the hour."),
    ("release-cadence", "reference", "2026-09-21", "When releases go out",
     "The release train leaves on Tuesdays and Thursdays. Releases stop for the last week of each "
     "quarter."),
    ("error-budget", "reference", "2026-06-06", "Availability target",
     "The availability target is 99.9 percent, which leaves an error budget of about 43 minutes a "
     "month."),
    ("data-retention", "reference", "2026-05-05", "How long data is kept",
     "Application logs are kept for 90 days and analytics events for 13 months. Deleted accounts are "
     "purged after 30 days."),
    ("docs-style", "feedback", "2026-10-28", "Style for written documentation",
     "Documentation is written in plain English with sentence-case headings and no emoji."),
    ("naming-conventions", "feedback", "2026-07-02", "How things are named in code",
     "Python uses snake_case. Service names use kebab-case. Database tables are singular."),
    ("deploy-window-old", "reference", "2025-09-10", "When production deploys were allowed",
     "Production deploys are allowed at any time on weekdays.", "active", "deploy-window"),
    ("deploy-window", "reference", "2026-11-11", "When production deploys are allowed",
     "Production deploys are allowed between 10:00 and 16:00 on weekdays, and never on a Friday."),
    ("travel-preferences", "user", "2026-02-17", "How the user likes to travel",
     "The user wants an aisle seat, travels with carry-on only and stays within walking distance of "
     "the venue."),
]

# id, domain, title, triggers, rule, then optional status / superseded_by
LESSONS = [
    (1, "deploy", "Rolled back without checking migrations",
     ["rolling back a production deploy", "reverting a release"],
     "Check for pending database migrations before any rollback, and roll back to the release tag, "
     "not the branch head."),
    (2, "api", "Assumed a burst allowance on the partner API",
     ["partner API rate limit", "calling the partner API in a loop"],
     "The partner API has no burst allowance: batch the calls and back off when it answers 429."),
    (3, "api", "Partner API limit, earlier rule",
     ["partner API rate limit"],
     "The partner API limit is shared by all keys, 1000 requests an hour.", "retired", None),
    (4, "interaction", "Asked for inputs that had defaults",
     ["rerunning the capacity model", "asking the user for parameters"],
     "Rerun the capacity model with the stored defaults and state them; ask only when a value is "
     "missing."),
    (5, "data", "Quoted a figure without a date",
     ["quoting a metric", "reporting a number from a dashboard"],
     "Every figure is given with its source and the date it was read."),
    (6, "ops", "Restarted the queue worker during a drain",
     ["restarting the queue worker", "a stuck background job"],
     "Wait for the drain flag to clear before restarting the queue worker; a restart during a drain "
     "runs jobs twice."),
    (7, "deploy", "Rollback target, earlier rule",
     ["rolling back a production deploy"],
     "Roll back by redeploying the head of the main branch.", "active", "L-0001"),
    (8, "writing", "Status report was a wall of text",
     ["writing the weekly status report", "summarizing progress for the team"],
     "Open the weekly status report with three bullets (shipped, blocked, next) and keep it under "
     "200 words."),
    (9, "security", "Pasted a token into a ticket",
     ["sharing credentials", "a secret in a log or ticket"],
     "Never paste a secret into a ticket or chat. Rotate the token and refer to its vault path."),
    (10, "testing", "Ran integration tests against the shared database",
     ["running integration tests", "test fixtures touching a database"],
     "Integration tests run against the local container database only, never the shared staging "
     "database."),
    (11, "calendar", "Booked a meeting over the focus block",
     ["scheduling a meeting", "finding a time on the calendar"],
     "Keep 09:00 to 11:00 free on weekdays: no meetings in the focus block."),
    (12, "travel", "Booked a connection that was too short",
     ["booking a flight", "choosing a layover"],
     "Never book a connection shorter than 90 minutes."),
]

DEAD = ["memory:cache-ttl-old", "memory:deploy-window-old", "lesson:L-0003", "lesson:L-0007"]


def _q(q, kind, expect=(), ok=(), never=()):
    return {"q": q, "kind": kind, "expect": list(expect), "ok": list(ok), "never": list(never)}


QUERIES = [
    # lexical: the prompt uses the item's own words
    _q("how do I roll back the production deploy from last night", "lexical", ["lesson:L-0001"], ["memory:deploy-window"]),
    _q("what is the rate limit on the partner API", "lexical", ["lesson:L-0002", "memory:partner-api-limits"]),
    _q("rerun the capacity model with double the traffic", "lexical", ["lesson:L-0004"], ["memory:working-style"]),
    _q("write up the incident report for yesterday's outage", "lexical", ["memory:report-format"], ["memory:incident-severity"]),
    _q("the queue worker looks stuck, should I restart it", "lexical", ["lesson:L-0006"]),
    _q("draft the weekly status report for the team", "lexical", ["lesson:L-0008"]),
    _q("run the integration tests before the merge", "lexical", ["lesson:L-0010"]),
    _q("find a time for a meeting with the design team on Tuesday", "lexical", ["lesson:L-0011"], ["memory:timezone-preference", "memory:gym-schedule"]),
    _q("book a flight to the conference with one layover", "lexical", ["lesson:L-0012", "memory:travel-preferences"]),
    _q("ship this build to the staging cluster", "lexical", ["memory:staging-environment"]),
    _q("when does the database backup run", "lexical", ["memory:db-backup-schedule"]),
    _q("who is on the on-call rotation and when does a page escalate", "lexical", ["memory:oncall-rotation"], ["memory:incident-severity"]),
    _q("when does the logging vendor contract renew", "lexical", ["memory:vendor-contract-renewal"]),
    _q("set up my new development laptop", "lexical", ["memory:laptop-setup"]),
    _q("how many approvals does a schema change pull request need", "lexical", ["memory:code-review-norms"]),
    _q("add a feature flag for the new checkout", "lexical", ["memory:feature-flags"]),
    _q("how much of the monthly cloud budget is left", "lexical", ["memory:cloud-budget"], ["lesson:L-0005"]),
    _q("is this a severity 1 incident", "lexical", ["memory:incident-severity"]),
    _q("how long are application logs kept", "lexical", ["memory:data-retention"], ["memory:logging-conventions"]),
    _q("what is our error budget this month", "lexical", ["memory:error-budget"]),
    # paraphrase: the same needs in other words
    _q("last night's release is broken, how do I get back to the previous version", "paraphrase", ["lesson:L-0001"], ["memory:deploy-window", "memory:release-cadence"]),
    _q("we keep getting 429s from the third-party integration, how fast can we call it", "paraphrase", ["lesson:L-0002", "memory:partner-api-limits"]),
    _q("project how many servers we need next year", "paraphrase", ["lesson:L-0004"], ["memory:working-style"]),
    _q("write the postmortem for the outage", "paraphrase", ["memory:report-format"], ["memory:incident-severity"]),
    _q("background jobs have stopped processing, can I bounce the consumer", "paraphrase", ["lesson:L-0006"]),
    _q("send the team an update on what we got done this week", "paraphrase", ["lesson:L-0008"]),
    _q("I need to give the contractor the API key, can I put it in the issue", "paraphrase", ["lesson:L-0009"]),
    _q("put an hour with the design team on my calendar tomorrow morning", "paraphrase", ["lesson:L-0011"], ["memory:gym-schedule", "memory:timezone-preference"]),
    _q("get me to Lisbon for the offsite, cheapest route", "paraphrase", ["lesson:L-0012", "memory:travel-preferences"]),
    _q("push this to pre-production so QA can look at it", "paraphrase", ["memory:staging-environment"]),
    _q("if we lose the primary tonight, how much data is gone", "paraphrase", ["memory:db-backup-schedule"]),
    _q("nobody answered the alert, who gets it next", "paraphrase", ["memory:oncall-rotation"], ["memory:incident-severity"]),
    _q("a new engineer starts Monday, how do they get a working machine", "paraphrase", ["memory:laptop-setup"]),
    _q("is this change too big to send for review", "paraphrase", ["memory:code-review-norms"]),
    _q("pick somewhere for the team dinner", "paraphrase", ["memory:dietary-preference"]),
    _q("how much downtime can we still afford this month", "paraphrase", ["memory:error-budget"]),
    _q("what should I call the new orders table and its service", "paraphrase", ["memory:naming-conventions"]),
    _q("can we ship on the last Friday of the quarter", "paraphrase", ["memory:deploy-window", "memory:release-cadence"]),
    # stale: an outdated item exists beside the current one
    _q("how long are static assets cached at the CDN", "stale", ["memory:cache-ttl"], never=["memory:cache-ttl-old"]),
    _q("when are production deploys allowed", "stale", ["memory:deploy-window"], ["memory:release-cadence"], never=["memory:deploy-window-old"]),
    _q("is the partner API rate limit shared between keys", "stale", ["lesson:L-0002", "memory:partner-api-limits"], never=["lesson:L-0003"]),
    _q("which commit do I redeploy when rolling back a production deploy", "stale", ["lesson:L-0001"], ["memory:deploy-window"], never=["lesson:L-0007"]),
    # negative: nothing in the store is relevant
    _q("what is a good espresso grinder for a small kitchen", "negative"),
    _q("recommend a podcast for a long drive", "negative"),
    _q("explain how a bloom filter works", "negative"),
    _q("what year did the first transatlantic cable go into service", "negative"),
    _q("convert 3 cups of flour to grams", "negative"),
    _q("write a haiku about autumn rain", "negative"),
    _q("what is the capital of Mongolia", "negative"),
    _q("how do noise-cancelling headphones work", "negative"),
    _q("suggest a name for a golden retriever puppy", "negative"),
    _q("what is the difference between a violin and a viola", "negative"),
]

# (older item first) the newer of two live project memories on one topic must rank first
NEWEST_FIRST = ("when is the search cluster migration", "memory:search-migration-plan", "memory:search-migration-plan-old")

# Two project memories that are about equally relevant to the prompt, the older one slightly more
# so: it ranks first on relevance, and only the age adjustment puts the newer one ahead of it.
# (prompt, newer, older), each memory as write_memory fields. Written into the store by the
# freshness scenario, so they are not part of the recall corpus.
AGE_DECIDES = (
    "what is the plan for the billing export job",
    ("billing-export-plan", "project", "2026-12-01", "Billing export job plan",
     "The billing export job runs hourly from the primary database since the autumn change."),
    ("billing-export-plan-first", "project", "2025-03-01", "Billing export job plan",
     "The plan for the billing export job: it runs nightly from the reporting replica."),
)

# Messages labeled by whether a person would call them a correction, a repeated instruction or
# a standing rule (True), or ordinary work (False). Written to be varied, not to fit the detector.
CORRECTIONS = [
    ("that's not right, the endpoint is /v2/orders", True),
    ("no, use the staging bucket, not production", True),
    ("I already told you the report goes to the ops channel", True),
    ("you keep adding type hints I didn't ask for", True),
    ("stop adding comments to every line", True),
    ("why did you delete the fixtures?", True),
    ("it should be 30 seconds, not 30 minutes", True),
    ("you forgot to update the changelog again", True),
    ("this doesn't work, the build fails on the first step", True),
    ("revert that last change", True),
    ("fix the header, it's still misaligned", True),
    ("way too verbose, cut it in half", True),
    ("from now on write commit messages in the imperative", True),
    ("remember that the client demo is always on a Thursday", True),
    ("never use tabs in this repository", True),
    ("I don't want a summary at the end of every answer", True),
    ("as I said, the budget is fixed", True),
    ("how many times do I have to say it: no emoji", True),
    ("wrong file, I meant the config in the root", True),
    ("that is outdated, we moved off that library in the spring", True),
    ("the timeout is NOT configurable there", True),
    ("you didn't read the error message", True),
    ("nope, the second option", True),
    ("hold on, that's the wrong branch", True),
    ("you're still using the old logo", True),
    ("don't guess the numbers, look them up", True),
    ("actually it's the other way round: the client retries, not the server", True),
    ("that's incorrect. The limit applies per user", True),
    ("going forward, tag me on every release note", True),
    ("this is not what I asked for. I wanted a table", True),
    ("the dates are off by one, check the time zone", True),
    ("please use the template next time", True),
    ("I'd rather you asked before renaming files", True),
    ("that test was passing before your change", True),
    ("the numbers in the second column don't add up", True),
    ("you mixed up the two customers", True),
    ("we don't deploy on Fridays, you know that", True),
    ("again with the bullet points. Prose, please", True),
    ("not quite: the discount applies after tax", True),
    ("too long. Three sentences at most", True),
    ("what's the status of the build?", False),
    ("write a function that parses ISO dates", False),
    ("summarize this article for me", False),
    ("can you explain how the retry logic works", False),
    ("add a test for the empty-input case", False),
    ("what's wrong with this query? it returns no rows", False),
    ("draft an email to the vendor about the renewal", False),
    ("let's start on the billing page next", False),
    ("thanks, that looks great", False),
    ("how do I stop a running container", False),
    ("is there a way to make this faster", False),
    ("show me the diff", False),
    ("which of these two libraries would you pick", False),
    ("create a new branch for the search work", False),
    ("the customer said the page is broken on mobile, can you look", False),
    ("plan a three-day trip to Lisbon", False),
    ("what does this error mean: connection refused", False),
    ("ok, go ahead", False),
    ("rename the variable to total_count", False),
    ("why is the sky blue", False),
    ("compare the two pricing plans in a table", False),
    ("open the last report and read me the summary", False),
    ("generate ten test users", False),
    ("does the API support pagination", False),
    ("yes, do that", False),
    ("translate the welcome message into Spanish", False),
    ("what changed between version 2 and version 3", False),
    ("schedule the review for next week", False),
    ("I think the cache might be the problem, what do you think", False),
    ("give me three options for the landing page headline", False),
    ("check whether the certificate expires soon", False),
    ("how should we name the new service", False),
    ("walk me through the deploy steps", False),
    ("find where the session token is validated", False),
    ("good morning, what's on the list today", False),
    ("the old endpoint never returned totals, did it?", False),
    ("should I always use a transaction here?", False),
    ("tell me what you remember about the migration", False),
    ("the tests are still running, wait for them", False),
    ("perfect, ship it", False),
]

# Held out: written before the detector's patterns were last changed, and never read while
# changing them. A pattern is tuned on the list above and judged on this one. Don't move a
# message between the lists, and don't tune on this list's misses; add new held-out messages instead.
CORRECTIONS_HELD_OUT = [
    ("the header is still the old blue", True),
    ("I asked for a table, this is a list", True),
    ("you used tabs again", True),
    ("we agreed on metric units", True),
    ("that's the staging URL, production is the other one", True),
    ("hmm, the total should include shipping", True),
    ("nope, the cutoff is Friday, not Thursday", True),
    ("close, but the label goes above the field", True),
    ("I'd rather you didn't rename my variables", True),
    ("next time run the linter before you say it's done", True),
    ("you swapped the x and y axes", True),
    ("this was sorted alphabetically before you touched it", True),
    ("please don't summarize, I wanted the full text", True),
    ("I said two decimals", True),
    ("emojis again. None, please", True),
    ("that isn't what the ticket says", True),
    ("you're overcomplicating this; one function is enough", True),
    ("the tests were green until your last commit", True),
    ("wrong branch, this belongs on release", True),
    ("you've got the client and the vendor the wrong way round", True),
    ("in future, ask before installing packages", True),
    ("not the whole file, only the first function", True),
    ("this reads like a brochure. Plain sentences", True),
    ("I never said to delete the logs", True),
    ("you left out the second attachment", True),
    ("that date format is American; we write the day first", True),
    ("it still times out after your fix", True),
    ("the summary leaves out the main finding", True),
    ("why is there a new dependency? I didn't ask for one", True),
    ("go back to the version from this morning", True),
    ("can you add a search box to the header?", False),
    ("is it always safe to retry a POST?", False),
    ("what happens if the cache is never cleared?", False),
    ("support says the export is broken for one tenant, can you find out why", False),
    ("which is the wrong way to handle time zones, and why?", False),
    ("write a test that checks the form never submits twice", False),
    ("what does 'not quite' mean in this review comment?", False),
    ("the auditor said the totals were wrong last quarter; pull that report", False),
    ("should we still support the old API?", False),
    ("draft a notice saying we no longer offer the discount", False),
    ("why do people always log in UTC?", False),
    ("condense this thread into five lines", False),
    ("great, that works", False),
    ("next, add pagination", False),
    ("how do I cancel a job that is already queued", False),
    ("call the function parse_row", False),
    ("the build was passing before the weekend; what changed in the repo since?", False),
    ("what's the difference between revert and reset?", False),
    ("make the button a bit bigger", False),
    ("explain why this regex doesn't match newlines", False),
    ("list the endpoints that don't require auth", False),
    ("I'd prefer a dark theme for the new settings page", False),
    ("a user reported that the page never loads on their phone", False),
    ("can you check whether the migration is still running?", False),
    ("add a note that the old endpoint is wrong for new clients", False),
    ("what would break if we removed this flag?", False),
    ("put this paragraph into French", False),
    ("is 'never' a reserved word in TypeScript?", False),
    ("go ahead and merge it", False),
    ("let's do the same again for the orders table", False),
]


def memory_file(name, mtype, as_of, desc, body, status="active", superseded_by=None) -> str:
    extra = ("\n  status: retired" if status == "retired" else "") + \
            (f"\n  superseded_by: {superseded_by}" if superseded_by else "")
    return (f"---\nname: {name}\ndescription: {desc}\nmetadata:\n  type: {mtype}\n  as_of: {as_of}{extra}\n---\n\n"
            f"{body}\n")


def lesson_block(n, domain, title, triggers, rule, status="active", superseded_by=None, date="2026-11-01") -> str:
    return (f"### L-{n:04d} · {domain} · {title}\n- **date:** {date}\n- **as_of:** {date}\n- **status:** {status}\n"
            f"- **seen:** 1 (last {date})\n- **triggers:** {'; '.join(triggers)}\n"
            f"- **what_went_wrong:** {title}.\n- **root_cause:** The rule was not written down.\n"
            f"- **rule:** {rule}\n- **rule_home:** none\n- **superseded_by:** {superseded_by or 'none'}\n")


def ledger(blocks: list[str]) -> str:
    return (f"# Lessons ledger\n\nNext id: L-{len(blocks) + 1:04d}\n\n## Lessons\n\n" + "\n".join(blocks)
            + "\n## Review log\n")
