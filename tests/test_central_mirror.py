"""What the JVM kits' mirror script does to a project's repository lists, read from Gradle itself.

Gradle runs offline in the kit's image, so no repository is asked for anything; only the wrapper fetches
Gradle's distribution. Needs Docker; without it these are skipped.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from spec_ledger.kits import kit_directory, load_kit
from support import needs_docker

pytestmark = needs_docker

WRAPPER = Path(__file__).parent / "oracle" / "fixtures" / "jvm-gradle-wrapper"
MIRROR = "https://maven-central.storage-download.googleapis.com/maven2/"
PORTAL = "https://plugins.gradle.org/m2"
NEXUS = "https://nexus.example/m2"
SETTINGS_PLUGIN = 'plugins { id("com.acme.settings") version "1" }\n'
BUILD_PLUGIN = 'plugins { id("com.acme.build") version "1" }\n'

# Prints the plugin repositories in force when each plugin is resolved, and each other list at the end.
PROBE = """
import groovy.json.JsonOutput
def show = { name, repositories ->
    println 'LIST ' + JsonOutput.toJson([name, repositories.collect { it.url.toString() }])
}
beforeSettings { settings ->
    settings.pluginManagement.resolutionStrategy.eachPlugin { details ->
        show(details.requested.id.id, settings.pluginManagement.repositories)
    }
}
settingsEvaluated { settings ->
    show('dependencyResolutionManagement', settings.dependencyResolutionManagement.repositories)
}
projectsEvaluated { gradle ->
    show('project', gradle.rootProject.repositories)
    show('buildscript', gradle.rootProject.buildscript.repositories)
}
"""


def plugin_repositories(declared: str) -> str:
    return f"pluginManagement {{ repositories {{ {declared} }} }}\n"


FILTERED_PORTAL = 'gradlePluginPortal { content { excludeGroupByRegex("com\\\\.acme.*") } }'

# Each project: its settings.gradle.kts, its build.gradle.kts, the list to read, and what that list must hold.
PROJECTS = {
    "settings plugin, no list declared": (SETTINGS_PLUGIN, "", "com.acme.settings", [MIRROR, PORTAL]),
    "build plugin, no list declared": ("", BUILD_PLUGIN, "com.acme.build", [MIRROR, PORTAL]),
    "filtered portal before a private repository, build plugin": (
        plugin_repositories(f'{FILTERED_PORTAL}; maven {{ url = uri("{NEXUS}") }}'),
        BUILD_PLUGIN,
        "com.acme.build",
        [PORTAL, NEXUS],
    ),
    "filtered portal before a private repository, settings plugin": (
        plugin_repositories(f'{FILTERED_PORTAL}; maven {{ url = uri("{NEXUS}") }}') + SETTINGS_PLUGIN,
        "",
        "com.acme.settings",
        [PORTAL, NEXUS],
    ),
    "private repository alone": (
        plugin_repositories(f'maven {{ url = uri("{NEXUS}") }}'),
        BUILD_PLUGIN,
        "com.acme.build",
        [NEXUS],
    ),
    "Maven Central declared for plugins": (
        plugin_repositories(f'maven {{ url = uri("{NEXUS}") }}; mavenCentral(); gradlePluginPortal()'),
        BUILD_PLUGIN,
        "com.acme.build",
        [NEXUS, MIRROR, PORTAL],
    ),
    "project repositories": (
        "",
        f'repositories {{ maven("{NEXUS}"); mavenCentral(); maven("https://repo1.maven.org/maven2") }}',
        "project",
        [NEXUS, MIRROR, MIRROR],
    ),
    "buildscript repositories": (
        "",
        f'buildscript {{ repositories {{ mavenCentral(); maven("{NEXUS}") }} }}',
        "buildscript",
        [MIRROR, NEXUS],
    ),
    "repositories declared in the settings": (
        f'dependencyResolutionManagement {{ repositories {{ maven("{NEXUS}"); mavenCentral() }} }}',
        "",
        "dependencyResolutionManagement",
        [NEXUS, MIRROR],
    ),
}


@pytest.fixture(scope="module")
def outputs(tmp_path_factory) -> dict[str, str]:
    """What Gradle printed for each project. One container runs them all, because starting Gradle is slow."""
    folder = tmp_path_factory.mktemp("mirror")
    (folder / "probe.gradle").write_text(PROBE, encoding="utf-8")
    shutil.copy2(kit_directory("java") / "central-mirror.gradle", folder)
    for number, (settings, build, _, _) in enumerate(PROJECTS.values()):
        project = folder / str(number)
        shutil.copytree(WRAPPER, project)
        (project / "settings.gradle.kts").write_text(settings, encoding="utf-8")
        (project / "build.gradle.kts").write_text(build, encoding="utf-8")
    script = (
        "cp -r /given /tmp/work; export GRADLE_USER_HOME=/tmp/home; for n in $(seq 0 $1); do "
        "cd /tmp/work/$n; echo PROJECT; "
        "sh ./gradlew --offline -q -I ../central-mirror.gradle -I ../probe.gradle help 2>&1; done"
    )
    image = load_kit(kit_directory("java")).image
    command = ["docker", "run", "--rm", "--volume", f"{folder}:/given:ro", image]
    command += ["sh", "-c", script, "sh", str(len(PROJECTS) - 1)]
    finished = subprocess.run(command, capture_output=True, text=True, timeout=300)
    printed = finished.stdout.split("PROJECT\n")[1:]
    assert len(printed) == len(PROJECTS), finished.stdout + finished.stderr
    return dict(zip(PROJECTS, printed, strict=True))


@pytest.mark.parametrize("name", PROJECTS)
def test_mirror_script_repository_list_keeps_the_projects_own_order(outputs, name):
    _, _, wanted, expected = PROJECTS[name]

    lists = [json.loads(line[5:]) for line in outputs[name].splitlines() if line.startswith("LIST ")]

    assert [urls for shown, urls in lists if shown == wanted] == [expected], outputs[name]
