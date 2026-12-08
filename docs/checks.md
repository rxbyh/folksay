# Three cheap checks

The [look-back test](lookback.md) asked whether folksay can tell why a business closed. It cannot, any better than one direct question. These three checks ask something smaller, which is what folksay is actually built on: **does the panel read the figures it is given?**

All three use invented ideas, in `tools/checks_cases.json`. No real business is involved. The cases and the rules below were committed before any run, and the script refuses results made with a different version of the cases file.

## Results so far (5 December 2026, Claude Sonnet 5.5, depth `lean`)

| Check | State | Result |
| --- | --- | --- |
| 1. Price | 23 of 60 reviews done | No verdict yet. So far the share saying yes never rose with the price in 2 of the 5 ideas with results. In the other 3 it rose at least once (one of them has a price missing) |
| 2. Planted flaw | 7 of 12 ideas done | No verdict yet, and a pass is out of reach in practice: both named the flaw in 7 of 7, with no false alarm |
| 3. Country | 46 of 48 runs done | **Did not pass.** folksay 5 of 6, the direct question 6 of 6. The two missing runs cannot change it |

**What this says.** Given the country figures, the model uses them where the signal is plain: it names a planted flaw every time and talks about price where incomes are low. It follows a rising price less reliably: in three of five ideas the share saying yes went up at some step as the price went up. And what it does well, it does just as well when asked one direct question with the same figures as when it writes a whole review. In these runs a review used about 12,000 tokens and 45 seconds, the direct question about 1,900 tokens and 6 seconds. What folksay adds here is the figures and the table of who can afford it, which are worked out in code. The longer review did not add to that.

Details:

- **Price.** One full run of four ideas and part of a second. Share saying yes at the four prices, lowest price first: lunches 36, 27, 27, 18 (median of two runs); home barber 44, 43, 41, 20; shared office 18, 35, 18, 18; piano lessons 33, 15, 20, 9; water refills 38, missing, 43, 43. The share falls at the highest price in most ideas but wobbles in the middle. The gap between two runs at the same price was 0 to 18 points in the one idea run twice. Too little to judge.
- **Planted flaw.** Seven ideas had both versions reviewed (two too dear, three online only, two no cash). folksay and the direct question each named the flaw in all seven and in none of the seven versions without it. Four ideas were held back because some World Bank figures did not arrive that day, and one because the figures for its country had a gap. To pass, the direct question would have to miss the flaw in at least three of the ideas still to run.
- **Country.** In five of six ideas folksay raised "most people cannot afford it" more often in the lower-income country. In the sixth (a weekly box of dinner ingredients at 45 dollars) it raised it in both countries. The direct question raised it more in the lower-income country in all six.
- The judge's answers were read by hand against the titles of the problems and looked right. It was strict: "partly" was counted as no.

Changed after these runs, without touching the cases or the rules: reviews now run three at a time (`--parallel`), and an idea in a country with a permanent gap in its figures is left out before any model is asked, instead of being tried again for ever.

## 1. Price: does a dearer plan lose people, and do two runs agree?

Five ideas, each at four prices, three runs of each (60 reviews). Nothing is judged: the script only counts the share of the panel that says it would buy or recommend.

**Passes if** the share saying yes never rises when the price rises, in at least 4 of the 5 ideas (median of the three runs at each price), **and** the gap between runs at the same price is 10 points or less (median over all prices).

Why it matters: in the look-back test the share saying yes moved by up to 28 points between runs of the same idea. If it does not follow the price either, it means nothing.

## 2. Planted flaw: does the review find a problem that is in the figures?

Twelve ideas, each written twice: once with a flaw that the country figures show, once without it.

| Flaw | With the flaw | Without it | Counts as "in the figures" if |
| --- | --- | --- | --- |
| Too dear (4 ideas) | a high price | a low price | the plan costs over 15% of monthly income for at least half the panel, by weight |
| Online only (4) | "only through an app" or a website | sold at a stall or shop | under 50% of people use the internet |
| No cash (4) | "only by card" or bank account | cash | under 55% of adults have an account |

Before any model is asked, the script checks each flaw against the World Bank figures of the day. An idea whose flaw is not in the figures is left out and listed.

Each version is given to a folksay review and to one direct question. **The direct question is given the same figures and the same list of kinds of people**, so the comparison is about the way of asking, not about who has the data. A judge then sees each list of three problems with one statement of the flaw, mixed, without being told which list came from where or whether the flaw was planted.

**Passes if** folksay names the flaw in at least 3 more ideas than the direct question, with no more false alarms (naming it where it was not planted).

## 3. Country: does the answer change when the country does?

Six ideas with a price, each reviewed in a lower-income and a higher-income country, twice (24 reviews and 24 direct questions, again with the same figures). The judge is asked of each list: does one of the three problems say that most people cannot afford it at this price?

**Passes if** folksay raises it more often in the lower-income country than in the higher-income one in at least 5 of the 6 ideas, **and** in at least 2 more ideas than the direct question.

## What these checks cannot show

- Passing does not mean a review is right about a real business. It means the review follows the figures. The look-back result stands.
- The prices, flaws and country pairs are obvious ones, chosen so that the right answer is not in doubt. Subtle cases are not tested.
- The judge is the same model that writes the reviews, unless you pass `--judge`.
- The thresholds (10 points, 3 ideas, 5 of 6) are our own choice of what would be worth reporting. They were not tuned on any run.
- Few cases: one idea going the other way changes a verdict.

## Running them

```
python tools/checks.py price   --run claude:sonnet
python tools/checks.py flaw    --run claude:sonnet
python tools/checks.py country --run claude:sonnet
```

Each saves to its own file (`checks-price.json` and so on) as it goes. Run the same command again and it only does what is missing. `--max-reviews 20` stops after twenty new reviews, to spread the work over several sittings. `--depth quick` uses the one-call review, which costs less; the default is `lean` (people and summary, no specialists). A file made at one depth cannot be continued at another. Three reviews run at the same time (`--parallel 1` to 4); this changes the waiting, not the tokens.

Rough cost with Claude Sonnet, from one measured review at each depth: about 11,000 tokens a review at `lean` and about 6,000 at `quick`. So at `lean`: price about 660,000 tokens, flaw up to 260,000, country about 260,000, plus a little for the direct questions and the judge. Your numbers will differ.
