"""Reassemble the three AquaScope checkpoints using only the standard library."""
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


def restore(parts, models):
    manifest = json.loads((parts / "manifest.json").read_text(encoding="utf-8"))
    for name, record in manifest.items():
        target = models / name
        if not target.resolve().is_relative_to(models.resolve()):
            raise ValueError(name)
        if target.exists():
            with target.open("rb") as src:
                if hashlib.file_digest(src, "sha256").hexdigest() != record["sha256"]:
                    raise FileExistsError(f"Different checkpoint already exists: {target}")
            print("Verified", name)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with NamedTemporaryFile(dir=target.parent, delete=False) as out:
            temp = Path(out.name)
        try:
            with temp.open("wb") as stream:
                for filename in record["parts"]:
                    if Path(filename).name != filename:
                        raise ValueError(filename)
                    data = (parts / filename).read_bytes()
                    digest.update(data)
                    stream.write(data)
            if digest.hexdigest() != record["sha256"]:
                raise ValueError(f"SHA-256 mismatch: {name}")
            temp.rename(target)
            print("Restored", name)
        finally:
            temp.unlink(missing_ok=True)


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent
    restore(folder, folder.parent)
