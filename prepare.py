"""Build an isolated, testable skill from the current checkout and pinned assets."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "pdf-preprocessing.zip"
ASSET_VERSION = "0846073747a256d9ae21cfdb91da302309c17b2b9b15b79cb0c4d8a21f4002a1"
MODELS = ("eng", "jpn", "chi_sim", "chi_tra", "jpn_vert", "chi_sim_vert", "chi_tra_vert")


def build(target):
    if target.exists():
        raise FileExistsError(f"Choose a new output directory: {target}")
    if sha256(ARCHIVE.read_bytes()).hexdigest() != ASSET_VERSION:
        raise ValueError("Asset archive digest mismatch")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as tmp, ZipFile(ARCHIVE) as source:
        stage = Path(tmp) / "project"
        skill = stage / "skill/pdf-preprocessing"
        for name in ("agents/openai.yaml", "assets/icon.svg", "references/mineru.md",
                     "assets/tessdata/LICENSE", "assets/tessdata/SHA256SUMS",
                     *(f"assets/tessdata/{model}.traineddata" for model in MODELS)):
            path = skill / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(source.read("pdf-preprocessing/skill/pdf-preprocessing/" + name))
        data = skill / "assets/tessdata"
        for line in (data / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
            expected, model = line.split()
            if model not in {m + ".traineddata" for m in MODELS}:
                raise ValueError("Unexpected model name")
            if sha256((data / model).read_bytes()).hexdigest() != expected:
                raise ValueError(f"Model digest mismatch: {model}")
        for folder, files in (
            (stage, ("requirements.txt", "LICENSE", "README.md", "README.en.md", "README.zh-CN.md", "validation.md", "validation.en.md", "validation.zh-CN.md", "ROADMAP.md", "DEPENDENCIES.md")),
            (skill, ("SKILL.md",)),
            (skill / "scripts", ("preprocess.py", "search.py", "visual_inventory.py")),
            (stage / "tests", ("smoke.py", "regressions.py")),
            (stage / "benchmarks", ("layout.py", "measure.py", "synthetic.py")),
        ):
            folder.mkdir(parents=True, exist_ok=True)
            for name in files:
                copyfile(ROOT / name, folder / name)
        stage.rename(target)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "work/build",
                        help="New output directory (default: work/build)")
    args = parser.parse_args()
    try:
        build(args.out.resolve())
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print(args.out.resolve())
