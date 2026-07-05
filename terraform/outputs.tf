output "cluster_name" {
  value = kind_cluster.this.name
}

output "kubeconfig_path" {
  value       = kind_cluster.this.kubeconfig_path
  description = "Run: export KUBECONFIG=$(terraform output -raw kubeconfig_path)"
}

output "cluster_endpoint" {
  value = kind_cluster.this.endpoint
}

output "ingress_url" {
  description = "api-gateway is reachable here once its Ingress is applied"
  value       = "http://localhost:8080"
}

output "grafana_port_forward" {
  description = "Run this to reach Grafana, then open http://localhost:3000 (admin/admin)"
  value       = "kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80"
}

output "prometheus_port_forward" {
  value = "kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090:9090"
}
