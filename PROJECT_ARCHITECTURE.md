# grocery-nl: Project Architecture

`grocery-nl` is a Python command-line tool that compares the price of a shopping list at two Dutch supermarkets, Albert Heijn (AH) and Vomar. Claude agents pick the matching products from a local price snapshot, and plain Python adds up the totals.

> **Read this first: live runs currently return no product data.** All 93 completed searches in the existing `price_audit.jsonl` were rejected as `malformed` by the project's own output hook. See [Known issues](#known-issues).

---

## 1. Prerequisites & Project Setup

### Runtime and tools

| Requirement | Version | Source |
|---|---|---|
| Python | `>=3.14` (pinned to `3.14`) | `pyproject.toml`, `.python-version` |
| uv (package manager) | Not pinned; `0.9.22` is installed on the current machine | `uv.lock` |
| Build backend | `uv_build>=0.9.22,<0.10.0` | `pyproject.toml` |

There is no `Dockerfile`, `package.json` or `.env.example`. Node.js is not required: the installed Agent SDK package includes its own Claude Code executable.

### Python dependencies

| Package | Minimum and locked version | Used for |
|---|---|---|
| `claude-agent-sdk` | 0.2.205 | Agent session, subagents, hooks, in-process MCP server |
| `httpx` | 0.29.0 | Downloading the price snapshot |
| `pydantic` | 2.14.4 | Input and output models |
| `rich` | 15.0.0 | Terminal table |
| `python-dotenv` | 1.2.5 | Only used by `smoke.py` |
| `selectolax` | 1.0.2 | Declared, but not imported anywhere |
| `pytest` (dev) | 9.2.0 | Tests |
| `pytest-asyncio` (dev) | 1.5.0 | Installed, but the tests call `asyncio.run()` directly |

### External services

- **Claude**, reached through the Agent SDK. Runs need valid credentials and consume paid usage.
- **Checkjebon dataset**, a public JSON file on GitHub that needs no key. The URL is `SOURCE_URL` in `src/grocery_nl/tools/catalog.py`. The current copy is about 10 MB.

There is no database, queue or cache server.

### Environment variables

| Variable | Required | Purpose | How to set it |
|---|---|---|---|
| `GROCERY_DATA_PATH` | No | Snapshot location. Default: `data/supermarkets.json`, relative to the current directory. Read once, at import. | `export GROCERY_DATA_PATH=/path/to/supermarkets.json` |
| `ANTHROPIC_API_KEY` | Only if not using another login | Claude API key. Read by the SDK/Claude Code, not by this project's code. | Create a key in the Claude Console, then `export ANTHROPIC_API_KEY=...` |
| `CLAUDE_CODE_OAUTH_TOKEN` | Alternative to the API key | Claude Code OAuth token. Also read by the SDK/Claude Code. | Run `claude setup-token` |

An existing Claude Code login on the machine is another option.

- **`.env` files are not loaded by the main CLI.** Only `smoke.py` calls `load_dotenv()`. Export variables in your shell, or use `uv run --env-file .env grocery-nl ...`.
- **`.env` is not in `.gitignore`.** Add it before creating one.
- `orchestrator.py` sets `CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS=1` for the agent process itself; you don't need to set it.
- `IJ_MCP_LAUNCH_ORIGIN` in `.mcp.json` belongs to a JetBrains IDE integration, not to the application.

### Installation

The repository has no Git remote or commits yet, so `<repository-url>` is a placeholder.

```bash
git clone <repository-url> grocery-nl
cd grocery-nl
uv python install 3.14
uv sync                              # creates .venv, installs locked and dev dependencies
export ANTHROPIC_API_KEY="..."       # skip if already logged in to Claude Code
uv run pytest                        # offline check
uv run grocery-nl --help
```

The snapshot downloads on the first search, and again whenever it is more than 24 hours old.

---

## 2. How to Run the Project

This is a one-shot CLI. It has no server, URL, port, background worker or container.

### Development mode

`uv sync` installs the project in editable mode, so source changes apply immediately. Run from the repository root, because the default data and audit paths are relative.

```bash
# One item: name[:brand[:quantity]]
uv run grocery-nl --item "halfvolle melk:Campina:2"

# Several items
uv run grocery-nl --item "melk" --item "kaas::2"

# From a file, with extra hook logging
uv run grocery-nl --list shopping_list.json --debug
```

`uv run python -m grocery_nl.cli ...` is equivalent.

