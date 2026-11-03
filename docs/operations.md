# Running it in production

## Settings

Everything is set through environment variables, listed in
[`.env.example`](../.env.example). Only `STEPWELL_DATABASE_URL` has no default.

| Command | |
| --- | --- |
| `stepwell migrate` | Create or update the tables. Safe to run from several places at once. |
| `stepwell serve` | Run the API, the web app and the background jobs |
| `stepwell reset-password EMAIL` | Print a new password and sign that person out everywhere |

Servers hold no state of their own. Run as many as you like.

## On AWS

[`deploy/terraform`](../deploy/terraform) creates a network, a load balancer with
TLS, Fargate servers, an encrypted PostgreSQL with backups, and alarms.

1. Create an ACM certificate for your host name.
2. Create the image repository first, then push the image:

   ```sh
   cd deploy/terraform
   terraform init
   terraform apply -target=aws_ecr_repository.this   # asks for the variables
   docker build -t "$REPOSITORY_URL:v1" ../.. && docker push "$REPOSITORY_URL:v1"
   terraform apply
   ```

3. Create the tables, then point your host name at `load_balancer_hostname`:

   ```sh
   aws ecs run-task --cluster stepwell --task-definition stepwell-migrate \
     --launch-type FARGATE --network-configuration \
     "awsvpcConfiguration={subnets=[SUBNET],securityGroups=[APP_GROUP],assignPublicIp=ENABLED}"
   ```

To release a new version, push it under a new tag, run the migration task for
it, then apply with the new `image_tag`. Keep Terraform's state in a private,
encrypted bucket: it contains the database password.

## What to watch

Set `STEPWELL_METRICS_PORT` to serve Prometheus metrics on a private port.

| Metric | Worry when |
| --- | --- |
| `stepwell_longest_wait_seconds` | It keeps growing: too few workers, or none connected |
| `stepwell_open_runs{status="waiting"}` | It keeps growing: nobody is approving |
| `stepwell_step_reports_total{outcome="uncertain"}` | It jumps: a tool or the model is failing |
| `stepwell_request_seconds` | p95 rises, usually because the database is busy |
| `stepwell_late_alerts` | Above zero for long: Slack refuses the messages |
| `stepwell_job_failures_total` | It rises: read the logs |

Each log line is one JSON object. `request_id` matches the `X-Request-Id` header.

## When something goes wrong

**Runs stay queued.** Open *Agents*. If no worker is connected, start one. If one
is, the run may belong to an older version with a tool that was since removed:
run a worker that still has it, or cancel the run. Check too that the team has
not reached its token limit.

**Many actions need checking at once.** Workers died in the middle of them, often
because they were killed without `SIGTERM` or ran out of memory. Resolve them in
the inbox, and give workers time to stop: 30 seconds suits most tools.

**The database was restored from a backup.** Anything done after the backup is
unknown to Stepwell. Before you start the workers, compare recent actions with
the systems they changed.

## Capacity

`scripts/load_test.py` measures Stepwell alone: the model and the tools answer at
once. On a 2017 laptop (Intel i5-8250U) that ran the server, the database and
the test together, one server handled about 20 steps a second, answering in
34 ms at the median with one worker. The limit was one CPU core of the server,
so add servers rather than bigger ones. Measure on your own hardware before you
plan around a number.

An agent usually waits seconds for the model at each step, so 20 steps a second
is on the order of a hundred runs in progress at once.
