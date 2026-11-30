# Copyright 2026 Saoussen Chaabnia
# Modifications Copyright 2026 Animesh
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

#!/usr/bin/env python3
"""
Deploy all 5 specialist agents to Cloud Run and collect their URLs
Supports parallel deployment for faster execution
"""

import asyncio
import os
import sys
from pathlib import Path

# Import env_utils from same directory
sys.path.insert(0, str(Path(__file__).parent))
import env_utils

# --dry-run prints the gcloud commands (pipe through scripts/mask_output.py) without running them.
DRY_RUN = "--dry-run" in sys.argv

# Each service runs as its own service account (least privilege), requires IAM auth,
# and is invoked only by the orchestrator's service account.
SA_PREFIX = "cs-"
ORCHESTRATOR_SA_ID = "cs-creative-director"
# Cloud Build runs source deploys as this account (the default compute account has no
# build permissions in newer projects: "does not have storage.objects.get").
BUILDER_SA_ID = "cs-builder"
BUILDER_ROLES = ["roles/cloudbuild.builds.builder"]
# Project roles: Vertex AI model calls and Cloud Logging writes.
PROJECT_ROLES = ["roles/aiplatform.user", "roles/logging.logWriter"]
# Request timeout per service (seconds). The Designer may wait on image quota backoff.
TIMEOUTS = {"designer": 1800, "critic": 900}
DEFAULT_TIMEOUT = 600


def sa_email(sa_id: str, project_id: str) -> str:
    return f"{sa_id}@{project_id}.iam.gserviceaccount.com"


# Agent configuration for deployment
AGENTS = [
    {
        "name": "brand-strategist",
        "dir": "brand_strategist",
        "port": 8080,
    },
    {
        "name": "copywriter",
        "dir": "copywriter",
        "port": 8080,
    },
    {
        "name": "designer",
        "dir": "designer",
        "port": 8080,
    },
    {
        "name": "critic",
        "dir": "critic",
        "port": 8080,
    },
    {
        "name": "project-manager",
        "dir": "project_manager",
        "port": 8080,
    },
]


async def run_command_async(
    cmd: list[str], cwd: Path | None = None
) -> tuple[int, str, str]:
    """
    Run a command asynchronously

    Args:
        cmd: Command as list of strings
        cwd: Working directory for command

    Returns:
        Tuple of (returncode, stdout, stderr)
    """
    if DRY_RUN:
        print("   [dry-run] " + " ".join(cmd))
        if "--format=value(status.url)" in cmd:
            return 0, f"https://{cmd[4]}-dry-run.run.app\n", ""
        if "--format=value(projectNumber)" in cmd:
            return 0, os.getenv("GOOGLE_CLOUD_PROJECT_NUMBER", "000000000000"), ""
        return 0, "", ""
    process = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, cwd=cwd
    )

    try:
        stdout, stderr = await process.communicate()
        return process.returncode, stdout.decode(), stderr.decode()
    except asyncio.CancelledError:
        process.terminate()
        await process.wait()
        raise


