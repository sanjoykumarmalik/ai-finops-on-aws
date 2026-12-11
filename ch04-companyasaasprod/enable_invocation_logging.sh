#!/usr/bin/env bash
# Chapter 4, Lab 4.1, step 2: turn on Bedrock model invocation logging for the Region.
# Status: [UNTESTED]. Shape follows PutModelInvocationLoggingConfiguration in the
# Amazon Bedrock API Reference. Logging is a per-Region, per-account setting:
# this REPLACES any existing configuration in us-east-1. Check first:
#   aws bedrock get-model-invocation-logging-configuration --region us-east-1
set -euo pipefail
REGION=${REGION:-us-east-1}
STACK=${STACK:-companyasaasprod-ch04}
out() { aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
          --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
BUCKET=$(out InvocationLogBucketName)
LOG_GROUP=$(out InvocationLogGroupName)
ROLE=$(out BedrockLoggingRoleArn)

# The Bedrock user guide says logging covers the modalities you select. For text
# models, select Text (textDataDeliveryEnabled=true) or you may get no records at
# all for those calls. Records then include prompts and completions, so the
# destinations must be access-restricted, encrypted and short-retention (Chapter 52).
# Verify the behavior with TEXT_DELIVERY=false in a sandbox before relying on it.
TEXT=${TEXT_DELIVERY:-true}

aws bedrock put-model-invocation-logging-configuration --region "$REGION" --logging-config "{
  \"cloudWatchConfig\": {\"logGroupName\": \"$LOG_GROUP\", \"roleArn\": \"$ROLE\"},
  \"s3Config\": {\"bucketName\": \"$BUCKET\", \"keyPrefix\": \"bedrock\"},
  \"textDataDeliveryEnabled\": $TEXT,
  \"imageDataDeliveryEnabled\": false,
  \"embeddingDataDeliveryEnabled\": false
}"
aws bedrock get-model-invocation-logging-configuration --region "$REGION"
