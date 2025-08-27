# This is very similar to the implementation in repo-to-text. We keep the same license.

import os
import json
import subprocess
import shutil
from typing import Optional, List, Dict, Any

# Use yamlcore for YAML support
try:
    import yamlcore  # type: ignore
    yaml = yamlcore.yaml  # Use yaml from yamlcore
except Exception:
    yamlcore = None  # type: ignore
    yaml = None

def _run_tree_command(path: str, prefix: str = "") -> str:
    print(path)
    """Recursively list directory contents with symlink targets, similar to tree."""
    entries = []
    try:
        items = sorted(os.listdir(path))
    except Exception:
        return ""
    for idx, name in enumerate(items):
        print(name)
        full_path = os.path.join(path, name)
        connector = "└── " if idx == len(items) - 1 else "├── "
        line_prefix = prefix + connector
        if os.path.islink(full_path):
            target = os.readlink(full_path)
            entries.append(f"{line_prefix}{name} -> {target}")
        elif os.path.isdir(full_path):
            entries.append(f"{line_prefix}{name}/")
            sub_prefix = prefix + ("    " if idx == len(items) - 1 else "│   ")
            sub_tree = _run_tree_command(full_path, sub_prefix)
            if sub_tree:
                entries.append(sub_tree)
        else:
            entries.append(f"{line_prefix}{name}")
    return "\n".join(entries)


def _setup_yamlcore_multiline():
    if yaml is None:
        return

    def str_presenter(dumper, data):
        # Decode bytes as latin1 and always use literal block style
        p = data
        if "\n" in p:
            return dumper.represent_scalar('tag:yaml.org,2002:str', p, style='|')
        return dumper.represent_scalar('tag:yaml.org,2002:str', p)
    def bytes_presenter(dumper, data):
        # Decode bytes as latin1 and always use literal block style
        p = data.decode('latin1')
        if "\n" in p:
            return dumper.represent_scalar('tag:yaml.org,2002:str', p, style='|')
        return dumper.represent_scalar('tag:yaml.org,2002:str', p)

    try:
        yaml.SafeDumper.add_representer(str, str_presenter)
        yaml.SafeDumper.add_representer(bytes, bytes_presenter)
    except Exception:
        pass


def save_repo_to_text(
    path: str = '.',
    output_dir: Optional[str] = None,
    to_stdout: bool = False,
    cli_ignore_patterns: Optional[List[str]] = None,  # kept for API compatibility, unused
    skip_binary: bool = True,
    output_json: bool = True,
) -> str:
    """Minimal saver: emits a single document with directory structure and files.

    - Always respects `skip_binary` (defaults True)
    - YAML output by default (falls back to JSON if yamlcore unavailable)
    - Ignores .gitignore and other complex settings for simplicity
    """
    # Normalize path and project name
    abs_path = os.path.abspath(path)
    project_name = os.path.basename(abs_path)

    # Directory structure
    tree_structure = _run_tree_command(abs_path)

    # Files payload
    files_json: List[Dict[str, Any]] = []
    for root, _, files in os.walk(abs_path):
        # Stable ordering
        files.sort()
        for filename in files:
            file_path = os.path.join(root, filename)
            rel_path = os.path.relpath(file_path, abs_path).replace('\\', '/')
            entry: Dict[str, Any] = {"full_path": rel_path}
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    text = f.read()
                # Assign raw string; custom representer will handle multiline style
                entry["content"] = text
            except UnicodeDecodeError:
                if skip_binary:
                    entry["content"] = "binary content skipped"
                else:
                    with open(file_path, 'rb') as f_bin:
                        entry["content"] = f_bin.read().decode('latin1')
            except FileNotFoundError:
                # File may have been removed or is a broken symlink; skip silently
                continue
            files_json.append(entry)

    payload = {
        "directory_structure": tree_structure,
        "files": files_json,
    }

    # Dump as YAML (prefer), fallback to JSON if yamlcore not installed
    if yaml is not None:
        _setup_yamlcore_multiline()
        output = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True, default_flow_style=False, width=4096)
    else:
        output = json.dumps(payload, ensure_ascii=False, indent=2)

    if to_stdout:
        print(output, end='')
        return output

    # Choose output location and filename
    base_dir = output_dir if output_dir else os.getcwd()
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir)

    # Default to deterministic name based on input folder
    if yamlcore is not None:
        filename = f"{project_name}.yaml"
    else:
        filename = f"{project_name}.json" if output_json else f"{project_name}.txt"
    full_path = os.path.join(base_dir, filename)

    with open(full_path, 'w', encoding='utf-8') as f:
        f.write(output)

    if yamlcore is not None:
        print(f"[SUCCESS] Saved YAML to \"{os.path.basename(full_path)}\"")
    else:
        print(f"[SUCCESS] Saved JSON to \"{os.path.basename(full_path)}\"")
    return full_path
