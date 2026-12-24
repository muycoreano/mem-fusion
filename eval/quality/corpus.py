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


# Long memories: each is several sections in the index, with one labeled answer deep inside.
# A prompt about that answer should bring back the section that holds it, not the file's start.
def _long(intro: str, sections: list[tuple[str, str]]) -> str:
    return intro + "\n\n" + "\n\n".join(f"## {title}\n\n{text}" for title, text in sections)


LONG_MEMORIES = [
    ("warehouse-handbook", "reference", "2026-10-12", "Handbook for the regional warehouse: receiving, storage, picking and returns", _long(
        "The regional warehouse runs two shifts and ships to forty stores. This handbook is what a new shift lead reads in the first week.", [
        ("Receiving", "Trucks are booked into half-hour slots at docks one to four. A driver without a booking waits in the yard until a slot opens. Every pallet is counted against the advance shipping notice before the driver leaves, and a short count is written on the delivery note and signed by both sides. Damaged cartons are photographed on the dock, never after they have been moved."),
        ("Storage", "Fast-moving lines live in the ground-level pick faces of aisles A to D. Reserve stock goes above, oldest date at the front. Chilled goods have their own chamber, held between two and five degrees, and its door alarm sounds after ninety seconds. Aerosols and lighter fluid are kept in the caged bay at the end of aisle K, which only shift leads can unlock."),
        ("Picking", "Pickers work from handheld scanners, one store per trolley. A pick that scans short is reported at once so the store is not sent an incomplete line without a note. Heavy items go on the trolley first. The pick rate target is one hundred and forty lines an hour, measured over the shift, not per order."),
        ("Returns", "Stores send returns back on the Thursday trailer. Each return needs a returns note with the reason code. Unopened stock goes back to its pick face after a date check. Anything opened or past its date goes to the write-off cage and is logged the same day, and the write-off cage is emptied by the waste contractor every second Tuesday."),
        ("Safety", "High-visibility vests and safety shoes are worn everywhere past the red line. Forklift drivers sound the horn at every aisle end. A spill is fenced with cones before anyone fetches a mop. The fire assembly point is the staff car park by the bicycle shelter."),
    ])),
    ("instrument-room", "reference", "2026-09-30", "Care, calibration and booking rules for the shared instrument room", _long(
        "The shared instrument room has six instruments that several groups use. These rules keep them working and keep the results comparable from month to month.", [
        ("Booking", "Instruments are booked on the wall calendar in two-hour blocks, at most two blocks a day for one person. A booking not started within twenty minutes is open to anyone. Overnight runs are allowed on the plate reader and the incubator shaker only, and need a note on the door with a phone number."),
        ("The balance", "The analytical balance sits on the stone bench and is never moved. Let a sample reach room temperature before weighing it. Brush the pan after every use. It is checked each Monday with the two hundred gram reference weight, and a reading more than a tenth of a milligram off is reported before anyone else uses it."),
        ("The centrifuge", "Tubes are balanced in pairs to within a tenth of a gram. The lid is not opened until the rotor has fully stopped. The rotor is taken out and wiped at the end of each day and left upside down to dry. A cracked tube means the whole run is repeated and the bowl is disinfected."),
        ("The spectrometer", "Warm the lamp for thirty minutes before the first reading of the day. Run a blank before every batch. Cuvettes are rinsed three times with the solvent in use and handled by the frosted sides only. The spectrometer is recalibrated with the holmium filter on the first working day of each quarter, and the printout is filed in the green binder."),
        ("When something breaks", "Put the red out-of-order card on the instrument and write what happened in the fault book, with the date. Do not try a repair yourself. The service contract covers the centrifuge and the spectrometer; the balance is repaired by the supplier."),
    ])),
    ("village-hall-hire", "project", "2026-10-20", "How the village hall is hired out: rooms, prices, keys and the rules for events", _long(
        "The village hall committee hires out three rooms. This note is what the bookings volunteer works from.", [
        ("Rooms", "The main hall seats one hundred and twenty at tables or holds two hundred standing. The committee room seats sixteen around one table. The annexe has a sprung floor and mirrors and is used mostly for dance and exercise classes. The kitchen is shared and is booked with either large room, never by itself."),
        ("Prices", "Residents pay eighteen an hour for the main hall and nine for the other rooms; others pay half as much again. Regular weekly hirers get every tenth session free. A deposit of one hundred is taken for any event with a bar and returned within a week if the hall is left clean."),
        ("Keys", "The bookings volunteer hands over the key on the day and takes it back the next morning. Regular hirers use the key safe by the side door; its code is changed on the first of each month and sent to them by text. A lost key costs the hirer the price of a new lock."),
        ("Events with music", "Amplified music ends at half past eleven and the hall is empty by midnight. Doors and windows on the lane side stay shut after nine. The limiter cuts the sockets on the stage if the sound stays over the set level for ten seconds, so bands are told to do a sound check with it before guests arrive."),
        ("After the event", "Chairs go back on the trolleys in stacks of eight and tables into the store flat, not on their edges. Floors are swept, bins emptied into the wheeled bins behind the hall, and the heating turned back to the frost setting. The hirer reports breakages on the sheet by the kitchen hatch."),
    ])),
    ("bakery-production", "reference", "2026-11-03", "Daily production notes for the bakery: doughs, ovens, slicing and delivery", _long(
        "The bakery makes about nine hundred loaves a night for shops and cafes within an hour's drive. These notes describe a normal night.", [
        ("Starters and doughs", "The rye starter is fed at four in the afternoon and again at ten. White and wholemeal doughs are mixed from eleven, the enriched doughs last because they prove fastest. Dough temperature off the mixer should be twenty-four degrees; in summer the water is chilled to get there. Every batch gets a ticket with the mix time."),
        ("Shaping and proving", "Loaves are scaled by hand to within ten grams. Tin loaves prove in the cabinet for about fifty minutes, baskets on the racks under cloths for longer. A loaf is ready when a floured finger leaves a dent that springs back slowly. Overproved dough is knocked back and reshaped once, never twice."),
        ("Ovens", "The deck oven is loaded from the top deck down. Steam for the first ten minutes, then the dampers are opened. Tin loaves bake for thirty-five minutes and are turned out at once so the sides do not sweat. The deck oven's stone is brushed out every night and the door seals are checked on the last Sunday of the month."),
        ("Slicing and packing", "Bread is sliced only when it has cooled to below thirty degrees at the centre, or the blades tear it. Sliced loaves are bagged and clipped with the day's colour of clip. Unsliced loaves go into paper. Each crate carries a label with the shop's name and the count."),
        ("Delivery", "The first van leaves at a quarter past four for the coast road shops, the second at five for the town. Crates are loaded in reverse drop order. Yesterday's returns are collected at each stop, counted against the sheet, and go to the pig farmer on Friday."),
    ])),
    ("choir-season", "project", "2026-11-10", "The community choir's season: rehearsals, music, concerts and money", _long(
        "The community choir has about sixty singers and gives three concerts a season. This is the plan the committee agreed for the current season.", [
        ("Rehearsals", "Rehearsals are on Wednesday evenings from half past seven to half past nine in the school hall. Sectional rehearsals for tenors and basses are on the first Monday of the month. A singer who misses three rehearsals before a concert sits that concert out. Warm-ups start on time whether or not the room is full."),
        ("Music", "Each singer borrows a folder with a numbered copy of every piece and returns it after the last concert. Pencil marks only. The librarian orders hire copies eight weeks ahead. Practice recordings for each voice part are on the members' page, and new pieces are added there the week they are first sung."),
        ("Concerts", "The autumn concert is in the parish church, the winter one in the town hall and the summer one outdoors in the park. Singers arrive ninety minutes before the start for a run-through. Dress is black with a plain coloured scarf for the autumn and winter concerts. Programme notes are written by the conductor and go to the printer two weeks before."),
        ("Money", "The subscription is paid in two halves, in September and January. Nobody is turned away for want of it; the treasurer handles reduced rates in confidence. Ticket income covers the hall and the orchestra. The accompanist is paid a fixed fee for each rehearsal and double that for a concert day, agreed at the start of the season."),
        ("Committee", "The committee meets on the second Tuesday of alternate months. It has a chair, a treasurer, a secretary, the librarian and two voice representatives. Minutes go to every member within a week. The annual meeting is held after the last rehearsal in June."),
    ])),
    ("allotment-rules", "reference", "2026-10-28", "Rules and practical notes for plot holders on the allotment site", _long(
        "The allotment site has eighty-four plots and a waiting list. These are the rules every plot holder signs, with the practical notes that go with them.", [
        ("Plots and paths", "A full plot is about two hundred and fifty square metres; most new holders start with a half. Three quarters of a plot must be under cultivation by the end of the first June. Paths between plots are shared and kept mown to the width of the site barrow. Plot numbers are painted on a post at the front corner."),
        ("Water", "Water comes from the six standpipes and the tanks beside them. Hoses may fill a water butt but are not left running on beds. The supply is turned off at the main from the first frost until the middle of March, so butts should be full by late October."),
        ("Sheds and structures", "One shed and one greenhouse or polytunnel are allowed on a full plot. A shed is no larger than two metres by one and a half and is set on slabs, not concrete. Glass is not allowed in new greenhouses; use polycarbonate. Anything taller than two metres needs the committee's agreement first."),
        ("Bonfires and waste", "Bonfires are allowed only between November and February, after four in the afternoon, and never when the wind is toward the houses. Only dry plant material from your own plot is burned. Everything else that will rot goes in the plot's compost bays. Rubble, carpet and treated timber are not brought onto the site at all."),
        ("Bees, hens and trees", "Up to two hives may be kept on a plot by a holder who belongs to the beekeepers' association and has told both neighbours. Hens are allowed, cockerels are not. Fruit trees are on dwarfing rootstock and planted at least two metres inside the boundary so that they do not shade the next plot."),
    ])),
]

