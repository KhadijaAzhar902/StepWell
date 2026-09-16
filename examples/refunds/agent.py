"""A customer service agent that can look up orders and, with approval, refund them.

Run it with your Claude credentials, or add --scripted to try Stepwell without them.
"""

import re
import sys
import uuid
from typing import Annotated, Any

import shop
from pydantic import Field
from stepwell_sdk import Agent, Context, ModelCall, ModelReply, ToolError, Worker

agent = Agent(
    "refunds",
    model="claude-opus-5-6",
    instructions="""\
You handle refund requests for an online shop.

Look the order up first. Refund it if it arrived broken or was lost, up to the
amount the customer paid and has not already had back. Otherwise explain why
you cannot. A colleague reviews every refund, and may decline it.

Finish with a short, friendly reply to the customer.""",
)


@agent.tool(retry_safe=True)
def find_order(order_id: str) -> dict[str, object]:
    """Look up an order: the item, what was paid, delivery and earlier refunds."""
    order = shop.find_order(order_id)
    if order is None:
        raise ToolError(f"There is no order {order_id}.")
    return order


@agent.tool(needs_approval=True)
def refund_order(
    context: Context,
    order_id: str,
    cents: Annotated[int, Field(gt=0, description="Amount to pay back, in cents")],
    reason: Annotated[str, Field(description="Why, for the colleague who reviews it")],
) -> str:
    """Pay money back to the customer. This cannot be undone."""
    try:
        shop.refund(order_id, cents, idempotency_key=context.idempotency_key)
    except shop.RefundDeclined as error:
        raise ToolError(f"The refund was not made: {error}.") from error
    return f"Refunded {cents / 100:.2f} for order {order_id}."


async def scripted(call: ModelCall) -> ModelReply:
    """Stands in for Claude: looks up the order, asks for a refund, then replies."""
    turn = sum(message["role"] == "assistant" for message in call.messages)
    order = re.search(r"A-\d+", call.messages[0]["content"])
    order_id = order.group() if order else "A-1001"
    if turn == 0:
        return _use("Let me look at that order.", "find_order", order_id=order_id)
    result = call.messages[-1]["content"][0]
    if turn == 1 and not result["is_error"]:
        paid = re.search(r'"paid_cents":(\d+)', result["content"])
        return _use(
            "The order qualifies for a refund.",
            "refund_order",
            order_id=order_id,
            cents=int(paid.group(1)) if paid else 100,
            reason="The customer reported a problem with the order.",
        )
    text = "I am sorry, I could not refund this order." if result["is_error"] else "All done!"
    text = f"{text} {result['content']}"
    return ModelReply("end_turn", [{"type": "text", "text": text}], 900, 40)


def _use(text: str, tool: str, **input: Any) -> ModelReply:
    call = {"type": "tool_use", "id": f"toolu_{uuid.uuid4().hex}", "name": tool, "input": input}
    return ModelReply("tool_use", [{"type": "text", "text": text}, call], 700, 60)


if __name__ == "__main__":
    Worker([agent], model=scripted if "--scripted" in sys.argv else None).run()
