# Amazon SES for replies from datos@viviendasobreplano.com (SPEC 15b): the rights channel answers
# from the domain, never from the owner's personal inbox. Mail only leaves through SES; it is
# received by Cloudflare Email Routing (docs/deploy.md).
#
# Easy DKIM signs with the domain, so DMARC (p=reject) passes on DKIM alignment even though the
# envelope sender stays amazonses.com. The three DKIM CNAMEs go into Cloudflare by hand
# (output ses_dkim_records), like every record of the zone.
#
# The SMTP user only has ses:SendRawEmail, and only as datos@. Its access key is created by hand
# after the apply (docs/deploy.md), so the secret never lands in the Terraform state or the repo.

resource "aws_sesv2_email_identity" "domain" {
  email_identity = var.mail_domain

  dkim_signing_attributes {
    next_signing_key_length = "RSA_2048_BIT"
  }
}

resource "aws_iam_user" "ses_smtp" {
  name = "sobreplano-ses-smtp"
}

data "aws_iam_policy_document" "ses_smtp" {
  statement {
    actions = ["ses:SendRawEmail"]
    # SES also checks the recipient's identity while the account is in the sandbox (a verified
    # address), so the resource is every identity of the account; the condition below still
    # lets the user send only as datos@.
    resources = ["arn:aws:ses:${var.region}:${local.account_id}:identity/*"]

    condition {
      test     = "StringEquals"
      variable = "ses:FromAddress"
      values   = [var.rights_email]
    }
  }
}

resource "aws_iam_user_policy" "ses_smtp" {
  name   = "sobreplano-ses-smtp"
  user   = aws_iam_user.ses_smtp.name
  policy = data.aws_iam_policy_document.ses_smtp.json
}
