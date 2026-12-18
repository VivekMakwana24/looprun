#!/usr/bin/env bash
# Run this ONCE yourself in AWS CloudShell (AWS console > the >_ icon), signed in as your own admin user.
# It lets GitHub Actions jobs of this repository manage Lightsail in your account WITHOUT any access key
# being created or pasted anywhere (GitHub OIDC -> short-lived role session, at most 1 hour).
#
#   bash setup-github-oidc-role.sh
#
# What it creates (idempotent, safe to re-run):
#   1. The GitHub OIDC identity provider (token.actions.githubusercontent.com), if your account has none.
#   2. IAM role LoopRunGitHubDeploy, which only GitHub Actions jobs of $REPO running in the GitHub
#      environment "$ENV_NAME" can assume. Add yourself as a required reviewer on that environment
#      (repo Settings > Environments > aws) and every AWS change waits for your click.
#   3. An inline policy on that role: Lightsail only (no EC2, IAM, S3, billing or anything else).
# It prints the role ARN at the end. The ARN is not a secret.
set -euo pipefail

REPO="${REPO:-VivekMakwana24/looprun}"
ROLE="${ROLE:-LoopRunGitHubDeploy}"
ENV_NAME="${ENV_NAME:-aws}"
HERE="$(cd "$(dirname "$0")" && pwd)"

CALLER="$(aws sts get-caller-identity --query Arn --output text)"
case "$CALLER" in
  *:root)
    echo "You are signed in as the account's root user. Sign in as an IAM admin user and run this again." >&2
    exit 1 ;;
esac
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
PROVIDER_ARN="arn:aws:iam::${ACCOUNT}:oidc-provider/token.actions.githubusercontent.com"

if aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$PROVIDER_ARN" >/dev/null 2>&1; then
  echo "GitHub OIDC provider already exists"
else
  echo "Creating GitHub OIDC provider"
  aws iam create-open-id-connect-provider \
    --url https://token.actions.githubusercontent.com \
    --client-id-list sts.amazonaws.com >/dev/null
fi

# GitHub now sends the subject with owner and repository ids, for example
# repo:VivekMakwana24@48508009/looprun@1444659648:environment:aws. Accept both forms.
REPO_WITH_IDS="${REPO_WITH_IDS:-VivekMakwana24@48508009/looprun@1444659648}"

TRUST="$(mktemp)"
cat > "$TRUST" <<JSON
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {"Federated": "${PROVIDER_ARN}"},
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": [
            "repo:${REPO}:environment:${ENV_NAME}",
            "repo:${REPO_WITH_IDS}:environment:${ENV_NAME}"
          ]
        }
      }
    }
  ]
}
JSON

if aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  echo "Role $ROLE exists; updating its trust policy"
  aws iam update-assume-role-policy --role-name "$ROLE" --policy-document "file://$TRUST"
else
  echo "Creating role $ROLE"
  aws iam create-role --role-name "$ROLE" --max-session-duration 3600 \
    --description "GitHub Actions of ${REPO} (environment ${ENV_NAME}): Lightsail only" \
    --assume-role-policy-document "file://$TRUST" >/dev/null
fi

if [ -f "$HERE/lightsail-only-policy.json" ]; then
  POLICY="$HERE/lightsail-only-policy.json"
else
  POLICY="$(mktemp)"
  printf '%s\n' '{"Version":"2012-10-17","Statement":[{"Sid":"LightsailOnly","Effect":"Allow","Action":"lightsail:*","Resource":"*"}]}' > "$POLICY"
fi
aws iam put-role-policy --role-name "$ROLE" --policy-name lightsail-only --policy-document "file://$POLICY"
rm -f "$TRUST"

echo
echo "Done. Role ARN (not a secret, send it to Claude):"
aws iam get-role --role-name "$ROLE" --query Role.Arn --output text
