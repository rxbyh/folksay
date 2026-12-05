# Three cheap checks

The [look-back test](lookback.md) asked whether folksay can tell why a business closed. It cannot, any better than one direct question. These three checks ask something smaller, which is what folksay is actually built on: **does the panel read the figures it is given?**

All three use invented ideas, in `tools/checks_cases.json`. No real business is involved. The cases and the rules below were committed before any run, and the script refuses results made with a different version of the cases file.

**No result yet.** This page will carry the numbers when the checks have been run, whether they pass or not.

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

Each saves to its own file (`checks-price.json` and so on) as it goes. Run the same command again and it only does what is missing. `--max-reviews 20` stops after twenty new reviews, to spread the work over several sittings. `--depth quick` uses the one-call review, which costs less; the default is `lean` (people and summary, no specialists). A file made at one depth cannot be continued at another.

Rough cost with Claude Sonnet, from one measured review at each depth: about 11,000 tokens a review at `lean` and about 6,000 at `quick`. So at `lean`: price about 660,000 tokens, flaw up to 260,000, country about 260,000, plus a little for the direct questions and the judge. Your numbers will differ.
