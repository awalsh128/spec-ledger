# Requirements Document

## Introduction

A small lending library charges a fee when a borrowed book comes back late. This feature works out that fee from the number of days the book is overdue.

## Requirements

### Requirement 1

**User Story:** As a librarian, I want late returns charged by the day, so that members bring books back on time.

#### Acceptance Criteria

1. WHEN a book is returned on or before its due date THEN the system SHALL charge no late fee.
2. WHEN a book is returned within the 2-day grace period after its due date THEN the system SHALL charge no late fee.
3. WHEN a book is returned after the grace period THEN the system SHALL charge 25 cents for each day late.
4. IF the late fee would exceed 500 cents THEN the system SHALL charge 500 cents.