| Option | Default | Meaning |
|---|---|---|
| `--list PATH` | none | JSON array of `{"item", "brand"?, "quantity"?}` |
| `--item TEXT` | none | Repeatable; can be combined with `--list` |
| `--max-turns N` | `30` | Agent turn limit |
| `--max-budget USD` | `1.0` | Spending limit for the run |
| `--audit PATH` | `price_audit.jsonl` | Audit log, always appended to |
| `--debug` | off | Also logs the hook input key names |

The sample `shopping_list.json` has 28 items, which needs 56 searches. That exceeds the limit of 40 per run, so start with a shorter list.

### Production build

There is no separate production configuration. Build and install a wheel:

```bash
uv build                                              # writes dist/
uv tool install dist/grocery_nl-0.1.0-py3-none-any.whl
grocery-nl --item "melk"
```

### Verifying that it works

1. `uv run python smoke.py` makes one small Claude call (capped at $0.05) to check credentials. It should print a `success` result.
2. `uv run grocery-nl --item "melk"` should print `Run finished: success, ...` and an "AH vs Vomar" table.
3. Check that `price_audit.jsonl` contains new `price_observed` lines. `malformed` lines mean the product data never reached the agents, even if a table appears.

| Exit code | Meaning |
|---|---|
| `0` | A comparison was rendered. It may still be incomplete; look for the "stopped early" warning. |
| `1` | No items were given, or the agent's reply could not be parsed. An uncaught exception also exits with 1. |
| `2` | Invalid input values, invalid JSON, an unreadable list file, or bad command-line arguments |

---

## 3. How to Run Tests

```bash
uv run pytest                                                   # all tests
uv run pytest tests/test_units.py                               # one file
uv run pytest tests/test_hooks.py::test_search_budget_is_capped # one test
uv run pytest -k brand                                          # by name
```

All 34 tests pass, offline and without credentials.

| File | Covers |
|---|---|
| `tests/test_units.py` | Package-size parsing and unit prices |
| `tests/test_catalog.py` | Search, brand fallback and empty results, using a temporary fixture snapshot |
| `tests/test_hooks.py` | Validation, throttling, sanitising, audit logging and hook registration |

- **Integration and end-to-end tests:** none. `smoke.py` is a manual credentials check.
- **Not covered:** `cli.py`, `orchestrator.py`, `basket.py`, `agents.py`, `tools/server.py` and the snapshot download.
- **Linting:** Ruff is neither a dependency nor configured, but `uvx ruff check .` works. It reports one issue: an unused `pytest` import at `tests/test_hooks.py:4`.
- **Type checking:** not configured.
- **Coverage:** not configured. For a one-off report:

```bash
uv run --with pytest-cov pytest --cov=grocery_nl --cov-report=term-missing
```

---

## 4. System Architecture

### Pattern

The project is a **single-process CLI using an orchestrator with specialist subagents**. The SDK runs Claude Code as a child process, while the tools and hooks run inside the Python process.

```mermaid
flowchart TD
    User["User in terminal"] --> CLI["cli.py"]
    CLI --> ORCH["orchestrator.py<br/>ClaudeSDKClient"]
    ORCH <--> CC["Claude Code child process<br/>orchestrator agent"]
    CC <--> API["Claude API"]

    CC --> AHS["ah-specialist<br/>haiku"]
    CC --> VS["vomar-specialist<br/>haiku"]
    CC --> PA["price-analyst"]

    AHS --> PRE["PreToolUse hook<br/>hooks.py"]
    VS --> PRE
    PA --> PRE
    PRE --> MCP["In-process MCP server<br/>tools/server.py"]
    MCP --> CAT["tools/catalog.py"]
    MCP --> UNITS["tools/units.py"]
    CAT --> UNITS
    CAT <--> SNAP[("data/supermarkets.json")]
    GH["Checkjebon dataset on GitHub"] -->|"if missing or over 24h old"| CAT
    MCP --> POST["PostToolUse hook<br/>hooks.py"]
    POST -->|"cleaned result"| CC
    PRE --> AUDIT[("price_audit.jsonl")]
    POST --> AUDIT

    ORCH -->|"RunResult"| CLI
    CLI --> BASKET["basket.py"]
    BASKET --> CLI
    CLI --> Out["Rich table"]
```

### Key design decisions

- **The model chooses; Python calculates.** Agents select products, and `basket.summarise()` does the arithmetic.
- **Each agent has one job.** Every agent has a restricted tool list, and the pre-hook enforces the same rule through `AGENT_TOOLS`. The orchestrator can only delegate.
- **Guardrails are ordinary code.** Hooks validate arguments, space out searches, cap them at 40 and clean the results.
- **Searches use a local snapshot, not live shop websites.** All query words must appear in the product name. Brand is also matched against the name, because the dataset has no brand field.
- **Runs are isolated.** `setting_sources=[]` ignores project Claude settings, and the built-in subagents are disabled.

