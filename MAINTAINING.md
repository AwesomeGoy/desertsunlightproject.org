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
