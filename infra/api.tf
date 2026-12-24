# The API Lambda behind a streaming function URL, and the daily maintenance Lambda (SPEC 12).
# Both come from Dockerfile.api: target api (with Lambda Web Adapter) and target maintenance.

locals {
  api_name         = "sobreplano-api"
  maintenance_name = "sobreplano-maintenance"
  ssm_arn_prefix   = "arn:aws:ssm:${var.region}:${local.account_id}:parameter"
  # "VARIABLE=/path" pairs that interface/ssm_settings.py reads at start; names, never values.
  api_ssm_parameters = {
    DATABASE_URL   = var.ssm_database_url_name
    OPENAI_API_KEY = var.ssm_openai_api_key_name
    RATE_LIMIT_KEY = var.ssm_rate_limit_key_name
    ORIGIN_SECRET  = var.ssm_origin_secret_name
    ALERT_LINK_KEY = var.ssm_alert_link_key_name # it checks the unsubscribe links
  }
  # The cleanups need the database; the corpus ingestion (SPEC 15c) also embeds new text, and the
  # alerts (SPEC 17b) sign their unsubscribe links.
  maintenance_ssm_parameters = {
    DATABASE_URL   = var.ssm_database_url_name
    OPENAI_API_KEY = var.ssm_openai_api_key_name
    ALERT_LINK_KEY = var.ssm_alert_link_key_name
  }
}

# API

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${local.api_name}"
  retention_in_days = 14
}

resource "aws_iam_role" "api" {
  name               = local.api_name
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "api" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.api.arn}:*"]
  }

  # aws/ssm managed key: no kms:Decrypt needed (see lambda.tf).
  statement {
    sid       = "ReadSecrets"
    actions   = ["ssm:GetParameters"]
    resources = [for name in values(local.api_ssm_parameters) : "${local.ssm_arn_prefix}${name}"]
  }
}

