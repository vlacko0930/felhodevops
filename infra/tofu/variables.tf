variable "kubeconfig_path" {
  description = "Path to kubeconfig (local kind/minikube)."
  type        = string
  default     = "~/.kube/config"
}

variable "kube_context" {
  description = "Kubernetes context name. Null uses current context."
  type        = string
  default     = null
}

variable "environment" {
  description = "Environment name (dev/prod)."
  type        = string
}

variable "namespace_name" {
  description = "Namespace to create/manage."
  type        = string
}

variable "labels" {
  description = "Extra labels."
  type        = map(string)
  default     = {}
}

variable "quota_cpu_requests" {
  description = "Total CPU requests quota."
  type        = string
  default     = "1"
}

variable "quota_cpu_limits" {
  description = "Total CPU limits quota."
  type        = string
  default     = "2"
}

variable "quota_memory_requests" {
  description = "Total memory requests quota."
  type        = string
  default     = "1Gi"
}

variable "quota_memory_limits" {
  description = "Total memory limits quota."
  type        = string
  default     = "2Gi"
}

variable "quota_pods" {
  description = "Max pods in namespace."
  type        = string
  default     = "10"
}