# (prompt, file, text that only the answering section holds)
LONG_QUERIES = [
    ("where do the aerosols and the lighter fluid get stored", "warehouse-handbook", "caged bay at the end of aisle K"),
    ("which bay is locked so that only shift leads can open it", "warehouse-handbook", "caged bay at the end of aisle K"),
    ("how often does the waste contractor empty the write-off cage", "warehouse-handbook", "every second Tuesday"),
    ("when is the spectrometer recalibrated with the holmium filter", "instrument-room", "first working day of each quarter"),
    ("where is the calibration printout for the spectrometer kept", "instrument-room", "green binder"),
    ("how closely do centrifuge tubes have to be balanced", "instrument-room", "within a tenth of a gram"),
    ("when does amplified music have to stop at the village hall", "village-hall-hire", "half past eleven"),
    ("the band says the power on the stage keeps cutting out during their set", "village-hall-hire", "limiter cuts the sockets"),
    ("how often is the key safe code changed", "village-hall-hire", "first of each month"),
    ("when are the deck oven door seals checked", "bakery-production", "last Sunday of the month"),
    ("how warm can a loaf be when it goes through the slicer", "bakery-production", "below thirty degrees"),
    ("what time does the first delivery van leave", "bakery-production", "quarter past four"),
    ("how is the accompanist paid for a concert day", "choir-season", "double that for a concert day"),
    ("how many rehearsals can a singer miss before sitting a concert out", "choir-season", "misses three rehearsals"),
    ("when is the water turned off at the allotment", "allotment-rules", "first frost until the middle of March"),
    ("can I have a bonfire on my plot in the summer", "allotment-rules", "between November and February"),
    ("am I allowed to keep a cockerel with my hens", "allotment-rules", "cockerels are not"),
    ("how big can my shed be", "allotment-rules", "two metres by one and a half"),
]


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
