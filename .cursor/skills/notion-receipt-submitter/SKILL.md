---
name: notion-receipt-submitter
description: Read PDF files from a directory and submit them to a Notion form. Uses Cursor's browser tools to fill forms, upload PDFs, and submit.
---

# Notion Receipt Submitter

## Instructions

When user provides a directory path:

1. List PDF files in directory. Ask user if non-PDF files found.
2. For each PDF, run `scripts/parse_filename.py <filename>` to extract data. This gives `program_name` (e.g., "Sentry", "Slack", "Flutterflow", "Crazy Egg", "Postman", "Smartlook", "GoDaddy", "Notion").
3. **Look up program name in table**: Use `@browser` to navigate to `https://www.notion.so/aimet/29b01ec6488c80ad9d88f43479566cf1?v=29b01ec6488c81998bff000c11b95d3c`. Find the row where the program name matches `program_name` (case-insensitive). Extract the "ชื่อโปรแกรม" value from that row. This is the value to use for "รายการเช่าโปรแกรม" field.
4. For each PDF file, use `@browser` to navigate to form: `https://www.notion.so/aimet/13c01ec6488c80ff8a19ea0eada3320b`
5. **Fill all fields in order**:
   - **หมวดหมู่การเบิก** (Reimbursement Category): Select "ค่าเช่าโปรแกรม"
   - **โปรแกรมที่ต้องการซื้อ** (Program to be purchased): Fill with `program_value` from parser output
   - **ใบเสร็จ** (Receipt): Upload the PDF file
   - **เลขที่ใบเสร็จ** (Receipt Number): Fill with "-"
   - **ชื่อบริษัท** (Company Name): Fill with "-"
   - **รายการเช่าโปรแกรม** (Program Rental List): Fill with the "ชื่อโปรแกรม" value found in step 3 (from the table lookup)
   - **วันที่ตัดบัตรค่าเช่าโปรแกรม** (Card Cut-off Date): Fill with `date_formatted` from parser output
   - **โครงการ** (Project): Select "เช่าโปรแกรม" in 2026
   - **จำนวนเงิน** (Amount): Leave empty (optional field)
6. Click the Submit button at the end (there is only one button after the last field).
7. After submitting, navigate back to the form URL again (`https://www.notion.so/aimet/13c01ec6488c80ff8a19ea0eada3320b`) before processing the next PDF file.
8. Repeat steps 3-7 for each PDF file.

## File Format

`ProgramName - Date.pdf` or `ProgramName - AccountOwner - Date.pdf`

Example: `Sentry - 6 ก.พ. 69.pdf`

