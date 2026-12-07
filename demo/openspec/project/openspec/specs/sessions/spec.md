# sessions Specification

## Purpose

Sign members out of the web app when they leave it idle, so that an unattended screen does not stay signed in.

## Requirements

### Requirement: Idle sign-out

The system SHALL sign a member out after 15 minutes without activity.

#### Scenario: Member leaves the app idle

- **GIVEN** a member is signed in
- **WHEN** 20 minutes pass with no activity
- **THEN** the member is signed out

#### Scenario: Member is active

- **GIVEN** a member is signed in
- **WHEN** 5 minutes pass with no activity
- **THEN** the member stays signed in
