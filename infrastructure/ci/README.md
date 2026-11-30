# infrastructure/ci

Deployment scripts and CI/CD integration for BioKey V2.

- `.github/workflows/ci.yml` — runs unit tests, ONNX training/export, FAR/FRR regression harness, and Docker container smoke check on every push/PR.
- `.github/workflows/deploy-aws.yml` — builds and pushes the backend image to Amazon ECR and triggers a rolling ECS Fargate deployment (via OIDC).
- `deploy_aws.ps1` / `deploy_aws.sh` — manual local deployment helpers once your AWS CLI is configured (`aws configure`).
