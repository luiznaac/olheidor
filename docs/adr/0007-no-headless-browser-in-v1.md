# No headless browser in v1

A read path is declared per adapter, and every adapter in v1 reads plain HTTP. Two of the five apartment portals answer a plain client — Chaves na Mão and UNA — while the GLUE APIs behind VivaReal and Zap and Imovelweb's result page answer 403 as `text/html` even with `x-domain` set and a Chrome User-Agent: the block follows the client's shape, not its network, so those three are not sources in v1. Playwright is unproven rather than ruled in.

## Considered options

- **A Playwright runtime in the stack** — deferred: it adds a browser's memory and time to a daily sweep, and it has never been shown to clear the three walls.
- **A partner key from the portals** — deferred: an enquiry, not a build.
- **Reading the three portals' result pages anyway** — rejected: a 403 is not a read.

## Consequences

The apartment watch starts with two sources; a browser runtime is a later ticket, and the three walled portals return only with one.
