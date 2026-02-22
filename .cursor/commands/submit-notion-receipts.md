# Submit Notion Receipts

Process PDF receipt files from a directory and submit them to the Notion reimbursement form.

## Instructions

1. **Get directory path**: **ALWAYS** check if the user provided a directory path after the command. If no directory path was provided, you MUST ask the user: "Please provide the directory path containing the PDF receipt files." Do NOT proceed until you have a valid directory path from the user.

2. Once you have the directory path, use the `notion-receipt-submitter` skill to:
   - Read all PDF files from the specified directory
   - Parse filenames to extract program name and date
   - Look up program name in the Notion table to get the correct "ชื่อโปรแกรม" value
   - Fill out the Notion form for each PDF
   - Upload the PDF file
   - Submit the form

## Usage

Type `/submit-notion-receipts` optionally followed by the directory path:

```
/submit-notion-receipts /path/to/receipt/directory
```

Or just:
```
/submit-notion-receipts
```
Then provide the directory path when prompted.

Example:
```
/submit-notion-receipts /Users/veerin/Downloads/Receipt-2-2026
```

## File Format

PDF files should be named: `ProgramName - Date.pdf` or `ProgramName - AccountOwner - Date.pdf`

Example: `Sentry - 6 ก.พ. 69.pdf`

