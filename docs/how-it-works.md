# How it works

## Runs and steps

A **run** is one request to an agent. It is made of **steps**, each either one
call to the model or one use of a tool. The server decides which step is next and
saves that decision before a worker sees it.

A worker claims a run and holds a **lease** on it for 60 seconds, renewed while
it works. If the lease runs out, another worker may take the run over.

```mermaid
stateDiagram-v2
  [*] --> awaiting_approval: tool needs approval
  [*] --> ready
  awaiting_approval --> ready: approved
  awaiting_approval --> rejected: declined
  ready --> started: given to a worker
  started --> succeeded
  started --> failed: definitely did not happen
  started --> ready: worker lost, safe to repeat
  started --> unknown: worker lost, not safe to repeat
  unknown --> succeeded: a person saw that it happened
  unknown --> ready: a person says do it again
  unknown --> failed: a person says skip it
```

## What Stepwell promises

1. **A step marked not safe to repeat is started once.** It is started again only
   after a person has said that the first attempt did not take effect.
2. **An action that needs approval is not given to a worker before it is approved.**
3. **Nothing is lost.** Once a result is reported, it is saved.

What it does not promise: no system can make an outside action happen exactly
once by itself. A worker that is frozen for over a minute and then wakes could
still finish an action that someone has since repeated. Pass
`context.idempotency_key` to services that accept one. It is the same for every
attempt at an action, so the service drops the duplicate.

## Three kinds of failure

| The tool | Meaning | What happens |
| --- | --- | --- |
| raises `ToolError` | It did not happen. | The model is told why. |
| raises anything else, or times out | Nobody knows. | As below. |
| never answers, because its worker is gone | Nobody knows. | Repeated if `retry_safe`, otherwise a person decides. |

Calls to the model change nothing in the world, so they are always safe to
repeat. After five failed attempts the run fails, and a person can try again.

## Lost replies

A worker chooses its own lease id and may send any request again. Claiming with
the same id, or reporting the same result twice, returns the same answer and
counts usage once. A dropped connection therefore never leaves an action in doubt.

