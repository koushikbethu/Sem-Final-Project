# Agentic FinOps Autopilot

Agentic FinOps Autopilot is a safety-first AWS cost-optimization control plane. It connects to customer AWS accounts through STS AssumeRole, finds underused resources, scores the risk of recommended actions, and keeps a tenant-scoped audit trail.

The repository contains:

- `production/` — the FastAPI production API.
- `infra/` — least-privilege IAM policy and trust-policy templates for customer accounts.
- `web/` and `app.py` — a self-contained demo dashboard; it never calls AWS.
- `DEPLOYMENT.md` — deployment and security guidance.

## Highlights

- Uses IAM role assumption with an external ID; AWS access keys are never accepted or stored.
- Discovers EC2, EBS, RDS, and Elastic IP resources across allowed AWS regions.
- Uses seven-factor risk scoring and routes actions to advisory, approval-required, or opt-in auto-execution paths.
- Supports pending, approved, rejected, and expired approval states; Slack delivery is optional.
- Provides EC2/RDS restore, keeps rollback metadata, and prevents automatic EBS deletion.
- Records scans, approvals, notifications, actions, and restores in a tenant-scoped audit log.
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
4. `GET /v1/dashboard` returns opportunity, realized savings, protection, and approval totals.
5. `POST /v1/approvals/{resource_id}/approve` or `/reject` resolves a pending approval.
6. `POST /v1/resources/{resource_id}/restore` restores an actioned EC2 or RDS resource.

## Safety defaults

- `AUTO_ACTIONS_ENABLED=false` by default.
- High-risk items are advisory-only.
- Medium-risk actions require explicit approval.
- EBS deletion cannot be auto-executed.
- Use a unique external ID and restrict the setup and API-doc routes before production exposure.

See [DEPLOYMENT.md](DEPLOYMENT.md) for production prerequisites, operational controls, and V1 boundaries.
For GitHub CI and hosting constraints, see [GITHUB_DEPLOYMENT.md](GITHUB_DEPLOYMENT.md).

## Development notes

Install Python dependencies with:

```bash
pip install -r requirements.txt
```

Do not commit `.env`, generated SQLite databases, or credential material. The included `.env.example` contains placeholders only.

## Verification

```bash
pip install -r requirements.txt
pytest -q
python -m compileall production
```

For the safe UI-only demo, run `python app.py` and visit `http://localhost:8099`. It contains seeded data only and does not use AWS credentials.

## AWS identity required for a real scan

The currently authenticated AWS root user cannot assume the application roles. Run the production API with a non-root IAM workload identity (ECS task role, EKS IRSA role, Lambda execution role, or an IAM Identity Center role) that is permitted to assume the customer role. Keep `AUTO_ACTIONS_ENABLED=false` until sandbox scanning, approval, restore, and change-control checks pass.
