import argparse
import os
import tarfile
import tempfile
import shutil
import subprocess
import hashlib
from .save import save_repo_to_text

def get_all_file_types(work_dir):
    file_types = {}
    try:
        result = subprocess.run(
            ["find", work_dir, "-type", "f", "-exec", "file", "--brief", "--", "{}", "+"],
            capture_output=True, text=True
        )
        output_lines = result.stdout.strip().split('\n')
        # Get all file paths in the same order as output
        find_result = subprocess.run(["find", work_dir, "-type", "f"], capture_output=True, text=True)
        file_paths = find_result.stdout.strip().split('\n')
        for path, ftype in zip(file_paths, output_lines):
            file_types[path] = ftype
    except Exception:
        pass
    return file_types

def extract_or_copy_to_workdir(fs_path, work_dir):
    if os.path.isdir(fs_path):
        # Copy directory contents to work_dir, preserving symlinks
        for item in os.listdir(fs_path):
            s = os.path.join(fs_path, item)
            d = os.path.join(work_dir, item)
            if os.path.islink(s):
                target = os.readlink(s)
                os.symlink(target, d)
            elif os.path.isdir(s):
                shutil.copytree(s, d, symlinks=True)
            else:
                shutil.copy2(s, d)
    elif tarfile.is_tarfile(fs_path):
        with tarfile.open(fs_path, 'r:*') as tar:
            tar.extractall(path=work_dir)
    else:
        raise ValueError("Unsupported filesystem input: must be a directory or tar archive.")

def replace_symlinks_with_text(work_dir):
    for root, dirs, files in os.walk(work_dir):
        for name in files + dirs:
            path = os.path.join(root, name)
            if os.path.islink(path):
                target = os.readlink(path)
                # Remove the symlink
                os.unlink(path)
                # Write the replacement file
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(f"symlink -> {target}\n")

def hash_file(filepath):
    hasher = hashlib.sha256()
    try:
        with open(filepath, 'rb') as f:
            for chunk in iter(lambda: f.read(8192), b''):
                hasher.update(chunk)
        return hasher.hexdigest()
    except Exception:
        return None

def decompile_elf_files(elf_files, work_dir):
    import tempfile
    # Hash ELF files and skip duplicates
    seen_hashes = {}
    unique_elfs = []
    for elf_path in elf_files:
        h = hash_file(elf_path)
        if h and h not in seen_hashes:
            seen_hashes[h] = elf_path
            unique_elfs.append(elf_path)
        else:
            print(f"Skipping duplicate ELF: {elf_path}")
    if not unique_elfs:
        return
    batch_size = 100
    with tempfile.TemporaryDirectory() as decomp_dir:
        for i in range(0, len(unique_elfs), batch_size):
            batch = unique_elfs[i:i+batch_size]
            try:
                subprocess.run([
                    "qlyz", "decompile", "--out", decomp_dir, "--jobs", str(10), *batch
                ], check=True)
                for elf_path in batch:
                    decompiled_path = os.path.join(
                        decomp_dir, os.path.basename(elf_path) + ".decompile"
                    )
                    if os.path.exists(decompiled_path):
                        # Avoid clobbering: if target exists, add suffix
                        target_path = elf_path
                        if os.path.exists(target_path):
                            os.remove(target_path)
                        else:
                            base, ext = os.path.splitext(target_path)
                            j = 1
                            while os.path.exists(target_path):
                                target_path = f"{base}_decompiled{j}{ext}"
                                j += 1
                        shutil.move(decompiled_path, target_path)
            except Exception as e:
                print(f"Failed to batch decompile: {e}")

def main():
    parser = argparse.ArgumentParser(description="Convert a filesystem structure to a text representation.")
    parser.add_argument("filesystem", help="Path to the root of the filesystem to convert.")
    parser.add_argument("-o", "--output", help="Output file name (default: <filesystem>.txt)")
    parser.add_argument("-i", "--in-place", action="store_true", help="Edit the directory in place (if input is a directory)")
    args = parser.parse_args()

    fs_path = args.filesystem
    if args.output:
        output_file = args.output
    else:
        fs_name = os.path.basename(os.path.normpath(fs_path))
        output_file = f"{fs_name}.txt"

    # Determine working directory
    use_in_place = args.in_place and os.path.isdir(fs_path)
    if use_in_place:
        work_dir = fs_path
        temp_dir = None
    else:
        temp_dir = tempfile.mkdtemp()
        extract_or_copy_to_workdir(fs_path, temp_dir)
        work_dir = temp_dir

    try:
        print(f"Working directory: {work_dir}")
        print(f"Output file: {output_file}")

        # replace_symlinks_with_text(work_dir)

        file_types = get_all_file_types(work_dir)
        elf_files = [path for path, ftype in file_types.items() if "ELF" in ftype]
        if elf_files:
            print(f"Found ELF files: {elf_files}")
            decompile_elf_files(elf_files, work_dir)

        save_repo_to_text(
            path=work_dir,
            output_dir=None,
            to_stdout=False,
            cli_ignore_patterns=None,
            skip_binary=True,
            output_json=True,
        )
        # Move or rename the output file if needed
        default_output = os.path.join(work_dir, os.path.basename(work_dir) + '.txt')
        if os.path.exists(default_output) and default_output != output_file:
            shutil.move(default_output, output_file)
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir)

if __name__ == "__main__":
    main()
