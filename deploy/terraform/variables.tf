variable "name" {
  type    = string
  default = "stepwell"
}

variable "region" {
  type    = string
  default = "eu-central-1"
}

variable "image_tag" {
  type        = string
  description = "Tag of the image already pushed to the ECR repository. Tags cannot be overwritten."
}

variable "public_url" {
  type        = string
  description = "Where people open Stepwell, such as https://stepwell.example.com."

  validation {
    condition     = can(regex("^https://[^/]+$", var.public_url))
    error_message = "public_url must start with https:// and have no path."
  }
}

variable "certificate_arn" {
  type        = string
  description = "ACM certificate for the host in public_url."
}

variable "database_class" {
  type    = string
  default = "db.t4g.small"
}

variable "high_availability" {
  type        = bool
  description = "Two servers and a standby database in another zone. Roughly doubles the cost."
  default     = true
}

variable "alarm_email" {
  type    = string
  default = ""
}