async def _add_secret_version(
    secret_id: str, value: str, project_id: str
) -> tuple[int, str, str]:
    """Add a version to an existing Secret Manager secret, passing the value via stdin."""
    if DRY_RUN:
        print(f"   [dry-run] gcloud secrets versions add {secret_id} --data-file=- (value via stdin)")
        return 0, "", ""
    process = await asyncio.create_subprocess_exec(
        "gcloud", "secrets", "versions", "add", secret_id,
        "--data-file=-",
        f"--project={project_id}",
        "--quiet",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await process.communicate(input=value.encode())
        return process.returncode, stdout.decode(), stderr.decode()
    except asyncio.CancelledError:
        process.terminate()
        await process.wait()
        raise


async def setup_notion_secrets(project_id: str) -> dict[str, str]:
    """
    Store Notion credentials in Secret Manager.
    Creates each secret if it doesn't exist, then adds a new version.

    Returns:
        {ENV_VAR_NAME: "secret-id:latest"} for --set-secrets,
        or empty dict if Notion credentials are not configured.
    """
    notion_token = os.getenv("NOTION_TOKEN")
    notion_db_id = os.getenv("NOTION_PROJECT_DATABASE_ID")
    notion_tasks_db_id = os.getenv("NOTION_TASKS_DATABASE_ID")

    if not notion_token or not notion_db_id:
        return {}

    credentials = {
        "NOTION_TOKEN": ("notion-token", notion_token),
        "NOTION_PROJECT_DATABASE_ID": ("notion-project-db-id", notion_db_id),
    }
    if notion_tasks_db_id:
        credentials["NOTION_TASKS_DATABASE_ID"] = ("notion-tasks-db-id", notion_tasks_db_id)

    secret_refs = {}
    for env_var, (secret_id, value) in credentials.items():
        # Create secret (idempotent - ALREADY_EXISTS is not an error)
        await run_command_async([
            "gcloud", "secrets", "create", secret_id,
            f"--project={project_id}",
            "--replication-policy=automatic",
            "--quiet",
        ])
        # Add new version with the credential value
        returncode, _, stderr = await _add_secret_version(secret_id, value, project_id)
        if returncode == 0:
            secret_refs[env_var] = f"{secret_id}:latest"
            print(f"   ✓ {secret_id} stored in Secret Manager")
        else:
            print(f"   Warning: Could not store {secret_id}: {stderr.strip()}")

    return secret_refs


async def grant_pm_secret_access(project_id: str, secret_refs: dict[str, str]) -> None:
    """
    Grant the Project Manager's own service account
    roles/secretmanager.secretAccessor on each Notion secret.
    """
    if not secret_refs:
        return

    pm_sa = sa_email(f"{SA_PREFIX}project-manager", project_id)
    print(f"   Granting Secret Manager access to {pm_sa}...")

    for _, secret_path in secret_refs.items():
        secret_id = secret_path.split(":")[0]
        returncode, _, stderr = await run_command_async([
            "gcloud", "secrets", "add-iam-policy-binding", secret_id,
            f"--member=serviceAccount:{pm_sa}",
            "--role=roles/secretmanager.secretAccessor",
            f"--project={project_id}",
            "--quiet",
        ])
        if returncode == 0:
            print(f"   ✓ Access granted to {secret_id}")
        else:
            print(f"   Warning: Could not grant access to {secret_id}: {stderr.strip()}")


async def deploy_single_agent(
    agent_config: dict, project_id: str, region: str
) -> str | None:
    """
    Deploy a single agent to Cloud Run

    Args:
        agent_config: Agent configuration dict
        project_id: GCP project ID
        region: GCP region

    Returns:
        Agent URL or None if deployment failed
    """
    name = agent_config["name"]
    agent_dir = agent_config["dir"]

    print(f"🚀 Deploying {name}...")

    # Build Cloud Run deployment command
    agent_path = Path(__file__).parent.parent / "agents" / agent_dir

    # Build environment variables
    # GOOGLE_CLOUD_LOCATION controls model routing - may be "global" for preview
    # models. Read from env rather than using the Cloud Run deployment region.
    gemini_model = os.environ["GEMINI_MODEL"]  # checked in main_async
    model_location = os.getenv("GOOGLE_CLOUD_LOCATION", "global")
    env_vars = (
        f"GOOGLE_GENAI_USE_VERTEXAI=true,"
        f"GOOGLE_CLOUD_PROJECT={project_id},"
        f"GOOGLE_CLOUD_LOCATION={model_location},"
        f"GEMINI_MODEL={gemini_model}"
    )

    # Add GCS bucket for image generation/review agents
    gcs_bucket = os.getenv("GCS_IMAGES_BUCKET", "")
    if gcs_bucket and name in ("designer", "critic"):
        print(f"   Adding GCS_IMAGES_BUCKET to {name}...")
        env_vars += f",GCS_IMAGES_BUCKET={gcs_bucket}"

    # The Designer needs the image model (required; no hardcoded fallback)
    if name == "designer":
        env_vars += f",GEMINI_IMAGE_MODEL={os.environ['GEMINI_IMAGE_MODEL']}"

    # Store Notion credentials in Secret Manager for project-manager
    secret_refs: dict[str, str] = {}
    if name == "project-manager":
        if os.getenv("NOTION_TOKEN") and os.getenv("NOTION_PROJECT_DATABASE_ID"):
            print(f"   Storing Notion credentials in Secret Manager...")
            secret_refs = await setup_notion_secrets(project_id)
            if secret_refs:
                # Grant SA access before deploy so the service starts cleanly
                await grant_pm_secret_access(project_id, secret_refs)
        else:
            print(
                f"   Warning: NOTION_TOKEN or NOTION_PROJECT_DATABASE_ID not set"
                f" - {name} will work without Notion integration"
            )

    cmd = [
        "gcloud",
        "run",
        "deploy",
        name,
        "--source=.",
        "--port=8080",
        "--platform=managed",
        f"--region={region}",
        f"--project={project_id}",
        # IAM auth: only the orchestrator's service account may invoke (run.invoker).
        "--no-allow-unauthenticated",
        f"--service-account={sa_email(SA_PREFIX + name, project_id)}",
        f"--build-service-account=projects/{project_id}/serviceAccounts/{sa_email(BUILDER_SA_ID, project_id)}",
        f"--set-env-vars={env_vars}",
        "--memory=1Gi",
        "--cpu=1",
        f"--timeout={TIMEOUTS.get(name, DEFAULT_TIMEOUT)}",
        "--max-instances=10",
        "--min-instances=0",
        "--quiet",
    ]
    if secret_refs:
        secrets_flag = ",".join(f"{k}={v}" for k, v in secret_refs.items())
        cmd.append(f"--set-secrets={secrets_flag}")

    # Run deployment
    try:
        returncode, stdout, stderr = await run_command_async(cmd, cwd=agent_path)
    except Exception as e:
        print(f"❌ Failed to deploy {name}: {e}")
        return None

    if returncode != 0:
        print(f"❌ Failed to deploy {name}")
        print(f"   Error: {stderr}")
        return None

    print(f"✓ {name} deployed successfully")

    # Get service URL
    url = await get_service_url(name, project_id, region)

    if url:
        # Update A2A configuration
        await update_agent_a2a_config(name, url, project_id, region)
        await grant_invoker(name, project_id, region)

    # Grant Designer SA write access to the GCS images bucket
    if name == "designer" and url and os.getenv("GCS_IMAGES_BUCKET"):
        await grant_designer_gcs_access(name, project_id, region)

    return url


async def get_service_url(
    service_name: str, project_id: str, region: str
) -> str | None:
    """
    Get Cloud Run service URL after deployment

    Args:
        service_name: Name of the Cloud Run service
        project_id: GCP project ID
        region: GCP region

    Returns:
        Service URL or None if not found
    """
    cmd = [
        "gcloud",
        "run",
        "services",
        "describe",
        service_name,
        "--platform=managed",
        f"--region={region}",
        f"--project={project_id}",
        "--format=value(status.url)",
    ]

    returncode, stdout, stderr = await run_command_async(cmd)

    if returncode != 0:
        print(f"   Warning: Could not get URL for {service_name}")
        return None

    url = stdout.strip()
    print(f"   URL: {url}")
    return url


async def update_agent_a2a_config(
    service_name: str, url: str, project_id: str, region: str
) -> None:
    """
    Update deployed agent with A2A configuration (PUBLIC_HOST, PORT, PROTOCOL).
    Notion credentials are handled via Secret Manager at deploy time, not here.

    Args:
        service_name: Name of the Cloud Run service
        url: Service URL
        project_id: GCP project ID
        region: GCP region
    """
    # Extract PUBLIC_HOST from URL (remove https:// and trailing path)
    public_host = url.replace("https://", "").replace("http://", "").split("/")[0]

    print(f"   Updating A2A config for {service_name}...")

    # Build environment variables update
    env_vars_update = f"PUBLIC_HOST={public_host},PUBLIC_PORT=443,PROTOCOL=https"

    cmd = [
        "gcloud",
        "run",
        "services",
        "update",
        service_name,
        "--platform=managed",
        f"--region={region}",
        f"--project={project_id}",
        f"--update-env-vars={env_vars_update}",
        "--quiet",
    ]

    returncode, stdout, stderr = await run_command_async(cmd)

    if returncode == 0:
        print(f"   ✓ A2A config updated for {service_name}")
    else:
        print(f"   Warning: Could not update A2A config for {service_name}: {stderr}")


async def grant_bucket_role(member_sa: str, role: str, project_id: str) -> None:
    """Grant one service account a role on the images bucket."""
    bucket = os.environ["GCS_IMAGES_BUCKET"]
    returncode, _, stderr = await run_command_async([
        "gcloud", "storage", "buckets", "add-iam-policy-binding",
        f"gs://{bucket}",
        f"--member=serviceAccount:{member_sa}",
        f"--role={role}",
        f"--project={project_id}",
    ])
    if returncode == 0:
        print(f"   ✓ {role} on the images bucket granted to {member_sa}")
    else:
        print(f"   Warning: Could not grant {role}: {stderr.strip()}")


async def grant_designer_gcs_access(
    service_name: str, project_id: str, region: str
) -> None:
    """The Designer's own service account may create objects (write-only) in the bucket."""
    await grant_bucket_role(sa_email(SA_PREFIX + service_name, project_id),
                            "roles/storage.objectCreator", project_id)


async def grant_invoker(service_name: str, project_id: str, region: str) -> None:
    """Only the orchestrator's service account may call this service (run.invoker)."""
    orchestrator = sa_email(ORCHESTRATOR_SA_ID, project_id)
    returncode, _, stderr = await run_command_async([
        "gcloud", "run", "services", "add-iam-policy-binding", service_name,
        f"--member=serviceAccount:{orchestrator}",
        "--role=roles/run.invoker",
        "--platform=managed",
        f"--region={region}",
        f"--project={project_id}",
        "--quiet",
    ])
    if returncode == 0:
        print(f"   ✓ run.invoker on {service_name} granted to the orchestrator")
    else:
        print(f"   Warning: Could not grant run.invoker on {service_name}: {stderr.strip()}")


async def ensure_service_accounts(project_id: str) -> None:
    """One service account per service, plus the orchestrator's, with project roles.

    The orchestrator's account also gets bucket read (to fetch images and sign
    links) and token-creator on itself (to sign image URLs with IAM signBlob).
    """
    ids = [SA_PREFIX + a["name"] for a in AGENTS] + [ORCHESTRATOR_SA_ID]
    print("⏳ Service accounts (one per service)...")
    for sa_id in ids:
        email = sa_email(sa_id, project_id)
        code, _, _ = await run_command_async([
            "gcloud", "iam", "service-accounts", "describe", email, f"--project={project_id}",
        ])
        if code != 0 or DRY_RUN:
            await run_command_async([
                "gcloud", "iam", "service-accounts", "create", sa_id,
                f"--display-name=Creative Studio {sa_id[len(SA_PREFIX):]}",
                f"--project={project_id}", "--quiet",
            ])
        for role in PROJECT_ROLES:
            await run_command_async([
                "gcloud", "projects", "add-iam-policy-binding", project_id,
                f"--member=serviceAccount:{email}", f"--role={role}",
                "--condition=None", "--quiet",
            ])
        print(f"   ✓ {sa_id}: {', '.join(PROJECT_ROLES)}")

    builder = sa_email(BUILDER_SA_ID, project_id)
    code, _, _ = await run_command_async([
        "gcloud", "iam", "service-accounts", "describe", builder, f"--project={project_id}",
    ])
    if code != 0 or DRY_RUN:
        await run_command_async([
            "gcloud", "iam", "service-accounts", "create", BUILDER_SA_ID,
            "--display-name=Creative Studio builder", f"--project={project_id}", "--quiet",
        ])
    for role in BUILDER_ROLES:
        await run_command_async([
            "gcloud", "projects", "add-iam-policy-binding", project_id,
            f"--member=serviceAccount:{builder}", f"--role={role}", "--condition=None", "--quiet",
        ])
    print(f"   ✓ {BUILDER_SA_ID}: {', '.join(BUILDER_ROLES)} (Cloud Build for source deploys)")

    orchestrator = sa_email(ORCHESTRATOR_SA_ID, project_id)
    await grant_bucket_role(orchestrator, "roles/storage.objectViewer", project_id)
    await run_command_async([
        "gcloud", "iam", "service-accounts", "add-iam-policy-binding", orchestrator,
        f"--member=serviceAccount:{orchestrator}",
        "--role=roles/iam.serviceAccountTokenCreator",
        f"--project={project_id}", "--quiet",
    ])
    # On Agent Engine the Storage client names the project as quota project, which needs
    # serviceusage.services.use on the project; without it display_image got a 403 (M6).
    await run_command_async([
        "gcloud", "projects", "add-iam-policy-binding", project_id,
        f"--member=serviceAccount:{orchestrator}",
        "--role=roles/serviceusage.serviceUsageConsumer", "--condition=None", "--quiet",
    ])
    print("   ✓ orchestrator: bucket objectViewer, token creator on itself (signed image links), "
          "service usage consumer (Storage reads from Agent Engine)")
    if "--grant-critic-bucket-read" in sys.argv:
        await grant_bucket_role(sa_email(SA_PREFIX + "critic", project_id),
                                "roles/storage.objectViewer", project_id)
    print()


async def deploy_all_agents(project_id: str, region: str) -> dict[str, str]:
    """
    Deploy all agents sequentially and collect their URLs.
    Sequential deployment avoids Cloud Build polling quota (60 req/min/user).
    """
    print("\n" + "=" * 70)
    print("Deploying all specialist agents to Cloud Run (sequential)")
    print("=" * 70 + "\n")

    # Pre-create the Artifact Registry repository
    print("⏳ Pre-creating Artifact Registry repository...")
    _, _, ar_err = await run_command_async([
        "gcloud", "artifacts", "repositories", "create", "cloud-run-source-deploy",
        "--repository-format=docker",
        f"--location={region}",
        f"--project={project_id}",
        "--quiet",
    ])
    if ar_err and "ALREADY_EXISTS" not in ar_err:
        print(f"   Warning: {ar_err.strip()}")
    else:
        print("   ✓ Artifact Registry repository ready\n")

    await ensure_service_accounts(project_id)

    agent_urls = {}
    failed = []
    # --only <name> [<name> ...] redeploys just those services (e.g. --only designer)
    only = sys.argv[sys.argv.index("--only") + 1:] if "--only" in sys.argv else []
    only = [a for a in only if not a.startswith("--")]
    agents = [a for a in AGENTS if not only or a["name"] in only]

    for i, agent in enumerate(agents, 1):
        print(f"[{i}/{len(agents)}] ", end="", flush=True)
        try:
            url = await deploy_single_agent(agent, project_id, region)
            if url:
                agent_urls[agent["name"]] = url
            else:
                failed.append(agent["name"])
        except Exception as e:
            print(f"⚠️  {agent['name']} raised an error: {e}")
            failed.append(agent["name"])

    print("\n" + "=" * 70)
    print(f"Deployment complete: {len(agent_urls)}/{len(agents)} agents deployed")
    print("=" * 70)

    if agent_urls:
        print("\nDeployed:")
        for name, url in agent_urls.items():
            print(f"  ✓ {name}: {url}")

    if failed:
        print("\nFailed (re-run to retry):")
        for name in failed:
            print(f"  ❌ {name}")

    print()
    return agent_urls


async def main_async():
    """Async main function"""
    print("Multi-Agent Cloud Run Deployment\n")

    # Load environment configuration
    config = env_utils.load_env_file()

    try:
        env_utils.validate_required_vars(config)
    except ValueError as e:
        print(f"Error: {e}")
        print("\nPlease set the required environment variables in .env file:")
        print("  GCP_PROJECT_ID - Your Google Cloud project ID")
        print("  GCP_REGION - Deployment region (default: us-central1)")
        sys.exit(1)

    project_id = config["PROJECT_ID"]
    region = config["REGION"]
    missing = [v for v in ("GEMINI_MODEL", "GEMINI_IMAGE_MODEL", "GCS_IMAGES_BUCKET") if not os.getenv(v)]
    if missing:
        print(f"Error: required variables not set: {', '.join(missing)}")
        sys.exit(1)
    if region == "global":
        print("Error: CLOUD_RUN_REGION must be a real region (e.g. us-central1), not global")
        sys.exit(1)

    print(f"Project: {project_id}")
    print(f"Region: {region}\n")

    # Check if gcloud is installed
    try:
        returncode, _, _ = await run_command_async(["gcloud", "version"])
        if returncode != 0:
            raise FileNotFoundError
    except FileNotFoundError:
        print("Error: gcloud CLI not found")
        print("Please install from: https://cloud.google.com/sdk/docs/install")
        sys.exit(1)

    # Deploy all agents
    try:
        agent_urls = await deploy_all_agents(project_id, region)

        if not agent_urls:
            print("\n❌ No agents were deployed successfully")
            sys.exit(1)

        # Update .env in-place with Cloud Run URLs (replaces localhost values)
        if DRY_RUN:
            print("[dry-run] .env not updated")
            return agent_urls
        env_utils.update_env_file_with_urls(agent_urls)

        print("\n✓ All specialist agents are ready!")
        print("  URLs written to .env")

        return agent_urls

    except Exception as e:
        print(f"\n❌ Error during deployment: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


def main():
    """Main entry point"""
    try:
        return asyncio.run(main_async())
    except KeyboardInterrupt:
        print("\n\nDeployment interrupted. Already-deployed agents were not affected.")
        print("Re-run the script to deploy the remaining agents.")
        sys.exit(1)


if __name__ == "__main__":
    main()
