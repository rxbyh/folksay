# Contributing to folksay

Thank you for helping. folksay has no dependencies and its tests run offline in a few seconds, so small changes are easy to try.

```
git clone https://github.com/rxbyh/folksay
cd folksay
pip install -e ".[dev]"
python -m pytest -q
```

## The most useful report: a review that was wrong

If folksay described people in your country in a way that does not match reality, or missed the obvious problem with an idea, open a "Review feedback" issue. Say the idea, the country, the model, and what was wrong. Do not include personal data or the name of a real business.

## Four things you can add without touching the engine

- **A language.** Copy `folksay/lang/es.json`, translate the values (keep the English keys and anything inside `{braces}`), and save it as the language code, for example `pt.json`. Set `dir` to `rtl` for right-to-left scripts. The tests check that no text is missing.
- **A correction to a translation.** Edit the value in the language file. Native speakers are especially welcome: Spanish, Chinese, Hindi and Arabic were all translated with an AI model.
- **A specialist.** Each file in `folksay/critics` is a few lines: an id, a name and what that specialist looks for.
- **A mode.** Each file in `folksay/modes` says what the panel reacts to. `price.md` is a short example.

## Ground rules

- Public, legally reusable data only, with its licence noted in `DATA_SOURCES.md`. No scraping, no personal data, no review sites or social networks.
- No runtime dependencies.
- folksay reviews small-business decisions. Politics, health advice, opinions about real people and personal legal or financial decisions stay out of scope.
- Do not claim anything the tool has not been shown to do. No scores and no predictions of success.
- Every change needs a test that runs offline.
