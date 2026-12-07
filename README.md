# nametrawl: AI domain name generator with availability check

[![PyPI](https://img.shields.io/pypi/v/nametrawl.svg)](https://pypi.org/project/nametrawl/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![GitHub stars](https://img.shields.io/github/stars/tchoumi313/nametrawl?style=social)](https://github.com/tchoumi313/nametrawl/stargazers)
[![Follow tchoumi313](https://img.shields.io/github/followers/tchoumi313?style=social&label=Follow)](https://github.com/tchoumi313)

nametrawl is an open-source domain name generator that only shows names that are
not registered yet. You describe your project, it suggests domain names, and it
checks each one against DNS, RDAP and WHOIS before you see it.

It runs on your own machine, from the command line or a small web page. It works
with a local model (LM Studio, Ollama) or a hosted one (OpenAI, Anthropic). The
availability checks need no account and no API key.

```bash
nametrawl suggest "AI tutor that helps kids learn math" -n 6 -t com,io,app --provider none
```

| # | Domain | Status | Score |
|---|---|---|---|
| 1 | usekids.io | available | 84 |
| 2 | usekids.app | available | 82 |
| 3 | gettutor.io | available | 82 |
| 4 | trytutor.io | available | 82 |
| 5 | usetutor.io | available | 80 |
| 6 | usetutor.app | available | 78 |

This is a real run from 7 December 2026, without an LLM (`--provider none`): 25 names
tried on 3 extensions, 59 already taken. Availability changes over time.

## Contents

- [How it works](#how-it-works)
- [Install](#install)
- [Usage](#usage): [command line](#command-line), [web UI](#web-ui-streamlit), [Python](#python-api)
- [LLM providers](#llm-providers)
- [How the availability check works](#how-the-availability-check-works)
- [FAQ](#faq)
- [Support the project](#support-the-project)

## How it works

Most domain name generators give you a long list, and you find out one by one that
the good names are taken. nametrawl does the checking for you:

1. An LLM suggests names from your description.
2. Each name is combined with the extensions you chose (`.com`, `.io`, `.app`, ...).
3. Each domain is checked: DNS first, then the registry's RDAP service, then WHOIS.
4. Taken names are sent back to the model so the next round tries other ideas.
5. It stops when it has found as many available domains as you asked for, and
   lists them with short, easy to say names first.

If no model is running, a rule-based mode builds names from the keywords of your
description. The names are plainer, but the availability check is the same.

## Install

Requires Python 3.10 or newer.

```bash
pip install nametrawl
```

Two optional extras:

| Extra | Install | Adds |
|---|---|---|
| `ui` | `pip install "nametrawl[ui]"` | the Streamlit web page |
| `anthropic` | `pip install "nametrawl[anthropic]"` | Claude models |

## Usage

### Command line

Generate available domain names:

```bash
nametrawl suggest "eco-friendly coffee subscription for remote workers"
nametrawl suggest "AI tutor for kids learning math" -n 20 -t com,ai,app --style playful
nametrawl suggest "a habit tracker for runners" --provider none --json
```

Check whether specific domains are available:

```bash
nametrawl check brewly.com brewly.io
```

| Option | Meaning |
|---|---|
| `-n`, `--count` | how many available domains to find (default 10) |
| `-t`, `--tlds` | comma list of extensions, e.g. `com,io,app` |
| `-s`, `--style` | naming style, e.g. `playful`, `short invented words` |
| `-p`, `--provider` | `lmstudio`, `ollama`, `openai`, `anthropic` or `none` |
| `-m`, `--model` | model name (default depends on the provider) |
| `--rounds` | maximum generate-and-check rounds (default 4) |
| `--json` | print JSON instead of a table |

### Web UI (Streamlit)

Needs the `ui` extra.

```bash
streamlit run "$(python -c 'import nametrawl, pathlib; print(pathlib.Path(nametrawl.__file__).with_name("app.py"))')"
```

From a clone of the repository, `streamlit run src/nametrawl/app.py` does the same.

### Python API

```python
import asyncio
from nametrawl.config import Settings
from nametrawl.pipeline import find_domains

settings = Settings(provider="ollama", tlds=["com", "dev"])
result = asyncio.run(find_domains("a habit tracker for runners", settings, target=5))
for suggestion in result.available:
    print(suggestion.domain, suggestion.status.value, suggestion.score)
```

## LLM providers

| Provider | Needs |
|---|---|
| `lmstudio` | LM Studio server running (default, local, free) |
| `ollama` | Ollama running |
| `openai` | `OPENAI_API_KEY` |
| `anthropic` | `pip install "nametrawl[anthropic]"` and `ANTHROPIC_API_KEY` |
| `none` | nothing, names come from keyword rules |

If the model cannot be reached, nametrawl switches to the rule-based mode and says so.
Defaults can be set with environment variables such as `NAMETRAWL_PROVIDER` and
`NAMETRAWL_TLDS`. The full list is in [.env.example](.env.example).

## How the availability check works

| Step | What it does | Result |
|---|---|---|
| 1. DNS | looks for nameserver records | found: **taken**, no further lookup |
| 2. RDAP | asks the registry (RDAP is the structured replacement for WHOIS) | 404: **available**, 200: **taken** |
| 3. WHOIS | for extensions with no RDAP server (`.io`, `.co`, `.me`, `.so`) | "not found": **available** |
| 4. DNS only | when no registry service answers | **likely available** |

A lookup that fails or gets rate-limited is reported as **unknown**, never as available.

"Available" means not registered. A premium or reserved name can still be expensive
or impossible to buy, so confirm at a registrar before you pay.

The design is described in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## FAQ

**Is nametrawl free?**
Yes. It is MIT-licensed. The availability checks use public DNS, RDAP and WHOIS
services that need no account. With a local model (LM Studio or Ollama) it costs
nothing to run.

**How do I check if a domain name is available from the command line?**
Run `nametrawl check example.com another.io`. It prints taken, available or unknown
for each domain, and which service gave the answer.

**How accurate is the availability check?**
An "available" answer comes from the registry itself (RDAP or WHOIS), so it is
reliable for "is this registered right now". It cannot see prices: a name can be
unregistered and still be a premium name. Always confirm at a registrar.

**Do I need an OpenAI or Anthropic API key?**
No. The default provider is a local LM Studio server, Ollama works too, and
`--provider none` uses no model at all.

**Which domain extensions (TLDs) are supported?**
Any TLD with an RDAP or WHOIS server. That covers `.com`, `.net`, `.org`, `.io`,
`.app`, `.dev`, `.ai`, `.co`, `.xyz` and many country codes. Pass them with `--tlds`.

**Does it register or buy the domain for me?**
No. It finds names that are free. You register the one you like at any registrar.

**Can I use it in my own Python code?**
Yes, see [Python API](#python-api). `find_domains()` returns ranked suggestions,
and `nametrawl.availability.check_domains()` checks a list of domains.

## Support the project

If nametrawl helped you find a name, [star the repository](https://github.com/tchoumi313/nametrawl). Stars help
other people find the project. To hear about new versions,
[follow tchoumi313](https://github.com/tchoumi313) on GitHub.

## Development

```bash
git clone https://github.com/tchoumi313/nametrawl.git
cd nametrawl
python3 -m venv .venv && source .venv/bin/activate
pip install -e '.[dev,ui]'
pytest
mypy src --ignore-missing-imports
```

The tests run offline. Issues and pull requests are welcome.

## License

[MIT](LICENSE)
