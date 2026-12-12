# Ansible

Idempotent host configuration for the order platform (Debian/Ubuntu).
Only `ansible.builtin` modules are used; no Galaxy collections required.

| Role        | Hosts       | What it does |
|-------------|-------------|--------------|
| `common`    | all         | Base packages, deploy user + SSH key, sudoers, sshd hardening (no root/password login), sysctl hardening, fail2ban, unattended security upgrades |
| `docker`    | `app_hosts` | Docker CE from the official apt repo, hardened `daemon.json` (log rotation, live-restore, no-new-privileges), compose/buildx plugins |
| `k8s_tools` | `k8s_admin` | kubectl (pkgs.k8s.io, version-pinned minor), Helm (official apt repo), kustomize (upstream tarball, version-checked) |

```bash
cp inventory/hosts.example.yml inventory/hosts.yml   # real hosts, git-ignored
# set deploy_ssh_public_key in inventory/group_vars/all.yml FIRST:
# the common role disables SSH password authentication.
ansible-playbook playbooks/site.yml --check --diff   # dry run
ansible-playbook playbooks/site.yml
ansible-lint                                          # lint (CI)
```

Secrets never live here: use Ansible Vault or an external secret store.
The example inventory uses RFC 5737 documentation addresses only.
