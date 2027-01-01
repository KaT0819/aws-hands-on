# 見積もりの対応表（cost_gate/mapping.py）にないリソースの例。シャード 1 個でも、時間で料金がかかる。
# add_kinesis が true のときだけ、計画に入る。このハンズオンでは、計画を作るだけで、リソースは作らない。
resource "aws_kinesis_stream" "events" {
  count       = var.add_kinesis ? 1 : 0
  name        = "${var.name_prefix}-events"
  shard_count = 1

  stream_mode_details {
    stream_mode = "PROVISIONED"
  }
}
