# A VPC without routes: no internet or NAT gateway, no endpoint, no DNS, no rule in the security group.
# Only the function that runs untrusted code is attached to it. The default route table and the default
# security group of the VPC are not managed; nothing uses them.
resource "aws_vpc" "sandbox" {
  cidr_block           = "10.52.0.0/24"
  enable_dns_support   = false
  enable_dns_hostnames = false
  tags                 = { Name = local.sandbox_name }
}

resource "aws_subnet" "sandbox" {
  vpc_id                  = aws_vpc.sandbox.id
  cidr_block              = "10.52.0.0/26"
  map_public_ip_on_launch = false
  tags                    = { Name = local.sandbox_name }
}

resource "aws_security_group" "sandbox" {
  name        = local.sandbox_name
  description = "No rule in either direction"
  vpc_id      = aws_vpc.sandbox.id
  tags        = { Name = local.sandbox_name }

  # Written out: a rule added by hand then shows as a change, and the tests can check it.
  ingress = []
  egress  = []
}
