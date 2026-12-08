# Choosing the AI that writes the answers

The first time you run folksay in a terminal it asks "Which AI should write the answers?" and offers three choices: Claude through your own plan, another AI service with a key, or a free local model with Ollama. If you choose Claude it shows a short notice you have to accept, then asks which model (Sonnet, Haiku or Opus) and how much it should think (Normal, Quick or Careful). It remembers the answers. Run `folksay setup` to change them, or override them for one run with `--backend`, `--model` and `--effort`.

| Backend | How | Needs |
| --- | --- | --- |
| `claude` | Claude Code in headless mode, with the `sonnet` model unless you choose another | Claude Code installed and signed in. No API key |
| `openai` | Any OpenAI-compatible service | `FOLKSAY_BASE_URL`, `FOLKSAY_MODEL`, and `FOLKSAY_API_KEY` if the service wants one |
| `ollama` | A local model | Ollama running. Your idea never leaves your computer |
| `demo` | Canned answers, no model | Nothing. For trying the interface |

## Settings read from the environment

| Variable | What it does |
| --- | --- |
| `FOLKSAY_BACKEND` | `claude`, `openai`, `ollama` or `demo` |
| `FOLKSAY_MODEL` | The model name |
| `FOLKSAY_BASE_URL` | The service address. Must start with `https://`, or `http://` for this computer or your own network. `OPENAI_BASE_URL` is read too |
| `FOLKSAY_API_KEY` | The key for that service |
| `OPENAI_API_KEY` | Read too, but only ever sent to `api.openai.com`. Any other service needs `FOLKSAY_API_KEY`, so a key is never handed to a service it was not meant for |
| `FOLKSAY_EFFORT` | `low`, `medium` or `high`, for Claude Code |

Keys are read from the environment only and are never written to disk or logs. `folksay setup` saves the backend, the model name and the service address, never a key, and refuses an address that has a password in it.

In scripts, where nobody can answer the question, folksay uses a service or a local model if one is set up. **If `FOLKSAY_MODEL` is set together with a service address or key, your idea is sent to that service.** folksay never starts Claude Code unless you chose it: in `folksay setup`, with `--backend claude` or with `FOLKSAY_BACKEND=claude`.

If Claude Code is not signed in or its session expired, folksay tells you so: run `claude`, type `/login`, and try again.

## About the Claude Code option

folksay starts the Claude Code program that you installed and signed in to yourself, unchanged, and passes it the text of the review. It never sees, stores or sends your sign-in. Each review is use of your own plan, under your own agreement with Anthropic, and counts against whatever limits or credits your plan has for running Claude Code from scripts. Check your plan before running many reviews. If you want to offer folksay to other people as a service, do not run it on your personal plan: use an API key. See Anthropic's [legal and compliance page for Claude Code](https://code.claude.com/docs/en/legal-and-compliance).

## Your choices on cost and quality

Nothing that trades cost for quality is decided for you. Each has a default, shown here:

| Choice | Default | Change it with |
| --- | --- | --- |
| Which Claude model | Sonnet | `folksay setup`, `--model haiku` |
| How much it thinks before answering (Claude Code only) | Claude Code's own setting | `folksay setup`, `--effort low`, `medium` or `high`, the page |
| How many kinds of people | 12 | `--people N`; the page offers 12 or 20 |
| Specialists | off, because the default depth is `quick` | `--depth full`, `folksay setup`, the page |
| Crowd of individual people | off | `--crowd`, the page |

On current Claude models thinking cannot be switched off outright; the effort level is the control Claude Code offers, and `low` is the cheapest. We have not measured how much it saves or what it does to the answers, which is why the default leaves it alone.

## Comparing models on your own idea

This needs a clone of the repository (see [CONTRIBUTING.md](https://github.com/rxbyh/folksay/blob/main/CONTRIBUTING.md)), because the tool is not part of the installed package:

```
python tools/compare_panels.py "your idea" --run claude:haiku --run claude:sonnet --people 12 20
```

It reports tokens, time and a few simple measures of the answers, and saves every review in full to `folksay-compare.json`. That file holds your ideas: keep it out of anything you publish.
