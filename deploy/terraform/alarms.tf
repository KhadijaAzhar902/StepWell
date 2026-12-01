resource "aws_sns_topic" "alarms" {
  name = "${var.name}-alarms"
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.alarm_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

resource "aws_cloudwatch_log_metric_filter" "errors" {
  name           = "errors"
  log_group_name = aws_cloudwatch_log_group.this.name
  pattern        = "{ $.level = \"error\" }"
  metric_transformation {
    namespace = var.name
    name      = "errors"
    value     = "1"
  }
}

locals {
  alarms = {
    # Includes background jobs, such as Slack alerts, that keep failing.
    errors = {
      namespace = var.name, metric = "errors", dimensions = {}
      statistic = "Sum", above = 5, minutes = 5
    }
    failed-requests = {
      namespace  = "AWS/ApplicationELB", metric = "HTTPCode_Target_5XX_Count"
      dimensions = { LoadBalancer = aws_lb.this.arn_suffix }
      statistic  = "Sum", above = 10, minutes = 5
    }
    unhealthy-servers = {
      namespace = "AWS/ApplicationELB", metric = "UnHealthyHostCount"
      dimensions = {
        LoadBalancer = aws_lb.this.arn_suffix
        TargetGroup  = aws_lb_target_group.api.arn_suffix
      }
      statistic = "Maximum", above = 0, minutes = 5
    }
    database-busy = {
      namespace  = "AWS/RDS", metric = "CPUUtilization"
      dimensions = { DBInstanceIdentifier = aws_db_instance.this.identifier }
      statistic  = "Average", above = 80, minutes = 15
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "this" {
  for_each            = local.alarms
  alarm_name          = "${var.name}-${each.key}"
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.dimensions
  statistic           = each.value.statistic
  period              = each.value.minutes * 60
  evaluation_periods  = 1
  threshold           = each.value.above
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
}
