"""Plan PR 6: `init --detect` proposes source roots for each shipped kit a folder uses, and `doctor` checks
the image of each kit the project uses. A CMake project is supported when its CMakeLists.txt is in the project's
top folder; one that is only in a subfolder is reported as not supported. A Python-only project's doctor output
does not change.

New public surface these tests pin:
  detect(root).source_roots -> the source roots proposed for each kit the folder uses, no duplicates
  detect(root).notes -> human notes; a CMakeLists.txt only in a subfolder has a note that says it is not supported
  run_doctor(project, probe, python_version) -> one check per kit the project uses, named "<kit> image",
      whose fix is the `docker pull` of the kit's pinned image when the image is missing
"""

import pytest
from spec_ledger.detect import detect
from spec_ledger.doctor import CommandResult, run_doctor

CPP_IMAGE = "gcc@sha256:ae5dd864170e7b0829922d8f25a9bf69443d304ef2b86aef6f86b858a4899779"
GO_IMAGE = "golang@sha256:d4287285014a0f2664e06158c254c19ac707abbdc2120e66cf6a5b6b6d29ed8f"
TYPESCRIPT_IMAGE = "node@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070"
SUPPORTED = (3, 12)
LEDGER = "specs: [spec.md]\nsource_roots: [src]\nlimits:\n  case_seconds: 2\n  process_seconds: 600\n"


class Machine:
    """Docker answers, and every image is present unless `missing` names one. It records each command."""

    def __init__(self, missing=()):
        self.missing = tuple(missing)
        self.ran: list[list[str]] = []

    def run(self, command):
        self.ran.append(list(command))
        if command[:2] == ["docker", "image"] and any(name in command for name in self.missing):
            return CommandResult(1, "")
        return CommandResult(0, "")

    def can_reach(self, host, port):
        return True


def by_name(checks):
    return {check.name: check for check in checks}


def write(root, path, text=""):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


@pytest.fixture
def project(tmp_path):
    write(tmp_path, "spec.md", "# Pricing\n")
    return tmp_path


def test_typescript_project_proposes_src_as_its_source_root(project):
    write(project, "package.json", '{"name": "pricing"}\n')
    write(project, "src/price.ts", "export function price(x: number) { return x; }\n")

    assert detect(project).source_roots == ("src",)


def test_gradle_java_project_proposes_its_main_java_folder(project):
    write(project, "gradlew", "#!/bin/sh\n")
    write(project, "settings.gradle", "rootProject.name = 'pricing'\n")
    write(project, "src/main/java/Pricing.java", "class Pricing {}\n")

    assert detect(project).source_roots == ("src/main/java",)


def test_gradle_kotlin_project_proposes_its_main_kotlin_folder(project):
    write(project, "gradlew", "#!/bin/sh\n")
    write(project, "settings.gradle.kts", 'rootProject.name = "pricing"\n')
    write(project, "src/main/kotlin/Pricing.kt", "class Pricing\n")

    assert detect(project).source_roots == ("src/main/kotlin",)


def test_plain_cpp_project_proposes_src(project):
    write(project, "src/pricing.cpp", "int price() { return 1; }\n")

    assert detect(project).source_roots == ("src",)


def test_go_module_proposes_the_folder_that_holds_its_go_mod(project):
    write(project, "go.mod", "module example.com/shop\n\ngo 1.24\n")
    write(project, "pricing/pricing.go", "package pricing\n")

    assert detect(project).source_roots == (".",)


def test_go_files_without_a_go_mod_propose_no_source_root_and_say_why(project):
    write(project, "pricing/pricing.go", "package pricing\n")

    proposal = detect(project)

    assert proposal.source_roots == ()
    assert any("go.mod" in note for note in proposal.notes)


def test_python_and_typescript_project_proposes_both_source_roots(project):
    write(project, "pyproject.toml", '[tool.setuptools.packages.find]\nwhere = ["py"]\n')
    write(project, "py/pricing.py", "def price():\n    return 1\n")
    write(project, "package.json", '{"name": "pricing"}\n')
    write(project, "src/price.ts", "export const price = 1;\n")

    assert set(detect(project).source_roots) == {"py", "src"}


def test_cmake_project_proposes_its_source_and_header_folders(project):
    write(project, "CMakeLists.txt", "project(pricing)\n")
    write(project, "src/pricing.cpp", "int price() { return 1; }\n")
    write(project, "include/shop/pricing.h", "int price();\n")

    proposal = detect(project)

    assert set(proposal.source_roots) == {"src", "include"}
    assert not any("not supported" in note for note in proposal.notes)


def test_doctor_does_not_report_a_build_system_for_a_top_level_cmake_file(project):
    write(project, "CMakeLists.txt", "project(pricing)\n")
    write(project, "pricing.cpp", "int price() { return 1; }\n")
    write(project, "spec-ledger.yaml", "specs: [spec.md]\nsource_roots: [.]\n")

    assert "build system" not in by_name(run_doctor(project, Machine(), SUPPORTED))


def test_cmake_file_only_in_a_subfolder_proposes_no_source_root_and_says_it_is_not_supported(project):
    write(project, "src/CMakeLists.txt", "project(pricing)\n")
    write(project, "src/pricing.cpp", "int price() { return 1; }\n")

    proposal = detect(project)

    assert proposal.source_roots == ()
    assert any("CMake" in note and "not supported" in note for note in proposal.notes)


def test_doctor_checks_the_image_of_the_cpp_kit_a_project_uses(project):
    write(project, "src/pricing.cpp", "int price() { return 1; }\n")
    machine = Machine()

    check = by_name(run_doctor(project, machine, SUPPORTED))["C++ image"]

    assert check.status == "ok"
    assert any(CPP_IMAGE in command for command in machine.ran)


def test_doctor_checks_the_image_of_the_go_kit_a_project_uses(project):
    write(project, "go.mod", "module example.com/shop\n\ngo 1.24\n")
    write(project, "pricing/pricing.go", "package pricing\n")
    machine = Machine()

    check = by_name(run_doctor(project, machine, SUPPORTED))["Go image"]

    assert check.status == "ok"
    assert any(GO_IMAGE in command for command in machine.ran)


def test_doctor_reports_go_files_without_a_go_mod(project):
    write(project, "pricing/pricing.go", "package pricing\n")

    check = by_name(run_doctor(project, Machine(), SUPPORTED))["go.mod"]

    assert check.status == "failed"
    assert "go mod init" in check.fix


def test_a_missing_kit_image_is_reported_with_its_pull_command(project):
    write(project, "package.json", '{"name": "pricing"}\n')
    write(project, "src/price.ts", "export const price = 1;\n")

    check = by_name(run_doctor(project, Machine(missing=[TYPESCRIPT_IMAGE]), SUPPORTED))["TypeScript image"]

    assert check.status == "failed"
    assert check.fix == f"docker pull {TYPESCRIPT_IMAGE}"


def test_a_python_only_project_adds_no_kit_image_check(project):
    write(project, "src/pricing.py", "def price():\n    return 1\n")

    names = set(by_name(run_doctor(project, Machine(), SUPPORTED)))

    assert names == {"python", "git", "docker", "image", "network"}
