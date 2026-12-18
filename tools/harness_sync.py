#!/usr/bin/env python3
"""Snapshot and publish the local harness archive repositories.

This tool intentionally snapshots declarations and text assets, never login
credentials, raw conversation databases, caches, or installed binaries.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve()
REPOS_ROOT = Path(os.environ.get("HARNESS_REPOS_ROOT", HERE.parents[2]))
ANNOUNCEMENT = REPOS_ROOT / "harness-announcement"
SKILLS = REPOS_ROOT / "harness-skills"
PLUGINS = REPOS_ROOT / "harness-plugins"
MEM_CODEX = REPOS_ROOT / "harness-memory-codex"
MEM_DSH = REPOS_ROOT / "harness-memory-dsh"
REPOS = [ANNOUNCEMENT, SKILLS, PLUGINS, MEM_CODEX, MEM_DSH]
GITHUB_OWNER = "Boni2324"
REMOTE_POLICIES = {
    "harness-announcement": (False, "Cross-harness archive governance and announcement"),
    "harness-skills": (True, "Shared and harness-specific agent skills"),
    "harness-plugins": (True, "Harness plugin snapshots and reconstruction manifests"),
    "harness-memory-codex": (True, "Independent curated memory for Codex"),
    "harness-memory-dsh": (True, "Independent curated memory for DSH"),
}

HOME = Path(os.environ.get("HARNESS_USER_HOME", str(Path.home()))).resolve()

SKIP_NAMES = {".DS_Store", "Thumbs.db", "__pycache__", ".pytest_cache"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".tmp", ".log"}
SAFE_SKILL_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def dump_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_files(root: Path) -> list[Path]:
    return sorted(
        (p for p in root.rglob("*") if p.is_file() and not p.is_symlink()),
        key=lambda p: p.relative_to(root).as_posix(),
    )


def copy_clean(src: Path, dst: Path) -> None:
    if not src.is_dir():
        raise FileNotFoundError(src)
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if any(part in SKIP_NAMES for part in rel.parts):
            continue
        if p.is_symlink():
            raise RuntimeError(f"refusing to archive symlink: {p}")
        target = dst / rel
        if p.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        if p.suffix.lower() in SKIP_SUFFIXES:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)


def content_digest(root: Path) -> str:
    h = hashlib.sha256()
    for p in tree_files(root):
        rel = p.relative_to(root).as_posix()
        h.update(rel.encode("utf-8") + b"\0" + sha256(p).encode("ascii") + b"\n")
    return h.hexdigest()


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed in {repo}:\n{proc.stdout}")
    return proc


def ensure_repo(repo: Path) -> None:
    if not (repo / ".git").exists():
        git(repo, "init", "-b", "main")
    for key, value in (
        ("user.name", "Boni2324"),
        ("user.email", "Boni2324@users.noreply.github.com"),
        ("core.autocrlf", "false"),
        ("core.quotepath", "false"),
    ):
        git(repo, "config", "--local", key, value)


def commit_repo(repo: Path, message: str) -> bool:
    ensure_repo(repo)
    git(repo, "add", "-A")
    if git(repo, "diff", "--cached", "--quiet", check=False).returncode == 0:
        return False
    git(repo, "commit", "-m", message)
    return True


def parse_frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        raise ValueError(f"missing frontmatter: {path}")
    end = text.find("\n---", 4)
    if end < 0:
        raise ValueError(f"unterminated frontmatter: {path}")
    result: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if ":" not in line or line[:1].isspace():
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        result[key.strip()] = value
    return result


def skill_items(root: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not root.exists():
        return items
    for d in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name):
        md = d / "SKILL.md"
        if not md.exists():
            raise ValueError(f"unexpected directory without SKILL.md: {d}")
        if not SAFE_SKILL_NAME.fullmatch(d.name):
            raise ValueError(f"non-portable skill directory name: {d.name}")
        fm = parse_frontmatter(md)
        if fm.get("name") != d.name or not fm.get("description"):
            raise ValueError(f"invalid skill frontmatter: {md}")
        files = tree_files(d)
        items.append(
            {
                "name": d.name,
                "description": fm["description"],
                "files": len(files),
                "bytes": sum(p.stat().st_size for p in files),
                "tree_sha256": content_digest(d),
            }
        )
    return items


def snapshot_skills() -> dict[str, Any]:
    # The harness-neutral installed directory is the capture source. Explicit
    # harness-specific directories are separate namespaces in the same repo.
    shared_src = HOME / ".agents" / "skills"
    codex_src = HOME / ".codex" / "skills"
    dsh_src = HOME / ".dsh" / "skills"
    shared_dst = SKILLS / "shared"
    copy_clean(shared_src, shared_dst)
    shared = skill_items(shared_dst)

    # DSH also sees the shared projection; only non-shared extra dirs belong in
    # dsh/. Codex's .system is bundled state, not a user backup.
    specific: dict[str, list[dict[str, Any]]] = {"codex": [], "dsh": []}
    for harness, src in (("codex", codex_src), ("dsh", dsh_src)):
        if not src.exists():
            continue
        shared_names = {x["name"] for x in shared}
        user_dirs = [
            d
            for d in sorted(src.iterdir(), key=lambda p: p.name)
            if d.is_dir() and not d.name.startswith(".") and d.name not in shared_names
        ]
        if not user_dirs:
            continue
        dst = SKILLS / harness / "skills"
        if dst.exists():
            shutil.rmtree(dst)
        dst.mkdir(parents=True)
        for d in user_dirs:
            copy_clean(d, dst / d.name)
        specific[harness] = skill_items(dst)

    builtin_codex = [
        d.name
        for d in sorted((codex_src / ".system").iterdir(), key=lambda p: p.name)
        if d.is_dir() and (d / "SKILL.md").exists()
    ] if (codex_src / ".system").exists() else []
    catalog = {
        "schema": 1,
        "kind": "skills",
        "policy": {
            "shared": "shared/<name> is portable across harnesses",
            "codex": "codex/skills/<name> is Codex-only",
            "dsh": "dsh/skills/<name> is DSH-only",
        },
        "shared": shared,
        "specific": specific,
        "builtin_excluded": {"codex": builtin_codex},
        "external_libraries": [
            {
                "harness": "codex",
                "repository": "https://github.com/Boni2324/BoniSkillsCool",
                "role": "existing Codex-specific skills library, preserved in place",
                "archived_here": False,
                "entry_count_documented": 16,
            }
        ],
    }
    dump_json(SKILLS / "catalog.json", catalog)
    return {"shared": len(shared), "codex_specific": len(specific["codex"]), "dsh_specific": len(specific["dsh"])}


def snapshot_codex_plugins() -> dict[str, Any]:
    codex_home = HOME / ".codex"
    cache = codex_home / "plugins" / "cache" / "openai-primary-runtime"
    runtime_market = (
        HOME / ".cache" / "codex-runtimes" / "codex-primary-runtime" / "plugins" / "openai-primary-runtime"
    )
    cfg_path = codex_home / "config.toml"
    if not cache.is_dir() or not cfg_path.is_file() or not (runtime_market / ".agents" / "plugins" / "marketplace.json").is_file():
        raise FileNotFoundError("expected Codex primary runtime plugin cache/config was not found")

    dest_cache = PLUGINS / "codex" / "plugins" / "cache" / "openai-primary-runtime"
    copy_clean(cache, dest_cache)
    shutil.copy2(
        runtime_market / ".agents" / "plugins" / "marketplace.json",
        PLUGINS / "codex" / "marketplace.json",
    )

    cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    # Other Codex settings may contain credentials or unrelated profiles. Only
    # read the two known official-runtime sections and rebuild from allow-listed
    # values; never copy unknown config text into the archive.
    markets = cfg.get("marketplaces", {})
    plugins_cfg = cfg.get("plugins", {})
    market = markets.get("openai-primary-runtime", {})
    if market.get("source_type") != "local" or not str(market.get("source", "")).endswith("openai-primary-runtime"):
        raise ValueError("unexpected Codex primary runtime marketplace source")
    template_lines = [
        "# Generated from a whitelist of non-secret fields; no credentials are copied.",
        "[marketplaces.openai-primary-runtime]",
        'source_type = "local"',
        'source = "${CODEX_PRIMARY_RUNTIME_PLUGIN_DIR}"',
        "",
    ]
    items: list[dict[str, Any]] = []
    enabled_names: set[str] = set()
    for plugin_id, settings in sorted(plugins_cfg.items()):
        name, _, marketplace = plugin_id.partition("@")
        if marketplace != "openai-primary-runtime":
            continue
        enabled = settings.get("enabled") is True
        if enabled:
            enabled_names.add(name)
        template_lines += [f'[plugins."{plugin_id}"]', f"enabled = {'true' if enabled else 'false'}", ""]
    for plugin_dir in sorted((dest_cache.iterdir()), key=lambda p: p.name):
        if not plugin_dir.is_dir():
            continue
        versions = sorted(p for p in plugin_dir.iterdir() if p.is_dir())
        if len(versions) != 1:
            raise ValueError(f"expected one cached version for {plugin_dir.name}")
        version_dir = versions[0]
        manifest_file = version_dir / ".codex-plugin" / "plugin.json"
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        if manifest.get("name") != plugin_dir.name:
            raise ValueError(f"plugin manifest mismatch: {manifest_file}")
        files = tree_files(version_dir)
        items.append(
            {
                "name": plugin_dir.name,
                "version": versions[0].name,
                "enabled": plugin_dir.name in enabled_names,
                "description": manifest.get("description", ""),
                "license": manifest.get("license"),
                "upstream": manifest.get("repository") or manifest.get("homepage"),
                "snapshot_path": f"plugins/cache/openai-primary-runtime/{plugin_dir.name}/{versions[0].name}",
                "files": len(files),
                "bytes": sum(p.stat().st_size for p in files),
                "tree_sha256": content_digest(version_dir),
            }
        )
    if enabled_names - {x["name"] for x in items}:
        raise ValueError("enabled Codex plugins missing from backup cache")
    (PLUGINS / "codex" / "config.toml.template").write_text("\n".join(template_lines), encoding="utf-8", newline="\n")
    inventory = {
        "schema": 1,
        "kind": "plugins",
        "harness": "codex",
        "backup_mode": "content_and_manifest",
        "source_profile": "~/.codex",
        "marketplace": {
            "name": "openai-primary-runtime",
            "manifest_snapshot": "marketplace.json",
            "original_source_type": "local",
            "original_source_template": "${CODEX_PRIMARY_RUNTIME_PLUGIN_DIR}",
        },
        "items": items,
        "total_files": sum(x["files"] for x in items),
        "total_bytes": sum(x["bytes"] for x in items),
        "capture_policy": [
            "Snapshot installed plugin payloads from ~/.codex/plugins/cache plus the marketplace manifest.",
            "Exclude __pycache__, .pyc/.pyo and symlinks.",
            "Config template is rebuilt from an allow-list of non-secret fields.",
            "Never archive OAuth tokens, auth.json, cookies, logs, SQLite state, or the 1.1 GB runtime dependencies tree.",
        ],
        "restore_note": "Restore into an isolated directory, substitute CODEX_PRIMARY_RUNTIME_PLUGIN_DIR, then validate before replacing any live Codex profile.",
    }
    dump_json(PLUGINS / "codex" / "plugins.json", inventory)
    return {"plugins": len(items), "files": inventory["total_files"], "bytes": inventory["total_bytes"]}


def normalize_git_url(value: Any) -> str | None:
    if isinstance(value, dict):
        value = value.get("url")
    if not value:
        return None
    text = str(value)
    if text.startswith("git+"):
        text = text[4:]
    return text


def snapshot_dsh_plugins() -> dict[str, Any]:
    profile = HOME / ".dsh" / "profiles" / "desktop"
    pkg_file = profile / "package.json"
    pkg = json.loads(pkg_file.read_text(encoding="utf-8"))
    items: list[dict[str, Any]] = []
    for name, requested in sorted(pkg.get("dependencies", {}).items()):
        installed_dir = profile / "node_modules" / name
        installed_pkg = json.loads((installed_dir / "package.json").read_text(encoding="utf-8"))
        entry: dict[str, Any] = {
            "name": installed_pkg.get("name", name),
            "requested": str(requested),
            "installed_version": installed_pkg.get("version"),
            "description": installed_pkg.get("description", ""),
            "upstream": normalize_git_url(installed_pkg.get("repository")) or installed_pkg.get("homepage"),
            "license": installed_pkg.get("license"),
        }
        if str(requested).startswith("link:"):
            entry["source_type"] = "local_link"
            tail = str(requested)[5:].replace("\\", "/")
            entry["requested_normalized"] = "link:<workspace>/" + tail.rsplit("/", 2)[-2] + "/" + tail.rsplit("/", 1)[-1]
            entry["restore_note"] = "Requires the linked local source checkout; binaries/source are not in this manifest."
        elif installed_pkg.get("repository"):
            entry["source_type"] = "git"
        else:
            entry["source_type"] = "package_registry_or_bundled"
        items.append(entry)
    inventory = {
        "schema": 1,
        "kind": "plugins",
        "harness": "dsh",
        "backup_mode": "manifest_only",
        "source_profile": "~/.dsh/profiles/desktop",
        "declared_dependencies_source": "package.json",
        "items": items,
        "total_items": len(items),
        "capture_policy": [
            "Record top-level DSH desktop profile plugin dependencies, installed versions and upstream metadata.",
            "Do not archive node_modules, native binaries, runtime caches, cookies, account files, logs, or sessions.",
            "Do not claim a plugin is runtime-enabled: declared dependency and installed package are verified facts.",
        ],
        "restore_note": "On another device use DSH's Plugin Market/plugin manager to install the same names/versions or clone upstream sources; relink local checkouts separately. Restore is not automated or destructive.",
    }
    dump_json(PLUGINS / "dsh" / "plugins.json", inventory)
    return {"plugins": len(items)}


def install_skills() -> dict[str, int]:
    shared = SKILLS / "shared"
    validated = skill_items(shared)
    installed: dict[str, int] = {}
    for label, parent in (
        ("agents", HOME / ".agents" / "skills"),
        ("codex", HOME / ".codex" / "skills"),
        ("dsh", HOME / ".dsh" / "skills"),
    ):
        parent.mkdir(parents=True, exist_ok=True)
        for item in validated:
            name = item["name"]
            if label == "codex" and name == ".system":
                raise RuntimeError("refusing to overwrite built-in Codex skills")
            dst = parent / name
            if dst.exists():
                if dst.is_symlink():
                    raise RuntimeError(f"refusing to replace symlink: {dst}")
                shutil.rmtree(dst)
            copy_clean(shared / name, dst)
        installed[label] = len(validated)
    return installed


def sync_local_announcement() -> Path:
    src = ANNOUNCEMENT / "ANNOUNCEMENT.md"
    dst = HOME / ".agents" / "ANNOUNCEMENT.md"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst


def find_token() -> str:
    for env_name in ("HARNESS_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(env_name):
            return os.environ[env_name].strip()
    candidates = [
        HOME / ".config" / "harness-github" / "token",
        REPOS_ROOT.parent / "deepseek-harness" / "default-workspace" / "downloads" / "_tools" / "gh-2.108.0" / "config" / "oauth_token.txt",
    ]
    for path in candidates:
        if path.is_file():
            token = path.read_text(encoding="utf-8").strip()
            if token:
                return token
    raise RuntimeError("no GitHub token available in environment or local token file")


def api_expect(token: str, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
    code, body = github_api(method, path, token, payload)
    if code not in (200, 201):
        raise RuntimeError(f"GitHub API {method} {path} failed (HTTP {code}): {str(body)[:500]}")
    return body


def push_via_git_data_api(repo: Path, token: str, message: str | None) -> str:
    """Fallback when github.com:443 is unreachable but api.github.com works.

    Upload only changed blobs, build a tree and a commit with the same metadata
    as the local commit, then advance main with force disabled. No token is
    written to Git config or disk.
    """
    base = f"/repos/{GITHUB_OWNER}/{repo.name}"
    local_head = git(repo, "rev-parse", "HEAD").stdout.strip()
    code, remote_ref = github_api("GET", base + "/git/ref/heads/main", token)
    if code != 200:
        raise RuntimeError(f"Git Data fallback needs an existing main for {repo.name} (HTTP {code})")
    remote_head = remote_ref["object"]["sha"]
    if remote_head == local_head:
        return "up-to-date"
    remote_commit = api_expect(token, "GET", base + f"/git/commits/{remote_head}")
    remote_tree_sha = remote_commit["tree"]["sha"]
    remote_tree = api_expect(token, "GET", base + f"/git/trees/{remote_tree_sha}?recursive=1")
    if remote_tree.get("truncated"):
        raise RuntimeError(f"remote tree too large for safe API fallback: {repo.name}")
    old_blobs = {x["path"]: x["sha"] for x in remote_tree.get("tree", []) if x.get("type") == "blob"}
    raw = subprocess.run(
        ["git", "-C", str(repo), "ls-tree", "-r", "-z", "HEAD"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if raw.returncode != 0:
        raise RuntimeError(raw.stderr.decode("utf-8", "replace"))
    local_blobs: dict[str, tuple[str, str]] = {}
    for item in raw.stdout.decode("utf-8").split("\0"):
        if not item:
            continue
        meta, path = item.split("\t", 1)
        mode, kind, sha = meta.split(" ", 2)
        if kind != "blob":
            raise RuntimeError(f"unsupported non-blob entry in API fallback: {path}")
        local_blobs[path] = (mode, sha)
    changes: list[dict[str, Any]] = []
    for path, (mode, local_sha) in sorted(local_blobs.items()):
        if old_blobs.get(path) == local_sha:
            continue
        content = (repo / path).read_bytes()
        uploaded = api_expect(
            token, "POST", base + "/git/blobs",
            {"content": base64.b64encode(content).decode("ascii"), "encoding": "base64"},
        )
        changes.append({"path": path, "mode": mode, "type": "blob", "sha": uploaded["sha"]})
    for path in sorted(set(old_blobs) - set(local_blobs)):
        changes.append({"path": path, "mode": "100644", "type": "blob", "sha": None})
    if not changes:
        # Identical trees but different metadata/parent: still create the commit.
        new_tree_sha = remote_tree_sha
    else:
        new_tree = api_expect(
            token, "POST", base + "/git/trees",
            {"base_tree": remote_tree_sha, "tree": changes},
        )
        new_tree_sha = new_tree["sha"]
    local_tree_sha = git(repo, "rev-parse", "HEAD^{tree}").stdout.strip()
    if new_tree_sha != local_tree_sha:
        raise RuntimeError(f"API tree digest differs from local Git tree for {repo.name}")
    msg = message if message is not None else git(repo, "log", "-1", "--format=%B").stdout
    # GitHub's Git Data API appends the commit-message terminator itself.
    # Strip payload newlines so the returned commit object has the same raw
    # message bytes as the local git commit.
    api_msg = msg.rstrip("\n")
    def ident(kind: str) -> dict[str, str]:
        prefix = "a" if kind == "author" else "c"
        return {
            "name": git(repo, "log", "-1", f"--format=%{prefix}n").stdout.strip(),
            "email": git(repo, "log", "-1", f"--format=%{prefix}e").stdout.strip(),
            "date": git(repo, "log", "-1", f"--format=%{prefix}I").stdout.strip(),
        }
    remote_new = api_expect(
        token, "POST", base + "/git/commits",
        {"message": api_msg, "tree": new_tree_sha, "parents": [remote_head], "author": ident("author"), "committer": ident("committer")},
    )
    if remote_new["sha"] != local_head:
        # The API stores the payload message verbatim, whereas local `git
        # commit` normally ends it with one newline. Since tree, parent, author
        # and committer are otherwise identical, test raw message terminator
        # counts; never move the branch unless Git hashes the candidate to
        # GitHub's exact SHA.
        local_raw = subprocess.run(
            ["git", "-C", str(repo), "cat-file", "commit", local_head],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        converged = False
        if local_raw.returncode == 0:
            base_raw = local_raw.stdout.rstrip(b"\n")
            for extra in (0, 1, 2):
                built = subprocess.run(
                    ["git", "-C", str(repo), "hash-object", "-w", "-t", "commit", "--stdin"],
                    input=base_raw + b"\n" * extra,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                )
                if built.returncode == 0 and built.stdout.decode().strip() == remote_new["sha"]:
                    git(repo, "update-ref", "refs/heads/main", remote_new["sha"])
                    local_head = remote_new["sha"]
                    converged = True
                    break
        if not converged:
            raise RuntimeError(
                f"API commit digest {remote_new['sha']} differs from local {local_head} for {repo.name}; refusing divergence"
            )
    api_expect(token, "PATCH", base + "/git/refs/heads/main", {"sha": local_head, "force": False})
    git(repo, "update-ref", "refs/remotes/origin/main", local_head)
    return "pushed-via-api"


def push_all(message: str | None = None) -> dict[str, str]:
    token = find_token()
    # Git's smart-HTTP endpoint accepts the OAuth token as a Basic password;
    # the header lives only on this child process, never in remote config.
    basic_auth = base64.b64encode(f"x-access-token:{token}".encode("ascii")).decode("ascii")
    result: dict[str, str] = {}
    for repo in REPOS:
        ensure_repo(repo)
        if message:
            commit_repo(repo, message)
        remote = git(repo, "remote", "get-url", "origin", check=False)
        if remote.returncode != 0:
            result[repo.name] = "skipped: no origin"
            continue
        local_head = git(repo, "rev-parse", "HEAD").stdout.strip()
        api_code, api_ref = github_api("GET", f"/repos/{GITHUB_OWNER}/{repo.name}/git/ref/heads/main", token)
        api_reachable = api_code == 200
        if api_reachable and api_ref["object"]["sha"] == local_head:
            result[repo.name] = "up-to-date"
            git(repo, "update-ref", "refs/remotes/origin/main", local_head)
            continue
        # One direct Git attempt; github.com:443 can be flaky even while the
        # REST API is healthy, so any failure falls through to Git Data API.
        proc = subprocess.run(
            [
                "git", "-C", str(repo),
                "-c", "credential.helper=",
                "-c", f"http.https://github.com/.extraHeader=AUTHORIZATION: basic {basic_auth}",
                "push", "-u", "origin", "main",
            ],
            text=True, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        if proc.returncode == 0:
            result[repo.name] = "pushed"
            continue
        try:
            result[repo.name] = push_via_git_data_api(repo, token, message)
        except Exception as exc:
            private = proc.stdout.replace(token, "<redacted>").replace(basic_auth, "<redacted>")
            raise RuntimeError(f"push failed for {repo.name}:\n{private}\nAPI fallback: {exc}")
    return result


def github_api(method: str, path: str, token: str, payload: dict[str, Any] | None = None) -> tuple[int, Any]:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "harness-sync-local-archive",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request("https://api.github.com" + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=40) as response:
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            body = json.loads(raw)
        except Exception:
            body = {"message": raw[:300]}
        return exc.code, body


def bootstrap_remote() -> dict[str, Any]:
    """Create only missing repositories, attach remotes, then push local mains.

    Refuses to overwrite a non-empty repository or to change repository
    visibility. Safe to rerun after a partial network failure.
    """
    token = find_token()
    code, user = github_api("GET", "/user", token)
    if code != 200 or not isinstance(user, dict):
        raise RuntimeError(f"GitHub authentication failed (HTTP {code}): {user}")
    login = user.get("login")
    if str(login).lower() != GITHUB_OWNER.lower():
        raise RuntimeError(f"authenticated as {login}, expected {GITHUB_OWNER}; refusing to publish under an unplanned owner")
    report: dict[str, Any] = {"owner": login, "repositories": {}, "push": {}}
    for repo in REPOS:
        name = repo.name
        private, description = REMOTE_POLICIES[name]
        code, existing = github_api("GET", f"/repos/{login}/{name}", token)
        if code == 404:
            code, created = github_api(
                "POST", "/user/repos", token,
                {"name": name, "description": description, "private": private, "has_issues": False, "has_wiki": False, "auto_init": False},
            )
            if code not in (200, 201):
                raise RuntimeError(f"failed to create {name} (HTTP {code}): {created}")
            report["repositories"][name] = {"action": "created", "private": created.get("private"), "url": created.get("html_url")}
        elif code == 200:
            if existing.get("private") != private:
                raise RuntimeError(f"{name} exists with private={existing.get('private')}, expected {private}; refusing visibility change")
            code_c, commits = github_api("GET", f"/repos/{login}/{name}/commits?per_page=1", token)
            if code_c == 200 and isinstance(commits, list) and commits:
                raise RuntimeError(f"{name} already has commits; refusing to overwrite unrelated history")
            if code_c not in (200, 409):
                raise RuntimeError(f"cannot inspect existing {name} history (HTTP {code_c}): {commits}")
            report["repositories"][name] = {"action": "existing-empty", "private": existing.get("private"), "url": existing.get("html_url")}
        else:
            raise RuntimeError(f"cannot inspect {name} (HTTP {code}): {existing}")
        url = f"https://github.com/{login}/{name}.git"
        git(repo, "remote", "remove", "origin", check=False)
        git(repo, "remote", "add", "origin", url)
        report["repositories"][name]["remote"] = url
    report["push"] = push_all()
    return report


def status() -> dict[str, Any]:
    rows: dict[str, Any] = {}
    for repo in REPOS:
        row: dict[str, Any] = {"exists": repo.exists()}
        if (repo / ".git").exists():
            row["branch"] = git(repo, "branch", "--show-current").stdout.strip()
            row["head"] = git(repo, "rev-parse", "--short", "HEAD", check=False).stdout.strip()
            row["dirty"] = bool(git(repo, "status", "--porcelain").stdout.strip())
            remote = git(repo, "remote", "get-url", "origin", check=False)
            row["origin"] = remote.stdout.strip() if remote.returncode == 0 else None
        rows[repo.name] = row
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("snapshot", help="refresh local snapshots")
    sub.add_parser("install-skills", help="install shared skills into local harnesses")
    sub.add_parser("sync-local", help="refresh the local announcement copy")
    sub.add_parser("status", help="show repository state")
    sub.add_parser("bootstrap", help="create planned GitHub repositories, set origins and push")
    p_sync = sub.add_parser("sync", help="snapshot, commit and push all repositories")
    p_sync.add_argument("--message", default="snapshot: refresh harness archives")
    args = parser.parse_args()

    if args.command == "snapshot":
        result = {
            "skills": snapshot_skills(),
            "codex_plugins": snapshot_codex_plugins(),
            "dsh_plugins": snapshot_dsh_plugins(),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "install-skills":
        print(json.dumps(install_skills(), ensure_ascii=False))
        return 0
    if args.command == "sync-local":
        print(sync_local_announcement())
        return 0
    if args.command == "status":
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return 0
    if args.command == "bootstrap":
        print(json.dumps(bootstrap_remote(), ensure_ascii=False, indent=2))
        return 0
    if args.command == "sync":
        snap = {
            "skills": snapshot_skills(),
            "codex_plugins": snapshot_codex_plugins(),
            "dsh_plugins": snapshot_dsh_plugins(),
        }
        pushes = push_all(args.message)
        print(json.dumps({"snapshot": snap, "push": pushes}, ensure_ascii=False, indent=2))
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
