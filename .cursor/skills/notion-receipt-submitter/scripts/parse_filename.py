#!/usr/bin/env python3
import re
import sys
import json

THAI_MONTHS = {
    'ม.ค.': 1, 'ก.พ.': 2, 'มี.ค.': 3, 'เม.ย.': 4,
    'พ.ค.': 5, 'มิ.ย.': 6, 'ก.ค.': 7, 'ส.ค.': 8,
    'ก.ย.': 9, 'ต.ค.': 10, 'พ.ย.': 11, 'ธ.ค.': 12
}

def parse_filename(filename):
    name_without_ext = filename.replace('.pdf', '').replace('.PDF', '')
    parts = [p.strip() for p in name_without_ext.split(' - ')]
    
    if len(parts) < 2:
        raise ValueError(f"Filename format not recognized: {filename}")
    
    return {
        'filename': name_without_ext,
        'program_name': parts[0],
        'account_owner': parts[1] if len(parts) > 2 else None,
        'date_str': parts[-1]
    }

def convert_thai_date_to_form_format(date_str):
    # Match pattern: day, month abbreviation (one or more Thai chars, period, one or more Thai chars, period), year
    match = re.match(r'(\d+)\s+([ก-ฮ]+\.[ก-ฮ]+\.)\s+(\d+)', date_str) or re.match(r'(\d+)\s+([ก-ฮ]+\.[ก-ฮ]+\.)\s*(\d+)', date_str)
    
    if not match:
        raise ValueError(f"Date format not recognized: {date_str}")
    
    day, month_abbr, year_be = match.group(1), match.group(2), match.group(3)
    
    if month_abbr not in THAI_MONTHS:
        raise ValueError(f"Unknown Thai month: {month_abbr}")
    
    return f"{day} {month_abbr} {year_be}"

def main():
    if len(sys.argv) < 2:
        print("Usage: python parse_filename.py <filename>", file=sys.stderr)
        sys.exit(1)
    
    try:
        parsed = parse_filename(sys.argv[1])
        program_date = convert_thai_date_to_form_format(parsed['date_str'])
        
        program_value = f"{parsed['program_name']} – {parsed['account_owner']} – ({program_date})" if parsed['account_owner'] else f"{parsed['program_name']} – ({program_date})"
        
        result = {
            'filename': parsed['filename'],
            'program_name': parsed['program_name'],
            'account_owner': parsed['account_owner'],
            'date_str': parsed['date_str'],
            'date_formatted': program_date,
            'program_value': program_value,
            'rental_list_value': parsed['filename']
        }
        
        print(json.dumps(result, ensure_ascii=False, indent=2))
        
    except Exception as e:
        print(json.dumps({'error': str(e)}, indent=2), file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()

