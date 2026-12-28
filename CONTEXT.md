# Olheidor

A shared watcher: it reads shop and listing-portal sources against the watches you edit in its frontend and briefs the hits in Discord. The vocabulary below is the domain the backend, the frontend and the briefing speak.

**Watch** — the criteria for one concern plus the list of sources they apply to; edited through the project's frontend, every write leaving a revision.
_Avoid_: rule set, query.

**Source** — one shop or listing portal olheidor reads, with its own namespace for entity ids and the attributes its coverage declares.
_Avoid_: feed, site.

**Subscription** — one watch–source pair with its own state: the next scan clock, the observation used as baseline, retirement.
_Avoid_: feed, watch copy.

**Scan** — one attempt to read one subscription's source at one time; it records start, finish, duration, status (`RUNNING`, `SUCCESS`, `FAILURE`), coverage (`COMPLETE`, `PARTIAL`), hit count and error, and a `RUNNING` scan is the claim on its subscription.
_Avoid_: run, crawl, poll.

**Sweep** — one 06:00 wake-up from the single shared chameidor task: it closes any stale `RUNNING` scan `FAILURE`, then scans every due subscription once against `subscription.next_scan_at`.
_Avoid_: batch, job, crawl.

**Entity** — one thing a source sells or lists, keyed by the source's own id: the platform's product or variant id when the payload carries one, otherwise the portal's listing id, otherwise the normalized URL path; never the title.
_Avoid_: product, item, SKU, listing.

**Attribute** — one fact a source publishes about an entity, declared once with a type (money, area, integer, text, enum), a unit and a label; a source supplies it or not, and its coverage says which.
_Avoid_: field, property, column.

**Read path** — the plain-HTTP path an adapter declares to reach a source: an API endpoint, a sitemap or a rendered page's JSON-LD.
_Avoid_: browser, scraper.

**Coverage** — what a source can supply: a row per source and attribute, and a scan's reach over its constraint range (`COMPLETE` or `PARTIAL`); a source that cannot supply a criterion's attribute is named in the health footer with the count it could not match.
_Avoid_: completeness, support matrix.

**Unit** — the measurement unit an entity's price is expressed in (`kg`, `un`), carried as the `unit` attribute when a source sells items in different units; two observations are compared only when their units match, and a numeric criterion or `below` trigger on a unit-bearing attribute applies only when the watch pins a unit.
_Avoid_: pack size, measure.

**Observation** — one read of one entity at one time, carrying that source's attribute values.
_Avoid_: sample, reading.

**Suspect observation** — an observation more than 60% away from the entity's last observation: stored, reported, never the baseline.
_Avoid_: outlier, bad price.

**Trigger** — what turns an observation into a hit: `new`, `drop` (a fall of at least a value in percent or reais on a named attribute), `below` (a named attribute under an absolute value); triggers combine by OR.
_Avoid_: predicate, alert rule.

**Drop** — how far an entity's price fell since its previous observation: the larger of (previous price − price) and the growth of the gap (`list_price` − price) since the previous observation, a first sighting's prior gap counting as zero; declared when the shop states a list price, inferred when the history gives it. A gap that merely persists is not a drop. Never the name of a trigger.
_Avoid_: discount, saving.

**Standing discount** — a declared gap between `list_price` and `price` already standing at an entity's first sighting: reported once, folded into its `new` hit as `R$ 155,72 · new · 18% off list`, ordered with the drops, and silent while the gap holds.
_Avoid_: sale, promo, ongoing discount.

**Criterion** — one filter condition in a watch (attribute, operator, value); criteria combine by AND and gate every trigger.
_Avoid_: rule, filter.

**Hit** — an entity that fired a trigger, at most one per entity per scan.
_Avoid_: match, alert, result.

**Cadence** — how often a watch's scans fall due; one value for every watch in v1, a single daily scan at 06:00, held to a closed set because each distinct value is a permanent chameidor registration.
_Avoid_: schedule, interval, frequency, cron.

**Briefing** — what one finished scan produces in Discord: the watch name and scan time, one interpreted sentence over the hits, the hits grouped by source with a `· N` header (`· 0` for a covered source with nothing to say) and ordered by the strongest drop in each group, new listings after drops, and a health footer naming a source that failed or could not supply a criterion (with the count it could not match). One briefing may span numbered parts when it outgrows a single message; the footer rides the last part. A scan with no hits produces no briefing.
_Avoid_: alert, notification, digest, report.
