# The private bucket between the daily job and the dashboards.
# An admin of Quiescent's AWS account applies this: README, "Production setup".

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = "us-east-2" # same region as Neon and the photo buckets
}

data "aws_caller_identity" "current" {}

locals {
  # Only a job running in this GitHub environment may assume the role, and the
  # environment only accepts jobs from `main`. The numbers are the ids of the
  # organization and the repo, so a repo recreated under this name gets nothing:
  #   gh api repos/quiescent-app/quiescent-data-pipelines/actions/oidc/customization/sub
  github_subject = "repo:quiescent-app@334612066/quiescent-data-pipelines@1518382808:environment:production"
}

# --- Bucket -----------------------------------------------------------------

# AWS encrypts new buckets and turns their ACLs off by default.
resource "aws_s3_bucket" "analytics" {
  bucket = "quiescent-analytics-${data.aws_caller_identity.current.account_id}-production"

  tags = {
    Application = "quiescent"
    Environment = "production"
    Purpose     = "analytics"
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "analytics" {
  bucket                  = aws_s3_bucket.analytics.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

data "aws_iam_policy_document" "require_tls" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.analytics.arn, "${aws_s3_bucket.analytics.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "require_tls" {
  bucket = aws_s3_bucket.analytics.id
  policy = data.aws_iam_policy_document.require_tls.json

  depends_on = [aws_s3_bucket_public_access_block.analytics]
}

# The files hold rows the app has deleted, so a bad run must be reversible.
resource "aws_s3_bucket_versioning" "analytics" {
  bucket = aws_s3_bucket.analytics.id

  versioning_configuration {
    status = "Enabled"
  }
}

# Old versions still hold closed accounts, which the privacy page promises to
# delete within 30 days.
resource "aws_s3_bucket_lifecycle_configuration" "analytics" {
  bucket = aws_s3_bucket_versioning.analytics.id

  rule {
    id     = "expire-old-versions"
    status = "Enabled"

    filter {}

    noncurrent_version_expiration {
      noncurrent_days = 14
    }
  }
}

# --- Daily job --------------------------------------------------------------

# An AWS account holds one of these per URL. If it already exists, import it:
#   terraform import aws_iam_openid_connect_provider.github \
#     arn:aws:iam::<account id>:oidc-provider/token.actions.githubusercontent.com
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "daily_job_trust" {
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

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [local.github_subject]
    }
  }
}

resource "aws_iam_role" "daily_job" {
  name               = "quiescent-analytics-daily-job"
  assume_role_policy = data.aws_iam_policy_document.daily_job_trust.json
}

data "aws_iam_policy_document" "daily_job" {
  # Without this, S3 calls a missing file "forbidden", and the extract could not
  # tell a first run from a failure.
  statement {
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.analytics.arn]

    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["raw/*"]
    }
  }

  statement {
    actions = ["s3:GetObject", "s3:PutObject"]
    resources = [
      "${aws_s3_bucket.analytics.arn}/raw/*",
      "${aws_s3_bucket.analytics.arn}/metrics/metrics.json",
    ]
  }
}

resource "aws_iam_role_policy" "daily_job" {
  name   = "raw-and-metrics"
  role   = aws_iam_role.daily_job.id
  policy = data.aws_iam_policy_document.daily_job.json
}

# --- Dashboards -------------------------------------------------------------

# Every laptop that runs quiescent-dashboard uses this user. It reaches the
# totals and nothing else. Create its access key by hand: Terraform would write
# the secret into its state file.
resource "aws_iam_user" "dashboard" {
  name = "quiescent-dashboard"
}

data "aws_iam_policy_document" "dashboard" {
  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.analytics.arn}/metrics/metrics.json"]
  }
}

resource "aws_iam_user_policy" "dashboard" {
  name   = "read-metrics"
  user   = aws_iam_user.dashboard.name
  policy = data.aws_iam_policy_document.dashboard.json
}

output "bucket" {
  description = "Value for the QUIESCENT_BUCKET secret."
  value       = aws_s3_bucket.analytics.id
}

output "role_arn" {
  description = "Value for the AWS_ROLE_ARN secret."
  value       = aws_iam_role.daily_job.arn
}
