# GitHub Actions deploys through OIDC: no AWS keys in GitHub. Only main of this repo (and its
# corpus and alerts environments), only pushing to the two ECR repositories, updating the three
# functions and invoking the maintenance one.

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "github_assume" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    # The repo uses GitHub's immutable subject claims: the sub carries the numeric owner
    # and repo IDs, so a deleted and re-created repo with the same name cannot deploy.
    # Check the format with: gh api repos/<owner>/<repo>/actions/oidc/customization/sub
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      # A job with an environment gets its own subject: corpus is the approved ingestion
      # (SPEC 15c) and alerts the approved news (SPEC 17b); both only invoke the maintenance Lambda.
      values = [
        "repo:${var.github_repository_subject}:ref:refs/heads/main",
        "repo:${var.github_repository_subject}:environment:corpus",
        "repo:${var.github_repository_subject}:environment:alerts",
      ]
    }
  }
}

resource "aws_iam_role" "github_deploy" {
  name                 = "sobreplano-github-deploy"
  assume_role_policy   = data.aws_iam_policy_document.github_assume.json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "github_deploy" {
  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"] # this action has no resource-level permissions
  }

  statement {
    sid = "PushImage"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:CompleteLayerUpload",
      "ecr:DescribeImages",
      "ecr:GetDownloadUrlForLayer",
      "ecr:GetRepositoryPolicy",
      "ecr:InitiateLayerUpload",
      "ecr:PutImage",
      "ecr:UploadLayerPart",
    ]
    resources = [aws_ecr_repository.scraper.arn, aws_ecr_repository.api.arn]
  }

  statement {
    sid = "UpdateFunction"
    actions = [
      "lambda:GetFunction",
      "lambda:GetFunctionConfiguration",
      "lambda:UpdateFunctionCode",
    ]
    resources = [
      aws_lambda_function.scraper.arn,
      aws_lambda_function.api.arn,
      aws_lambda_function.maintenance.arn,
    ]
  }
}

# regulations-ingest.yml (SPEC 15c) runs the corpus dry run and, once approved, --apply in the
# maintenance Lambda, and send-news.yml (SPEC 17b) does the same with the news: invoking that one
# function, nothing else.
data "aws_iam_policy_document" "github_invoke_maintenance" {
  statement {
    sid       = "InvokeMaintenance"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.maintenance.arn]
  }
}

resource "aws_iam_role_policy" "github_invoke_maintenance" {
  name   = "sobreplano-github-invoke-maintenance"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_invoke_maintenance.json
}

resource "aws_iam_role_policy" "github_deploy" {
  name   = "sobreplano-github-deploy"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_deploy.json
}
