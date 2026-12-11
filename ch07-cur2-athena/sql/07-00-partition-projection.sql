-- Chapter 7, Lab 7.1, step 4 (manual path): after creating the table from the AWS-delivered
-- <export-name>-create-table.sql, enable partition projection so new billing periods are
-- queryable without crawlers or ALTER TABLE ADD PARTITION.
-- Replace <database>, <table>, <bucket>, <export-name>. Status: [UNTESTED].
ALTER TABLE <database>.<table> SET TBLPROPERTIES (
  'projection.enabled'                          = 'true',
  'projection.billing_period.type'              = 'date',
  'projection.billing_period.format'            = 'yyyy-MM',
  'projection.billing_period.range'             = '2026-01,NOW',
  'projection.billing_period.interval'          = '1',
  'projection.billing_period.interval.unit'     = 'MONTHS',
  'storage.location.template'                   = 's3://<bucket>/cur2/<export-name>/data/BILLING_PERIOD=${billing_period}/'
);