### State

| State | Location | Lifetime |
|---|---|---|
| Search count and last call per store | `StoreThrottle` | One run |
| Parsed snapshot | `lru_cache` on `catalog._load()` | One process |
| Price snapshot | `data/supermarkets.json` (ignored by Git) | Refreshed after 24 hours |
| Audit events | `price_audit.jsonl` (**not** ignored by Git) | Appended to indefinitely |

If a refresh fails with an HTTP error, the old snapshot is used. Without an old snapshot, the search fails.

### Authentication

The application has no users or login of its own. The SDK handles Claude authentication, and the dataset download is anonymous.

### Known issues

1. **Search results are discarded in live runs.** The audit log has 93 completed searches, 93 `malformed` events and no `price_observed` events.
   - **Likely cause:** `hooks._extract_payload()` accepts a string or a `{"content": [...]}` dictionary, but returns `None` for a bare list of content blocks. The live response is probably such a list. This has not been confirmed, because the log records only key names, not the response's shape.
   - **Why tests miss it:** they only supply the dictionary form.
   - **Next step:** log the type of `tool_response` in a live run, then handle that shape and add a test. Check the shape returned by `_text_result()` too: saved transcripts show the replacement reaching the agent as a literal `{"content": [...]}` string.
2. **Parallel searches bypass the throttle and cap.** `StoreThrottle` has no lock and increments its counter after waiting. In a local check, five simultaneous calls ran at 0, 0.2, 0.2, 0.2 and 0.2 seconds with a 0.2-second interval, and six calls ran against a cap of two.
3. **Totals ignore package size.** `basket.py` compares shelf prices, so a 500 g pack can "beat" a 1 kg pack. Unit prices only inform the analyst's choice and notes, and the CLI displays neither.
4. **Data coverage is uneven.** The current snapshot has 16,173 AH products and 887 Vomar products. No unit price can be calculated for 520 (3%) and 376 (42%) of them respectively.

---

## 5. Codebase Map (File & Logic Breakdown)

```text
grocery-nl/
├── pyproject.toml            # Metadata, dependencies, CLI command
├── uv.lock                   # Locked dependency versions
├── .python-version           # Python 3.14
├── .mcp.json                 # JetBrains IDE integration (not used by the app)
├── README.md                 # Working notes
├── shopping_list.json        # Sample 28-item list
├── smoke.py                  # Manual Claude credentials check
├── price_audit.jsonl         # Generated audit log
├── data/
│   └── supermarkets.json     # Generated price snapshot
├── src/grocery_nl/
│   ├── __init__.py           # Leftover template main(); not the entry point
│   ├── cli.py                # Entry point
│   ├── orchestrator.py       # Agent session
│   ├── agents.py             # Agent prompts and definitions
│   ├── hooks.py              # Guardrails and audit log
│   ├── models.py             # Pydantic models
│   ├── basket.py             # Totals
│   └── tools/
│       ├── server.py         # MCP tools
│       ├── catalog.py        # Snapshot and search
│       ├── ah.py             # AH wrapper
│       ├── vomar.py          # Vomar wrapper
│       └── units.py          # Size parsing and unit prices
└── tests/
    ├── test_catalog.py
    ├── test_hooks.py
    └── test_units.py
```

| Layer | File | Core logic |
|---|---|---|
| Entry point and output | `cli.py` | `main()`, `load_items()`, `parse_item_arg()`, `parse_picks()`, `render()` |
| Agent session | `orchestrator.py` | `run_comparison()`, `build_options()`, `build_prompt()`, `RunResult` |
| Agent definitions | `agents.py` | `ORCHESTRATOR_PROMPT`, `build_agents()`, `SPECIALIST_MODEL` |
| Middleware | `hooks.py` | `build_hooks()`, `make_pre_hook()`, `make_post_hook()`, `sanitize_search_payload()`, `StoreThrottle`, `AuditLog` |
| Data models | `models.py` | `ShoppingItem`, `Product`, `Pick`, `Picks` |
| Business logic | `basket.py` | `summarise()`, `ItemOutcome`, `BasketSummary` |
| Tool interface | `tools/server.py` | `search_ah_products`, `search_vomar_products`, `calculate_unit_price`, `grocery_tools` |
| Data access | `tools/catalog.py` | `ensure_snapshot()`, `_load()`, `search_store()` |
| Store wrappers | `tools/ah.py`, `tools/vomar.py` | `search_ah()`, `search_vomar()` |
| Utilities | `tools/units.py` | `parse_amount()`, `calculate_unit_price()` |

