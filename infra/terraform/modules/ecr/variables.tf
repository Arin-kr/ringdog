variable "repository_names" {
  description = "List of ECR repository names to create, one per RingDog app."
  type        = list(string)
  default = [
    "ringdog-frontend",
    "ringdog-backend-api",
    "ringdog-chatbot-service",
    "ringdog-order-consumer",
  ]
}

variable "untagged_image_expiry_days" {
  description = "Number of days after which untagged images are expired by the lifecycle policy."
  type        = number
  default     = 14
}

variable "tags" {
  description = "Common tags applied to all repositories."
  type        = map(string)
  default     = {}
}

variable "force_delete" {
  description = "true면 이미지가 남아 있어도 저장소를 삭제한다(매번 destroy하는 환경용). 상시 유지하는 공용 ECR은 false."
  type        = bool
  default     = true
}

variable "keep_tagged_images" {
  description = "태그가 있는 이미지를 최근 몇 개까지 유지할지."
  type        = number
  default     = 30
}
