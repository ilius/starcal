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
- `year_moment`: the normalized `لحظهٔ تحویل سال` text keyed by its Jalali date,
  for example `"1405/12/29"`. The format follows the existing entries in
  `plugins/iran-jalali-data.txt`.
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

## Day 30 entries in 29-day months

Some plugin entries use day 30 even though a month may have only 29 days, for example:

```text
02/30	شهادت حضرت امام رضا(ع)(۲۰۳ ه‍.ق)
```

The Iranian plugins use `lastDayMerge: true`, so day 30 is merged into day 29 when the
month has only 29 days. The event therefore appears on day 29 in those years. The same
applies to similar day-30 entries in other 29-day months.


## Comparing with the plugins

After generating a new `Calendar-YYYY.json`, compare it with the official Iranian
plugin data:

```sh
python3 scripts/iran-yearly/3-compare-plugins.py 1406
```

If no year is given, the script uses the newest `Calendar-YYYY.json` in this directory:

```sh
python3 scripts/iran-yearly/3-compare-plugins.py
```

The script reads `plugins/iran-jalali-data.txt`, `plugins/iran-hijri-data.txt`, and
`plugins/iran-gregorian-data.txt`, ignores small author-side corrections, and prints
only the remaining mismatches. Each event is annotated with the first year it appears
in the available `Calendar-YYYY.json` files.

To save the report to a file:

```sh
python3 scripts/iran-yearly/3-compare-plugins.py 1406 -o comparison.md
```

Comparison reports are generated on demand; `comparison.md` is not kept in the
repository.


## Intentional comparison difference

The remaining mismatch reported for `1406/06/02` is intentional:

- PDF: `شهادت سید علی اندرزگو (۱۹ رمضان - ۱۳۵۷ هـ ش)`
- Plugin: `شهادت سید علی اندرزگو(۲ شهریور ۱۳۵۷ ه‍.ش و ۱۹ رمضان ۱۳۹۸ ه‍.ق)`

The PDF text mixes a lunar day with a solar year (`۱۹ رمضان - ۱۳۵۷ هـ ش`), which is
misleading and vague. The plugin keeps the precise solar and lunar dates instead.


## Generated files

The directory contains generated JSON files such as:

- `Calendar-1400.json`
- `Calendar-1401.json`
- `Calendar-1402.json`
- `Calendar-1403.json`
- `Calendar-1404.json`
- `Calendar-1405.json`
- `Calendar-1406.json`