resource "aws_iam_role_policy" "api" {
  name   = local.api_name
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

resource "aws_lambda_function" "api" {
  function_name = local.api_name
  role          = aws_iam_role.api.arn
  package_type  = "Image"
  # First apply only: pushed by hand (docs/deploy.md); then deploy-api.yml, hence ignore_changes.
  image_uri     = "${aws_ecr_repository.api.repository_url}:api-bootstrap"
  architectures = ["arm64"]
  memory_size   = 512
  # The advisor's turn is capped at 60 s (SPEC 11c); 90 leaves room for the cold start.
  timeout = 90
  # A cost cap and a cap on Supabase connections. Leaves 26 of the account's 40 unreserved
  # (scraper 2, maintenance 2); AWS requires at least 10.
  reserved_concurrent_executions = 10

  environment {
    variables = merge({
      SSM_PARAMETERS   = join(",", [for variable, name in local.api_ssm_parameters : "${variable}=${name}"])
      CLIENT_IP_HEADER = "x-client-ip"
      API_DOCS_ENABLED = "false"
      ACCOUNTS_ENABLED = tostring(var.accounts_enabled)
    }, var.supabase_url == "" ? {} : { SUPABASE_URL = var.supabase_url })
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.api.name
  }

  lifecycle {
    ignore_changes = [image_uri]
  }

  depends_on = [
    aws_iam_role_policy.api,
    aws_ecr_repository_policy.api,
  ]
}

# Public on purpose: the Cloudflare Worker calls it, and the API refuses with 403 whatever
# lacks the origin secret. AWS_IAM would need SigV4 keys stored in Cloudflare (SPEC 12).
resource "aws_lambda_function_url" "api" {
  function_name      = aws_lambda_function.api.function_name
  authorization_type = "NONE"
  invoke_mode        = "RESPONSE_STREAM"
}

# A public function URL needs both statements: InvokeFunctionUrl, and InvokeFunction limited
# to calls that come through the URL.
resource "aws_lambda_permission" "api_url" {
  statement_id           = "FunctionUrlPublic"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = aws_lambda_function.api.function_name
  principal              = "*"
  function_url_auth_type = "NONE"
}

resource "aws_lambda_permission" "api_url_invoke" {
  statement_id             = "FunctionUrlInvoke"
  action                   = "lambda:InvokeFunction"
  function_name            = aws_lambda_function.api.function_name
  principal                = "*"
  invoked_via_function_url = true
}

# Maintenance

resource "aws_cloudwatch_log_group" "maintenance" {
  name              = "/aws/lambda/${local.maintenance_name}"
  retention_in_days = 14
}

resource "aws_iam_role" "maintenance" {
  name               = local.maintenance_name
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "maintenance" {
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.maintenance.arn}:*"]
  }

  statement {
    sid       = "ReadSecrets"
    actions   = ["ssm:GetParameters"]
    resources = [for name in values(local.maintenance_ssm_parameters) : "${local.ssm_arn_prefix}${name}"]
  }

  # The owner's reports (SPEC 16). SES checks the recipient's identity too while the account is
  # in the sandbox, hence every identity of the account; the condition fixes the sender.
  statement {
    sid       = "SendReports"
    actions   = ["ses:SendEmail", "ses:SendRawEmail"]
    resources = ["arn:aws:ses:${var.region}:${local.account_id}:identity/*"]

    condition {
      test     = "StringEquals"
      variable = "ses:FromAddress"
      values   = [var.report_email_from]
    }
  }

  # The alerts and the news (SPEC 17b), as their own sender and through their configuration set.
  statement {
    sid     = "SendAlerts"
    actions = ["ses:SendEmail", "ses:SendRawEmail"]
    resources = [
      "arn:aws:ses:${var.region}:${local.account_id}:identity/*",
      aws_sesv2_configuration_set.alerts.arn,
    ]

    condition {
      test     = "StringEquals"
      variable = "ses:FromAddress"
      values   = [var.alert_email_from]
    }
  }

  statement {
    sid       = "StoreReports"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.reports.arn}/*"]
  }
}

resource "aws_iam_role_policy" "maintenance" {
  name   = local.maintenance_name
  role   = aws_iam_role.maintenance.id
  policy = data.aws_iam_policy_document.maintenance.json
}

resource "aws_lambda_function" "maintenance" {
  function_name = local.maintenance_name
  role          = aws_iam_role.maintenance.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.api.repository_url}:maintenance-bootstrap"
  architectures = ["arm64"]
  memory_size   = 512
  # The corpus dry run took 59 s in this image (SPEC 15c, measured 2026-12-20): 300 s is enough.
  timeout = 300
  # Two, so a bounce that arrives while the alerts are leaving is not throttled (SPEC 17b). Two
  # equal runs racing do no harm: the cleanups repeat the same deletes and each email is claimed.
  reserved_concurrent_executions = 2

  environment {
    variables = {
      SSM_PARAMETERS          = join(",", [for variable, name in local.maintenance_ssm_parameters : "${variable}=${name}"])
      REPORT_EMAIL_TO         = var.alert_email
      REPORT_EMAIL_FROM       = var.report_email_from
      REPORT_STORE            = "s3://${aws_s3_bucket.reports.bucket}"
      ALERTS_MODE             = var.alerts_mode
      ALERT_EMAIL_FROM        = var.alert_email_from
      ALERT_CONFIGURATION_SET = aws_sesv2_configuration_set.alerts.configuration_set_name
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.maintenance.name
  }

  lifecycle {
    ignore_changes = [image_uri]
  }

  depends_on = [
    aws_iam_role_policy.maintenance,
    aws_ecr_repository_policy.api,
  ]
}

resource "aws_lambda_function_event_invoke_config" "maintenance" {
  function_name = aws_lambda_function.maintenance.function_name
  # The cleanups are idempotent, so Lambda's retries of a failed run are safe; a report that
  # failed after its email would only arrive twice.
  maximum_retry_attempts       = 2
  maximum_event_age_in_seconds = 3600
}

# Its own scheduler role, so the scraper's stays as it is.
resource "aws_iam_role" "maintenance_scheduler" {
  name               = "${local.maintenance_name}-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

data "aws_iam_policy_document" "maintenance_scheduler" {
  statement {
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.maintenance.arn]
  }
}

resource "aws_iam_role_policy" "maintenance_scheduler" {
  name   = "${local.maintenance_name}-scheduler"
  role   = aws_iam_role.maintenance_scheduler.id
  policy = data.aws_iam_policy_document.maintenance_scheduler.json
}

resource "aws_scheduler_schedule" "maintenance" {
  name                         = local.maintenance_name
  schedule_expression          = var.maintenance_schedule
  schedule_expression_timezone = "America/Bogota"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.maintenance.arn
    role_arn = aws_iam_role.maintenance_scheduler.arn
    input    = jsonencode({})

    retry_policy {
      maximum_retry_attempts       = 2
      maximum_event_age_in_seconds = 3600
    }
  }
}

# The owner's reports (SPEC 16): the same Lambda, with the task's name in the event.
resource "aws_scheduler_schedule" "report" {
  for_each = var.report_schedules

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
