variable "oidc_provider_arn" {
  description = "ARN of the EKS cluster's IAM OIDC provider (from the eks module), used to trust Kubernetes service accounts."
  type        = string
}

variable "oidc_provider_url" {
  description = "URL (without https://) of the EKS cluster's OIDC issuer (from the eks module)."
  type        = string
}

variable "namespace" {
  description = "Kubernetes namespace the RingDog apps deploy into."
  type        = string
  default     = "ringdog"
}

variable "service_account_names" {
  description = "Map of app key -> Kubernetes ServiceAccount name, used to scope each IRSA role's trust policy `sub` condition."
  type        = map(string)
  default = {
    backend_api     = "backend-api"
    chatbot_service = "chatbot-service"
    order_consumer  = "order-consumer"
  }
}

variable "rds_secret_arn" {
  description = "ARN of the Secrets Manager secret holding RDS credentials (from the rds module), granted to backend-api/chatbot-service/order-consumer."
  type        = string
}

variable "jwt_secret_arn" {
  description = "ARN of the Secrets Manager secret holding the JWT signing key (from the secrets module). Granted to the GitHub Actions deploy role so CD can resolve it at deploy time instead of storing it as a GitHub Secret."
  type        = string
}

variable "datadog_secret_arn" {
  description = "ARN of the Secrets Manager secret holding the Datadog DBM account (from the rds module). Granted to the GitHub Actions deploy role only, so CD can resolve it at deploy time."
  type        = string
}

variable "msk_cluster_name" {
  description = "MSK cluster name, used to scope the GitHub Actions deploy role's kafka:GetBootstrapBrokers permission so CD can resolve broker addresses at deploy time."
  type        = string
}

variable "opensearch_domain_name" {
  description = "OpenSearch domain name, used to scope the GitHub Actions deploy role's es:DescribeDomain permission so CD can resolve the endpoint at deploy time."
  type        = string
}

variable "bedrock_model_id" {
  description = <<-EOT
    Bedrock foundation model id the chatbot-service is allowed to invoke.
    Default is Claude 3 Haiku, chosen in the PRD for demo cost/latency.
    NOTE: Bedrock model availability varies by region; verify Claude Haiku
    is enabled/available in your target region before relying on this.
  EOT
  type        = string
  default     = "anthropic.claude-3-haiku-20240307-v1:0"
}

variable "github_repo" {
  description = "GitHub repo (\"org/name\") allowed to assume the GitHub Actions deploy role, e.g. \"your-org/ringdog\"."
  type        = string
  default     = "your-org/ringdog"
}

variable "project_name" {
  description = "Project name used in resource names/tags."
  type        = string
  default     = "ringdog"
}

variable "environment" {
  description = "Environment name used in resource names/tags."
  type        = string
  default     = "demo"
}

variable "tags" {
  description = "Common tags applied to all resources in this module."
  type        = map(string)
  default     = {}
}

variable "eks_cluster_name" {
  description = "EKS cluster name — when set, grants the GitHub Actions deploy role cluster-admin via EKS Access Entries."
  type        = string
  default     = ""
}

variable "create_github_oidc_provider" {
  description = "Create the account-wide GitHub Actions OIDC provider. Set false when another project in the account already owns it (it is then looked up)."
  type        = bool
  default     = true
}
