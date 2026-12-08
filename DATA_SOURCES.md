# Data sources

folksay uses only public, aggregate data. It uses no personal data, scrapes no website and reads no social network, review site or commercial map.

## World Bank Open Data

- Site: https://data.worldbank.org · API: `https://api.worldbank.org/v2`
- Licence: Creative Commons Attribution 4.0 (CC BY 4.0) unless an indicator says otherwise. See https://data.worldbank.org/summary-terms-of-use and https://www.worldbank.org/en/about/legal/terms-of-use-for-datasets
- Attribution, in the form those terms ask for: "The World Bank: World Development Indicators". Every report prints it.
- Changes made: folksay rounds the figures and derives new ones from them (the share of adults each kind of person stands for, and a rough income per person per month for each income tier). Those derived numbers are folksay's, not the World Bank's, and every report says so.
- No endorsement: the World Bank does not sponsor or endorse folksay. Its name appears only as the source of the data. Its logo is not used.
- How folksay uses it: the latest available value of each indicator below is requested for the country you name, at run time, and cached locally for 30 days. The repository ships no World Bank data. Every report prints the year of each figure and the attribution.

| Indicator | Code |
| --- | --- |
| Population, total | `SP.POP.TOTL` |
| Population ages 0–14, 15–64, 65+ (% of total) | `SP.POP.0014.TO.ZS`, `SP.POP.1564.TO.ZS`, `SP.POP.65UP.TO.ZS` |
| Urban population (% of total) | `SP.URB.TOTL.IN.ZS` |
| GNI per capita, Atlas method (current US$) and PPP | `NY.GNP.PCAP.CD`, `NY.GNP.PCAP.PP.CD` |
| Income share held by each 20% of the population | `SI.DST.FRST.20`, `SI.DST.02ND.20`, `SI.DST.03RD.20`, `SI.DST.04TH.20`, `SI.DST.05TH.20` |
| Individuals using the Internet (% of population) | `IT.NET.USER.ZS` |
| Account ownership (% of adults; all, poorest 40%, richest 60%) | `FX.OWN.TOTL.ZS`, `FX.OWN.TOTL.40.ZS`, `FX.OWN.TOTL.60.ZS` |
| Official exchange rate (local currency per US$, average of the year) | `PA.NUS.FCRF` |

Licence check, 5 December 2026: the World Bank metadata for these indicators (`api.worldbank.org/v2/sources/2/series/<code>/metadata`) gives `License_Type: CC BY-4.0` for the six that were checked, one per group: `SP.POP.TOTL`, `SP.URB.TOTL.IN.ZS`, `NY.GNP.PCAP.CD`, `SI.DST.FRST.20`, `IT.NET.USER.ZS` and `FX.OWN.TOTL.ZS`, including the ones compiled from third parties. Check again before adding an indicator.

The exchange rate (`PA.NUS.FCRF`) is used only to turn a price you give in local money into US dollars. The World Bank compiles it from the International Monetary Fund's International Financial Statistics. Its licence line was not among the six checked above, so it is still to be confirmed. folksay shows the single yearly value it used, with its year.

Some World Bank indicators are compiled from third parties: internet use comes from the International Telecommunication Union, account ownership from the Global Findex Database, and income shares from the Poverty and Inequality Platform. folksay shows single values from them with attribution and does not redistribute the series. Before adding an indicator, check its licence on its World Bank metadata page. If you plan to redistribute figures yourself, check each indicator's licence first.

## OpenStreetMap

- Licence: Open Database License (ODbL). Attribution: © OpenStreetMap contributors, https://www.openstreetmap.org/copyright
- Off by default. Used only when you turn the map on (`--map`, `--osm`, or the tick boxes in the browser page):
  - **Nominatim** (`nominatim.openstreetmap.org`) turns the place name into a point. Policy: https://operations.osmfoundation.org/policies/nominatim/
  - **Map tiles** (`tile.openstreetmap.org`) draw the map in the local page. Policy: https://operations.osmfoundation.org/policies/tiles/
  - **Overpass API**, only with `--osm`: one `out count` query per review. It returns totals per category and nothing else. folksay uses the public regional instances run by dresel.systems (`ovp.dresel.systems`, one per continent, picked from the country of the place). Their stated policy is "Free to use, no API key", with at most 4 parallel queries per address and a User-Agent that identifies the application; folksay sends one query at a time and identifies itself. Data there is refreshed once a night. Russia and Antarctica are not covered, so counts are not available there. List of instances and policies: https://wiki.openstreetmap.org/wiki/Overpass_API. folksay does not use the main instance, `overpass-api.de`: its policy reserves it for the OpenStreetMap community and discourages applications that only read the data.
- How folksay stays within the usage rules: an identifying User-Agent, at most one request per second, one lookup and one count query per review (the count is retried with growing waits, for at most 45 seconds, when the server reports it is busy), results cached on disk (place lookups 180 days, counts 14 days), no bulk or background requests, and a limit of 30 uncached requests per computer per day. If you run folksay for many users, host your own Nominatim and tile service instead of using the public ones.
- These public servers are run by volunteers, come with no guarantee, and their operators can block an application or ask it to stop. Each one can be replaced or switched off without a new release of folksay, with the environment variables `FOLKSAY_NOMINATIM_URL`, `FOLKSAY_OVERPASS_URL` and `FOLKSAY_TILE_URL` (a URL, or `off`).
- The Nominatim policy asks that no personal data is sent to it. Type a neighbourhood or a city, not a home address or a person's name. The interface says so next to the field.
- The map tiles are loaded by your browser straight from OpenStreetMap, with the normal `Referer` header and the browser's own cache. folksay does not download, store or pre-fetch tiles, and the saved report contains no map.
- OpenStreetMap does not sponsor or endorse folksay.

## What folksay will not use

Commercial map services, review sites, social networks, the model's own web search, or any source of data about identifiable people or named businesses.
