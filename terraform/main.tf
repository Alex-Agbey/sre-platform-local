terraform {
  required_version = ">= 1.6.0"

  required_providers {
    kind = {
      source  = "tehcyx/kind"
      version = "~> 0.6"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.29"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 2.13"
    }
  }

  # Local state is fine for a local/portfolio project — no S3 backend needed.
  # If you want remote state anyway, swap in a `backend "s3" {}` or
  # Terraform Cloud block here; nothing else in this file has to change.
}

# ---------------------------------------------------------------------------
# Local Kubernetes cluster (kind = Kubernetes IN Docker)
# 1 control-plane + N worker nodes, mirroring the original 3-node layout.
# ---------------------------------------------------------------------------
resource "kind_cluster" "this" {
  name           = var.cluster_name
  wait_for_ready = true

  kind_config {
    kind        = "Cluster"
    api_version = "kind.x-k8s.io/v1alpha4"

    node {
      role  = "control-plane"
      image = var.kubernetes_version

      kubeadm_config_patches = [
        "kind: InitConfiguration\nnodeRegistration:\n  kubeletExtraArgs:\n    node-labels: \"ingress-ready=true\"\n"
      ]

      extra_port_mappings {
        container_port = 80
        host_port       = 8080
      }
      extra_port_mappings {
        container_port = 443
        host_port       = 8443
      }
    }

    dynamic "node" {
      for_each = range(var.worker_node_count)
      content {
        role  = "worker"
        image = var.kubernetes_version
      }
    }
  }
}

provider "kubernetes" {
  host                   = kind_cluster.this.endpoint
  client_certificate     = kind_cluster.this.client_certificate
  client_key             = kind_cluster.this.client_key
  cluster_ca_certificate = kind_cluster.this.cluster_ca_certificate
}

provider "helm" {
  kubernetes {
    host                   = kind_cluster.this.endpoint
    client_certificate     = kind_cluster.this.client_certificate
    client_key             = kind_cluster.this.client_key
    cluster_ca_certificate = kind_cluster.this.cluster_ca_certificate
  }
}

resource "kubernetes_namespace" "production" {
  metadata { name = "production" }
  depends_on = [kind_cluster.this]
}

resource "kubernetes_namespace" "monitoring" {
  metadata { name = "monitoring" }
  depends_on = [kind_cluster.this]
}

resource "kubernetes_namespace" "sre_tools" {
  metadata { name = "sre-tools" }
  depends_on = [kind_cluster.this]
}

# ---------------------------------------------------------------------------
# Ingress: NGINX Ingress Controller (replaces AWS ALB Ingress Controller)
# ---------------------------------------------------------------------------
resource "helm_release" "ingress_nginx" {
  name             = "ingress-nginx"
  repository       = "https://kubernetes.github.io/ingress-nginx"
  chart            = "ingress-nginx"
  version          = "4.11.1"
  namespace        = "ingress-nginx"
  create_namespace = true

  values = [
    yamlencode({
      controller = {
        nodeSelector = { "ingress-ready" = "true" }
        tolerations = [
          { key = "node-role.kubernetes.io/control-plane", operator = "Equal", effect = "NoSchedule" }
        ]
        service = { type = "NodePort" }
        hostPort = { enabled = true }
      }
    })
  ]

  depends_on = [kind_cluster.this]
}

# ---------------------------------------------------------------------------
# Postgres (replaces AWS RDS) — Bitnami chart, single primary, PVC-backed
# ---------------------------------------------------------------------------
resource "helm_release" "postgresql" {
  name       = "postgresql"
  repository = "https://charts.bitnami.com/bitnami"
  chart      = "postgresql"
  version    = "15.5.20"
  namespace  = kubernetes_namespace.production.metadata[0].name

  values = [
    yamlencode({
      auth = {
        username = "userservice_app"
        password = var.postgres_password
        database = "userservice"
      }
      primary = {
        persistence = { size = "1Gi" }
        resources = {
          requests = { cpu = "100m", memory = "256Mi" }
          limits   = { cpu = "500m", memory = "512Mi" }
        }
      }
    })
  ]
}

# ---------------------------------------------------------------------------
# Redis (replaces AWS ElastiCache) — Bitnami chart, standalone mode
# ---------------------------------------------------------------------------
resource "helm_release" "metrics_server" {
  name       = "metrics-server"
  repository = "https://kubernetes-sigs.github.io/metrics-server/"
  chart      = "metrics-server"
  version    = "3.12.1"
  namespace  = "kube-system"

  set {
    name  = "args[0]"
    value = "--kubelet-insecure-tls"
  }

  depends_on = [kind_cluster.this]
}

resource "helm_release" "redis" {
  name       = "redis"
  repository = "https://charts.bitnami.com/bitnami"
  chart      = "redis"
  version    = "19.6.4"
  namespace  = kubernetes_namespace.production.metadata[0].name

  values = [
    yamlencode({
      architecture = "standalone"
      auth         = { enabled = false } # local/dev only — enable auth for anything beyond a portfolio demo
      master = {
        persistence = { size = "1Gi" }
        resources = {
          requests = { cpu = "50m", memory = "128Mi" }
          limits   = { cpu = "250m", memory = "256Mi" }
        }
      }
    })
  ]
}
