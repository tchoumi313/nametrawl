# Architecture

nametrawl turns a project description into a ranked list of domain names that are
not registered. It is a small Python package: one async pipeline, with a command
line and a Streamlit page in front of it.

## Overview

```mermaid
flowchart LR
    U([User]) --> CLI[cli.py<br/>Typer and Rich]
    U --> UI[app.py<br/>Streamlit]
    CLI --> P
    UI --> P
    subgraph core [nametrawl core]
        P[pipeline.py<br/>find_domains] --> G[generator.py<br/>LLM or rule ideas]
        P --> A[availability.py<br/>DNS, RDAP, WHOIS]
        P --> R[ranking.py<br/>score]
        G --> L[llm.py<br/>provider factory]
        C[config.py<br/>Settings from env] -.-> P
        C -.-> L
    end
    L --> LLMs[(LM Studio, Ollama<br/>OpenAI, Anthropic)]
    A --> NET[(DNS resolvers<br/>IANA bootstrap<br/>registry RDAP and WHOIS)]
```

The CLI and the Streamlit page do the same three things: build a `Settings`, call
`find_domains()`, show the `SearchResult`. The logic lives in the core, so another
front-end (an HTTP API, an MCP server) would be one more small file.

## Modules

| Module | Responsibility | Main names |
|---|---|---|
| `config.py` | Reads `NAMETRAWL_*` environment variables, and a `.env` file found from the current directory upward, into a dataclass. | `Settings`, `PROVIDERS`, `DEFAULT_TLDS`, `parse_tlds()` |
| `llm.py` | Builds a LangChain chat model for the chosen provider. LM Studio, Ollama and OpenAI share `ChatOpenAI` with a different base URL. Anthropic is an optional extra. `none` returns no model. | `build_llm()`, `LLMUnavailable` |
| `generator.py` | Produces name labels (the part before the extension), from the LLM or from keyword rules. Every label goes through `normalize_label()` so it is a valid DNS label. | `llm_labels()`, `rule_labels()`, `parse_labels()`, `keywords()` |
| `availability.py` | Decides whether a domain is registered. Async, limited concurrency, one lookup per domain per run. | `AvailabilityChecker`, `check_domains()`, `Status`, `CheckResult` |
| `ranking.py` | Scores a domain from 0 to 100: length, hyphens and digits, how easy it is to say, the extension, and a match with the description. | `score()`, `pronounceability()` |
| `pipeline.py` | Runs the generate, check, rank loop. | `find_domains()`, `SearchResult`, `Suggestion` |
| `cli.py` | `nametrawl suggest`, `nametrawl check`, and `nametrawl ui` to start the Streamlit page. | Typer `app` |
| `app.py` | Streamlit page: description, style, provider, extensions, results table. | `show_result()` |

## Search loop

```mermaid
sequenceDiagram
    participant FE as CLI or Streamlit
    participant P as pipeline
    participant G as generator
    participant A as availability
    participant R as ranking
    FE->>P: find_domains(description, settings, target)
    loop until target reached or max_rounds
        P->>G: llm_labels(description, avoid=tried)
        alt LLM error
            G-->>P: exception
            P->>G: rule_labels(description, avoid=tried)
        end
        G-->>P: new labels
        P->>P: combine labels with TLDs
        P->>A: check_many(domains)
        A-->>P: one CheckResult per domain
        P->>R: score(available domain)
    end
    P-->>FE: SearchResult
```

Each round sends the labels already tried back to the model with "do not repeat,
try other directions", so later rounds explore new ideas. If the model fails once,
the rest of the run uses the keyword rules. A label that ends with its own
extension (`kidsio.io`) is skipped.

Progress messages go through an `on_progress` callback. The CLI shows them in a
spinner, Streamlit in a status box.

## Availability check

The checker goes from the cheapest test to the most authoritative one and stops
at the first answer.

```mermaid
flowchart TD
    D[domain] --> DNS{NS records?}
    DNS -- yes --> T[TAKEN, source dns]
    DNS -- no or inconclusive --> B{RDAP server for this TLD?}
    B -- yes --> RD{RDAP lookup}
    RD -- 404 --> AV[AVAILABLE, source rdap]
    RD -- 200 --> T2[TAKEN, source rdap]
    RD -- 429 or error after 3 tries --> UN[UNKNOWN]
    B -- no --> W{WHOIS server for this TLD?}
    W -- reply says not found --> AV2[AVAILABLE, source whois]
    W -- reply has a record --> T3[TAKEN, source whois]
    W -- no server or unclear reply --> DO{DNS said NXDOMAIN?}
    DO -- yes --> LA[LIKELY_AVAILABLE, source dns-only]
    DO -- no --> UN2[UNKNOWN]
```

Why this order:

