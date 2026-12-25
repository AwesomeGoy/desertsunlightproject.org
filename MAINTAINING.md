# Maintaining Civic Watch

`civic-watch.html` is generated. Do not edit it by hand. Edit `data/civic-watch.json`, then rebuild.

## Add a dispatch

1. Open `data/civic-watch.json`.
2. Copy an existing object in `"dispatches"` and change its fields:
   - `id`: stable anchor, e.g. `d-mesa-2027-01-5a`. Never reuse or rename an old id, because people may have linked to it.
   - `date` (`YYYY-MM-DD`), `date_display` (e.g. `Thursday, January 14, 2027`), `month` (`YYYY-MM`).
   - `body`: `mesa`, `bos` or `mps` (the list is under `"bodies"`).
   - `meeting`: the text after the date, e.g. `Regular meeting, 5:45 PM`.
   - `title`, `decided_by`, `item`, `amount`, `status` (the vote or result).
   - `summary_paragraphs`: list of paragraphs, copied from the record where possible.
   - `sources_label`: `Source` or `Sources`; `sources`: list of `{label, url}`.
   - `subitems` (optional): list of HTML fragments for grouped consent items.
3. Build: `python3 tools/build_civic_watch.py`
4. Check: `python3 tools/build_civic_watch.py --check` should say it is up to date.
5. Open the page locally and look at it at 320px and 390px wide.
6. Commit `data/civic-watch.json` and `civic-watch.html` together.

In text fields, write `&` as `&amp;` and `<` as `&lt;`. Typographic quotes are plain text.

## How the page is organised

- Months are grouped newest first. Inside each month, dispatches are grouped by body, and the body with the newest meeting comes first.
- The jump menu lists each month with its bodies and item counts.
- Each dispatch is a collapsed `<details>` block. Its summary line shows the title, item, amount and status.
- Each dispatch has a stable anchor (`#` + `id`), and opening a link to it expands it.
- The newest `recent_months_shown` months (3) are shown in full. Older months move into an "Archive: earlier months" section, where each month is collapsed.
- The filter chips (All / Mesa Council / County Board / Mesa Schools) need JavaScript (`site.js`). Without it, every dispatch is shown.
- The back-to-top button is on every page. It is added by hand to the other pages and by the build script to `civic-watch.html` (the template is in `page` in the JSON).

## Content rules

1. Use neutral, factual wording only. No accusations, loaded adjectives, speculation or statements about motives.
2. Quote the record rather than paraphrase where the wording could be loaded.
3. Use primary records only: agendas, minutes, official summaries of action, official meeting video, official replies. Do not cite press reports or third-party mirrors as the source.
4. Never cite Snopes, PolitiFact, NYT, CNN, MSNBC/MS NOW, Fox News or the ADL.
5. Do not publish records-request numbers, personal email addresses or home addresses.
6. Do not name staff or private individuals. Elected officials and public bodies are fine.
7. Do not publish anything marked Question, unverified or draft as fact. If a result is not posted, say so.
8. Keep existing wording when correcting an entry unless the correction requires a change.

## Errors and Questions page

`errors-and-questions.html` is a separate top-nav page, listed right after Civic Watch in the main navigation of every page and in `sitemap.xml`. It is written by hand, in the same newspaper style as the other pages (same header, nav, footer and back-to-top button). Its entries reuse the Civic Watch dispatch markup (`ol.dispatches` > `li.dispatch` > `details.dsp`), with stable anchors such as `#eq-2187-reply`.

It holds three kinds of entry, kept apart from Civic Watch's verified-record dispatches:

- clerical errors in official responses, such as a wrong date in a records reply;
- public-records items that are still pending or were not supplied;
- open questions that the posted public records do not answer.

Rules for this page:

1. Keep Civic Watch to verified public-record dispatches. Put errors, pending items and open questions here instead.
2. Label each entry by type (for example "Clerical error and pending records" or "Open question") and state its status.
3. Quote official responses and records where possible, and link the official records that show the error or leave the question open. If a quoted response is not posted online, say so.
4. Use neutral, factual wording. Do not speculate about motives, and do not name staff or private individuals.
5. Records-request numbers may appear on this page when the entry is about that request. Civic Watch content rule 5 still applies to `civic-watch.html`.
6. When the records answer an entry, update its status or remove it, and add any confirmed facts to Civic Watch as a dispatch.
7. Link entries to the related Civic Watch dispatches where there are any.

## Navigation

The main nav is repeated by hand on every page. `civic-watch.html` takes its nav from the `page.header` template in `data/civic-watch.json`, so a nav change must be made there as well, and then `civic-watch.html` rebuilt. After changing the nav, check that it wraps cleanly at desktop and phone widths (320px and 390px) and that no line starts with a stray separator.

## AI Legislation page

`ai-legislation.html` is generated. Do not edit it by hand. It lists the Arizona records in the OIF AI Legislation Tracker (https://legislationtracker.ai/, Open Intelligence Foundation): Arizona state AI measures, the Arizona state legislators who authored them, federal AI bills sponsored or cosponsored by Arizona members of Congress, and AI lawsuits filed in Arizona courts.

1. Refresh the data and rebuild the page: `python3 tools/build_ai_legislation.py`. This downloads the tracker's JSON feeds, writes the Arizona subset to `data/ai-legislation.json`, and writes `ai-legislation.html`.
2. To rebuild the page from the saved data only: `python3 tools/build_ai_legislation.py --render-only`.
3. Check: `python3 tools/build_ai_legislation.py --check` should say it is up to date.
4. Commit `data/ai-legislation.json` and `ai-legislation.html` together.

Rules for this page:

1. Keep the legislative or court record (number, title, status, sponsor, dates, docket) separate from the OIF rating. Label every rating as OIF analysis.
2. A record with `rated: false` or no score is "Not yet rated". Never count it as no material effect.
3. Say how each rating was reached (clause-by-clause reading or automated screen).
4. Link each record to its tracker page and to the source URL the tracker gives. Do not invent official links.
5. List public officials and court records only. Do not add personal details about private individuals.

## Search page

`search.html` is a client-side search across the records already on this site. It reads `search/index.json`, which is generated. Do not edit the index by hand.

1. After changing Public Dollars data, `data/civic-watch.json`, `errors-and-questions.html`, `data/ai-legislation.json` or `tools.html`, rebuild: `python3 tools/build_search_index.py`.
2. Check: `python3 tools/build_search_index.py --check` should say it is up to date.
3. Commit `search/index.json` together with the data it was built from.

The index covers the Arizona Medicare DMEPOS suppliers and USASpending recipient addresses in `public-dollars/data/`, the Civic Watch dispatches, the Errors and Questions entries, the AI Legislation records, and the project and section pages. Result links to Public Dollars use `?q=` (and `dataset=grants`), which `public-dollars/public-dollars.js` copies into the table search so the linked record is shown. The main nav lists Search after Tools on every page, including the `page.header` template in `data/civic-watch.json` and `NAV` in `tools/build_ai_legislation.py`.
