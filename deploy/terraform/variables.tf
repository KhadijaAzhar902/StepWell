variable "name" {
  type    = string
  default = "stepwell"
}

variable "region" {
  type    = string
  default = "eu-central-1"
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

