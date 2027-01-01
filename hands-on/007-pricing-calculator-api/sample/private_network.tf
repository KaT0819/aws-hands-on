# 上限を超える変更の例: NAT ゲートウェイと RDS。どちらも、使わなくても時間で料金がかかる。
# add_nat_and_rds が true のときだけ、計画に入る。このハンズオンでは、計画を作るだけで、リソースは作らない。

locals {
  # 変数が false のときは、このファイルのリソースを 0 個にする。
  network_count = var.add_nat_and_rds ? 1 : 0
  # アベイラビリティーゾーンの一覧を AWS に問い合わせると認証情報が必要になるため、名前を直接書く。
  private_zones = var.add_nat_and_rds ? { a = "${var.region}a", b = "${var.region}b" } : {}
}

# VPC とサブネット、経路表に料金はかからない。
resource "aws_vpc" "main" {
  count      = local.network_count
  cidr_block = "10.0.0.0/16"
}

# インターネットへの出口。NAT ゲートウェイが使う。
resource "aws_internet_gateway" "main" {
  count  = local.network_count
  vpc_id = aws_vpc.main[0].id
}

# NAT ゲートウェイを置く、パブリックサブネット。
resource "aws_subnet" "public" {
  count             = local.network_count
  vpc_id            = aws_vpc.main[0].id
  cidr_block        = "10.0.0.0/24"
  availability_zone = "${var.region}a"
}

# RDS を置く、プライベートサブネット。RDS のサブネットグループには、2 つ以上のゾーンが必要。
resource "aws_subnet" "private" {
  for_each          = local.private_zones
  vpc_id            = aws_vpc.main[0].id
  cidr_block        = each.key == "a" ? "10.0.10.0/24" : "10.0.11.0/24"
  availability_zone = each.value
}

# パブリックサブネットの経路表。インターネットゲートウェイに向ける。
resource "aws_route_table" "public" {
  count  = local.network_count
  vpc_id = aws_vpc.main[0].id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main[0].id
  }
}

resource "aws_route_table_association" "public" {
  count          = local.network_count
  subnet_id      = aws_subnet.public[0].id
  route_table_id = aws_route_table.public[0].id
}

# NAT ゲートウェイに付けるパブリック IPv4 アドレス。アドレスにも、時間で料金がかかる。
resource "aws_eip" "nat" {
  count  = local.network_count
  domain = "vpc"
}

# NAT ゲートウェイ。置いている時間と、処理したデータ量の両方に料金がかかる。
resource "aws_nat_gateway" "main" {
  count         = local.network_count
  allocation_id = aws_eip.nat[0].id
  subnet_id     = aws_subnet.public[0].id

  # インターネットゲートウェイができてから作る。
  depends_on = [aws_internet_gateway.main]
}

# プライベートサブネットの経路表。外向きの通信を NAT ゲートウェイに向ける。
resource "aws_route_table" "private" {
  count  = local.network_count
  vpc_id = aws_vpc.main[0].id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.main[0].id
  }
}

resource "aws_route_table_association" "private" {
  for_each       = aws_subnet.private
  subnet_id      = each.value.id
  route_table_id = aws_route_table.private[0].id
}

# RDS を置くサブネットの組。
resource "aws_db_subnet_group" "main" {
  count      = local.network_count
  name       = "${var.name_prefix}-db"
  subnet_ids = [for subnet in aws_subnet.private : subnet.id]
}

# RDS への接続を、VPC の中からの PostgreSQL だけに絞る。
resource "aws_security_group" "db" {
  count       = local.network_count
  name        = "${var.name_prefix}-db"
  description = "PostgreSQL from the VPC"
  vpc_id      = aws_vpc.main[0].id
}

resource "aws_vpc_security_group_ingress_rule" "db" {
  count             = local.network_count
  security_group_id = aws_security_group.db[0].id
  cidr_ipv4         = aws_vpc.main[0].cidr_block
  ip_protocol       = "tcp"
  from_port         = 5432
  to_port           = 5432
}

# RDS for PostgreSQL。インスタンスの時間と、確保したストレージの両方に料金がかかる。
resource "aws_db_instance" "main" {
  count          = local.network_count
  identifier     = "${var.name_prefix}-db"
  engine         = "postgres"
  engine_version = "18"
  # 標準サポートが終わった版を使い続けたときに、延長サポートの料金がかからないようにする。書かなければ有効になる。
  engine_lifecycle_support = "open-source-rds-extended-support-disabled"
  instance_class           = "db.t4g.micro"
  multi_az                 = false
  storage_type             = "gp3"
  allocated_storage        = 20
  storage_encrypted        = true
  db_subnet_group_name     = aws_db_subnet_group.main[0].name
  vpc_security_group_ids   = [aws_security_group.db[0].id]
  publicly_accessible      = false

  # パスワードをコードと状態ファイルに書かず、Secrets Manager に作らせる。シークレット 1 個分の料金が足される。
  username                    = "app"
  manage_master_user_password = true

  # 自動バックアップ。DB のストレージと同じ量までは、追加の料金がかからない。
  backup_retention_period = 7
  skip_final_snapshot     = true
}
