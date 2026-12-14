# Security

## What is protected, and how

| Threat | Defence |
| --- | --- |
| A model is tricked into a harmful action | Tools marked `needs_approval` wait for a person. The server enforces it, not the prompt. |
| A stolen worker key approves its own actions | Worker keys can only fetch steps and report results. |
| One team reads another's data | Every query is limited to the caller's team. Other teams' ids answer 404. |
| Stolen database backup | Keys, sessions and invitations are stored as SHA-256 hashes, passwords with scrypt. |
| Password guessing | Ten attempts per account and address, and wider limits, every 15 minutes |
| Another website uses a signed-in browser | `HttpOnly`, `SameSite=Lax` cookies, plus a header that other sites cannot send |
| Script injection through tool output or model text | React escapes it, and the content security policy allows only our own scripts. |
| The server is made to call internal addresses | Alerts go only to `hooks.slack.com`. |
| An insider hides what they did | Decisions, keys, roles and settings are written to the audit log in the same transaction. |

## What you must do

- **Mark your tools honestly.** Stepwell cannot know that a tool is risky. Set
  `needs_approval` on anything you would not let a new colleague do alone, and
  `retry_safe` only if running it twice does no harm.
- **Check what approvers see.** The model writes the tool's input, including any
  "reason". Approvers should verify it against your own systems.
- **Protect the database.** It holds the full text of runs, and Slack webhook
  addresses as plain text. Encrypt its disk; the Terraform here does.
- **Set how long runs are kept** if they contain personal data.

## Known limits

- Email addresses are not verified, so a sign-up does not prove who someone is.
  An invitation's link is the secret, so send it privately.
- There is no single sign-on or second factor yet.
- Forgotten passwords are reset by an operator: `stepwell reset-password EMAIL`.
- Request limits are counted by each server, so two servers allow twice as much.

## Reporting a problem

Please report security problems privately to the owner of this repository, not in
a public issue.