**Where to make common changes**

- **Add a store:** add a wrapper in `tools/`, a tool in `server.py`, an agent in `agents.py`, and entries in `SEARCH_TOOLS` and `AGENT_TOOLS`. AH and Vomar are also hard-coded in the prompts, `Pick`, `basket.py` and `render()`.
- **Support a new package unit:** edit `_UNITS` in `tools/units.py`.
- **Change the search limits:** edit the defaults of `build_hooks()` in `hooks.py`.

---

## 6. Execution & Call Flow Diagram

This traces `grocery-nl --item "melk"`. It shows the **intended** flow; at present, step 7 takes the `malformed` branch in live runs.

```mermaid
sequenceDiagram
    actor User
    participant CLI as cli.py
    participant Orch as orchestrator.py
    participant Main as Orchestrator agent
    participant Spec as Store specialists
    participant Hooks as hooks.py
    participant Tools as tools/server.py
    participant Cat as tools/catalog.py
    participant Analyst as price-analyst
    participant Basket as basket.py

    User->>CLI: grocery-nl --item "melk"
    CLI->>CLI: load_items()
    CLI->>Orch: run_comparison(items)
    Orch->>Orch: build_options()
    Orch->>Main: client.query(build_prompt(items))

    par AH and Vomar, for each item
        Main->>Spec: Delegate item
        Spec->>Hooks: pre_tool_use()
        alt Denied
            Hooks-->>Spec: Reason for denial
        else Allowed
            Hooks->>Tools: search_ah_products or search_vomar_products
            Tools->>Cat: search_store()
            Cat->>Cat: ensure_snapshot(), _load()
            Cat-->>Tools: Up to 8 matches
            Tools->>Hooks: post_tool_use()
            alt Readable
                Hooks-->>Spec: Cleaned matches, logs price_observed
            else Unreadable
                Hooks-->>Spec: No data message, logs malformed
            end
        end
        Spec-->>Main: Chosen product as JSON
    end

    Main->>Analyst: All items and store results
    opt Package sizes differ
        Analyst->>Hooks: pre_tool_use()
        Hooks->>Tools: calculate_unit_price
        Tools->>Hooks: post_tool_use()
        Hooks-->>Analyst: Unit price
    end
    Analyst-->>Main: JSON picks
    Main-->>Orch: ResultMessage
    Orch-->>CLI: RunResult
    CLI->>CLI: parse_picks()
    CLI->>Basket: summarise(picks)
    Basket-->>CLI: BasketSummary
    CLI-->>User: render() prints the table
```

### Walkthrough

1. **Start.** The `grocery-nl` command, defined in `pyproject.toml`, calls `main(argv)` in `cli.py`.
2. **Read input.** `load_items(list_path, cli_items)` in `cli.py` builds validated `ShoppingItem` objects.
3. **Configure the session.** `run_comparison(items, ...)` in `orchestrator.py` calls `build_options(...)`, which combines `build_agents()`, `build_hooks(...)` and `grocery_tools`.
4. **Delegate.** `build_prompt(items)` in `orchestrator.py` creates the request. The orchestrator is told to call both specialists for every item in parallel.
5. **Check each search.** `pre_tool_use(input_data, tool_use_id, context)` in `hooks.py` checks agent permission, arguments and search budget. It then awaits `StoreThrottle.wait_turn(store)`.
6. **Search.** The tool in `tools/server.py` calls `search_ah(query, brand)` or `search_vomar(query, brand)`. Both use `search_store(store, query, brand, ...)` in `tools/catalog.py`, which adds unit prices.
7. **Clean the result.** `post_tool_use(input_data, tool_use_id, context)` in `hooks.py` calls `_extract_payload()` and `sanitize_search_payload()`. It logs each product, or logs `malformed` and tells the agent there is no data.
8. **Choose products.** The `price-analyst` selects one product per store for each item, calling `calculate_unit_price` when package sizes differ.
9. **Collect the answer.** `run_comparison()` reads messages until the final `ResultMessage` and returns a `RunResult`.
10. **Validate, total and display.** `cli.py` runs `parse_picks(text)`, passes the picks to `summarise(picks)` in `basket.py`, and prints the result with `render(summary)`.
