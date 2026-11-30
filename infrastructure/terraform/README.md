# BioKey V2 — AWS Cloud Deployment Guide (Terraform + ECS Fargate)

This stack provisions a production-ready, low-cost AWS deployment for BioKey V2:
- **VPC + 2 public subnets** (avoids ~$32/mo NAT Gateway charges; ECS tasks are protected by ALB-only Security Group)
- **Amazon ECR** repository (`biokey-v2-prod-backend`) with image scanning
- **Amazon S3** bucket for `.onnx` models & evaluation reports
- **Application Load Balancer (ALB)** with `/health` target checks
- **Amazon ECS Fargate** service running `backend_service` on port `8000` + CloudWatch Logs
- **Optional GitHub Actions OIDC role** for keyless CI/CD

## When Your New AWS Account Is Ready

### 1. Prerequisites
- Install AWS CLI v2 (`aws --version`) and Docker Desktop.
- Terraform (`terraform --version`) is already installed (`C:\terraform\terraform.exe`).
- Create an IAM admin/deployer user (never use root access keys) and run:
  ```powershell
  aws configure
  aws sts get-caller-identity
  ```

### 2. Provision Infrastructure & Push First Image

Because ECS needs a container image in ECR before the service task becomes healthy, bootstrap ECR first:

```powershell
cd infrastructure/terraform
Copy-Item terraform.tfvars.example terraform.tfvars

terraform init
# Step 1: Create ECR repo first
terraform apply -target=aws_ecr_repository.backend -auto-approve
```

Build and push the backend image (from repo root):

```powershell
cd ../..
.\infrastructure\ci\deploy_aws.ps1 -Region us-east-1 -SkipEcsDeploy
```

Now apply the full AWS stack (ALB, ECS Fargate, S3, CloudWatch):

```powershell
cd infrastructure/terraform
terraform apply
```

### 3. Verify Live Deployment

`terraform output` prints your live endpoints:
- `health_check_url` -> `http://<alb-dns>/health`
- `telemetry_endpoint_url` -> `http://<alb-dns>/api/v1/telemetry/verify`

Test live scoring & point your clients at the cloud URL:
```powershell
# Desktop agent
python client/src/client_agent.py --server-url http://<alb-dns>/api/v1/telemetry/verify

# Or run the evaluation harness over HTTP against AWS
python test_harness/evaluate.py --mode http --server-url http://<alb-dns>
```
And open `client/web/index.html` in any browser and paste `http://<alb-dns>` into **Backend API Base URL**.

### 4. Tear Down Between Demos (Save AWS Credits)
```powershell
cd infrastructure/terraform
terraform destroy
```
