# Iranian yearly calendar PDF scripts

These scripts parse the official Iranian yearly calendar PDFs and update the Hijri
month lengths used by StarCalendar.

## Scripts

### `1-parse-yearly-pdf.py`

Parses a yearly calendar PDF and writes a JSON file next to the script, named from the
4-digit year in the PDF's parent folder.

```sh
python3 scripts/iran-yearly/1-parse-yearly-pdf.py \
	~/devel/starcal-work/iran-yearly/1406/Full.pdf
```

This writes `scripts/iran-yearly/Calendar-1406.json`.

Requirements: `pdftotext` (from Poppler).

The output JSON contains:

- `sourcePdf`: the PDF file name
- `hijri_months`: a mapping like `"1448/11": 30`
- `table`: one entry per day with:
  - `page`
  - `jalali`, `gregorian`, and `hijri` dates as `YYYY/MM/DD` strings
  - `weekday`
  - `events` as a list

Events are normalized: Arabic Yeh/Kaf are converted to Persian forms, ditto marks are
resolved, mirrored parentheses are fixed, detached `ای` suffixes use ZWNJ, decorative
Tatweel is removed, and Ta Marbuta is corrected except for whitelisted words such as
`رحمة` and `فاطمة`.

### `2-update-hijri-monthes.py`

Applies `hijri_months` from the parsed JSON to
`scal3/cal_types/hijri-monthes.json`.

```sh
python3 scripts/iran-yearly/2-update-hijri-monthes.py [months.json] [target.json]
```

Defaults:

- `months.json`: `scripts/iran-yearly/Calendar-1406.json`
- `target.json`: `scal3/cal_types/hijri-monthes.json`

Running it again with the same input produces no changes.

## 1401 and 1402 PDF corruption

The `1401/Full.pdf` and `1402/Full.pdf` files have corrupted embedded text layers for
the table digits, while the visual PDFs are correct. Examples:

- Hijri year `1444` is extracted as `0444`
- Gregorian year `2023` is extracted as `2122`
- Jalali day `1` is extracted as `0`

The parser has special cases for these years that rebuild the date columns without
OCR. It uses the known start dates:

```text
1401/01/01 = 2022/03/21 = 1443/08/18
1402/01/01 = 2023/03/21 = 1444/08/28
```

It then advances Jalali, Gregorian, and Hijri dates row by row using the correct month
names from the PDF. This also makes the derived Hijri month lengths correct.

The repair is implemented in `repair_corrupted_dates()` in
`1-parse-yearly-pdf.py`. Comments in that function document the corruption.

Limitation: years embedded inside event descriptions still come from the corrupted
text layer and are not repaired. Correcting those would require OCR or a PDF with a
valid text layer.

## Generated files

The directory contains generated JSON files such as:

- `Calendar-1400.json`
- `Calendar-1401.json`
- `Calendar-1402.json`
- `Calendar-1403.json`
- `Calendar-1404.json`
- `Calendar-1405.json`
- `Calendar-1406.json`

`comparison.md` contains the day-by-day comparison of `Calendar-1406.json` against the
Iranian event plugins.
