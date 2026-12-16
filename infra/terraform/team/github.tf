# GitHub Actions OIDC — 계정 전체에서 1개(URL당 1개). envs/demo가 아니라 team 스택이 소유한다.
# 썸프린트는 GitHub OIDC 토큰 엔드포인트의 중간 CA 썸프린트다. AWS는 지금 공개 인증서 체인으로 검증하지만
# provider 리소스가 인자를 요구하므로 남겨둔다.
resource "aws_iam_openid_connect_provider" "github_actions" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
  thumbprint_list = [
    "6938fd4d98bab03faadb97b34396831e3780aea1",
    "1c58a3a8518e8759bf075b76b750d4f2df264fcd",
  ]
}

data "aws_partition" "current" {}
data "aws_region" "current" {}

# repo마다 Role 1개(ringdog-gha-deploy-<key>). 자기 repo의 main 브랜치만 신뢰한다.
# pull_request는 신뢰하지 않는다: PR 실행(특히 외부 기여 코드)이 시크릿을 읽거나 이미지를 push하면 안 된다.
data "aws_iam_policy_document" "github_deploy_trust" {
  for_each = var.github_repos

  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github_actions.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      # 이전 형식(repo:owner/name)과 변하지 않는 subject 형식(repo:owner@<id>/name@<id>)을 모두 허용한다.
      # 조직·repo 이름에는 @가 들어갈 수 없어 다른 조직의 repo가 두 번째 패턴에 걸리지 않는다.
      values = [
        "repo:${each.value}:ref:refs/heads/main",
        "repo:${split("/", each.value)[0]}@*/${split("/", each.value)[1]}@*:ref:refs/heads/main",
      ]
    }
  }
}

resource "aws_iam_role" "github_deploy" {
  for_each = var.github_repos

  name               = "ringdog-gha-deploy-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.github_deploy_trust[each.key].json
}

# 데모 범위로 넓게 허용: 환경(env_id)마다 리소스 이름이 ringdog-<id>이므로 이름 패턴(ringdog-*)으로 연다.
# CD가 배포 시점에 DB 자격증명·JWT·MSK·OpenSearch 설정을 고정 이름 패턴으로 조회한다.
# AWS_ROLE_ARN만 AWS 자격증명 이전에 필요하므로 각 repo의 GitHub Secret으로 둔다.
data "aws_iam_policy_document" "github_deploy_permissions" {
  statement {
    effect    = "Allow"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    effect = "Allow"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:GetDownloadUrlForLayer",
      "ecr:PutImage",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload",
      "ecr:DescribeImages", # cd가 이미지 존재 여부를 확인한다.
    ]
    resources = values(module.ecr.repository_arns)
  }

  # 클러스터 이름이 env_id마다 달라서 이름으로 한정하지 않는다(ListClusters는 리소스 수준 권한이 없다).
  statement {
    effect    = "Allow"
    actions   = ["eks:DescribeCluster", "eks:ListClusters"]
    resources = ["*"]
  }

  statement {
    effect    = "Allow"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = ["arn:${data.aws_partition.current.partition}:secretsmanager:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:secret:ringdog-*"]
  }

  # ListClustersV2는 리소스 수준 권한이 없다(반드시 "*"). 고정 이름으로 클러스터 ARN을 얻는 데 쓴다.
  statement {
    effect    = "Allow"
    actions   = ["kafka:ListClustersV2"]
    resources = ["*"]
  }

  statement {
    effect    = "Allow"
    actions   = ["kafka:GetBootstrapBrokers"]
    resources = ["arn:${data.aws_partition.current.partition}:kafka:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:cluster/ringdog-*/*"]
  }

  statement {
    effect    = "Allow"
    actions   = ["es:DescribeDomain"]
    resources = ["arn:${data.aws_partition.current.partition}:es:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:domain/ringdog-*"]
  }
}

resource "aws_iam_role_policy" "github_deploy" {
  for_each = var.github_repos

  name   = "ringdog-gha-deploy-policy"
  role   = aws_iam_role.github_deploy[each.key].id
  policy = data.aws_iam_policy_document.github_deploy_permissions.json
}

# repo마다 인프라 Role 1개(ringdog-gha-infra-<key>): GitHub Actions `env` 워크플로가 환경을 올리고(terraform apply)
# 내린다(destroy). VPC·EKS·RDS·MSK·OpenSearch·IAM을 만들고 지우므로 팀 IAM 그룹과 같은 관리자 권한(데모 범위).
# 신뢰는 배포 Role과 같다: 자기 repo의 main 브랜치만. 각 repo의 AWS_INFRA_ROLE_ARN Secret에 넣는다.
# EKS 접근은 ringdog-demo-eks-admin을 assume해서 한다(그 Role은 계정 신뢰라 이 Role도 assume할 수 있다).
resource "aws_iam_role" "github_infra" {
  for_each = var.github_repos

  name                 = "ringdog-gha-infra-${each.key}"
  assume_role_policy   = data.aws_iam_policy_document.github_deploy_trust[each.key].json
  max_session_duration = 7200 # up(약 40분) + cd 대기
}

resource "aws_iam_role_policy_attachment" "github_infra_admin" {
  for_each = var.github_repos

  role       = aws_iam_role.github_infra[each.key].name
  policy_arn = "arn:aws:iam::aws:policy/AdministratorAccess"
}
