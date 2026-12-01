output "repository_url" {
  value = aws_ecr_repository.this.repository_url
}

output "load_balancer_hostname" {
  value = aws_lb.this.dns_name
}

output "cluster" {
  value = aws_ecs_cluster.this.name
}

output "public_subnets" {
  value = aws_subnet.public[*].id
}

output "app_security_group" {
  value = aws_security_group.app.id
}
