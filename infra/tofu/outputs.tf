output "namespace" {
  description = "Managed namespace name."
  value       = kubernetes_namespace_v1.this.metadata[0].name
}

output "resource_quota" {
  description = "Resource quota name."
  value       = kubernetes_resource_quota_v1.this.metadata[0].name
}
