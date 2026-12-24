# The emails of the alerts and the news (SPEC 17b): their own configuration set, whose bounces and
# complaints reach the maintenance Lambda through SNS, and our own MAIL FROM for the whole domain.

resource "aws_sesv2_configuration_set" "alerts" {
  configuration_set_name = "sobreplano-alerts"

  # The account's suppression list is on by default: who marks an alert as spam would stop getting
  # the sign-in codes too, and could never turn the alerts back on. The Lambda stops the alerts of
  # that account instead (paused_reason).
  suppression_options {
    suppressed_reasons = []
  }

  # No tracking options: no pixel and no rewritten link.

  # SES gives back an empty delivery_options that we never set: every plan would want to remove it.
  lifecycle {
    ignore_changes = [delivery_options]
  }
}

resource "aws_sns_topic" "ses_feedback" {
  name = "sobreplano-ses-feedback"
}

data "aws_iam_policy_document" "ses_feedback" {
  statement {
    sid       = "SesPublishes"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.ses_feedback.arn]

    principals {
      type        = "Service"
      identifiers = ["ses.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceArn"
      values   = [aws_sesv2_configuration_set.alerts.arn]
    }
  }
}

resource "aws_sns_topic_policy" "ses_feedback" {
  arn    = aws_sns_topic.ses_feedback.arn
  policy = data.aws_iam_policy_document.ses_feedback.json
}

resource "aws_sesv2_configuration_set_event_destination" "feedback" {
  configuration_set_name = aws_sesv2_configuration_set.alerts.configuration_set_name
  event_destination_name = "feedback"

  event_destination {
    enabled              = true
    matching_event_types = ["BOUNCE", "COMPLAINT"]

    sns_destination {
      topic_arn = aws_sns_topic.ses_feedback.arn
    }
  }

  depends_on = [aws_sns_topic_policy.ses_feedback] # SES checks that it may publish
}

# How many alerts left, so that the alarm of the sign-in codes does not count them (alerts.tf).
resource "aws_sesv2_configuration_set_event_destination" "sends" {
  configuration_set_name = aws_sesv2_configuration_set.alerts.configuration_set_name
  event_destination_name = "sends"

  event_destination {
    enabled              = true
    matching_event_types = ["SEND"]

    cloud_watch_destination {
      dimension_configuration {
        dimension_name          = "ses:configuration-set" # a tag SES adds by itself
        dimension_value_source  = "MESSAGE_TAG"
        default_dimension_value = aws_sesv2_configuration_set.alerts.configuration_set_name
      }
    }
  }
}

resource "aws_lambda_permission" "ses_feedback" {
  statement_id  = "SesFeedback"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.maintenance.function_name
  principal     = "sns.amazonaws.com"
  source_arn    = aws_sns_topic.ses_feedback.arn
}

resource "aws_sns_topic_subscription" "ses_feedback" {
  topic_arn = aws_sns_topic.ses_feedback.arn
  protocol  = "lambda"
  endpoint  = aws_lambda_function.maintenance.arn

  depends_on = [aws_lambda_permission.ses_feedback]
}

# The envelope sender of everything the domain sends, the sign-in codes included. Until its two
# records are in Cloudflare (output ses_mail_from_records), SES keeps using amazonses.com.
resource "aws_sesv2_email_identity_mail_from_attributes" "domain" {
  email_identity         = aws_sesv2_email_identity.domain.email_identity
  mail_from_domain       = "${var.mail_from_subdomain}.${var.mail_domain}"
  behavior_on_mx_failure = "USE_DEFAULT_VALUE"
}

# The two daily tasks: the same Lambda and role as the reports (api.tf).
resource "aws_scheduler_schedule" "alerts" {
  for_each = var.alert_schedules

  name                         = "${local.maintenance_name}-${replace(each.key, "_", "-")}"
  schedule_expression          = each.value
  schedule_expression_timezone = "America/Bogota"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.maintenance.arn
    role_arn = aws_iam_role.maintenance_scheduler.arn
    input    = jsonencode({ task = each.key })

    retry_policy {
      maximum_retry_attempts       = 2
      maximum_event_age_in_seconds = 3600
    }
  }
}
