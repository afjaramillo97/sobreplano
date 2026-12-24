# Names the deploy needs: the image repositories, the functions and the GitHub role.

output "raw_html_bucket" {
  description = "Bucket with the raw HTML."
  value       = aws_s3_bucket.raw_html.bucket
}

output "ecr_repository_url" {
  description = "Where to push the scraper image."
  value       = aws_ecr_repository.scraper.repository_url
}

output "lambda_function_name" {
  description = "The scraper function."
  value       = aws_lambda_function.scraper.function_name
}

output "api_ecr_repository_url" {
  description = "Where to push the api-* and maintenance-* images (Dockerfile.api)."
  value       = aws_ecr_repository.api.repository_url
}

output "api_function_name" {
  description = "The API function."
  value       = aws_lambda_function.api.function_name
}

output "maintenance_function_name" {
  description = "The daily cleanups function."
  value       = aws_lambda_function.maintenance.function_name
}

output "api_function_url" {
  description = "The API's function URL: the Worker's API_ORIGIN (without the final slash). Kept out of the repo."
  value       = aws_lambda_function_url.api.function_url
}

output "schedule_names" {
  description = "The EventBridge Scheduler schedules, by developer slug."
  value       = { for slug, schedule in aws_scheduler_schedule.scraper : slug => schedule.name }
}

output "github_deploy_role_arn" {
  description = "Role for .github/workflows/deploy-scraper.yml (repository variable, not a secret)."
  value       = aws_iam_role.github_deploy.arn
}

output "alerts_topic_arn" {
  description = "SNS topic of the error alarm."
  value       = aws_sns_topic.alerts.arn
}

output "ses_dkim_records" {
  description = "The three DKIM CNAMEs to add in Cloudflare by hand (DNS only, not proxied)."
  value = [
    for token in aws_sesv2_email_identity.domain.dkim_signing_attributes[0].tokens :
    "${token}._domainkey.${var.mail_domain} CNAME ${token}.dkim.amazonses.com"
  ]
}

output "ses_smtp_user" {
  description = "IAM user whose access key, created by hand, becomes the SMTP credentials."
  value       = aws_iam_user.ses_smtp.name
}

output "ses_smtp_accounts_user" {
  description = "The same for the SMTP settings of Supabase Auth."
  value       = aws_iam_user.ses_smtp_accounts.name
}

output "ses_mail_from_records" {
  description = "The two records of the MAIL FROM to add in Cloudflare by hand (SPEC 17b)."
  value = [
    "${aws_sesv2_email_identity_mail_from_attributes.domain.mail_from_domain} MX 10 feedback-smtp.${var.region}.amazonses.com",
    "${aws_sesv2_email_identity_mail_from_attributes.domain.mail_from_domain} TXT \"v=spf1 include:amazonses.com ~all\"",
  ]
}
