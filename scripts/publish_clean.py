"""One-time owner-only publication of the audited source, without Git history."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile

OWNER = "awsyoo"
NAME = "dbd-tracker"
BACKUP = "dbd-tracker-private"
STAGING = "dbd-tracker-clean"
REPO = f"{OWNER}/{NAME}"
BACKUP_REPO = f"{OWNER}/{BACKUP}"
STAGING_REPO = f"{OWNER}/{STAGING}"
AUDITED = "d7fa8d322cfe7d1c9b20ba3a9b352069dcfbeb6b"
ORIGINAL_ID = 1510400317
NOREPLY = "88574169+awsyoo@users.noreply.github.com"
OWNER_FILES = {"publish-clean.bat", "scripts/publish_clean.py"}
PUBLIC_FILES = {
    ".gitattributes", ".gitignore", ".github/workflows/tests.yml",
    "CHANGELOG.md", "LICENSE", "README.md", "README.ru.md", "SECURITY.md",
    "config.example.json", "install.bat", "migrate.bat", "requirements.txt",
    "scripts/migrate.py", "start-debug.bat", "start.bat",
    "tests/test_perks.py", "tests/test_tracker.py", "tracker.py", "update.bat",
}
# Use GitHub CLI credentials only in this process; do not change global Git config.
GIT = ("git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential")


def run(*args: str, cwd: Path | None = None, capture: bool = True) -> str:
    result = subprocess.run(
        args, cwd=cwd, check=True, text=True, encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    return (result.stdout or "").strip()


def api(path: str):
    return json.loads(run("gh", "api", "--hostname", "github.com", path))


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify_remote(repo: str, expected_id: int, expected_sha: str):
    metadata = api(f"repos/{repo}")
    require(metadata["id"] == expected_id, f"Unexpected repository ID: {repo}")
    require(metadata["private"], f"{repo} is unexpectedly public")
    require(metadata["default_branch"] == "main", "Unexpected default branch")
    commits = api(f"repos/{repo}/commits?per_page=2")
    require(len(commits) == 1 and commits[0]["sha"] == expected_sha,
            "Remote history must contain exactly the verified root commit")
    commit = commits[0]["commit"]
    require(commit["author"]["email"] == NOREPLY and commit["committer"]["email"] == NOREPLY,
            "Remote commit email is not the expected GitHub noreply address")
    require(not commits[0]["parents"], "Remote commit has parents")


def publish():
    require(shutil.which("git"), "Install Git for Windows first.")
    require(shutil.which("gh"), "Install GitHub CLI: winget install --id GitHub.cli -e")
    if subprocess.run(["gh", "auth", "status", "--hostname", "github.com"],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        run("gh", "auth", "login", "--hostname", "github.com",
            "--git-protocol", "https", "--web", "--scopes", "workflow", capture=False)
    require(api("user")["login"].lower() == OWNER, f"Sign in as {OWNER} first.")
    original = api(f"repos/{REPO}")
    require(original["id"] == ORIGINAL_ID and original["private"],
            "Original private repository does not match the audited repository.")
    repositories = json.loads(run("gh", "repo", "list", OWNER, "--limit", "1000", "--json", "name"))
    existing = {r["name"].lower() for r in repositories}
    require(BACKUP not in existing and STAGING not in existing,
            "A backup or staging repository already exists. Stop and inspect it first.")

    print(f"Original {REPO} will remain private, renamed to {BACKUP_REPO}.")
    print(f"A clean repository will be published under {REPO}.")
    print("No game files, local matches, credentials or previous commits will be copied.")
    print("Existing Git clones must be replaced, not force-pulled.")
    if input("Type PUBLISH to proceed: ").strip() != "PUBLISH":
        print("Cancelled. No changes made.")
        return

    with tempfile.TemporaryDirectory(prefix="dbd-public-") as temp:
        root = Path(temp)
        source, clean = root / "source", root / "clean"
        run(*GIT, "clone", "--single-branch", "--branch", "main",
            f"https://github.com/{REPO}.git", str(source), capture=False)
        head = run("git", "rev-parse", "HEAD", cwd=source)
        changes = set(run("git", "diff", "--name-only", AUDITED, head, cwd=source).splitlines())
        require(changes <= OWNER_FILES, "Source changed since the audit. Re-audit before publication.")
        files = set(run("git", "ls-tree", "-r", "--name-only", AUDITED, cwd=source).splitlines())
        require(files == PUBLIC_FILES, "Unexpected files in the audited snapshot.")
        archive = root / "source.zip"
        run("git", "archive", "--format=zip", f"--output={archive}", AUDITED, cwd=source)
        shutil.unpack_archive(str(archive), str(clean))

        run("git", "init", "--initial-branch=main", cwd=clean)
        run("git", "config", "--local", "user.name", OWNER, cwd=clean)
        run("git", "config", "--local", "user.email", NOREPLY, cwd=clean)
        run("git", "config", "--local", "commit.gpgsign", "false", cwd=clean)
        run("git", "add", "--all", cwd=clean)
        staged = set(run("git", "diff", "--cached", "--name-only", cwd=clean).splitlines())
        require(staged == PUBLIC_FILES, "Unexpected files in the new Git repository.")
        run("git", "commit", "-m", "DBD Tracker 0.3.1: initial public release", cwd=clean)
        new_sha = run("git", "rev-parse", "HEAD", cwd=clean)
        require(run("git", "rev-list", "--count", "HEAD", cwd=clean) == "1",
                "New repository has extra commits.")
        require(run("git", "show", "-s", "--format=%ae%n%ce", "HEAD", cwd=clean).splitlines()
                == [NOREPLY, NOREPLY], "Local Git email was overridden. No files uploaded.")
        # Check every committed file against the audited blob. Git may normalize
        # CRLF to LF for batch files according to .gitattributes.
        for path in sorted(PUBLIC_FILES):
            original_blob = subprocess.check_output(
                ["git", "show", f"{AUDITED}:{path}"], cwd=source)
            clean_blob = subprocess.check_output(
                ["git", "show", f"HEAD:{path}"], cwd=clean)
            if path.endswith(".bat"):
                original_blob = original_blob.replace(b"\r\n", b"\n")
                clean_blob = clean_blob.replace(b"\r\n", b"\n")
            require(original_blob == clean_blob,
                    f"Exported source differs from the audit: {path}. No files uploaded.")
        print("Verified source and anonymous commit. Creating private staging repository...")
        run("gh", "repo", "create", STAGING_REPO, "--private",
            "--description", "Local Dead by Daylight match tracker for Windows", capture=False)
        staging = api(f"repos/{STAGING_REPO}")
        staging_id = staging["id"]
        require(staging["private"] and staging_id != ORIGINAL_ID, "Unsafe staging repository.")
        run("git", "remote", "add", "origin", f"https://github.com/{STAGING_REPO}.git", cwd=clean)
        run(*GIT, "push", "-u", "origin", "main", cwd=clean, capture=False)
        run("gh", "repo", "edit", STAGING_REPO, "--default-branch", "main", capture=False)
        verify_remote(STAGING_REPO, staging_id, new_sha)
        require(api(f"repos/{REPO}/git/ref/heads/main")["object"]["sha"] == head,
                "Original repository changed during publication. Stop before renaming.")

        print("Preserving original private repository and switching the public URL...")
        run("gh", "repo", "rename", BACKUP, "--repo", REPO, "--yes", capture=False)
        backup = api(f"repos/{BACKUP_REPO}")
        require(backup["id"] == ORIGINAL_ID and backup["private"], "Private backup not verified.")
        run("gh", "repo", "rename", NAME, "--repo", STAGING_REPO, "--yes", capture=False)
        verify_remote(REPO, staging_id, new_sha)
        run("gh", "repo", "edit", REPO, "--visibility", "public",
            "--accept-visibility-change-consequences", capture=False)
        public = api(f"repos/{REPO}")
        require(public["id"] == staging_id and not public["private"], "Publication not verified.")
        backup = api(f"repos/{BACKUP_REPO}")
        require(backup["id"] == ORIGINAL_ID and backup["private"], "Private backup not verified.")

    print(f"Published: https://github.com/{REPO}")
    print(f"Original private backup: https://github.com/{BACKUP_REPO}")
    print("For continued use, clone the new repository into another folder.")
    print("Do not delete the old installation or its local data.")
    print("Notify the maintainer/assistant to verify future commit email privacy.")


if __name__ == "__main__":
    try:
        publish()
    except (RuntimeError, subprocess.CalledProcessError, OSError, KeyError) as exc:
        print(f"Stopped: {exc}")
        if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
            print(exc.stderr.strip())
        print("Do not rerun blindly. Inspect the original, private backup and staging repositories.")
        print("No repository is deleted by this script.")
        raise SystemExit(1)
