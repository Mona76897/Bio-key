output "api_base_url" {
  description = "Public base URL for the deployed BioKey V2 FastAPI backend."
  value       = "http://${aws_lb.api.dns_name}"
}

output "health_check_url" {
  description = "Health endpoint URL."
  value       = "http://${aws_lb.api.dns_name}/health"
}

output "telemetry_endpoint_url" {
  description = "Full URL for client_agent.py (--server-url) and web dashboard."
  value       = "http://${aws_lb.api.dns_name}/api/v1/telemetry/verify"
}

output "ecr_repository_url" {
  description = "ECR repository URL for pushing backend Docker images."
  value       = aws_ecr_repository.backend.repository_url
}

output "ecs_cluster_name" {
  value = aws_ecs_cluster.main.name
}

output "ecs_service_name" {
  value = aws_ecs_service.backend.name
}

output "models_s3_bucket" {
  description = "S3 bucket for ONNX model artifacts and evaluation reports."
  value       = aws_s3_bucket.models.bucket
}

output "github_deploy_role_arn" {
  description = "IAM Role ARN for GitHub Actions OIDC (set as AWS_DEPLOY_ROLE_ARN secret)."
  value       = var.enable_github_oidc ? aws_iam_role.github_deploy[0].arn : ""
}
