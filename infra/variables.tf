# Inputs. Secrets are never variables: Terraform only knows the SSM parameter names.

variable "region" {
  description = "AWS region for every resource."
  type        = string
  default     = "us-east-1"
}

variable "alert_email" {
  description = "Email for the error alarm and the budget. Set TF_VAR_alert_email in .env; not committed."
  type        = string

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.alert_email))
    error_message = "alert_email must be an email address."
  }
}

variable "scrape_schedules" {
  description = "Developer slug -> EventBridge Scheduler expression, in America/Bogota time."
  type        = map(string)
  # 15 minutes apart: a run takes under 2, so they never overlap and the alarm's time
  # tells which developer failed.
  default = {
    "londono-gomez"        = "cron(0 6 * * ? *)"
    "constructora-capital" = "cron(15 6 * * ? *)"
  }
}

variable "monthly_budget_usd" {
  description = "Monthly cost budget for the account, in USD."
  type        = number
  default     = 5
}

variable "ssm_database_url_name" {
  description = "SSM SecureString with the transaction-pooler DATABASE_URL (created by scripts/sync-ssm-secrets.sh)."
  type        = string
  default     = "/sobreplano/prod/database_url"
}

variable "ssm_openai_api_key_name" {
  description = "SSM SecureString with OPENAI_API_KEY (created by scripts/sync-ssm-secrets.sh)."
  type        = string
  default     = "/sobreplano/prod/openai_api_key"
}

variable "ssm_rate_limit_key_name" {
  description = "SSM SecureString with RATE_LIMIT_KEY, the HMAC key of the client IPs (SPEC 10, 12)."
  type        = string
  default     = "/sobreplano/prod/rate_limit_key"
}

variable "ssm_origin_secret_name" {
  description = "SSM SecureString with ORIGIN_SECRET, the same value as the Cloudflare Worker's secret (SPEC 12)."
  type        = string
  default     = "/sobreplano/prod/origin_secret"
}

variable "maintenance_schedule" {
  description = "EventBridge Scheduler expression of the daily cleanups, in America/Bogota time."
  type        = string
  # Far from the scraper runs (6:00 and 6:15) and from the site's rebuild (7:30).
  default = "cron(0 3 * * ? *)"
}

variable "report_schedules" {
  description = "Report task -> EventBridge Scheduler expression, in America/Bogota time (SPEC 16)."
  type        = map(string)
  # After the scraper runs (6:00 and 6:15) and the site's rebuild (7:30).
  default = {
    "catalog_health"   = "cron(47 7 ? * MON *)"
    "developer_report" = "cron(17 7 1 * ? *)"
  }
}

variable "report_email_from" {
  description = "The only address the maintenance Lambda may send as; on the SES domain."
  type        = string
  default     = "informes@viviendasobreplano.com"
}

variable "alert_schedules" {
  description = "Alert task -> EventBridge Scheduler expression, in America/Bogota time (SPEC 17b)."
  type        = map(string)
  # The detection waits for the slowest scraper: 6:15, three tries of 10 minutes and their waits.
  # The Lambda itself skips the holidays. The hour of the emails is also SEND_AT, in the code.
  default = {
    "detect_changes" = "cron(53 6 * * ? *)"
    "send_alerts"    = "cron(23 9 ? * MON-SAT *)"
  }
}

variable "alerts_mode" {
  description = "shadow: only the owner gets the alerts. live: who asked for them (SPEC 17b)."
  type        = string
  default     = "shadow"

  validation {
    condition     = contains(["shadow", "live"], var.alerts_mode)
    error_message = "alerts_mode must be shadow or live."
  }
}

variable "alert_email_from" {
  description = "Sender of the alerts and the news, apart from the sign-in codes (SPEC 17b)."
  type        = string
  default     = "alertas@viviendasobreplano.com"
}

variable "ssm_alert_link_key_name" {
  description = "SSM SecureString with ALERT_LINK_KEY, which signs the unsubscribe links (SPEC 17b). Never rotated: the links of the emails already sent would stop working."
  type        = string
  default     = "/sobreplano/prod/alert_link_key"
}

variable "mail_from_subdomain" {
  description = "Subdomain of the envelope sender. SES asks that nothing else uses it, neither to send nor to receive."
  type        = string
  default     = "rebotes"
}

variable "rate_limited_alarm_threshold" {
  description = "429s in 15 minutes above which the rate limit alarm emails. Lower it only to test the alarm (docs/deploy.md)."
  type        = number
  default     = 100
}

variable "github_repository_subject" {
  description = "Repository as it appears in the GitHub OIDC sub claim (owner@owner_id/repo@repo_id); only its main branch may deploy."
  type        = string
  default     = "afjaramillo97@128142098/sobreplano@1431332064"
}

variable "mail_domain" {
  description = "Domain SES sends from (SPEC 15b)."
  type        = string
  default     = "viviendasobreplano.com"
}

variable "rights_email" {
  description = "The only address the SES SMTP user may send as: the data rights channel."
  type        = string
  default     = "datos@viviendasobreplano.com"
}

variable "accounts_email" {
  description = "The only address the SMTP user of Supabase Auth may send as: the sign-in codes (SPEC 17a)."
  type        = string
  default     = "cuenta@viviendasobreplano.com"
}

variable "ses_sends_alarm_threshold" {
  description = "Emails sent by SES in an hour, without the alerts, at which the alarm emails. Supabase Auth stops at 100 codes an hour."
  type        = number
  default     = 100
}

variable "supabase_url" {
  description = "Supabase project whose access tokens the API accepts, https://<ref>.supabase.co. Not a secret; set TF_VAR_supabase_url in .env. Empty, /me answers 503."
  type        = string
  default     = ""

  validation {
    condition     = var.supabase_url == "" || can(regex("^https://[a-z0-9-]+\\.supabase\\.co$", var.supabase_url))
    error_message = "supabase_url must be https://<ref>.supabase.co, without a final slash."
  }
}

variable "accounts_enabled" {
  description = "Whether the advisor's quota goes by account (SPEC 17a). Off, 30 questions per IP and no reserve."
  type        = bool
  default     = false

  validation {
    condition     = !var.accounts_enabled || var.supabase_url != ""
    error_message = "accounts_enabled needs supabase_url."
  }
}
