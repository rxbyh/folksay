# All the options

Every option has a default, and none of them is needed for a first review. `folksay --help` lists them too.

## What to review

| Mode | What the panel reacts to | Status |
| --- | --- | --- |
| `idea` (default) | The whole idea | Stable |
| `--mode name` | One or more candidate names | Experimental |
| `--mode price` | A price, or several options | Experimental |

Modes are plain text files in [`folksay/modes`](https://github.com/rxbyh/folksay/blob/main/folksay/modes).

## The panel

- `--country NAME`: the country to build the panel from. Repeat it for up to three; the panel is shared between them.
- `--people N`: how many kinds of people at most, from 4 to 20. The default is 12. Above 12, income is split in fifths instead of three tiers. Twenty is the ceiling because that is the finest split the public figures support: more "people" would be copies with the same figures. The number of model calls stays the same; the answers get longer. On the page the choice is 12 or 20.
- `--where city` or `--where countryside`: asks only that half of the country, for an idea that can only reach one of them (a delivery service in one city, for example). The default is `all`, the whole country. With `all`, if everyone from the countryside answers that it does not reach them, the review says so and suggests `--where city`. The shares are then shares of city (or countryside) adults, and the freed places go to a finer income split. The figures stay national: this is not a panel of one particular city. No extra model calls. On the page it is "Who is on the panel".
- `--price AMOUNT` and `--times N`: what one customer would pay each time, in US dollars (or local money, see `--currency`), and how many times a month (default 1). With them, folksay computes for every kind of person what the plan would cost as a share of their monthly income, and how many adults are in each band (under 5%, 5% to 15%, over 15%). No model is involved, so it costs nothing and gives the same answer every time. The model is then given that column and told its answers must be consistent with it. Without a price the table still shows how many adults each kind of person stands for. On the page these are the first two fields under "Your area and other options".
- `--depth full|lean|quick`: how much the AI writes. A trade between cost and detail that you choose; the default is `quick` unless you picked another in `folksay setup` (or set `FOLKSAY_DEPTH`), and folksay says so when it uses it. Quick is the default because in our own checks ([checks.md](checks.md)) the longer reviews read the figures no better than one direct question did; the default was `full` before. Those checks ran at `lean`: the quick review itself has not been checked. On the page it is "How much the AI writes".
  - `full`: everyday people, three specialists, a summary. Three model calls.
  - `lean`: no specialists. Two calls, roughly a third less. `--no-experts` means the same.
  - `quick`: one call that writes a short answer per kind of person, three problems and three tests. You lose the specialists, the suggested changes and where people disagreed. In the one run measured so far (Claude Sonnet, nine kinds of people) it used about 6,100 tokens, against about 15,900 for a full review of a similar idea measured earlier: roughly 40%. One run each, so treat it as a rough guide.
- `--crowd [N]` and `--max-tokens N`: experimental, see [crowd.md](crowd.md).

## Your area

- `--currency usd|local` (default `usd`): the money `--price` and `--rival-price` are in. Incomes come from the World Bank in US dollars, so a price in local money is turned into dollars first, with the official exchange rate averaged over the latest year on file (World Development Indicators, from the IMF's International Financial Statistics). It is a yearly average, not today's rate, and where the official rate is far from what people really pay it will mislead: the report says which year it used. If the World Bank has no rate from the last three years, or the review covers more than one country, folksay says so and asks for dollars. Euro countries use the euro-area rate. No other service is contacted.
- `--rival-price AMOUNT`: what competitors charge each time, in the same money as `--price`. folksay shows, by arithmetic alone, how far your price is from theirs and how many adults could afford theirs, under "What it is up against". It does not look up, name or guess at any business: the number is yours.
- `--kind`: which sort of place your business is (`eat`, `food`, `shop`, `beauty`, `health`, `school`, `gym`, `stay`, `office`). With `--zone` it turns `--osm` on and shows, on its own line, how many places of that sort are mapped within 800 m of the centre of your area. A count only, and a minimum. If the count server is busy the review goes ahead without it and says so.
- `--zone` and `--competitors`: you describe your area and who you compete with, in your own words. This is the main path, and it sends nothing to any map service.
- `--map`: looks the area up on OpenStreetMap, so the page can show it on a map and folksay can tell which country it is in. Off by default, because it sends the place name to OpenStreetMap's public servers.
- `--osm` (experimental, includes `--map`): counts how many mapped places of a few broad categories (places to eat, shops, pharmacies and so on) lie within 800 m of the centre of your area. Counts only: no business names, no addresses, no reviews. OpenStreetMap coverage is uneven, so every count is a minimum. Counts come from free public servers refreshed once a night; if the server does not answer within 45 seconds the review goes ahead without counts and says so.

Each map service can be replaced or turned off without updating folksay: set `FOLKSAY_NOMINATIM_URL`, `FOLKSAY_OVERPASS_URL` or `FOLKSAY_TILE_URL` to another server, or to `off`.

## Output

- `-o FILE`: writes the report to a `.html`, `.md` or `.json` file.
- `--json`: prints the raw result.
- `--lang CODE`: headings and answers in that language (`es`, `zh`, `hi`, `ar`). Without it, headings are in English and the answers are in the language of your idea.
- `--no-cache`: asks the model again even if the same review was run before.

## The page

`folksay web` accepts `--port N` (default 8642), `--no-browser`, `--backend` and `--model`. Panel size, crowd, map, area counts, language and effort are chosen on the page itself.

## The AI

`--backend`, `--model` and `--effort` are explained in [models.md](models.md).

## The try-it page

[rxbyh.github.io/folksay](https://rxbyh.github.io/folksay/) is a single static page, in `docs/`, served by GitHub Pages. It shows the table of who could afford a price, and the comparison with what rivals charge, for any country. It uses no AI and has no server of its own: your browser asks the World Bank's public API for the figures and does the sums, the same sums as `folksay/panel.py` (a test compares the two). Nothing you type is sent anywhere. Its words come from `folksay/lang`; after changing a language file, run `python tools/build_try.py`.
