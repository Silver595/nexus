ui = false
api_addr = "https://vault:8200"
cluster_addr = "https://vault:8201"
log_level = "warn"

storage "raft" {
  path = "/bao/file"
  node_id = "nexus"
}

listener "tcp" {
  address = "0.0.0.0:8200"
  cluster_address = "0.0.0.0:8201"
  tls_cert_file = "/etc/bao-tls/cert.pem"
  tls_key_file = "/etc/bao-tls/key.pem"
}

audit "file" "nexus" {
  description = "HMAC-redacted credential vault audit"
  options {
    file_path = "/bao/file/audit.jsonl"
    mode = "0600"
  }
}
