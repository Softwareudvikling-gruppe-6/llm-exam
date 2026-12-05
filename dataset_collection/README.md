# Danish film dataset: repeatable collection

`collect.py` rebuilds `data/danish_movies.csv` (the file the Q&A app reads) from public sources.
It starts from an index of Danish films taken from Wikidata, and adds details from Wikidata,
plots from Danish Wikipedia and ratings from IMDb's official dataset files. Nothing is typed in
by hand: if no source has a value, the field stays empty.

## Run it

```bash
pip install -r requirements.txt
export COLLECT_CONTACT="your e-mail"   # goes into the User-Agent, as Wikimedia asks
python collect.py                      # today's date: downloads into raw/<today>/, reuses what is there
python collect.py --date 2026-12-04    # rebuild exactly from the files saved on that date (no new downloads)
python collect.py --refresh            # delete raw/<today>/ and download everything again
```

Every download is saved under `raw/<retrieval date>/` and reused on the next run, so a run that
stops halfway can simply be started again, and a given date folder always rebuilds the same CSV.
A first run takes roughly half an hour to an hour, mostly because Wikidata throttles the entity
downloads (the script waits as long as the server asks). A rerun from cache takes a few minutes.

## Stages

1. **Index (Wikidata).** SPARQL query at query.wikidata.org:

   ```sparql
   SELECT DISTINCT ?film WHERE {
     ?film wdt:P495 wd:Q35 .                 # country of origin includes Denmark
     ?film wdt:P31/wdt:P279* wd:Q11424 .     # instance of film, or of any subclass of film
   }
   ```

   The full Wikidata entity of each candidate is then downloaded (`wbgetentities`, 50 per request)
   and the index rule decides which candidates are kept:

   - **Countries:** Denmark must be among the countries of origin (P495). Co-productions with other
     countries are kept.
   - **Types:** excluded if any "instance of" (P31) value is short film, animated short film,
     television film, TV series / season / episode / programme / special, music video,
     advertisement, film project, abandoned project, video album or "Wikimedia duplicated page".
   - **IMDb type:** excluded if the film has an IMDb ID and IMDb's title type is not `movie` or
     `video` (so `short`, `tvMovie`, `tvSeries`, `tvEpisode` and the like are dropped).
   - **Length:** excluded if the runtime is known and under 40 minutes (the usual feature-film
     limit). Films with unknown runtime are kept.
   - **Released:** excluded if the earliest publication date is after the retrieval date.

   `data/index_candidates.csv` lists every candidate with the reason it was excluded (blank =
   kept). `data/index.csv` is the kept index: QID, Danish title, original title, year, IMDb ID and
   Danish Wikipedia article.

2. **Details (Wikidata).** From the same entities: runtime (P2047), genres (P136, Danish labels),
   directors (P57), screenwriters (P58), cast (P161) with character roles (qualifiers P453/P4633).
   Names and genre labels are fetched in Danish, falling back to the multilingual (`mul`) and
   English label.
3. **Plot (Danish Wikipedia).** MediaWiki API, `action=query&prop=extracts&exintro&explaintext`,
   20 articles per request, at least 1.2 seconds between requests, honouring `Retry-After` on
   HTTP 429. The plot is the article's introduction. (The API only returns several extracts in
   one response when `exintro` is set; fetching whole articles one by one was rate-limited.)
   If a cached full-article extract is present and has a *Handling* section, that section is
   used instead. Remaining markup is stripped. In `danish_movies.csv` the plot is cut at the end
   of a sentence to at most 600 characters; the uncut text is in `danish_movies_full.csv`.
4. **IMDb (official dataset files).** `title.ratings`, `title.basics`, `title.principals` and
   `name.basics` from https://datasets.imdbws.com/, joined on the IMDb ID stored in Wikidata
   (P345). They give rating and votes, IMDb's title type and runtime (used only for the index
   rule and as a runtime fallback), and the billed cast with character names. IMDb's web pages
   are not scraped.

## Where each column comes from

| Column | Source | Fallback |
|---|---|---|
| title | Wikidata Danish label | original title (P1476), then `mul`/English label |
| year | Wikidata earliest publication date (P577) | – |
| runtime | Wikidata P2047 (minutes) | IMDb title.basics |
| genres | Wikidata P136, Danish labels | – |
| director | Wikidata P57 | IMDb principals (director) |
| writers | Wikidata P58 | IMDb principals (writer) |
| actors | IMDb principals, billing order, "Name as Role" | Wikidata P161 with role qualifiers |
| rating, votes | IMDb title.ratings | – |
| plot | Danish Wikipedia (Handling section, else intro) | – |

Actors come from IMDb first because Wikidata's cast lists have no billing order and almost no
character roles (about 4% of cast statements on Danish films have one).
`danish_movies_full.csv` adds the QID, IMDb ID, Wikipedia title, countries, the uncut plot and a
`*_source` column per field that has a fallback.

## Outputs

- `data/danish_movies.csv`: the app's columns (`title,year,runtime,genres,director,writers,actors,rating,votes,plot`)
- `data/danish_movies_full.csv`: the same rows plus IDs, sources and the uncut plot
- `data/index.csv`, `data/index_candidates.csv`: the film index and every excluded candidate
- `data/coverage_report.md` / `.json`: film count, exclusions per reason, missing values per field
- `raw/<date>/`: the downloads (Wikidata query result and entities, Wikipedia extracts, IMDb files),
  gzip-compressed

## Licences

- **Wikidata:** CC0 (public domain).
- **Danish Wikipedia text (plots):** CC BY-SA 4.0. The plot texts must be attributed to Danish
  Wikipedia and shared under the same licence if redistributed.
- **IMDb datasets:** IMDb's non-commercial licence (https://developer.imdb.com/non-commercial-datasets/):
  personal and non-commercial use only; the data may not be republished or used commercially.
  "Information courtesy of IMDb (https://www.imdb.com). Used with permission."
