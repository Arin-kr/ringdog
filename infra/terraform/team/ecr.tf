# 공용 ECR — 환경(env_id)과 무관하게 상시 유지한다. 이미지는 CD가 push하고 모든 환경이 pull한다.
# force_delete = false: 이미지가 남은 저장소는 실수로 destroy되지 않는다.
module "ecr" {
  source = "../modules/ecr"

  force_delete = false
}
