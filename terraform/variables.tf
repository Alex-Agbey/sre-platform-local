variable "cluster_name" {
  description = "Name of the local kind cluster"
  type        = string
  default     = "sre-platform"
}

variable "kubernetes_version" {
  description = "Node image tag for kind (maps to a Kubernetes minor version)"
  type        = string
  default     = "kindest/node:v1.30.0"
}

variable "worker_node_count" {
  description = "Number of worker nodes (in addition to the control-plane node)"
  type        = number
  default     = 2
}

variable "image_registry" {
  description = "Container registry the services are pushed to"
  type        = string
  default     = "ghcr.io/alex-agbey"
}

variable "postgres_password" {
  description = "Password for the in-cluster Postgres instance (pass via TF_VAR_postgres_password)"
  type        = string
  sensitive   = true
  default     = "changeme-local-dev-only"
}
