# Looking back: two real businesses

folksay does not predict whether a business will work. This page records what happened the one time we checked its reviews against two businesses whose outcome is public. Two cases are an anecdote, not a validation.

## How it was done

- Two delivery businesses in the same large city. One closed after about two years. The other is still running and growing after five. They are not named here.
- Each was described in one sentence, as it looked at launch, with no name and no hint of the outcome.
- The reviews were written by Claude Sonnet 5.5 through Claude Code, in December 2026. The closure happened after that model's knowledge ends (June 2026), so it could not know of the closure, though this kind of business failing was already a familiar story. The other business was already doing well before that date, so that half of the test is not blind.
- What would count as a hit was written down before the reviews were run, in a message, not in a dated public record. Next time the cases and criteria should be committed first.

## What was checked, and the result

| | Business A (closed) | Business B (still running) |
| --- | --- | --- |
| The idea | Monthly grocery shopping delivered next day from its own warehouse and vans | Hot meals from local restaurants, delivered by motorbike riders |
| What happened | Too few orders to pay for the warehouse, vans and staff; a funding round did not close | Operates in many cities and raised new funding |
| Hit if | One of the three problems is "not enough orders to cover the fixed costs of its own warehouse and vans" | More people say yes than for A, and no problem calls it unworkable |
| Result | **Partial hit.** Problem 2 was "Own warehouse and vans: break-even unknown", with the advice to rent storage and use a rider service first. The description already said "own warehouse and vans", and the review did not say orders would be too few | **Cannot be judged.** 12% said yes against 0% for A, but the two panels differed (see below), and the review was just as doubtful about costs per order as it was for A |

## What this shows

- For the business that closed, the review pointed at the cost that sank it, in words the description already contained. Its suggested change (rent, do not own) is what the surviving kind of business does.
- The review did not tell the survivor from the failure. It raised cost doubts about both. folksay is a critic: it finds reasons an idea could fail, and it finds them for ideas that go on to succeed too. That is why it gives no score.
- More than a third of the panel was people from the countryside, who all answered "this is not where I live". For an idea tied to one city those answers are noise. There is now an option to ask only city people (`--where city`), and the review suggests it when this happens.
- Two of the three problems named for the survivor were really "your sentence does not say this". Such problems are now marked "find out first" and listed after the others.

## A fault this test found

The two reviews did not use the same panel. In the first, the income figures failed to arrive from the World Bank, and folksay silently built a coarser panel of four kinds of people with no income split, so nobody on it could afford the service. That makes the 0% against 12% comparison unfair to business A. folksay now asks again for any figure that fails, says so in the review if the panel is still incomplete or has no income split, and records which figures were missing in the saved result.

## Limits

- folksay uses the latest World Bank figures, not those of the launch year.
- One run per idea. Another run can give different wording and somewhat different shares.
- The descriptions were written, and the hits judged, by someone who knew the outcomes.
- National figures were used for a single city.
- No comparison was made with simply asking the same model "what could stop this idea?".
- The changes made after this test were shaped by two cases with known outcomes. They have not been tested on new cases.

## A larger test, written down before it is run

The pilot above cannot say whether a folksay review is any better than asking the model one plain question. This test is built to answer that, and its rules are fixed here before any result exists.

**The cases.** Twenty real businesses in Nigeria, India and the United States, in `tools/lookback_cases.json`, not named. Ten closed after June 2026, which is after the knowledge of the model first tested (Claude Sonnet 5.5) ends, each with a reason given in public by the company or reported in the press. Ten are still running, and each is the nearest match we found to one of the closed ones: same country, similar kind of business. Each is described in one sentence as it looked at launch, with no hint of how it went. The file was committed before any review was run, and the script refuses results made with a different version of it.

**The two contestants.** A full folksay review, and one direct question to the same model: "name the three problems most likely to stop this business". Three runs of each for every business, never cached. A review whose country figures came back incomplete is thrown away and done again.

**The judge.** A model that is shown the three problems, the idea, and two statements in random order: the real reason for the closure, and a reason borrowed from an unrelated closed business. It is not told who wrote the list, how the business ended, or which statement is which. For a business that is still running, the "real" statement is the reason its closed twin gave.

**What is counted.**

- How often the list names the real reason of a closed business.
- How often it names the borrowed reason. This is the rate anyone gets by listing the usual worries.
- How often it names the closed twin's reason for the business that is still running. If this is as high as the first number, the review is not telling the two apart.
- For folksay only, the share of the panel saying yes, for closed and for running businesses.

**What would count as what**, decided now:

- *folksay adds something over a direct question* if most of its runs name the real reason in at least three more of the ten closed businesses than the direct question does, and its borrowed-reason rate is not higher.
- *Either one can see a closure coming* only if it names the real reason clearly more often for closed businesses than it names that same reason for their running twins, by at least three businesses of ten.
- Anything smaller is "no difference found". With ten pairs this test can show a large effect or nothing; it cannot show a small one.

**Known weaknesses, before the run.**

- The running businesses were already known successes before June 2026, so the model may recognise them. The script asks the model, before anything else, whether it recognises each description, and prints the results again without the ones it says it knows.
- The cases were chosen and described by someone who knew the outcomes, from closures that made the news. One of the ten closed over a dispute with a lender, which no review of the idea could be expected to see; it is kept in so the list is not tidied towards a good score.
- The reasons a company gives for closing are its own account.
- The judge is a model, by default the same one. Its verdicts are saved next to the lists it judged so a person can check them.
- Three countries, mostly apps and delivery. Latest World Bank figures, not those of the launch year.

**To run it** (from a clone, on your own plan; about 60 reviews, roughly a million tokens, and it can be split over several sittings):

```
python tools/lookback.py --run claude:sonnet --max-reviews 20
```

Run the same line again to continue. Results will be published here whatever they show.
