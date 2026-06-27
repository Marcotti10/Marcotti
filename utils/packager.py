import os
import shutil
import zipfile
from pathlib import Path


def package_as_folder(source_dir: Path, dest_dir: Path) -> Path:
    target = dest_dir / source_dir.name
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source_dir, target)
    return target


def package_as_zip(source_dir: Path, dest_dir: Path) -> Path:
    zip_path = dest_dir / f"{source_dir.name}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for file in source_dir.rglob("*"):
            if file.is_file():
                zf.write(file, file.relative_to(source_dir.parent))
    return zip_path


def open_folder(path: Path) -> None:
    import sys
    folder = path if path.is_dir() else path.parent
    if sys.platform == "win32":
        os.startfile(folder)
    elif sys.platform == "darwin":
        os.system(f'open "{folder}"')
    else:
        os.system(f'xdg-open "{folder}"')
