# RingDog ECR module
#
# One repository per app: ringdog-frontend, ringdog-backend-api,
# ringdog-chatbot-service, ringdog-order-consumer. Image scanning on push is
# enabled (free basic scanning) per the PRD's security principles.

resource "aws_ecr_repository" "this" {
  for_each = toset(var.repository_names)

  name                 = each.value
  image_tag_mutability = "MUTABLE"

  # 이 데모 환경은 세션 사이마다 destroy/재생성된다(envs/demo README 참고). 그 시점에는 CD가 push한
  # 이미지가 항상 저장소에 남아 있어서, force_delete가 없으면 `terraform destroy`가
  # RepositoryNotEmptyException으로 실패하고 저장소가 남아 state가 꼬인다.
  # 상시 유지하는 공용 ECR(team 스택)은 false로 넘겨 이미지가 있는 저장소의 삭제를 막는다.
  force_delete = var.force_delete

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = merge(var.tags, {
    Name = each.value
  })
}

resource "aws_ecr_lifecycle_policy" "expire_untagged" {
  for_each = aws_ecr_repository.this

  repository = each.value.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Expire untagged images after ${var.untagged_image_expiry_days} days"
      selection = {
        tagStatus   = "untagged"
        countType   = "sinceImagePushed"
        countUnit   = "days"
        countNumber = var.untagged_image_expiry_days
      }
      action = {
        type = "expire"
      }
      },
      {
        rulePriority = 2
        description  = "Keep only the latest ${var.keep_tagged_images} tagged images"
        selection = {
          tagStatus      = "tagged"
          tagPatternList = ["*"]
          countType      = "imageCountMoreThan"
          countNumber    = var.keep_tagged_images
        }
        action = {
          type = "expire"
        }
    }]
  })
}
