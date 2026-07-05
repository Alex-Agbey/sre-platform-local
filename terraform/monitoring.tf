# ---------------------------------------------------------------------------
# Prometheus + Grafana (kube-prometheus-stack) via Helm — identical to the
# AWS version, just scoped down resource requests to fit a laptop-sized kind cluster.
# ---------------------------------------------------------------------------
resource "helm_release" "kube_prometheus_stack" {
  name       = "kube-prometheus-stack"
  repository = "https://prometheus-community.github.io/helm-charts"
  chart      = "kube-prometheus-stack"
  version    = "58.2.1"
  namespace  = kubernetes_namespace.monitoring.metadata[0].name

  values = [
    yamlencode({
      grafana = {
        adminPassword = "admin"   # local/dev only — change before exposing this anywhere
        persistence   = { enabled = false }
      }
      prometheus = {
        prometheusSpec = {
          retention = "3d"
          resources = {
            requests = { cpu = "100m", memory = "256Mi" }
            limits   = { cpu = "500m", memory = "1Gi" }
          }
          additionalScrapeConfigs = [
            {
              job_name = "microservices"
              kubernetes_sd_configs = [{
                role = "pod"
                namespaces = { names = ["production"] }
              }]
              relabel_configs = [
                {
                  source_labels = ["__meta_kubernetes_pod_annotation_prometheus_io_scrape"]
                  action        = "keep"
                  regex         = "true"
                }
              ]
            }
          ]
          ruleSelectorNilUsesHelmValues = false
        }
      }
      alertmanager = {
        alertmanagerSpec = { resources = { requests = { cpu = "50m", memory = "64Mi" } } }
      }
    })
  ]

  depends_on = [kind_cluster.this]
}

# ---------------------------------------------------------------------------
# Loki stack for log aggregation
# ---------------------------------------------------------------------------
resource "helm_release" "loki_stack" {
  name       = "loki"
  repository = "https://grafana.github.io/helm-charts"
  chart      = "loki-stack"
  version    = "2.10.2"
  namespace  = kubernetes_namespace.monitoring.metadata[0].name

  values = [
    yamlencode({
      grafana  = { enabled = false } # already deployed via kube-prometheus-stack
      promtail = { enabled = true }
      loki = {
        persistence = { enabled = false } # ephemeral is fine for a local/CI demo cluster
      }
    })
  ]

  depends_on = [helm_release.kube_prometheus_stack]
}

# ---------------------------------------------------------------------------
# Apply SLO recording/alert rules as a PrometheusRule CRD
# ---------------------------------------------------------------------------
resource "kubernetes_manifest" "slo_rules" {
  manifest   = yamldecode(file("${path.module}/../slo/slo-definitions.yaml"))
  depends_on = [helm_release.kube_prometheus_stack]
}

resource "kubernetes_manifest" "burn_rate_alerts" {
  manifest   = yamldecode(file("${path.module}/../slo/alert_rules.yml"))
  depends_on = [helm_release.kube_prometheus_stack]
}
