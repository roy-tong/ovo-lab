from pathlib import Path
import tempfile

from setuptools import find_packages, setup
from setuptools.command.build_py import build_py

ROOT = Path(__file__).resolve().parent


class BuildPy(build_py):
    def run(self):
        super().run()
        for package in ("ovo_acceptance", "ovo_content"):
            self.copy_tree(str(ROOT / "contracts"), str(Path(self.build_lib) / package / "contracts"))
        self.copy_tree(str(ROOT / "knowledge"), str(Path(self.build_lib) / "ovo_content" / "knowledge"))
        cases = ROOT / "benchmarks" / "cases"
        if cases.is_dir():
            import sys
            sys.path.insert(0, str(ROOT))
            from ovo_eval import export
            with tempfile.TemporaryDirectory() as tmp:
                public = Path(tmp) / "benchmarks"
                try:
                    export.export_suite(ROOT / "benchmarks", "flagship", public,
                                        classification="synthetic",
                                        approved_by="release-build", strict=False)
                except ValueError:
                    public = None
                if public is not None:
                    self.copy_tree(str(public), str(Path(self.build_lib) / "ovo_eval" / "benchmarks"))
        self.copy_tree(str(ROOT / "eval_policies"),
                       str(Path(self.build_lib) / "ovo_eval" / "eval_policies"))


EXTRAS_REQUIRE = {
    "content": ["pypdf>=4.0", "python-docx>=1.0", "openpyxl>=3.1", "Pillow>=10.0"],
    "deck": ["Pillow>=10.0", "python-pptx>=0.6.23"],
    "runtime": ["playwright>=1.40"],
    "eval": ["jsonschema>=4.18"],
    "telemetry": [],
}
EXTRAS_REQUIRE["all"] = sorted({dep for deps in EXTRAS_REQUIRE.values() for dep in deps})


setup(
    name="ovo-lab",
    version="1.10.1",
    description="OVO Lab shared contracts, acceptance, content knowledge, research registry and evaluation engine",
    long_description=(ROOT / "README.md").read_text(encoding="utf-8"),
    long_description_content_type="text/markdown",
    python_requires=">=3.9",
    license="MIT",
    install_requires=[],
    extras_require=EXTRAS_REQUIRE,
    packages=find_packages(exclude=("tests", "tests.*", "scripts", "scripts.*")),
    package_data={"ovo_acceptance": ["contracts/*.json"],
                  "ovo_content": ["contracts/*.json", "knowledge/*.json", "knowledge/*/*.json"],
                  "ovo_eval": ["eval_policies/*.json"]},
    cmdclass={"build_py": BuildPy},
    entry_points={"console_scripts": ["ovo-lab=ovo_acceptance.cli:main",
                                       "ovo-content=ovo_content.cli:main",
                                       "ovo-eval=ovo_eval.cli:main",
                                       "ovo-telemetry=ovo_telemetry.cli:main"]},
)
