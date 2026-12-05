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
