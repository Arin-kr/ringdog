# RingDog ECR module
#
# One repository per app: ringdog-frontend, ringdog-backend-api,
# ringdog-chatbot-service, ringdog-order-consumer. Image scanning on push is
# enabled (free basic scanning) per the PRD's security principles.

resource "aws_ecr_repository" "this" {
  for_each = toset(var.repository_names)

  name                 = each.value
  image_tag_mutability = "MUTABLE"

  # (force_delete 기본 true) This demo env is destroyed/recreated between sessions (see envs/demo
  # README), and by the time that happens the repo always has images in it
  # from CD pushes — without this, `terraform destroy` fails with
  # RepositoryNotEmptyException and leaves the repos (and everything that
  # implicitly depends on this module's state) stuck.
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
