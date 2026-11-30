param(
    [string]$Region = "us-east-1",
    [string]$Environment = "prod",
    [string]$Project = "biokey-v2",
    [string]$ImageTag = "latest",
    [switch]$SkipEcsDeploy
)

$ErrorActionPreference = "Stop"

$AccountId = (aws sts get-caller-identity --query Account --output text).Trim()
$RepoName = "$Project-$Environment-backend"
$EcrRegistry = "$AccountId.dkr.ecr.$Region.amazonaws.com"
$ImageUri = "$EcrRegistry/${RepoName}:$ImageTag"

Write-Host "Logging into ECR: $EcrRegistry"
aws ecr get-login-password --region $Region | docker login --username AWS --password-stdin $EcrRegistry

Write-Host "Building Docker image: $ImageUri"
docker build -f backend_service/Dockerfile -t $ImageUri .

Write-Host "Pushing image to ECR..."
docker push $ImageUri

if (-not $SkipEcsDeploy) {
    $Cluster = "$Project-$Environment-cluster"
    $Service = "$Project-$Environment-service"
    Write-Host "Triggering rolling ECS deployment on $Cluster / $Service..."
    aws ecs update-service --region $Region --cluster $Cluster --service $Service --force-new-deployment | Out-Null
    aws ecs wait services-stable --region $Region --cluster $Cluster --services $Service
    Write-Host "Deployment complete and healthy."
}
