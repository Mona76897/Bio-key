#!/usr/bin/env bash
set -euo pipefail

REGION="${AWS_REGION:-us-east-1}"
ENVIRONMENT="${BIOKEY_ENV:-prod}"
PROJECT="${BIOKEY_PROJECT:-biokey-v2}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
SKIP_ECS_DEPLOY="${SKIP_ECS_DEPLOY:-false}"

ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
REPO_NAME="${PROJECT}-${ENVIRONMENT}-backend"
ECR_REGISTRY="${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com"
IMAGE_URI="${ECR_REGISTRY}/${REPO_NAME}:${IMAGE_TAG}"

aws ecr get-login-password --region "${REGION}" | docker login --username AWS --password-stdin "${ECR_REGISTRY}"
docker build -f backend_service/Dockerfile -t "${IMAGE_URI}" .
docker push "${IMAGE_URI}"

if [[ "${SKIP_ECS_DEPLOY}" != "true" ]]; then
  CLUSTER="${PROJECT}-${ENVIRONMENT}-cluster"
  SERVICE="${PROJECT}-${ENVIRONMENT}-service"
  aws ecs update-service --region "${REGION}" --cluster "${CLUSTER}" --service "${SERVICE}" --force-new-deployment >/dev/null
  aws ecs wait services-stable --region "${REGION}" --cluster "${CLUSTER}" --services "${SERVICE}"
  echo "Deployment complete and healthy."
fi
