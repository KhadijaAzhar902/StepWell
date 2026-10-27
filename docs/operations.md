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

