-- Chapter 12, Query 12.0a: Athena table over Bedrock model invocation logs in S3.
-- Status: [UNTESTED] on Athena. Field names follow the Amazon Bedrock User Guide "Log entry format"
-- (retrieved 2026-12-10). The cache token fields input.cacheReadInputTokenCount and
-- input.cacheWriteInputTokenCount are not in that table; they are taken from publicly documented
-- third-party schemas. Confirm them in one of your own records before relying on them.
-- S3 layout: s3://<bucket>/<prefix>/AWSLogs/<account>/BedrockModelInvocationLogs/...
-- Check the key layout below that prefix with `aws s3 ls --recursive` and adjust LOCATION and the
-- projection template. Records are gzipped JSON, a batch of records per object.
CREATE EXTERNAL TABLE IF NOT EXISTS ${log_db}.bedrock_invocation_logs (
  schemaType      string,
  schemaVersion   string,
  `timestamp`     string,
  accountId       string,
  region          string,
  requestId       string,
  operation       string,
  modelId         string,
  errorCode       string,
  identity        struct<arn:string>,
  requestMetadata map<string,string>,
  input           struct<inputContentType:string, inputTokenCount:bigint,
                         cacheReadInputTokenCount:bigint, cacheWriteInputTokenCount:bigint>,
  output          struct<outputContentType:string, outputTokenCount:bigint>
)
PARTITIONED BY (dt string)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
WITH SERDEPROPERTIES ('ignore.malformed.json' = 'true')
LOCATION 's3://${log_bucket}/${log_prefix}/AWSLogs/${account_id}/BedrockModelInvocationLogs/us-east-1/'
TBLPROPERTIES (
  'projection.enabled'          = 'true',
  'projection.dt.type'          = 'date',
  'projection.dt.format'        = 'yyyy/MM/dd',
  'projection.dt.range'         = '2026/01/01,NOW',
  'projection.dt.interval'      = '1',
  'projection.dt.interval.unit' = 'DAYS',
  'storage.location.template'   = 's3://${log_bucket}/${log_prefix}/AWSLogs/${account_id}/BedrockModelInvocationLogs/us-east-1/${dt}/'
);
