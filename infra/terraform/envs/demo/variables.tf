# --- Core --------------------------------------------------------------

variable "env_id" {
  description = "데모 환경 식별자. 모든 리소스 이름(ringdog-<env_id>)·태그·state key가 이 값으로 갈린다. 스크립트가 -var env_id=<id>로 넘긴다."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9]{1,11}$", var.env_id)) && var.env_id != "demo"
    error_message = "env_id는 영문 소문자로 시작하고 영문 소문자·숫자만 쓰는 2~12자여야 합니다 (정규식 ^[a-z][a-z0-9]{1,11}$). 예: arin, kim01. demo는 예약어(옛 단일 환경 state·ringdog-demo* 팀 리소스와 충돌)라 쓸 수 없습니다."
  }
}


variable "project_name" {
  description = "Project name, used as a prefix/tag across all resources."
  type        = string
  default     = "ringdog"
}

variable "aws_region" {
  description = "AWS region to deploy RingDog into."
  type        = string
  default     = "ap-northeast-2"
}

# --- Networking ----------------------------------------------------------

variable "vpc_cidr" {
  description = "CIDR block for the RingDog VPC."
  type        = string
  default     = "10.60.0.0/16"
}

variable "azs" {
  description = "Availability zones to use. Demo cost tradeoff: 2 AZs instead of 3."
  type        = list(string)
  default     = ["ap-northeast-2a", "ap-northeast-2c"]
}

# --- EKS -------------------------------------------------------------

variable "k8s_version" {
  description = "Kubernetes version for the EKS control plane. Must be a STANDARD_SUPPORT version (`aws eks describe-cluster-versions`) — EXTENDED_SUPPORT versions incur extra per-hour cost."
  type        = string
  default     = "1.33"
}

variable "node_instance_types" {
  description = "Instance types for the EKS managed node group. Demo cost tradeoff: t4g.medium (Graviton, ARM — node_ami_type과 짝, cd.yml이 arm64 이미지를 빌드). 노드 자동 확장(Cluster Autoscaler) 없음 — 시나리오 ①의 HPA 최대치 + k6 browser를 3대에 올림."
  type        = list(string)
  default     = ["t4g.medium"]
}

variable "node_ami_type" {
  description = "EKS managed node group AMI type. node_instance_types의 CPU 아키텍처와 맞춰야 한다 (t4g = ARM). 앱 이미지는 cd.yml이 arm64로만 빌드한다."
  type        = string
  default     = "AL2023_ARM_64_STANDARD"
}

variable "node_min_size" {
  type    = number
  default = 1
}

variable "node_max_size" {
  type    = number
  default = 4
}

variable "node_desired_size" {
  type    = number
  default = 3
}

# --- RDS -------------------------------------------------------------

variable "rds_instance_class" {
  description = "RDS instance class. 시나리오 ① 대량 데이터·DBM 수집 때문에 small (Graviton db.t4g.small)."
  type        = string
  default     = "db.t4g.small"
}

variable "rds_db_name" {
  type    = string
  default = "ringdog"
}

variable "rds_username" {
  type    = string
  default = "ringdog"
}

# --- MSK -------------------------------------------------------------

variable "msk_instance_type" {
  description = "MSK broker instance type. Demo cost tradeoff: kafka.t3.small."
  type        = string
  default     = "kafka.t3.small"
}

variable "msk_number_of_broker_nodes" {
  description = "Number of MSK broker nodes. Must be a multiple of length(var.azs)."
  type        = number
  default     = 2
}

# --- OpenSearch --------------------------------------------------------

variable "opensearch_instance_type" {
  description = "OpenSearch node instance type. Demo cost tradeoff: t3.small.search, single node. OpenSearch에는 t4g가 없고(CreateDomain 400) Graviton 최소 사양 m7g.medium.search는 더 비싸서 t3 유지."
  type        = string
  default     = "t3.small.search"
}

# --- IRSA / Kubernetes ---------------------------------------------------

variable "k8s_namespace" {
  description = "Kubernetes namespace the RingDog apps deploy into."
  type        = string
  default     = "ringdog"
}

variable "service_account_names" {
  description = "Map of app key -> Kubernetes ServiceAccount name, for IRSA trust policies."
  type        = map(string)
  default = {
    backend_api     = "backend-api"
    chatbot_service = "chatbot-service"
    order_consumer  = "order-consumer"
  }
}

variable "bedrock_model_id" {
  description = "Bedrock foundation model id the chatbot-service may invoke (demo default: Claude 3 Haiku)."
  type        = string
  default     = "anthropic.claude-3-haiku-20240307-v1:0"
}

variable "team_eks_admin_role_name" {
  description = "infra/terraform/team이 만든 EKS 관리자 Role 이름. 이 스택보다 먼저 team 스택이 apply되어 있어야 함."
  type        = string
  default     = "ringdog-demo-eks-admin"
}
