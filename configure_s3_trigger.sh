#!/bin/bash
# Wires the S3 -> Lambda ObjectCreated notification manually, bypassing SAM's
# `Events: Type: S3` shorthand (see the comment in template.yaml for why).
# Run this once after `samlocal deploy` succeeds - and again after any deploy
# that recreates the bucket (e.g. after a fresh `docker compose up -d`, since
# LocalStack's Hobby tier has no persistence and a container restart wipes
# everything, so the whole stack - and this wiring - needs to come back).
set -e

export AWS_ACCESS_KEY_ID=test
export AWS_SECRET_ACCESS_KEY=test
export AWS_DEFAULT_REGION=us-east-1
ENDPOINT=http://localhost:4566
STACK_NAME=instagram-image-service
BUCKET=instagram-images-local

echo "=== Fetching UpdateImageStatusFunction ARN from stack outputs ==="
FUNCTION_ARN=$(aws --endpoint-url=$ENDPOINT cloudformation describe-stacks \
  --stack-name "$STACK_NAME" \
  --query "Stacks[0].Outputs[?OutputKey=='UpdateImageStatusFunctionArn'].OutputValue" \
  --output text)

if [ -z "$FUNCTION_ARN" ] || [ "$FUNCTION_ARN" == "None" ]; then
  echo "Could not find the function ARN in stack outputs. Is the stack deployed? (samlocal deploy)"
  exit 1
fi
echo "Function ARN: $FUNCTION_ARN"

echo ""
echo "=== Wiring S3 ObjectCreated notification -> Lambda ==="
aws --endpoint-url=$ENDPOINT s3api put-bucket-notification-configuration \
  --bucket "$BUCKET" \
  --notification-configuration '{
    "LambdaFunctionConfigurations": [
      {
        "LambdaFunctionArn": "'"$FUNCTION_ARN"'",
        "Events": ["s3:ObjectCreated:*"],
        "Filter": {
          "Key": {
            "FilterRules": [
              {"Name": "prefix", "Value": "images/"}
            ]
          }
        }
      }
    ]
  }'

echo ""
echo "=== Verifying ==="
aws --endpoint-url=$ENDPOINT s3api get-bucket-notification-configuration --bucket "$BUCKET"

echo ""
echo "Done. Upload an image and PUT the bytes to S3 - its DynamoDB status should"
echo "flip from 'pending' to 'active' within a second or two."
