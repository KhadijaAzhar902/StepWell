# Stepwell

**AI agents that can be trusted with real actions.** Stepwell records every step
an agent takes, carries on where it stopped after a crash, and asks a person
before anything risky happens.

![An agent asks for approval before it refunds a customer](docs/inbox.png)

## The problem

An agent that refunds customers, sends emails or changes records will one day
crash halfway through. Start it again, and it may pay twice. Don't, and nobody
knows whether it paid at all.

Stepwell treats that moment as something to handle, not to hope away:

- **A risky action is never started twice by guesswork.** If a worker dies in the
  middle of one, the run stops and a person sees what was attempted, when, and
  under which key. They look, then answer *it happened*, *do it again* or *skip it*.
- **Approval is enforced by the server.** The worker is not given an action that
  needs approval until someone with the right role agrees, and a worker's key
  can never approve anything.
- **Your secrets stay with you.** Tools and calls to Claude run in your own
  process, with your own keys. Stepwell holds the state and decides what is next.

## An agent

```python
from stepwell_sdk import Agent, Context, Worker

agent = Agent("refunds", model="claude-opus-5-6", instructions="You handle refund requests.")


@agent.tool(retry_safe=True)
def find_order(order_id: str) -> dict:
    """Look up an order."""
    return shop.find_order(order_id)


@agent.tool(needs_approval=True)
def refund_order(context: Context, order_id: str, cents: int) -> str:
    """Pay money back to the customer."""
    payments.refund(order_id, cents, idempotency_key=context.idempotency_key)
    return "Refunded."


Worker([agent]).run()
```

## Try it

You need Docker and [uv](https://docs.astral.sh/uv/).

```sh
docker compose up --build          # then open http://localhost:8000 and sign up
```

Create a worker key under **Settings**, then run the
[refund example](examples/refunds/README.md). It has a scripted mode that needs
no Claude key.

## What is included

| | |
| --- | --- |
| Durable runs | Every step is saved before the next begins. Workers can come and go. |
| Approvals | In the web app, over the API, and announced on Slack. |
| Teams | Viewer, approver and admin roles, invitations, scoped API keys, an audit log. |
| Budgets | Tokens counted per team and agent, with a monthly limit that pauses runs. |
| Operations | Prometheus metrics, JSON logs, safe migrations, Terraform for AWS. |

## How it fits together

```mermaid
flowchart LR
  person([People]) -->|approve, watch| web[Web app]
  backend[Your backend] -->|start runs| api
  web --> api[Stepwell server]
  api <--> db[(PostgreSQL)]
  api -->|needs a person| slack[Slack]
  subgraph yours [Your infrastructure]
    worker[Worker, Python SDK] --> tools[Your tools and systems]
  end
  worker -->|asks for the next step, reports results| api
  worker -->|your key| claude[Claude]
```

Read more: [how it works](docs/how-it-works.md) · [API](docs/api.md) ·
[security](docs/security.md) · [running it in production](docs/operations.md) ·
[contributing](CONTRIBUTING.md)

## Licence

Copyright, all rights reserved. No licence to use, copy or distribute this
software is granted without written permission.
