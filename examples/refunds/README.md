# Refund agent

A customer service agent that looks orders up by itself and asks a person
before it pays money back. `shop.py` stands in for your order system.

1. In Stepwell, open **Settings** and create a worker key.
2. Start the worker:

   ```sh
   export STEPWELL_URL=http://localhost:8000
   export STEPWELL_API_KEY=sw_worker_...
   export ANTHROPIC_API_KEY=...            # not needed with --scripted
   uv run examples/refunds/agent.py        # add --scripted to try it without Claude
   ```

3. In Stepwell, open **Runs**, start one with *"My lamp from order A-1001 arrived
   broken"*, and approve the refund in the **Inbox**.

To see what makes Stepwell different, stop the worker with `kill -9` while a
refund is in progress. The run stops and asks you what happened, instead of
paying twice or pretending that nothing was wrong.
