# How folksay works

## What is arithmetic and what is written by the model

Who the people are, how many adults each kind stands for, what they earn, and what share of that your price would take: all of this is computed in code from World Bank figures, before any model is asked. It is the same every time and each figure has a source and a year.

What each person says, the three problems and the three tests are written by the model. They change from run to run. In our own look-back test ([lookback.md](lookback.md)) the three problems were no better than asking the same model one direct question, so they are shown after the tests and labelled as typical problems, not a forecast.

## How the prompts avoid flattery

1. The idea is presented as some unrelated company's plan, so the model has nobody to please.
2. Judge first, suggest later.
3. Every answer cites a figure from the market sheet or is marked as an assumption. The model decides which, and folksay does not check the figure it cites. In a full review each specialist's objection also quotes the part of the plan it is about.
4. The people panel and the specialists never see each other's answers. (The people themselves are written in one call, so their answers are not independent of each other.)
5. In a full review, one advocate argues the best honest case, so a good idea is not killed by habit.

Points 4 and 5 need the specialists, so they apply only at `--depth full`. The default quick review is one model call with no specialists and no advocate.

People types are described by figures, never by character traits attributed to a nationality. The model is told that a stance must follow from a person's figures, not from a wish for variety.

## One pass, no staged debate

All the people are written in one model call, in a single pass. The page shows them one after another, but nobody is "talking" to anybody: folksay does not stage a debate that did not happen.

## The text you type is treated as data

Your idea, your area and your competitors are fenced off in the prompt and the model is told to treat them as a plan to judge, not as instructions. The model is given no tools, so the worst a hostile text can do is skew its own review.
