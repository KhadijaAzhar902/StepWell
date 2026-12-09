# API

The server describes every endpoint at `/docs`. This page covers starting and
following runs from your own backend.

Create a **manage** key under Settings and send it as a bearer token.

```sh
curl $STEPWELL_URL/v1/runs \
  -H "Authorization: Bearer $STEPWELL_KEY" -H "Content-Type: application/json" \
  -d '{"agent": "refunds", "input": "Order A-1001 arrived broken", "request_key": "ticket-552"}'
```

`request_key` makes the call safe to repeat: the same key returns the first run
instead of starting another. Use your own id for the request, such as a ticket number.

| | |
| --- | --- |
| `GET /v1/runs/{id}` | The run with all its steps |
| `GET /v1/runs?status=waiting&agent=refunds` | Newest first. For the next page, pass the last id as `before`. |
| `POST /v1/runs/{id}/cancel` | Start nothing more. An action in progress still finishes. |
| `POST /v1/runs/{id}/retry` | Repeat the model call that a failed run ended on |
| `GET /v1/inbox` | Actions that need a person |
| `POST /v1/steps/{id}/decision` | `{"approve": true, "note": "..."}` |
| `POST /v1/steps/{id}/resolution` | `{"resolution": "happened"}`, `"retry"` or `"give_up"` |

A run is finished when its status is `completed`, `failed` or `cancelled`.

| Status | Meaning |
| --- | --- |
| 401 | The key is missing, wrong or revoked |
| 403 | The key may not do this. Worker keys cannot manage runs, and the reverse. |
| 404 | It does not exist, or belongs to another team |
| 409 | It no longer fits, for example because someone else decided first |
| 429 | Too many requests. Wait a second and send it again. |