- DNS first. Most good names are taken and already delegated. One NS query settles
  them without calling a registry, which is where most of the speed comes from.
- RDAP second. It is the registry's own answer, structured, free and without an
  account. The server for each TLD comes from the IANA bootstrap file, fetched once
  per run.
- WHOIS last, for TLDs with no RDAP server (`.io`, `.co`, `.me`, `.so` when checked
  in December 2026). The WHOIS server is found by asking `whois.iana.org`.
  Registries throttle WHOIS hard, so at most 2 queries run at a time.

Overall concurrency is `NAMETRAWL_CONCURRENCY` (default 10) and each request times
out after `NAMETRAWL_TIMEOUT` seconds (default 8). RDAP backs off on HTTP 429.

"Available" means not registered. A premium or reserved name can still be
expensive or impossible to buy. Only a registrar API can tell that (see
[Extension points](#extension-points)).

## Statuses

| Status | Meaning | Shown to the user |
|---|---|---|
| `AVAILABLE` | RDAP 404, or a WHOIS "not found" reply | yes |
| `LIKELY_AVAILABLE` | NXDOMAIN and no registry service to confirm | yes, labelled |
| `TAKEN` | delegated in DNS, or a registry record exists | in the "taken" list |
| `UNKNOWN` | lookups failed or were rate-limited | counted only |

## Configuration

Settings come from environment variables or `.env` (see `.env.example`). CLI
options and the Streamlit sidebar override them for one run.

| Variable | Default | Notes |
|---|---|---|
| `NAMETRAWL_PROVIDER` | `lmstudio` | `lmstudio`, `ollama`, `openai`, `anthropic` or `none` |
| `NAMETRAWL_MODEL` | provider default | |
| `NAMETRAWL_BASE_URL` | provider default | for example LM Studio on another host |
| `NAMETRAWL_TEMPERATURE` | `0.9` | high on purpose, naming needs variety |
| `NAMETRAWL_TLDS` | `com,io,app,dev,co` | the order also affects ranking |
| `NAMETRAWL_CONCURRENCY` | `10` | |
| `NAMETRAWL_TIMEOUT` | `8` | seconds |

## Design decisions

- A plain LangChain chain, not an agent. The flow is fixed (generate, check, rank),
  so `prompt | llm | parser` is cheaper and works with small local models that are
  bad at tool calling. The retry loop is ordinary Python and can be tested.
- JSON in text, not structured output. Many LM Studio and Ollama models do not
  support tool calls reliably. `parse_labels()` accepts a JSON array wrapped in
  prose or code fences, and falls back to one name per line.
- The LLM is optional. With `none`, or after a model failure, the tool still
  returns names.
- Async lookups, sync LLM call. Checks run concurrently with `httpx` and the
  `dnspython` async resolver. The LLM call runs in a worker thread so any
  LangChain chat model works.
- Labels and TLDs are separate. The model only invents labels and the pipeline
  combines them with extensions. Prompts stay short and the user chooses the
  extensions.
- No account and no key by default: a local model and public DNS, RDAP and WHOIS.

## Testing

The tests in `tests/` run offline.

- `test_generator.py`: label normalization, JSON and line parsing, rule-based
  names.
- `test_ranking.py`: ranking order.
- `test_config.py`: a `.env` file in the current directory is read.
- `test_cli.py`: the `ui` command, with and without Streamlit installed.
- `test_availability.py`: HTTP calls are mocked with `respx`, DNS and WHOIS are
  replaced on the checker. It covers each status, the cache and WHOIS parsing.

Type checking: `mypy src --ignore-missing-imports`.

Not covered yet: a full run against a real LLM.

## Extension points

| Goal | Where |
|---|---|
| New LLM provider | a branch in `llm.build_llm()` |
| Better prompt or naming styles | `generator.PROMPT`, the `style` parameter |
| Registrar prices and premium names (Porkbun, Namecheap) | a step after `AVAILABLE` in `availability.py`, and a `price` field on `Suggestion` |
| Better ranking, for example a model-judged score | `ranking.score()`, or a second chain in `pipeline.py` |
| Saved favourites or history | a new `storage.py`, used from `app.py` |
| HTTP API or MCP server | a new front-end that calls `find_domains()` |

## Directory layout

```
pyproject.toml          dependencies, extras (anthropic, ui, dev), the nametrawl command
.env.example
README.md, LICENSE
docs/
    ARCHITECTURE.md
    index.html          landing page for GitHub Pages
    og.png, favicon.svg, sitemap.xml
src/nametrawl/
    config.py  llm.py  generator.py  availability.py  ranking.py  pipeline.py
    cli.py              Typer front-end
    app.py              Streamlit front-end
tests/
    test_availability.py
    test_generator.py
    test_ranking.py
    test_config.py
    test_cli.py
```
