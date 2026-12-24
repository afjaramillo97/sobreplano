# Email alerts: any scraper error, the API and maintenance alarms (SPEC 12), and the monthly
# cost budget. All go to the same SNS topic.

resource "aws_sns_topic" "alerts" {
  name = "sobreplano-alerts"
}

resource "aws_sns_topic_subscription" "alerts_email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email # AWS sends a confirmation email; the subscription waits for it
}

resource "aws_cloudwatch_metric_alarm" "scraper_errors" {
  alarm_name          = "${local.name}-errors"
  alarm_description   = "The scraper Lambda raised an error (a failed run, a timeout or a crash). See docs/deploy.md."
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.scraper.function_name }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  # No invocation means no data, not an error.
  treat_missing_data = "notBreaching"
  alarm_actions      = [aws_sns_topic.alerts.arn]
  ok_actions         = [aws_sns_topic.alerts.arn]
}

resource "aws_budgets_budget" "monthly" {
  name         = "sobreplano-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.alert_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.alert_email]
  }
}

# SPEC 12: more 429s than normal. The API logs one line per refused request
# ("rate_limited bucket=... window=... client=<hash>", interface/api/rate_limit.py); the
# filter counts them. Throttles of Lambda itself have their own alarm below.
resource "aws_cloudwatch_log_metric_filter" "api_rate_limited" {
  name           = "sobreplano-api-rate-limited"
  log_group_name = aws_cloudwatch_log_group.api.name
  pattern        = "\"rate_limited bucket=\""

  metric_transformation {
    namespace     = "Sobreplano"
    name          = "RateLimited"
    value         = "1"
    default_value = "0"
    unit          = "Count"
  }
}

resource "aws_cloudwatch_metric_alarm" "api_rate_limited" {
  alarm_name          = "sobreplano-api-rate-limited"
  alarm_description   = "More than ${var.rate_limited_alarm_threshold} requests refused with 429 in 15 minutes: a scraper or a bot is hitting the API. See docs/security.md."
  namespace           = "Sobreplano"
  metric_name         = aws_cloudwatch_log_metric_filter.api_rate_limited.metric_transformation[0].name
  statistic           = "Sum"
  period              = 900
  evaluation_periods  = 1
  threshold           = var.rate_limited_alarm_threshold
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}

# SPEC 17a: someone may be flooding other people's mailboxes with sign-in codes, or the hourly cap
# of Supabase Auth is leaving people without theirs. The metric of the whole account, less the
# alerts of SPEC 17b, which leave together every morning: what remains besides the codes are the
# reports and the replies from datos@, a few a week.
resource "aws_cloudwatch_metric_alarm" "ses_sends" {
  alarm_name          = "sobreplano-ses-sends"
  alarm_description   = "SES sent ${var.ses_sends_alarm_threshold} emails or more in an hour besides the alerts, probably sign-in codes. See docs/deploy.md."
  evaluation_periods  = 1
  threshold           = var.ses_sends_alarm_threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]

  metric_query {
    id          = "codes"
    expression  = "everything - FILL(alerts, 0)"
    label       = "Emails without the alerts"
    return_data = true
  }

  metric_query {
    id = "everything"
    metric {
      namespace   = "AWS/SES"
      metric_name = "Send"
      stat        = "Sum"
      period      = 3600
    }
  }

  metric_query {
    id = "alerts"
    metric {
      namespace   = "AWS/SES"
      metric_name = "Send"
      stat        = "Sum"
      period      = 3600
      dimensions  = { "ses:configuration-set" = aws_sesv2_configuration_set.alerts.configuration_set_name }
    }
  }
}

# SPEC 17b: somebody marked one of our emails as spam. One in a thousand is already a lot for Gmail,
# and the domain is the one of the sign-in codes. Of the whole account, codes included.
resource "aws_cloudwatch_metric_alarm" "ses_complaints" {
  alarm_name          = "sobreplano-ses-complaints"
  alarm_description   = "Somebody marked an email of ours as spam; if it was an alert, their alerts are already off. See docs/deploy.md."
  namespace           = "AWS/SES"
  metric_name         = "Complaint"
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}

locals {
  # Errors: a crash, a timeout or an exception that reached Lambda (an HTTP 500 from the
  # API is a response, not a Lambda error). Throttles: invocations refused because the
  # reserved concurrency was full.
  lambda_alarms = {
    "sobreplano-api-errors" = {
      function    = aws_lambda_function.api.function_name
      metric      = "Errors"
      description = "The API Lambda crashed or timed out. See docs/deploy.md."
    }
    "sobreplano-api-throttles" = {
      function    = aws_lambda_function.api.function_name
      metric      = "Throttles"
      description = "The API Lambda refused invocations: its reserved concurrency (10) was full. See docs/deploy.md."
    }
    "sobreplano-maintenance-errors" = {
      function    = aws_lambda_function.maintenance.function_name
      metric      = "Errors"
      description = "A daily cleanup, a report, the detection of changes or the alerts failed. See docs/deploy.md."
    }
    "sobreplano-maintenance-throttles" = {
      function    = aws_lambda_function.maintenance.function_name
      metric      = "Throttles"
      description = "The maintenance Lambda was throttled: more than two runs at once. See docs/deploy.md."
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "lambda" {
  for_each = local.lambda_alarms

  alarm_name          = each.key
  alarm_description   = each.value.description
  namespace           = "AWS/Lambda"
  metric_name         = each.value.metric
  dimensions          = { FunctionName = each.value.function }
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "GreaterThanOrEqualToThreshold"
  # No invocation means no data, not an error.
  treat_missing_data = "notBreaching"
  alarm_actions      = [aws_sns_topic.alerts.arn]
  ok_actions         = [aws_sns_topic.alerts.arn]
}
