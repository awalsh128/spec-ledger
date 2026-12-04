# Requirements Document - Invoice Extraction System

## Introduction

The Invoice Extraction System automatically detects invoice documents, extracts key financial information (vendor, date, amount), and maintains a structured expense tracking database. The system provides automated data extraction with manual review fallback for complex cases.

## Glossary

- **Invoice Detector**: The component that identifies files containing invoice content
- **Invoice Extractor**: The component that parses invoice text to extract structured data
- **Expense Database**: A CSV file storing extracted invoice information
- **Vendor**: The business or individual that issued the invoice
- **Invoice Date**: The date the invoice was issued in ISO format (YYYY-MM-DD)
- **Invoice Amount**: The total amount due, normalized to decimal with two fractional digits
- **Manual Review Queue**: A markdown file listing invoices that failed automatic extraction
- **Invoice Cue**: A keyword or pattern indicating invoice content (invoice, receipt, tax invoice, bill)
- **Currency Pattern**: A regex pattern matching currency symbols or codes (₹, INR, Rs.)
- **PDF Extractor**: A component that extracts text content from PDF files
- **OCR Engine**: An optional component for extracting text from image-based PDFs

## Requirements

### Requirement 1

**User Story:** As a user, I want invoices automatically detected in my files, so that I don't have to manually identify which documents are invoices.

#### Acceptance Criteria

1. WHEN a file contains the text "invoice", "receipt", "tax invoice", or "bill" (case-insensitive), THE Invoice Detector SHALL flag it as an invoice
2. WHEN a file contains currency patterns matching ₹, INR, or Rs., THE Invoice Detector SHALL flag it as an invoice
3. WHEN a file is flagged as an invoice, THE Invoice Detector SHALL pass it to the Invoice Extractor for processing
4. WHEN invoice detection fails due to file read errors, THE Invoice Detector SHALL log the error and continue processing other files

### Requirement 2

**User Story:** As a user, I want vendor information extracted from invoices, so that I can track which businesses I've paid.

#### Acceptance Criteria

1. WHEN extracting invoice data, THE Invoice Extractor SHALL search for vendor names using regex patterns with named group "vendor"
2. WHEN multiple vendor patterns match, THE Invoice Extractor SHALL use the first match found
3. WHEN no vendor is found, THE Invoice Extractor SHALL record "Unknown Vendor" in the manual review queue
4. WHEN a vendor name is extracted, THE Invoice Extractor SHALL trim whitespace and normalize to title case

### Requirement 3

**User Story:** As a user, I want invoice dates extracted and normalized, so that I can sort and filter expenses by date.

#### Acceptance Criteria

1. WHEN extracting invoice data, THE Invoice Extractor SHALL search for dates using regex patterns with named group "date"
2. WHEN a date is found, THE Invoice Extractor SHALL normalize it to ISO format YYYY-MM-DD
3. WHEN date parsing fails, THE Invoice Extractor SHALL record the invoice in the manual review queue with the parsing error
4. WHEN multiple date formats are present, THE Invoice Extractor SHALL prioritize dates labeled as "Invoice Date" or "Date"

### Requirement 4

**User Story:** As a user, I want invoice amounts extracted and normalized, so that I can calculate total expenses accurately.

#### Acceptance Criteria

1. WHEN extracting invoice data, THE Invoice Extractor SHALL search for amounts using regex patterns with named group "amount"
2. WHEN an amount is found, THE Invoice Extractor SHALL normalize it to decimal format with exactly two fractional digits
3. WHEN amount parsing fails, THE Invoice Extractor SHALL record the invoice in the manual review queue with the parsing error
4. WHEN multiple amounts are present, THE Invoice Extractor SHALL prioritize amounts labeled as "Total" or "Amount Due"
5. WHEN normalizing amounts, THE Invoice Extractor SHALL use Python Decimal type to prevent floating-point errors

### Requirement 5

**User Story:** As a user, I want extracted invoice data saved to a CSV file, so that I can import it into spreadsheet applications.

#### Acceptance Criteria

1. WHEN invoice extraction succeeds, THE Invoice Extractor SHALL append a row to data/expenses.csv
2. WHEN appending to CSV, THE Invoice Extractor SHALL include columns: file, vendor, date, amount, source, category
3. WHEN appending to CSV, THE Invoice Extractor SHALL use atomic write operations to prevent file corruption
4. WHEN the CSV file does not exist, THE Invoice Extractor SHALL create it with a header row
5. WHEN writing to CSV, THE Invoice Extractor SHALL properly escape commas and quotes in field values

### Requirement 6

**User Story:** As a user, I want failed extractions logged for manual review, so that I can handle complex invoices that automation cannot process.

#### Acceptance Criteria

1. WHEN invoice extraction fails, THE Invoice Extractor SHALL append an entry to reports/manual_review.md
2. WHEN logging for manual review, THE Invoice Extractor SHALL include the file path, timestamp, and failure reason
3. WHEN logging for manual review, THE Invoice Extractor SHALL include any partial data that was successfully extracted
4. WHEN the manual review file does not exist, THE Invoice Extractor SHALL create it with a header section

### Requirement 7

**User Story:** As a user, I want daily expense reports generated automatically, so that I can review my spending patterns.

#### Acceptance Criteria

1. WHEN generating reports, THE Invoice Extractor SHALL create reports/daily.md with the current date
2. WHEN generating reports, THE Invoice Extractor SHALL include total amount, invoice count, and vendor breakdown
3. WHEN generating reports, THE Invoice Extractor SHALL sort vendors by total amount in descending order
4. WHEN generating reports, THE Invoice Extractor SHALL format amounts with currency symbols and two decimal places

### Requirement 8

**User Story:** As a user, I want PDF invoices processed efficiently, so that large files don't slow down the system.

#### Acceptance Criteria

1. WHEN extracting text from PDFs, THE Invoice Extractor SHALL use streaming extraction to avoid loading entire files into memory
2. WHEN PDF extraction fails, THE Invoice Extractor SHALL log the error with file path and exception details
3. WHEN processing PDFs, THE Invoice Extractor SHALL use pypdf or pdfminer.six libraries with pinned versions
4. WHEN a PDF is password-protected, THE Invoice Extractor SHALL log it for manual review and continue processing

### Requirement 9

**User Story:** As a developer, I want OCR capability for image-based PDFs, so that scanned invoices can be processed.

#### Acceptance Criteria

1. WHEN text extraction from a PDF yields empty or minimal content, THE Invoice Extractor SHALL attempt OCR processing
2. WHEN OCR is not available, THE Invoice Extractor SHALL log the file for manual review with reason "OCR required"
3. WHEN OCR processing fails, THE Invoice Extractor SHALL log the error and add the file to manual review queue
4. WHEN OCR succeeds, THE Invoice Extractor SHALL process the extracted text using standard extraction patterns

### Requirement 10

**User Story:** As a user, I want all extraction errors logged separately, so that I can troubleshoot issues without affecting normal operation.

#### Acceptance Criteria

1. WHEN any extraction error occurs, THE Invoice Extractor SHALL append details to logs/errors.log
2. WHEN logging errors, THE Invoice Extractor SHALL include timestamp, file path, error type, and stack trace
3. WHEN logging errors, THE Invoice Extractor SHALL continue processing remaining files without interruption
4. WHEN the error log grows large, THE Invoice Extractor SHALL rotate logs to prevent disk space issues
