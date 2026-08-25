# Production deployment guide

This service connects to a customer's AWS account using an IAM Role ARN. It never accepts or stores AWS access keys. Every AWS session is obtained with STS `AssumeRole` and a deployment-specific external ID.

## Before deployment

1. Create a platform AWS role that your API workload (ECS/EKS/Lambda) assumes.
2. Generate a unique `AWS_EXTERNAL_ID`, `JWT_SECRET`, `SETUP_KEY`, and PostgreSQL password with a secrets manager. Do not commit `.env`.
3. In each customer account, create an IAM role using [customer-role-policy.json](infra/customer-role-policy.json) and [customer-role-trust-policy.json](infra/customer-role-trust-policy.json). Replace the two placeholders before applying it.
4. Deploy API and PostgreSQL to private subnets. Terminate TLS at an ALB/API gateway and restrict `/docs` and `/v1/onboarding/aws` to administrators.
5. Run the API workload as a non-root IAM role that can call `sts:AssumeRole` on each customer role. Root-account CLI credentials cannot be used for this application.

## Start

```bash
cp .env.example .env
# Fill every CHANGE_ME value, then:
docker compose up --build
```

The service exposes OpenAPI documentation at `/docs`. First connect an account with `POST /v1/onboarding/aws`, using the `X-Setup-Key` header. Store the returned bearer token only in an encrypted HTTP-only session cookie managed by your identity provider—not in browser local storage.

## Operational controls

- `AUTO_ACTIONS_ENABLED=false` is the safe default. With it enabled, only low-risk EC2/RDS/Elastic IP actions can run automatically. EBS deletion always requires explicit approval.
- Keep action privileges in a separate AWS role or use permission boundaries in production.
- Schedule `POST /v1/scans` through a protected queue/worker every 4–6 hours. Do not expose that endpoint to the public internet.
- Configure CloudTrail, CloudWatch alarms, database backups, TLS, WAF/rate limiting, log retention, and a real OIDC provider before onboarding customers.
- Add `SLACK_WEBHOOK_URL` only through a secrets manager. When absent, approval delivery is explicitly recorded as `not_configured` in the audit log.
- Retain `AUTO_ACTIONS_ENABLED=false` until a separate sandbox account has validated scan, approval, action, and restore paths.

## Important V1 boundary

The source includes working AWS discovery and execution calls, but no credentials are bundled. A real deployment still needs your platform AWS account ID, customer IAM-role setup, a managed PostgreSQL instance, and OIDC/notification-provider configuration. Those are deployment-specific security decisions and cannot be safely invented in code.
