# GitHub delivery and deployment

## What GitHub can host

GitHub Pages can host static HTML, CSS, and JavaScript. It cannot run the FastAPI API, PostgreSQL, scheduled scans, or an AWS workload identity. This repository therefore uses GitHub Actions for continuous integration and publishes a Docker-ready backend for deployment to a runtime such as AWS ECS/Fargate, Render, Railway, or Fly.io.

## GitHub Actions

The included CI workflow installs pinned dependencies, runs unit tests, and compiles the production modules on every push and pull request.

## Backend deployment contract

Deploy the Docker image with these environment variables supplied by a secret manager, never committed GitHub secrets in plain text:

- `DATABASE_URL`, `POSTGRES_PASSWORD`, `JWT_SECRET`, `SETUP_KEY`
- `AWS_EXTERNAL_ID`, `AWS_REGIONS`, `AUTO_ACTIONS_ENABLED=false`
- an AWS workload identity permitted to assume `AgenticFinOpsCustomer`

Use the container's `/healthz` endpoint for the deployment health check. The backend listens on port `8080`.

## GitHub Pages

Do not deploy the current dashboard to GitHub Pages as-is: it uses same-origin authenticated API requests and is intended to be served by the FastAPI container. Deploy it with the backend, or set up a separate static frontend build with a configured HTTPS API URL and CORS policy.
