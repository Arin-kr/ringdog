# RingDog IAM / IRSA module
#
# IRSA (IAM Roles for Service Accounts) roles that let specific Kubernetes
# ServiceAccounts in the `ringdog` namespace assume least-privilege IAM roles
# via the EKS cluster's OIDC provider. (GitHub Actions 배포 Role·OIDC provider는
# infra/terraform/team 스택으로 이동했다.)

data "aws_partition" "current" {}

locals {
  name = "${var.project_name}-${var.environment}"
}

# ==========================================================================
# (a) IRSA roles for application service accounts
# ==========================================================================

# --- backend-api: Secrets Manager (RDS credentials) only -----------------

data "aws_iam_policy_document" "backend_api_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [var.oidc_provider_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${var.oidc_provider_url}:sub"
      values   = ["system:serviceaccount:${var.namespace}:${var.service_account_names["backend_api"]}"]
    }

    condition {
      test     = "StringEquals"
      variable = "${var.oidc_provider_url}:aud"
      values   = ["sts.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "backend_api" {
  name               = "${local.name}-backend-api-irsa"
  assume_role_policy = data.aws_iam_policy_document.backend_api_trust.json
  tags               = var.tags
}

data "aws_iam_policy_document" "backend_api_permissions" {
  statement {
    effect    = "Allow"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [var.rds_secret_arn]
  }
}

resource "aws_iam_role_policy" "backend_api" {
  name   = "${local.name}-backend-api-secrets"
  role   = aws_iam_role.backend_api.id
  policy = data.aws_iam_policy_document.backend_api_permissions.json
}

# --- chatbot-service: Secrets Manager (RDS) + Bedrock InvokeModel --------

data "aws_iam_policy_document" "chatbot_service_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [var.oidc_provider_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${var.oidc_provider_url}:sub"
      values   = ["system:serviceaccount:${var.namespace}:${var.service_account_names["chatbot_service"]}"]
    }

    condition {
      test     = "StringEquals"
      variable = "${var.oidc_provider_url}:aud"
      values   = ["sts.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "chatbot_service" {
  name               = "${local.name}-chatbot-service-irsa"
  assume_role_policy = data.aws_iam_policy_document.chatbot_service_trust.json
  tags               = var.tags
}

data "aws_iam_policy_document" "chatbot_service_permissions" {
  statement {
    effect    = "Allow"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [var.rds_secret_arn]
  }

  statement {
    effect = "Allow"
    actions = [
      "bedrock:InvokeModel",
      "bedrock:InvokeModelWithResponseStream",
    ]
    resources = [
      "arn:${data.aws_partition.current.partition}:bedrock:*::foundation-model/${var.bedrock_model_id}",
    ]
  }
}

resource "aws_iam_role_policy" "chatbot_service" {
  name   = "${local.name}-chatbot-service-secrets-bedrock"
  role   = aws_iam_role.chatbot_service.id
  policy = data.aws_iam_policy_document.chatbot_service_permissions.json
}

# --- order-consumer: Secrets Manager (RDS credentials) only ---------------

data "aws_iam_policy_document" "order_consumer_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [var.oidc_provider_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${var.oidc_provider_url}:sub"
      values   = ["system:serviceaccount:${var.namespace}:${var.service_account_names["order_consumer"]}"]
    }

    condition {
      test     = "StringEquals"
      variable = "${var.oidc_provider_url}:aud"
      values   = ["sts.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "order_consumer" {
  name               = "${local.name}-order-consumer-irsa"
  assume_role_policy = data.aws_iam_policy_document.order_consumer_trust.json
  tags               = var.tags
}

data "aws_iam_policy_document" "order_consumer_permissions" {
  statement {
    effect    = "Allow"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = [var.rds_secret_arn]
  }
}

resource "aws_iam_role_policy" "order_consumer" {
  name   = "${local.name}-order-consumer-secrets"
  role   = aws_iam_role.order_consumer.id
  policy = data.aws_iam_policy_document.order_consumer_permissions.json
}

# --- aws-load-balancer-controller: provisions ALBs/NLBs for Ingress ------
#
# Not one of the RingDog app service accounts — this is the cluster add-on
# (installed via Helm in cd.yml) that watches Ingress/Service resources and
# actually creates the ALB behind them. Without it, the `ringdog` Ingress
# sits with an empty `.status.loadBalancer` forever. Trust policy is scoped
# to its own well-known namespace/service-account name (`kube-system` /
# `aws-load-balancer-controller`), fixed by the upstream Helm chart.

data "aws_iam_policy_document" "alb_controller_trust" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [var.oidc_provider_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "${var.oidc_provider_url}:sub"
      values   = ["system:serviceaccount:kube-system:aws-load-balancer-controller"]
    }

    condition {
      test     = "StringEquals"
      variable = "${var.oidc_provider_url}:aud"
      values   = ["sts.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "alb_controller" {
  name               = "${local.name}-alb-controller-irsa"
  assume_role_policy = data.aws_iam_policy_document.alb_controller_trust.json
  tags               = var.tags
}

# Upstream-authored policy, vendored verbatim from
# https://raw.githubusercontent.com/kubernetes-sigs/aws-load-balancer-controller/main/docs/install/iam_policy.json
# — don't hand-edit; re-download to update.
resource "aws_iam_policy" "alb_controller" {
  name   = "${local.name}-alb-controller-policy"
  policy = file("${path.module}/aws-load-balancer-controller-policy.json")
}

resource "aws_iam_role_policy_attachment" "alb_controller" {
  role       = aws_iam_role.alb_controller.name
  policy_arn = aws_iam_policy.alb_controller.arn
}
