# Feature Specification: Child fares

**Feature Branch**: `001-child-fares`
**Created**: 2026-12-07
**Status**: Draft
**Input**: User description: "Children ride for half the adult fare."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Buy a child's ticket (Priority: P1)

A parent buys a ticket for a child and pays half of the adult fare for the same trip.

**Why this priority**: Families are a large share of riders, and the half fare is advertised.

**Independent Test**: Price one trip for an adult and for a child and compare the two amounts.

**Acceptance Scenarios**:

1. **Given** an adult fare of 300 cents, **When** a rider aged 8 buys a ticket, **Then** the fare is 150 cents.
2. **Given** an adult fare of 300 cents, **When** a rider aged 30 buys a ticket, **Then** the fare is 300 cents.

### Edge Cases

- What happens when half the adult fare is not a whole number of cents?

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST charge riders under 12 years old half the adult fare.
- **FR-002**: System MUST charge riders aged 12 and over the full adult fare.
- **FR-003**: System MUST round a half fare to the nearest cent.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A child's fare is never more than the adult fare for the same trip.
