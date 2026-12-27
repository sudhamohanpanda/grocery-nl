import asyncio
from dotenv import load_dotenv
from claude_agent_sdk import query, ClaudeAgentOptions, ResultMessage

load_dotenv()

async def main():
    options = ClaudeAgentOptions(tools=[], max_turns=1, max_budget_usd=0.05)
    async for msg in query(prompt="Zeg 'hallo' in één woord.", options=options):
        if isinstance(msg, ResultMessage):
            print(msg.subtype, msg.result, msg.total_cost_usd)

asyncio.run(main())