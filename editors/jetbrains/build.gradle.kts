// Builds the spec-ledger plugin for JetBrains IDEs: a thin client that starts `spec-ledger lsp` through LSP4IJ.
import org.jetbrains.intellij.platform.gradle.IntelliJPlatformType
import org.jetbrains.intellij.platform.gradle.tasks.VerifyPluginTask
plugins {
    java
    id("org.jetbrains.intellij.platform") version "2.20.1"
}

group = "io.github.awalsh128.specledger"
version = "0.0.0"

// IntelliJ 2024.2 (build 242), the oldest the plugin supports and the oldest LSP4IJ supports, runs on Java 21.
java {
    toolchain {
        languageVersion = JavaLanguageVersion.of(21)
    }
}

repositories {
    mavenCentral()
    intellijPlatform {
        defaultRepositories()
    }
}

dependencies {
    intellijPlatform {
        intellijIdeaCommunity("2024.2.6")
        bundledPlugin("org.intellij.plugins.markdown")
        plugin("com.redhat.devtools.lsp4ij:0.30.3")
    }
    testImplementation("org.junit.jupiter:junit-jupiter:6.1.3")
    testRuntimeOnly("org.junit.platform:junit-platform-launcher")
}

intellijPlatform {
    pluginConfiguration {
        ideaVersion {
            sinceBuild = "242"
            untilBuild = provider { null }
        }
    }
    pluginVerification {
        // APIs the newest IDE will remove count as failures, not only broken ones.
        failureLevel = listOf(
            VerifyPluginTask.FailureLevel.COMPATIBILITY_PROBLEMS,
            VerifyPluginTask.FailureLevel.INVALID_PLUGIN,
            VerifyPluginTask.FailureLevel.SCHEDULED_FOR_REMOVAL_API_USAGES,
        )
        // The oldest IDE the plugin supports and the newest release; every IDE between shares their APIs.
        ides {
            create(IntelliJPlatformType.IntellijIdeaCommunity, "2024.2.6")
            create(IntelliJPlatformType.IntellijIdea, "2026.3.1")
        }
    }
}

// CI's dependency audit runs with -PauditLocks and --write-locks: Gradle then writes gradle.lockfile, listing
// every resolved dependency, for the scanner to read. The lockfile is not committed.
if (providers.gradleProperty("auditLocks").isPresent) {
    val audited = setOf("compileClasspath", "runtimeClasspath", "testCompileClasspath", "testRuntimeClasspath")
    configurations.matching { it.name in audited }.configureEach {
        resolutionStrategy.activateDependencyLocking()
    }
}

tasks.test {
    useJUnitPlatform()
}
