
- I am using pandaai.gmail without ANTHROPIC_API_KEY
- Currently it is not fetching any real data from AH or vomar, it is using static JSON files from supermarkt/checkjebon:
https://raw.githubusercontent.com/supermarkt/checkjebon/main/data/supermarkets.json
- same type look https://www.checkjebon.nl/ https://github.com/supermarkt/checkjebon
- start with uv run grocery-nl --item "halfvolle melk:Campina:2"
- it call main method in cli.py
    - convert to list[ShoppingItem] : items
    - call run_comparison method in orchestrator.py and pass items and max_turns, max_budget ...
    - run_comparison build options and prompt and create ClaudeSDKClient:client and call query with prompt.
    - with in run_comparison method it called build_options which create ORCHESTRATOR_PROMPT, create agents (ah-specialist,vomar-specialist, price-analyst) and assign, create mcp grocery_tools(search_ah_products, search_vomar_products, calculate_unit_price_tool), 
    - ah-specialist has AH_TOOL, vomar-specialist has VOMAR_TOOL and price-analyst has PRICE_TOOL






- argparse is Python’s built-in library for building command-line interfaces (CLIs). It lets your script accept inputs, flags, and options directly from the terminal when you run it, instead of hardcoding values or using input() prompts.

Vomar has only 887 products against 16,173 for AH. The Vomar kipfilet search returned nothing, so Vomar results will often be empty.
There are no bonus or aanbieding flags, so the specialists can't check AH Bonus or Vomar offers from this source.
There's no brand field. Brands only appear inside product names, so brand filtering is a text match.

# challenges 
price are in per 200g, per stuck so need to normalise
25% data are blank sizes so can not be normalised. 


# Files
- src/grocery_nl/tools/units.py: parses sizes like 1,5 l, 330ML, Per 200 g, 2 x 35g, ca. 100 g, per stuk, and returns €/L, €/kg, or €/stuk. Approximate weights are flagged.
- src/grocery_nl/tools/catalog.py: downloads the dataset if it's missing or over a day old, and searches it. All query words must match. A brand match is preferred, but if nothing matches the brand, the tool shows other brands with a note.
- src/grocery_nl/tools/ah.py and vomar.py: thin wrappers over the catalog search.
- src/grocery_nl/tools/server.py: the three @tool functions and grocery_tools
- tests/test_units.py and tests/test_catalog.py: offline tests using a small fixture.

# hooks
What the hooks do

PreToolUse runs before every grocery tool call, including calls from subagents:

Validates arguments. Empty or overlong queries, non-string brands, odd characters, and out-of-range prices are denied with a reason the model can read.
Throttles each store. Calls to the same store are spaced at least one second apart. AH and Vomar run in parallel, so each has its own timer.
Caps total searches per run at 40, so a looping agent can't run up work.

PostToolUse runs after each tool returns:

Sanitises scraper output. It removes control characters, drops rows with bad prices or missing names, and keeps only https:// URLs.
Replaces unreadable output with a plain message saying the store has no data for this item, so the agent doesn't try to parse garbage.
Writes price_audit.jsonl, one line per product observed, with the timestamp, store, query, name, price, and the snapshot's download time.