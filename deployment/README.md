# Kubernetes and cloud readiness (not deployed)

The [Kustomize template](kubernetes/kustomization.yaml) is a reviewable backend
readiness example, not a complete installed cluster. Render locally with
`kubectl kustomize deployment/kubernetes` from the repository root. No apply,
cluster creation, image build, cloud provisioning or billing is part of this work.

The template specifies one backend replica, bounded CPU/RAM, a non-root read-only
container, dropped capabilities, no service-account token, internal ClusterIP,
readiness/liveness probes and scoped ingress/egress. It uses a deliberately local
image name and `imagePullPolicy: Never`. Model generation is disabled. There is
no Docker socket mount, hostPath, public load balancer or Kubernetes action client.

Before any separately authorized deployment:

- Supply a reviewed backend image by digest and matching dependencies. Do not
  reuse the development Vite server as a public production frontend.
- Provision isolated PostgreSQL and Prometheus services in the target namespace
  with matching network-policy labels and persistent storage/backups. This
  template does not move or reuse the existing Docker/PostgreSQL volumes.
- Supply `aiops-runtime` secret keys `database-url` and `jwt-secret` through an
  approved secret manager; do not commit real values. Configure CORS and TLS for
  the intended frontend origin. No secrets are supplied by this repository.
- Run reviewed Alembic migrations as a separate explicitly approved step before
  starting the backend. The Deployment overrides the image migration-on-start
  command to avoid every replica attempting migrations.
- Verify network policy enforcement with the cluster CNI and DNS labels. Pod
  security and policies are not proof of isolation until tested in that cluster.
- Container monitoring is currently scoped to the local Compose project and
  five services. Kubernetes telemetry requires a separate adapter/identity model;
  this template does not claim the Docker collector monitors Kubernetes pods.
- Review capacity for an 8 GB laptop: keep this optional cluster off during the
  normal Compose demonstration. Resource limits here are initial bounds, not
  measured production sizing or an availability guarantee.

Cloud readiness requires identity/least privilege, private networking, TLS,
secret rotation, backups/restore drills, image scanning, quotas and cost review.
No Terraform provider credentials or paid resources are included. GCP remains
deferred. A local render is not a Kubernetes admission or runtime validation.

References: [Pod Security Standards](https://kubernetes.io/docs/concepts/security/pod-security-standards/)
and [Network Policies](https://kubernetes.io/docs/concepts/services-networking/network-policies/).
