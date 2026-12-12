#!/usr/bin/env python3
"""Inject Terraform outputs into the prod GitOps overlays.

The prod overlays ship with unmistakable placeholders
(``REPLACE-ME-...`` / account ``111122223333``) because the real values
only exist after ``terraform apply`` in a real AWS account -- this repo
never commits a fabricated ARN. Promotion is therefore a step, not a
hand edit:

    cp terraform/prod.tfvars.example terraform/prod.tfvars  # review it
    terraform -chdir=terraform apply -var-file=prod.tfvars
    terraform -chdir=terraform output -json > /tmp/tf-outputs.json
    python scripts/inject_terraform_outputs.py --outputs /tmp/tf-outputs.json
    python scripts/inject_terraform_outputs.py --check   # promotion gate
    git commit -am "Promote prod overlays to provisioned AWS resources"

The variable defaults are dev (``environment = "dev"``,
``app_namespace = "orders-dev"``), so a bare ``terraform apply`` would
provision dev resources whose ARNs must never land in the prod
overlays. The injector therefore refuses outputs whose ``environment``
is not ``prod`` or whose ``app_namespace`` is not ``orders-prod``.

``--check`` is the promotion gate: it exits 2 while any placeholder
survives in the prod / prod-secrets overlays (exit 1 is reserved for
execution errors, so CI can tell a legitimate gate failure from a
broken script). It is run
before committing a promotion (and in CI against an injected fixture,
proving the gate works) -- it is deliberately NOT a blocking check on
every push to main, because main legitimately carries placeholders
until an environment is provisioned.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

PLACEHOLDER_PATTERNS = ("REPLACE-ME", "111122223333", "CHANGE-ME")

# output name -> (files it is injected into, placeholder/value regex)
# Each substitution replaces whatever value is currently there, so the
# script is idempotent and re-running it after a re-provision updates
# the overlays instead of stacking edits.
INJECTIONS: dict[str, list[tuple[str, str]]] = {
    "rds_master_secret_arn": [
        (
            "k8s/overlays/prod-secrets/externalsecret.yaml",
            r"(key:\s*)\S+(\s*\n\s*property:\s*(?:username|password|host|port|dbname))",
        ),
    ],
    "app_config_secret_name": [
        (
            "k8s/overlays/prod-secrets/externalsecret.yaml",
            r"(key:\s*)\S+(\s*\n\s*property:\s*(?:REDIS_URL|SECRET_KEY))",
        ),
    ],
    "app_iam_role_arn": [
        (
            "k8s/overlays/prod-secrets/serviceaccount.yaml",
            r"(eks\.amazonaws\.com/role-arn:\s*)\S+",
        ),
    ],
    "artifacts_bucket": [
        (
            "k8s/overlays/prod/patches/configmap.yaml",
            r"(S3_ARTIFACTS_BUCKET:\s*)\S+",
        ),
    ],
    "aws_region": [
        (
            "k8s/overlays/prod/patches/configmap.yaml",
            r"(AWS_REGION:\s*)\S+",
        ),
        (
            "k8s/overlays/prod-secrets/secretstore.yaml",
            r"(region:\s*)\S+",
        ),
    ],
}

CHECKED_PATHS = (
    "k8s/overlays/prod",
    "k8s/overlays/prod-secrets",
)


class InjectionError(RuntimeError):
    """Execution error -- exit 1. Placeholders use exit 2 (see main)."""


# The overlays this script writes are production. Refusing non-prod
# outputs here is what stops a bare `terraform apply` (dev defaults)
# from injecting dev ARNs into prod.
REQUIRED_ENVIRONMENT = {"environment": "prod", "app_namespace": "orders-prod"}


def load_outputs(path: Path | None, terraform_dir: Path) -> dict[str, str]:
    if path is not None:
        try:
            raw = path.read_text()
        except OSError as exc:
            # Clean execution error, preserving the real errno/message:
            # main() prefixes it with "error: ", exit 1, no traceback.
            raise InjectionError(f"[Errno {exc.errno}] {exc.strerror}: '{path}'") from exc
    else:
        proc = subprocess.run(
            ["terraform", f"-chdir={terraform_dir}", "output", "-json"],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise InjectionError(
                f"terraform output failed: {proc.stderr.strip() or proc.stdout.strip()}"
            )
        raw = proc.stdout
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InjectionError(f"outputs are not valid JSON: {exc}") from exc
    values: dict[str, str] = {}
    for name, entry in parsed.items():
        # `terraform output -json` wraps values; accept bare values too
        # so fixtures stay terse.
        value = entry.get("value") if isinstance(entry, dict) else entry
        if value is not None:
            values[name] = str(value)
    return values


def inject(root: Path, values: dict[str, str]) -> list[str]:
    for name, expected in REQUIRED_ENVIRONMENT.items():
        actual = values.get(name)
        if actual != expected:
            raise InjectionError(
                f"refusing to inject into prod overlays: output {name} is "
                f"{actual!r}, expected {expected!r} -- apply with "
                "-var-file=prod.tfvars (environment=prod, "
                "app_namespace=orders-prod), not the dev defaults"
            )
    missing = [name for name in INJECTIONS if not values.get(name)]
    if missing:
        raise InjectionError(
            "missing required Terraform outputs: "
            + ", ".join(sorted(missing))
            + " (run terraform apply first, then pass `terraform output -json`)"
        )
    for name, value in values.items():
        if any(p in value for p in PLACEHOLDER_PATTERNS):
            raise InjectionError(f"output {name} still contains a placeholder: {value}")
    changed: list[str] = []
    for name, targets in INJECTIONS.items():
        for rel, pattern in targets:
            file = root / rel
            if not file.exists():
                raise InjectionError(f"target file not found: {rel}")
            text = file.read_text()

            def _repl(m: re.Match[str], value: str = values[name]) -> str:
                tail = m.group(2) if m.lastindex and m.lastindex >= 2 else ""
                return f"{m.group(1)}{value}{tail or ''}"

            new, count = re.subn(pattern, _repl, text)
            if count == 0:
                raise InjectionError(f"no injection point for {name} in {rel}")
            if new != text:
                file.write_text(new)
                changed.append(f"{rel} <- {name} ({count} field(s))")
    return changed


def find_placeholders(root: Path) -> list[str]:
    hits: list[str] = []
    for rel in CHECKED_PATHS:
        base = root / rel
        for file in sorted(base.rglob("*.yaml")):
            for lineno, line in enumerate(file.read_text().splitlines(), 1):
                if any(p in line for p in PLACEHOLDER_PATTERNS):
                    hits.append(f"{file.relative_to(root)}:{lineno}: {line.strip()}")
    return hits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument(
        "--outputs",
        type=Path,
        help="file with `terraform output -json` (default: run terraform)",
    )
    parser.add_argument("--terraform-dir", type=Path, default=None)
    parser.add_argument(
        "--check",
        action="store_true",
        help="promotion gate: fail if placeholders remain in prod overlays",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        if args.check:
            hits = find_placeholders(root)
            if hits:
                print("promotion gate: placeholders still present:", file=sys.stderr)
                for hit in hits:
                    print(f"  {hit}", file=sys.stderr)
                print(
                    "run scripts/inject_terraform_outputs.py with real "
                    "Terraform outputs before promoting",
                    file=sys.stderr,
                )
                return 2
            print("promotion gate: no placeholders in prod overlays")
            return 0
        terraform_dir = args.terraform_dir or root / "terraform"
        values = load_outputs(args.outputs, terraform_dir)
        for line in inject(root, values):
            print(f"injected {line}")
        hits = find_placeholders(root)
        if hits:
            print("placeholders remain after injection:", file=sys.stderr)
            for hit in hits:
                print(f"  {hit}", file=sys.stderr)
            return 2
        print("prod overlays now carry the provisioned values; commit them to promote")
        return 0
    except InjectionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: [Errno {exc.errno}] {exc.strerror}: '{exc.filename}'", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
