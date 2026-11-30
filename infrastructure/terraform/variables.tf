variable "project_name" {
  description = "Project prefix for AWS resource names."
  type        = string
  default     = "biokey-v2"
}

variable "environment" {
  description = "Deployment environment name (e.g. dev, prod)."
  type        = string
  default     = "prod"
}

variable "aws_region" {
  description = "AWS region to deploy BioKey V2 into."
  type        = string
  default     = "us-east-1"
}

variable "task_cpu" {
  description = "Fargate task CPU units (256 = 0.25 vCPU)."
  type        = number
  default     = 256
}

variable "task_memory" {
  description = "Fargate task memory in MiB."
  type        = number
  default     = 512
}

variable "desired_count" {
  description = "Number of ECS Fargate tasks to run."
  type        = number
  default     = 1
}

variable "image_tag" {
  description = "Docker image tag in ECR to deploy."
  type        = string
  default     = "latest"
}

variable "scorer_mode" {
  description = "Backend scorer mode: auto, onnx, or stub."
  type        = string
  default     = "auto"
}

variable "cors_origins" {
  description = "Comma-separated CORS origins allowed by FastAPI."
  type        = string
  default     = "*"
}

variable "acm_certificate_arn" {
  description = "Optional ACM certificate ARN for HTTPS (port 443) on the ALB."
  type        = string
  default     = ""
}

variable "enable_github_oidc" {
  description = "Set true to provision an OIDC IAM role for keyless GitHub Actions deploys."
  type        = bool
  default     = false
}

variable "github_repo" {
  description = "GitHub repository in 'owner/repo' format (used when enable_github_oidc = true)."
  type        = string
  default     = ""
}
