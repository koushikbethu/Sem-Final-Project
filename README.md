# Agentic FinOps Autopilot

Agentic FinOps Autopilot is a safety-first AWS cost-optimization control plane. It connects to customer AWS accounts through STS AssumeRole, finds underused resources, scores the risk of recommended actions, and keeps a tenant-scoped audit trail.

The repository contains:

- `production/` — the FastAPI production API.
- `infra/` — least-privilege IAM policy and trust-policy templates for customer accounts.
- `web/` and `app.py` — an earlier local dashboard demonstration; it is not the production service.
- `DEPLOYMENT.md` — deployment and security guidance.

## Highlights

- Uses IAM role assumption with an external ID; AWS access keys are never accepted or stored.
- Discovers EC2, EBS, RDS, and Elastic IP resources across allowed AWS regions.
- Assigns risk and routes actions to advisory, approval-required, or opt-in auto-execution paths.
- Prevents automatic EBS deletion and records scans and actions in an audit log.
- Provides OpenAPI documentation at `/docs`.

## Run locally

Prerequisites: Docker and Docker Compose.

```bash
cp .env.example .env
# Replace every CHANGE_ME value with secure deployment-specific secrets.
docker compose up --build
```

The API will be available at `http://localhost:8080`, with interactive API docs at `http://localhost:8080/docs`.

Before onboarding an AWS account, create the customer IAM role from the templates in `infra/` and replace the placeholder values in the trust policy. The onboarding request needs the setup key configured in `.env`.

## API flow

1. `POST /v1/onboarding/aws` validates the customer Role ARN with AWS STS and returns a tenant-scoped bearer token.
2. `POST /v1/scans` discovers eligible AWS resources and records recommendations.
3. `GET /v1/resources` and `GET /v1/audit-events` list recommendations and audit history.
4. `POST /v1/approvals/execute` executes an approval-required action for the authenticated tenant.

## Safety defaults

- `AUTO_ACTIONS_ENABLED=false` by default.
- High-risk items are advisory-only.
- Medium-risk actions require explicit approval.
- EBS deletion cannot be auto-executed.
- Use a unique external ID and restrict the setup and API-doc routes before production exposure.

See [DEPLOYMENT.md](DEPLOYMENT.md) for production prerequisites, operational controls, and V1 boundaries.

## Development notes

Install Python dependencies with:

```bash
pip install -r requirements.txt
```

Do not commit `.env`, generated SQLite databases, or credential material. The included `.env.example` contains placeholders only.
