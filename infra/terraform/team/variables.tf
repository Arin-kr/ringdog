variable "datadog_external_id" {
  description = "Datadog AWS 통합 타일(Integrations → AWS → Add account → Manually)이 발급한 External ID. 비우면 Datadog 연동 Role을 만들지 않는다. public repo이므로 값은 gitignore된 team/terraform.tfvars에만 둔다."
  type        = string
  default     = ""
  sensitive   = true
}

variable "github_repos" {
  description = "배포·인프라 Role을 만들 GitHub repo 맵. key = Role 이름 접미사(ringdog-gha-deploy-<key>, ringdog-gha-infra-<key>), value = owner/name. 예(GitHub 표시 대소문자 그대로): { dev = \"Arin-kr/ringdog\", share = \"mzc-isv-group/ringdog-demo\" }"
  type        = map(string)

  validation {
    condition     = alltrue([for k in keys(var.github_repos) : can(regex("^[a-z][a-z0-9-]{0,20}$", k))])
    error_message = "github_repos의 key는 ^[a-z][a-z0-9-]{0,20}$ 형식(소문자 시작, 최대 21자)이어야 한다."
  }

  validation {
    condition     = alltrue([for v in values(var.github_repos) : can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", v))])
    error_message = "github_repos의 value는 owner/name 형식이어야 한다."
  }
}
