// Lets Gradle download the Java 21 toolchain the IntelliJ Platform plugin asks for when none is installed.
plugins {
    id("org.gradle.toolchains.foojay-resolver-convention") version "1.0.0"
}

rootProject.name = "spec-ledger-jetbrains"
