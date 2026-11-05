data "aws_caller_identity" "current" {}

locals {
  # env_id 하나로 모든 리소스 이름·태그·state key가 갈린다.
  name = "ringdog-${var.env_id}"

  # 호출자 ARN의 마지막 "/" 뒤 문자열 (IAM user 이름 또는 assumed-role 세션 이름)
  owner = element(split("/", data.aws_caller_identity.current.arn), length(split("/", data.aws_caller_identity.current.arn)) - 1)

  # provider default_tags용: data 소스를 참조하면 provider ↔ data 순환이 생기므로 Owner는 뺀다.
  base_tags = {
    Project     = var.project_name
    Environment = var.env_id
    DemoEnv     = var.env_id
    ManagedBy   = "terraform"
  }

  common_tags = merge(local.base_tags, { Owner = local.owner })
}

# --- Networking ----------------------------------------------------------

module "vpc" {
  source = "../../modules/vpc"

  vpc_cidr     = var.vpc_cidr
  azs          = var.azs
  cluster_name = local.name
  project_name = var.project_name
  environment  = var.env_id
  tags         = local.common_tags
}

# --- EKS (needs VPC outputs) -----------------------------------------

module "eks" {
  source = "../../modules/eks"

  cluster_name        = local.name
  k8s_version         = var.k8s_version
  vpc_id              = module.vpc.vpc_id
  private_subnet_ids  = module.vpc.private_subnet_ids
  public_subnet_ids   = module.vpc.public_subnet_ids
  node_instance_types = var.node_instance_types
  node_ami_type       = var.node_ami_type
  node_min_size       = var.node_min_size
  node_max_size       = var.node_max_size
  node_desired_size   = var.node_desired_size
  project_name        = var.project_name
  environment         = var.env_id
  tags                = local.common_tags
}

# --- Data stores (need VPC + EKS node/cluster SG outputs) -------------

module "rds" {
  source = "../../modules/rds"

  identifier                 = local.name
  vpc_id                     = module.vpc.vpc_id
  private_subnet_ids         = module.vpc.private_subnet_ids
  allowed_security_group_ids = [module.eks.cluster_security_group_id]
  instance_class             = var.rds_instance_class
  db_name                    = var.rds_db_name
  username                   = var.rds_username
  project_name               = var.project_name
  environment                = var.env_id
  tags                       = local.common_tags
}

module "msk" {
  source = "../../modules/msk"

  cluster_name               = local.name
  vpc_id                     = module.vpc.vpc_id
  private_subnet_ids         = module.vpc.private_subnet_ids
  allowed_security_group_ids = [module.eks.cluster_security_group_id]
  instance_type              = var.msk_instance_type
  number_of_broker_nodes     = var.msk_number_of_broker_nodes
  project_name               = var.project_name
  environment                = var.env_id
  tags                       = local.common_tags
}

module "opensearch" {
  source = "../../modules/opensearch"

  domain_name                = local.name
  vpc_id                     = module.vpc.vpc_id
  private_subnet_ids         = module.vpc.private_subnet_ids
  allowed_security_group_ids = [module.eks.cluster_security_group_id]
  instance_type              = var.opensearch_instance_type
  project_name               = var.project_name
  environment                = var.env_id
  tags                       = local.common_tags
}

# --- IRSA (needs EKS OIDC provider output + RDS secret) ----------------

module "iam_irsa" {
  source = "../../modules/iam-irsa"

  oidc_provider_arn     = module.eks.oidc_provider_arn
  oidc_provider_url     = module.eks.oidc_provider_url
  namespace             = var.k8s_namespace
  service_account_names = var.service_account_names
  rds_secret_arn        = module.rds.secret_arn
  bedrock_model_id      = var.bedrock_model_id
  project_name          = var.project_name
  environment           = var.env_id
  tags                  = local.common_tags
}

# --- App secrets ---------------------------------------------------------

module "secrets" {
  source = "../../modules/secrets"

  project_name = var.project_name
  environment  = var.env_id
  tags         = local.common_tags
}

# --- Team kubectl access (infra/terraform/team) ------------------------

# team 스택이 없으면 여기서 "no IAM Role found" 오류로 실패한다 →
# docs/setup/02-infra.md 2-2절(team 스택 apply)을 먼저 수행.
data "aws_iam_role" "team_eks_admin" {
  name = var.team_eks_admin_role_name
}

resource "aws_eks_access_entry" "team_eks_admin" {
  cluster_name  = module.eks.cluster_name
  principal_arn = data.aws_iam_role.team_eks_admin.arn
  type          = "STANDARD"
}

resource "aws_eks_access_policy_association" "team_eks_admin" {
  cluster_name  = module.eks.cluster_name
  principal_arn = data.aws_iam_role.team_eks_admin.arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

  access_scope {
    type = "cluster"
  }

  depends_on = [aws_eks_access_entry.team_eks_admin]
}

# --- 배포 Role (infra/terraform/team 의 ringdog-gha-deploy-<key>) --------
#
# repo마다 하나씩 team 스택이 만든 Role 전부에 이 클러스터의 admin 권한을 준다.
# team 스택이 아직 apply되지 않아 Role이 하나도 없으면 빈 집합이 되어 아무것도 만들지 않는다.
data "aws_iam_roles" "github_deploy" {
  name_regex = "^ringdog-gha-deploy-"
}

resource "aws_eks_access_entry" "github_deploy" {
  for_each = toset(data.aws_iam_roles.github_deploy.arns)

  cluster_name  = module.eks.cluster_name
  principal_arn = each.value
  type          = "STANDARD"
}

resource "aws_eks_access_policy_association" "github_deploy" {
  for_each = aws_eks_access_entry.github_deploy

  cluster_name  = module.eks.cluster_name
  principal_arn = each.value.principal_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

  access_scope {
    type = "cluster"
  }
}
