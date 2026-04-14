# Stepwell SDK

Write an agent as ordinary Python functions. Stepwell records every step, picks
up where it left off after a crash, and asks a person before risky actions.

```python
from stepwell_sdk import Agent, Context, ToolError, Worker

agent = Agent("refunds", model="claude-opus-5-6", instructions="You handle refund requests.")


@agent.tool(retry_safe=True)
async def find_order(order_id: str) -> dict:
    """Look up an order."""
    return await shop.get_order(order_id)


@agent.tool(needs_approval=True)
async def refund(context: Context, order_id: str, cents: int) -> str:
    """Refund an order."""
    try:
        await payments.refund(order_id, cents, idempotency_key=context.idempotency_key)
    except payments.Declined as error:
        raise ToolError(f"The refund was declined: {error}") from error
    return "Refunded."


Worker([agent]).run()
```

Set `STEPWELL_URL`, `STEPWELL_API_KEY` (a worker key) and `ANTHROPIC_API_KEY`.
Tools run in your own process, and your Claude key never leaves it.

## What happens when a tool goes wrong

| The tool | Stepwell |
| --- | --- |
| returns | records the result |
| raises `ToolError` | records that nothing happened and tells the model why |
| raises anything else, times out, or the process dies | cannot know whether it took effect |

In the last case a tool marked `retry_safe=True` runs again. Any other tool
stops the run until a person says what happened.
`context.idempotency_key` stays the same for every attempt at one action, so
pass it to services that accept one.
