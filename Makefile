.PHONY: up down deploy destroy port-forward-grafana port-forward-prometheus smoke-test chaos

# Spin up the whole stack: kind cluster, ingress-nginx, Postgres, Redis,
# Prometheus/Grafana/Loki, metrics-server.
up:
	cd terraform && terraform init && terraform apply -auto-approve
	@echo "Cluster is up. Run 'make deploy' next."

# Apply the three microservices on top of the infra `up` created.
deploy:
	kubectl apply -f services/api-gateway/k8s/
	kubectl apply -f services/user-service/k8s/
	kubectl apply -f services/payment-service/k8s/
	kubectl rollout status deployment/api-gateway -n production --timeout=120s
	kubectl rollout status deployment/user-service -n production --timeout=120s
	kubectl rollout status deployment/payment-service -n production --timeout=120s
	@echo "Deployed. App reachable at http://localhost:8080"

smoke-test:
	./scripts/smoke_test.sh

chaos:
	python3 chaos/chaos_runner.py --namespace sre-tools

port-forward-grafana:
	kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80

port-forward-prometheus:
	kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090:9090

# Tear everything down (deletes the kind cluster via Terraform).
down:
	cd terraform && terraform destroy -auto-approve
