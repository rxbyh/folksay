<p align="center"><img src="https://raw.githubusercontent.com/rxbyh/folksay/main/assets/folksay-mark.svg" alt="folksay logo: a speech bubble made of many dots" width="200"></p>

# folksay

**Describe a business idea in one sentence. A panel of simulated everyday people, built from World Bank figures for your country, reacts to it. You get who could afford it, three things that could stop it, and three tests to run with real people this week. The people are simulated: an AI model writes their answers.**

folksay itself is free (MIT, no dependencies). The answers are written by an AI you choose: your Claude plan through Claude Code (no API key), any OpenAI-compatible service, or a free local model with Ollama. The page and the report come in English, Spanish, Chinese, Hindi and Arabic.

folksay answers as the people who would have to pay for the idea, and shows who would not. It is not a better critic than a blunt question to the same AI: in our own test it named what later closed real businesses no more often, at about thirteen times the cost (see [Limits](#limits-you-should-know)). What it adds is the panel: who is in your country, what they earn, and which of them the idea leaves out.

```
folksay "Healthy lunches for offices in Mexico City" --price 6 --times 8
```

**Try the part that needs no AI, with nothing to install: [rxbyh.github.io/folksay](https://rxbyh.github.io/folksay/).** Pick a country and a price and see how many adults could afford it.

Give it a price and how often a customer would pay, and before any AI is asked folksay works out, from World Bank figures, what that costs each kind of person as a share of their income and how many adults that is. The same figures every time, with their source. Then the AI writes what those people might say and three tests to run with real ones.

![A review in the folksay page: an idea and a price are typed, a table shows how many adults could afford it, then come three tests to run with real people and the problems to expect](https://raw.githubusercontent.com/rxbyh/folksay/main/assets/demo.gif)

_A real review written by Claude, replayed in the local page. The table of who could afford it is computed live by folksay. The replay is faster than a real run, which takes about a minute._

- **Everyday people first.** Up to 12 kinds of people by default (20 with `--people`), shared between the countries you name and weighted by their share of adults. They speak in the first person, in plain words. A few specialists (costs, competition, permits) add a short section.
- **Who the people are comes from data.** People types, their share of adults and their income come from World Bank figures: age, city or countryside, income tier, access to an account and to the internet. What each of them says is written by the model.
- **You choose how much the AI writes.** Quick (the default): short answers, three problems and three tests in one model call, the cheapest. Without the specialists: people and a summary, two calls. Full: people, specialists and a summary, three calls. Choose in `folksay setup`, on the page, or with `--depth`. The table of who could afford it uses no AI and is the same in all three. Repeating a review costs nothing: answers are cached.
- **No score, no go/no-go.** A number would pretend to a precision that does not exist.

> folksay does not predict whether an idea will work and does not replace talking to customers. It is a way to get to those conversations better prepared.

## Install

1. Install Python 3.10 or newer from [python.org](https://www.python.org/downloads/). folksay needs nothing else.
2. Open a terminal (on Windows: PowerShell).
3. Paste this and press Enter:

```
pip install https://github.com/rxbyh/folksay/archive/main.zip
```

4. Type `folksay`. A page opens in your browser. The first time, it asks in the terminal which AI should write the answers. If the command is not found, type `python -m folksay` instead.

To look around before choosing an AI, run `folksay web --backend demo`. The answers are canned examples, not a review of your idea; the country figures are real and are fetched from the World Bank.

**Update:** `pip install --force-reinstall https://github.com/rxbyh/folksay/archive/main.zip`. **Remove:** `pip uninstall folksay`, then delete the two folders listed under "Privacy".

## Use

**In the browser.** `folksay` (or `folksay web`) opens a chat page that runs on your own computer (`127.0.0.1`). Write your idea and the answers appear as messages. Under "Your area and other options" you can add your neighbourhood and the competitors you know. The page follows your browser's language and you can change it at the top.

**In the terminal.**

```
folksay "A mobile bike repair van in Rotterdam, Netherlands, 25 euros a visit"
folksay "Dog walking, 5 dollars a walk" --country Kenya --zone "Kilimani, Nairobi" --competitors "two neighbours do it informally"
folksay "..." -o report.html
folksay compare "Lunches in Peru for 6 dollars" "Lunches in Peru for 4 dollars"
```

Write in your own language: the answers come back in it. If folksay cannot tell which country you mean, it asks.

The options people use most:

| Option | What it does |
| --- | --- |
| `--country` | The country to build the panel from. Repeat it for up to three |
| `--price 6 --times 8` | What one customer pays each time, in US dollars, and how many times a month. Fills in the table of who could afford it |
| `--price 120 --currency local` | The price is in the money of the country. It is turned into dollars with the World Bank's average official rate for the latest year |
| `--rival-price 5` | What competitors charge each time. Shows how your price compares and who could afford theirs. No AI, and no business is named |
| `--zone "Roma Norte" --kind eat` | Counts places like yours near your area on OpenStreetMap: `eat`, `food`, `shop`, `beauty`, `health`, `school`, `gym`, `stay`, `office` |
| `--depth full` | How much the AI writes: `full`, `lean` (no specialists) or `quick` (one call) |
| `--zone`, `--competitors` | Your area and who you compete with, in your own words. Sent to no map service |
| `-o report.html` | Saves the report as one file (`.html`, `.md` or `.json`) |
| `--lang es` | Headings and answers in that language (`es`, `zh`, `hi`, `ar`) |
| `--mode name`, `--mode price` | Review candidate names or a price instead of the whole idea (experimental) |

Everything else (panel size, the map, area counts, the crowd, effort, cache) is in [docs/options.md](https://github.com/rxbyh/folksay/blob/main/docs/options.md). folksay only reviews small-business decisions. Politics, health advice, opinions about real people and personal legal or financial decisions are refused.

## Choose your AI

The first time, folksay asks which AI should write the answers and remembers it. Change it with `folksay setup`, or for one run with `--backend`.

| Choice | Needs | Your idea goes to |
| --- | --- | --- |
| Claude, through Claude Code | Claude Code installed and signed in with your plan. No API key | Anthropic |
| Another AI service | `FOLKSAY_BASE_URL`, `FOLKSAY_MODEL` and `FOLKSAY_API_KEY` | That service |
| Ollama | Ollama running on this computer | Nobody |
| `demo` | Nothing. Canned answers for trying the page | Nobody |

Claude Code is never started unless you chose it. API keys are read from environment variables only and are never written to disk or logs. Nothing that trades cost for quality (which model, how much it thinks, how many people) is decided for you: each has a stated default you can change. Details, including what running on your own Claude plan means, are in [docs/models.md](https://github.com/rxbyh/folksay/blob/main/docs/models.md).

folksay is an independent project. It is not affiliated with, sponsored by or endorsed by Anthropic, OpenAI, Ollama, the World Bank or OpenStreetMap. Their names are used only to say what folksay works with.

## What a review contains

1. **Your idea, as we understood it.** One sentence, to catch misunderstandings.
2. **Who could afford it.** For each kind of person: how many adults they are, what they earn a month, and, if you gave a price, what share of that it would take. Worked out in code, with no AI.
3. **Three tests for this week.** Who to ask, what to ask, and which answer should change the plan. The saved report prints them with boxes to tick as you ask.
4. **What can stop it.** Three problems of the kind that stop businesses like this one, each marked as resting on a figure or on an assumption.
5. **Concrete improvements**, and **where opinions differ**. Disagreement is shown, not averaged. (Not in a quick review.)
6. **What people said.** One card per kind of person: who they are and the share of adults they stand for.
7. **Who would want it most and least.** Hypotheses to test.
8. **What the specialists saw.** Short. Only in a full review (`--depth full`).
9. **What this review does not know.**

How the prompts are built to avoid flattery is in [docs/how-it-works.md](https://github.com/rxbyh/folksay/blob/main/docs/how-it-works.md).

## Limits you should know

- **Not validated yet.** This is a first version. A look-back at twenty real businesses, ten of which later closed, found that a folksay review was no better than asking the model one direct question at naming what closed them, and that neither could tell a business that closed from a similar one still running. The rules were written down before the run and the full result is in [docs/lookback.md](https://github.com/rxbyh/folksay/blob/main/docs/lookback.md). What folksay is built for, showing who would buy and what to ask real people first, has not been tested yet. Three smaller checks of whether the panel follows the figures it is given are in [docs/checks.md](https://github.com/rxbyh/folksay/blob/main/docs/checks.md). So far the results are mixed: the model named an obvious planted flaw every time (7 of 7), but the share of the panel saying yes rose with the price at some point in three of the five ideas tried. And a review read the figures no better than one direct question given the same figures. Feedback from people who try it on a real idea is the most useful thing you can send: open an issue.
- **National averages.** Figures describe a whole country and hide differences inside it.
- **The price table is arithmetic on averages.** It divides your price by an estimated income per person. It knows nothing about household size, prices in your city, or what the purchase would replace. The 5% and 15% lines it uses are a reading aid chosen by folksay, not a finding.
- **Answers change between runs.** In our test the share of the panel saying yes moved by up to 28 points between two runs of the same idea. That is why the page shows how many kinds of people gave each answer and no percentage.
- **Rough weights.** Shares multiply age, place and income as if they were independent. They are not.
- **Income is a proxy.** "Income per person per month" is national income per person scaled by each tier's share of income. It is not a household survey.
- **Not advice.** Points about permits, tax or money are prompts to check with a professional.
- **Written by an AI model.** Everything the people and the specialists "say" is generated text. It can be wrong, and it can repeat stereotypes about a group. Treat each card as a guess to test, never as what real people of that group think.
- **No warranty.** The software is provided as is, under the MIT licence. You decide what to do with a review and you are responsible for that decision.

## Privacy

folksay has no server of its own, no account, no analytics and no telemetry. This is everything that leaves your computer:

| What | Goes to | When |
| --- | --- | --- |
| Your idea, your area and your competitors, as text | The AI you chose (nobody, with a local model) | Every review |
| A country code | The World Bank API | Every review, unless cached. The same for an exchange rate with `--currency local`, and for the [try-it page](https://rxbyh.github.io/folksay/), where your browser asks the World Bank directly and nothing you type is sent |
| The place name you typed | OpenStreetMap's Nominatim search | Only if you turn the map on |
| A point and a radius | A public Overpass server | Only if you turn area counts on |
| Map image requests from your browser | OpenStreetMap's tile servers | Only if you turn the map on, in the page |

Each of those services sees your IP address, as any website does, and handles it under its own privacy policy. What the AI provider does with your text depends on your plan and settings with that provider.

folksay keeps two folders on your computer:

- **A cache**, so repeated reviews are free: the answers (kept until you delete them), country figures and place lookups. `~/.cache/folksay` on macOS and Linux, `C:\Users\<you>\.cache\folksay` on Windows, or wherever `FOLKSAY_CACHE_DIR` points. Delete the folder to erase it, or use `--no-cache`. On macOS and Linux folksay creates it readable only by your user; on Windows it relies on your user folder's own protection.
- **Your settings**: which AI, the model name and the service address, never a key. `~/.config/folksay/config.json`, or `%APPDATA%\folksay\config.json` on Windows.

The page remembers only your language choice, in the browser.

Do not put personal data in a review: no names of private people, no home addresses, no customer lists. folksay does not need them.

## Data sources and licences

- Code: [MIT](https://github.com/rxbyh/folksay/blob/main/LICENSE).
- Country figures: **The World Bank: World Development Indicators**, [data.worldbank.org](https://data.worldbank.org), CC BY 4.0. Fetched from the official API at run time and cached on your machine; not redistributed in this repository. The income per person shown for each kind of person is folksay's own calculation from those figures, not a World Bank figure.
- Place lookup, map and area counts: **© OpenStreetMap contributors**, ODbL, [openstreetmap.org/copyright](https://www.openstreetmap.org/copyright).
- Map display: [Leaflet](https://leafletjs.com), BSD 2-Clause, bundled in `folksay/web/vendor`.

Details, indicator list and usage rules: [DATA_SOURCES.md](https://github.com/rxbyh/folksay/blob/main/DATA_SOURCES.md).

## Contributing

See [CONTRIBUTING.md](https://github.com/rxbyh/folksay/blob/main/CONTRIBUTING.md): how to run the tests, add a language or fix a translation. Spanish, Chinese, Hindi and Arabic were translated with an AI model and have not yet been checked by native speakers. The most useful thing you can send is a review that got your country or your kind of business wrong. Security problems: see [SECURITY.md](https://github.com/rxbyh/folksay/blob/main/SECURITY.md).

## Support

folksay is free and will stay free. If it helped you and you want to support its development, you can leave a tip at [ko-fi.com/robyh](https://ko-fi.com/robyh). It is entirely optional. A tip is a gift: it buys no support, features, priority or warranty, and folksay remains an independent project provided as is.
