output "team_group_name" {
  value = aws_iam_group.team.name
}

output "eks_admin_role_name" {
  value = aws_iam_role.eks_admin.name
}

output "datadog_integration_role_name" {
  value = try(aws_iam_role.datadog_integration[0].name, "")
}

output "github_deploy_role_arns" {
  description = "repo key -> 배포 Role ARN. 각 repo의 AWS_ROLE_ARN Secret에 넣는다."
  value       = { for k, r in aws_iam_role.github_deploy : k => r.arn }
}

output "ecr_repository_urls" {
  value = module.ecr.repository_urls
}

output "github_infra_role_arns" {
  description = "repo key -> 인프라 Role ARN(env up/down). 각 repo의 AWS_INFRA_ROLE_ARN Secret에 넣는다."
  value       = { for k, r in aws_iam_role.github_infra : k => r.arn }
}
