#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from pathlib import Path

NS = "{http://www.w3.org/1999/xhtml}"

WEEKDAY_NAMES = (
	"یکشنبه",
	"دوشنبه",
	"سهشنبه",
	"چهارشنبه",
	"پنجشنبه",
	"جمعه",
	"شنبه",
)

JALALI_MONTHS = (
	"فروردین",
	"اردیبهشت",
	"خرداد",
	"تیر",
	"مرداد",
	"شهریور",
	"مهر",
	"آبان",
	"آذر",
	"دی",
	"بهمن",
	"اسفند",
)

HIJRI_MONTHS = (
	"محرم",
	"صفر",
	"ربیعالاول",
	"ربیعالثانی",
	"جمادیالاولی",
	"جمادیالثانیه",
	"رجب",
	"شعبان",
	"رمضان",
	"شوال",
	"ذیالقعده",
	"ذیالحجه",
)

GREGORIAN_MONTHS = (
	"ژانویه",
	"فوریه",
	"مارس",
	"آوریل",
	"مه",
	"ژوئن",
	"ژوئیه",
	"اوت",
	"سپتامبر",
	"اکتبر",
	"نوامبر",
	"دسامبر",
)

BIDI_MARKS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
PARENTHESIS_SWAP = str.maketrans("()", ")(")
ARABIC_YEH_FIX = str.maketrans("ي", "ی")
EVENT_SEPARATOR = "ـ"
ZWNJ = "\u200c"
EVENT_AY = re.compile(r"(?<=\S)[ \t]+ای(?=[\s()،؛:.!?]|$)")
RAHMA_SPACING = re.compile(r"ر\s+حم[ـ]*ة")
TA_MARBUTA_WHITELIST = ("رحمة", "فاطمة")
DIGITS = str.maketrans(
	"٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹",
	"01234567890123456789",
)
PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
ASSUMED_UNKNOWN_MONTH_LENGTH = 29
HIJRI_MONTH_DISPLAY = {
	"ربیعالاول": "ربیع‌الاول",
	"ربیعالثانی": "ربیع‌الثانی",
	"جمادیالاولی": "جمادی‌الاولی",
	"جمادیالثانیه": "جمادی‌الثانیه",
	"ذیالقعده": "ذی‌القعده",
	"ذیالحجه": "ذی‌الحجه",
}


@dataclass(frozen=True)
class Word:
	"""A word with its position in the PDF."""

	page: int
	x: float
	y: float
	text: str


@dataclass(frozen=True)
class TableRow:
	"""A row of the yearly calendar table."""

	page: int
	jalali_year: int
	jalali_month: str
	jalali_day: int
	gregorian_year: int
	gregorian_month: str
	gregorian_day: int
	hijri_year: int
	hijri_month: str
	hijri_day: int
	weekday: str
	events: list[str]


@dataclass(frozen=True)
class ResolvedFields:
	"""Previously resolved values used to fill ditto cells."""

	jalali_month: str
	gregorian_year: int
	gregorian_month: str
	hijri_year: int
	hijri_month: str


def normalize_text(text: str) -> str:
	"""Strip bidi marks and normalize Arabic presentation forms."""
	return unicodedata.normalize("NFKC", BIDI_MARKS.sub("", text)).strip()


def normalize_word(text: str) -> str:
	"""Convert a visually ordered PDF word to logical order."""
	text = text.strip()
	normalized = unicodedata.normalize("NFKC", text)
	if any(
		unicodedata.name(char, "").startswith("ARABIC LETTER") for char in normalized
	):
		text = text[::-1]
	return unicodedata.normalize("NFKC", text)


def normalize_key(text: str) -> str:
	"""Normalize text for matching names and numbers."""
	return (
		text.replace("ي", "ی")
		.replace("ك", "ک")
		.replace("\u200c", "")
		.replace("\u200d", "")
		.replace(" ", "")
		.strip()
	)


def remove_extra_kashida(text: str) -> str:
	"""Remove decorative Tatweel characters while keeping the Heh abbreviation."""
	placeholder = "\ue010"
	text = text.replace("هـ", placeholder)
	text = text.replace(EVENT_SEPARATOR, "")
	return text.replace(placeholder, "هـ")


def fix_ta_marbuta(text: str) -> str:
	"""Replace incorrect Ta Marbuta while keeping whitelisted words."""
	text = RAHMA_SPACING.sub("رحمة", text)
	text = remove_extra_kashida(text)
	placeholders: list[tuple[str, str]] = []
	for index, word in enumerate(TA_MARBUTA_WHITELIST):
		placeholder = f"\ue000{index}\ue001"
		if word in text:
			text = text.replace(word, placeholder)
			placeholders.append((placeholder, word))
	text = re.sub(r"ة\b", "هٔ", text)
	for placeholder, word in placeholders:
		text = text.replace(placeholder, word)
	return text


def fix_event_text(text: str) -> str:
	"""Fix mirrored parentheses, Arabic Yeh, and detached Ay suffixes."""
	text = text.translate(PARENTHESIS_SWAP).translate(ARABIC_YEH_FIX)
	text = EVENT_AY.sub(ZWNJ + "ای", text)
	text = text.replace("االله", "الله")
	return fix_ta_marbuta(text)


def build_lookup(names: tuple[str, ...]) -> dict[str, str]:
	"""Build a normalized-name to canonical-name lookup."""
	return {normalize_key(name): name for name in names}


WEEKDAY_LOOKUP = build_lookup(WEEKDAY_NAMES)
JALALI_LOOKUP = build_lookup(JALALI_MONTHS)
HIJRI_LOOKUP = build_lookup(HIJRI_MONTHS)
HIJRI_LOOKUP.update(
	{
		normalize_key("ربيالاول"): "ربیعالاول",
		normalize_key("ربیاالول"): "ربیعالاول",
		normalize_key("ربيعاالول"): "ربیعالاول",
		normalize_key("ربيالثاني"): "ربیعالثانی",
		normalize_key("ربیاالثاني"): "ربیعالثانی",
		normalize_key("ربيعاالثاني"): "ربیعالثانی",
		normalize_key("جمادياالولی"): "جمادیالاولی",
		normalize_key("جمادياالاولي"): "جمادیالاولی",
	},
)
GREGORIAN_LOOKUP = build_lookup(GREGORIAN_MONTHS)
JALALI_MONTH_NUMBERS = {name: index + 1 for index, name in enumerate(JALALI_MONTHS)}
HIJRI_MONTH_NUMBERS = {name: index + 1 for index, name in enumerate(HIJRI_MONTHS)}
GREGORIAN_MONTH_NUMBERS = {
	name: index + 1 for index, name in enumerate(GREGORIAN_MONTHS)
}


def run_pdftotext(pdf_path: Path, mode: str) -> str:
	"""Run pdftotext on the PDF and return its output."""
	result = subprocess.run(
		["pdftotext", mode, str(pdf_path), "-"],
		check=True,
		capture_output=True,
		text=True,
	)
	return result.stdout


def extract_jalali_year(layout_text: str) -> int:
	"""Read the Jalali year from the PDF title."""
	for line in layout_text.splitlines()[:20]:
		text = normalize_text(line).translate(DIGITS)
		match = re.search(r"سال\s*([0-9]{4})", text)
		if match:
			return int(match.group(1))
	raise ValueError("Could not find the Jalali year in the PDF")


def build_months(table: list[TableRow]) -> dict[str, int]:
	"""Build a YYYY/MM to month-length mapping from the parsed table."""
	starts = [
		(index, row.hijri_year, row.hijri_month)
		for index, row in enumerate(table)
		if row.hijri_day == 1
	]
	if not starts:
		raise ValueError("No Hijri month starts found in the PDF")
	months: dict[str, int] = {}
	for index, (row_index, year, month_name) in enumerate(starts):
		month = HIJRI_MONTH_NUMBERS[month_name]
		if index + 1 < len(starts):
			length = starts[index + 1][0] - row_index
		else:
			length = ASSUMED_UNKNOWN_MONTH_LENGTH
		months[f"{year}/{month:02d}"] = length
	return months


def load_words(pdf_path: Path) -> list[list[Word]]:
	"""Extract positioned words from every PDF page."""
	root = ET.fromstring(run_pdftotext(pdf_path, "-bbox-layout"))
	pages = []
	for page_index, page in enumerate(root.iter(NS + "page")):
		words = []
		for word in page.iter(NS + "word"):
			text = normalize_word(word.text or "")
			if not text:
				continue
			x = (float(word.attrib["xMin"]) + float(word.attrib["xMax"])) / 2
			y = (float(word.attrib["yMin"]) + float(word.attrib["yMax"])) / 2
			words.append(Word(page_index, x, y, text))
		pages.append(words)
	return pages


def group_lines(
	words: list[Word], tolerance: float = 4
) -> list[tuple[float, list[Word]]]:
	"""Group words into visual lines by vertical position."""
	lines: list[tuple[float, list[Word]]] = []
	for word in sorted(words, key=lambda item: item.y):
		if lines and abs(lines[-1][0] - word.y) < tolerance:
			lines[-1][1].append(word)
		else:
			lines.append((word.y, [word]))
	return lines


def weekday_candidate(words: list[Word]) -> tuple[int, str] | None:
	"""Return the weekday word count and canonical name if the line has a weekday."""
	ordered = sorted(words, key=lambda word: word.x, reverse=True)
	for count in range(1, min(4, len(ordered)) + 1):
		candidate = "".join(word.text for word in ordered[:count])
		canonical = WEEKDAY_LOOKUP.get(normalize_key(candidate))
		if canonical is not None:
			return count, canonical
	return None


def is_number(text: str) -> bool:
	"""Return whether the text is an integer in Arabic or Persian digits."""
	return bool(re.fullmatch(r"[0-9]+", text.translate(DIGITS)))


def to_int(text: str) -> int:
	"""Convert Arabic or Persian digits to an integer."""
	return int(text.translate(DIGITS))


def match_month(
	tokens: list[str],
	lookup: dict[str, str],
	start: int,
) -> tuple[int, str] | None:
	"""Match a one- or two-word month name at the given token index."""
	for count in range(4, 0, -1):
		if start + count <= len(tokens):
			canonical = lookup.get(
				normalize_key("".join(tokens[start : start + count]))
			)
			if canonical is not None:
				return count, canonical
	return None


def resolve_month(
	tokens: list[str],
	index: int,
	lookup: dict[str, str],
	previous: str | None,
	label: str,
) -> tuple[int, str]:
	"""Resolve a month cell, filling a ditto mark from the previous row."""
	match = match_month(tokens, lookup, index)
	if match is not None:
		return match
	if index < len(tokens) and tokens[index] == '"':
		if previous is None:
			raise ValueError(f"Unresolved ditto for {label}")
		return 1, previous
	raise ValueError(f"Could not parse {label}: {tokens[index : index + 4]}")


def merge_unbalanced_events(events: list[str]) -> list[str]:
	"""Join event fragments until their parentheses are balanced."""
	merged: list[str] = []
	pending: list[str] = []
	depth = 0
	for event in events:
		pending.append(event)
		depth += event.count("(") - event.count(")")
		if depth <= 0:
			merged.append(" ".join(pending))
			pending = []
			depth = 0
	if pending:
		merged.append(" ".join(pending))
	return merged


def parse_row(
	words: list[Word],
	previous: ResolvedFields | None,
	jalali_year: int,
	page: int,
) -> TableRow:
	"""Parse one calendar table row from its words."""
	ordered = sorted(words, key=lambda word: word.x, reverse=True)
	weekday_match = weekday_candidate(words)
	if weekday_match is None:
		raise ValueError("Could not find the weekday in a calendar row")
	count, weekday = weekday_match
	index = count

	if index >= len(ordered) or not is_number(ordered[index].text):
		raise ValueError(f"Could not parse Jalali day: {ordered[:12]}")
	jalali_day = to_int(ordered[index].text)
	index += 1

	jalali_count, jalali_month = resolve_month(
		[word.text for word in ordered],
		index,
		JALALI_LOOKUP,
		previous.jalali_month if previous else None,
		"Jalali month",
	)
	index += jalali_count

	if index >= len(ordered) or not is_number(ordered[index].text):
		raise ValueError(f"Could not parse Hijri day: {ordered[:12]}")
	hijri_day = to_int(ordered[index].text)
	index += 1

	hijri_count, hijri_month = resolve_month(
		[word.text for word in ordered],
		index,
		HIJRI_LOOKUP,
		previous.hijri_month if previous else None,
		"Hijri month",
	)
	index += hijri_count

	if index >= len(ordered):
		raise ValueError("Could not parse Hijri year")
	hijri_year_text = ordered[index].text
	index += 1
	if hijri_year_text == '"':
		if previous is None:
			raise ValueError("Unresolved ditto for Hijri year")
		hijri_year = previous.hijri_year
	else:
		hijri_year = to_int(hijri_year_text)

	if index >= len(ordered) or not is_number(ordered[index].text):
		raise ValueError(f"Could not parse Gregorian day: {ordered[:12]}")
	gregorian_day = to_int(ordered[index].text)
	index += 1

	gregorian_count, gregorian_month = resolve_month(
		[word.text for word in ordered],
		index,
		GREGORIAN_LOOKUP,
		previous.gregorian_month if previous else None,
		"Gregorian month",
	)
	index += gregorian_count

	if index >= len(ordered):
		raise ValueError("Could not parse Gregorian year")
	gregorian_year_text = ordered[index].text
	index += 1
	if gregorian_year_text == '"':
		if previous is None:
			raise ValueError("Unresolved ditto for Gregorian year")
		gregorian_year = previous.gregorian_year
	else:
		gregorian_year = to_int(gregorian_year_text)

	events: list[str] = []
	current_event: list[str] = []
	for _, line in group_lines(ordered[index:]):
		for word in sorted(line, key=lambda item: item.x, reverse=True):
			if word.text == '"':
				continue
			text = word.text
			is_separator = text == EVENT_SEPARATOR
			if is_separator:
				text = ""
			elif text.endswith(EVENT_SEPARATOR) and ("(" in text or ")" in text):
				text = text[: -len(EVENT_SEPARATOR)]
				is_separator = True
			if text:
				current_event.append(text)
			if is_separator:
				event = " ".join(current_event).strip()
				if event:
					events.append(fix_event_text(event))
				current_event = []
	event = " ".join(current_event).strip()
	if event:
		events.append(fix_event_text(event))
	events = merge_unbalanced_events(events)

	return TableRow(
		page=page,
		jalali_year=jalali_year,
		jalali_month=jalali_month,
		jalali_day=jalali_day,
		gregorian_year=gregorian_year,
		gregorian_month=gregorian_month,
		gregorian_day=gregorian_day,
		hijri_year=hijri_year,
		hijri_month=hijri_month,
		hijri_day=hijri_day,
		weekday=weekday,
		events=events,
	)


# The 1401 and 1402 PDFs have broken embedded text layers for table digits:
# for example 1401/1402 are extracted as 6166-ish years, Hijri 1443/1444
# loses its leading 1, and day numbers become values like 60 or 61. The
# visual PDFs are correct, but the hidden text is not. Instead of OCR, these
# years are rebuilt from their known start dates and the correct month names
# in each row.
CORRUPTED_DATE_LAYERS = {
	1401: (dt.date(2022, 3, 21), 1443, 18),  # 1401/01/01 = 1443/08/18
	1402: (dt.date(2023, 3, 21), 1444, 28),  # 1402/01/01 = 1444/08/28
}


def repair_corrupted_dates(
	rows: list[TableRow],
	jalali_year: int,
	gregorian_start: dt.date,
	hijri_start_year: int,
	hijri_start_day: int,
) -> list[TableRow]:
	"""Rebuild table dates for PDFs with corrupted digit text layers."""
	jalali_month = rows[0].jalali_month
	jalali_day = 1
	hijri_year = hijri_start_year
	hijri_month = rows[0].hijri_month
	hijri_day = hijri_start_day
	repaired = []
	for index, row in enumerate(rows):
		gregorian = gregorian_start + dt.timedelta(days=index)
		if index > 0:
			if row.jalali_month != jalali_month:
				jalali_month = row.jalali_month
				jalali_day = 1
			else:
				jalali_day += 1
			new_hijri_month = HIJRI_MONTH_NUMBERS[row.hijri_month]
			old_hijri_month = HIJRI_MONTH_NUMBERS[hijri_month]
			if new_hijri_month != old_hijri_month:
				hijri_month = row.hijri_month
				hijri_day = 1
				if new_hijri_month < old_hijri_month:
					hijri_year += 1
			else:
				hijri_day += 1
		repaired.append(
			replace(
				row,
				jalali_year=jalali_year,
				jalali_month=jalali_month,
				jalali_day=jalali_day,
				gregorian_year=gregorian.year,
				gregorian_month=GREGORIAN_MONTHS[gregorian.month - 1],
				gregorian_day=gregorian.day,
				hijri_year=hijri_year,
				hijri_month=hijri_month,
				hijri_day=hijri_day,
			),
		)
	return repaired


def fix_line_wrap_artifacts(rows: list[TableRow]) -> list[TableRow]:
	"""Fix known event text split across two rows by PDF line wrapping."""
	fixed: list[TableRow] = []
	for row in rows:
		events = list(row.events)
		if (
			fixed
			and events
			and events[0].startswith("آمریکایی - صهیونی")
			and fixed[-1].events
			and fixed[-1].events[-1].endswith("در تجاوز")
		):
			previous = fixed[-1]
			fixed[-1] = replace(
				previous,
				events=[
					*fixed[-1].events[:-1],
					f"{fixed[-1].events[-1]} {events.pop(0)}",
				],
			)
		new_events = []
		for event in events:
			marker = " روز بعثت مردم ایران"
			if event.startswith("روز حماسهٔ دفاع از ایران") and marker in event:
				prefix, suffix = event.split(marker, 1)
				new_events.append(prefix.strip())
				new_events.append(f"روز بعثت مردم ایران{suffix}".strip())
			else:
				new_events.append(event)
		fixed.append(replace(row, events=new_events))
	return fixed


def extract_table(pdf_path: Path, jalali_year: int) -> list[TableRow]:
	"""Extract the whole calendar table from the dated PDF pages."""
	rows = []
	previous: ResolvedFields | None = None
	for page_index, words in enumerate(load_words(pdf_path)):
		lines = group_lines(words)
		row_ys = []
		header_ys = []
		for y, line in lines:
			if weekday_candidate(line) is not None:
				row_ys.append(y)
			texts = [word.text for word in line]
			if any("مناسبت" in text for text in texts) and any(
				"هفته" in text for text in texts
			):
				header_ys.append(y)
		if len(row_ys) < 20 or not header_ys:
			continue
		first_row_y = row_ys[0]
		above_header = [y for y in header_ys if y < first_row_y]
		lower = (
			(max(above_header) + first_row_y) / 2 if above_header else first_row_y - 15
		)
		page_rows: list[list[Word]] = [[] for _ in row_ys]
		for word in words:
			if word.y < lower:
				continue
			best = min(
				range(len(row_ys)),
				key=lambda index: abs(row_ys[index] - word.y),
			)
			page_rows[best].append(word)
		for row_words in page_rows:
			row = parse_row(row_words, previous, jalali_year, page_index + 1)
			rows.append(row)
			previous = ResolvedFields(
				jalali_month=row.jalali_month,
				gregorian_year=row.gregorian_year,
				gregorian_month=row.gregorian_month,
				hijri_year=row.hijri_year,
				hijri_month=row.hijri_month,
			)
	if jalali_year in CORRUPTED_DATE_LAYERS:
		gregorian_start, hijri_start_year, hijri_start_day = CORRUPTED_DATE_LAYERS[
			jalali_year
		]
		rows = repair_corrupted_dates(
			rows,
			jalali_year,
			gregorian_start,
			hijri_start_year,
			hijri_start_day,
		)
	return fix_line_wrap_artifacts(rows)


def date_string(
	year: int,
	month: str,
	day: int,
	month_numbers: dict[str, int],
) -> str:
	"""Format a date as YYYY/MM/DD."""
	month_number = month_numbers[month]
	return f"{year:04d}/{month_number:02d}/{day:02d}"


def table_row_to_dict(row: TableRow) -> dict[str, object]:
	"""Convert a table row to its JSON object."""
	return {
		"page": row.page,
		"jalali": date_string(
			row.jalali_year,
			row.jalali_month,
			row.jalali_day,
			JALALI_MONTH_NUMBERS,
		),
		"gregorian": date_string(
			row.gregorian_year,
			row.gregorian_month,
			row.gregorian_day,
			GREGORIAN_MONTH_NUMBERS,
		),
		"hijri": date_string(
			row.hijri_year,
			row.hijri_month,
			row.hijri_day,
			HIJRI_MONTH_NUMBERS,
		),
		"weekday": row.weekday,
		"events": row.events,
	}


def extract_year_moment(layout_text: str) -> dict[str, str]:
	"""Extract the normalized year-turn moment from the PDF title pages."""
	lines = [normalize_text(line) for line in layout_text.splitlines()]
	target_year: int | None = None
	time_match: tuple[str, str, str, str, str, str, str] | None = None
	date_match: tuple[str, str, str, str, str, str] | None = None
	for line in lines[:40]:
		text = line.replace("ي", "ی").replace("ك", "ک").translate(DIGITS)
		if target_year is None:
			match = re.search(r"تحویل\s*سال\s*([0-9]{4})", text)
			if match:
				target_year = int(match.group(1))
		if time_match is None:
			match = re.search(
				r"ساعت\s*([0-9]+)\s*و\s*([0-9]+)\s*دقیقه\s*و\s*([0-9]+)"
				r"\s*ثانیه\s*روز\s*(\S+)\s*([0-9]+)\s*(\S+)\s*([0-9]{4})",
				text,
			)
			if match:
				time_match = match.groups()  # type: ignore[assignment]
			else:
				match = re.search(
					r"([0-9]+)\s*دقیقه\s*و\s*([0-9]+)\s*ثانیه\s*بامداد"
					r"\s*روز\s*(\S+)\s*([0-9]+)\s*(\S+)\s*([0-9]{4})",
					text,
				)
				if match:
					minute, second, weekday, jday, jmonth, jyear = match.groups()
					time_match = ("0", minute, second, weekday, jday, jmonth, jyear)
		if date_match is None:
			match = re.search(
				r"مطابق\s*([0-9]+)\s*(\S+)\s*([0-9]{4})\s*هجری\s*قمری"
				r"\s*و\s*([0-9]+)\s*(\S+)\s*([0-9]{4})",
				text,
			)
			if match:
				date_match = match.groups()  # type: ignore[assignment]
		if target_year is not None and time_match and date_match:
			break
	if target_year is None or time_match is None or date_match is None:
		return {}
	hour, minute, second, weekday_text, jday_text, jmonth_text, jyear_text = time_match
	hday_text, hmonth_text, hyear_text, gday_text, gmonth_text, gyear_text = date_match
	weekday = WEEKDAY_LOOKUP.get(normalize_key(weekday_text))
	jmonth = JALALI_LOOKUP.get(normalize_key(jmonth_text))
	hmonth = HIJRI_LOOKUP.get(normalize_key(hmonth_text))
	gmonth = GREGORIAN_LOOKUP.get(normalize_key(gmonth_text))
	if weekday is None or jmonth is None or hmonth is None or gmonth is None:
		return {}
	jyear = int(jyear_text)
	jday = int(jday_text)
	month = JALALI_MONTH_NUMBERS[jmonth]
	key = f"{jyear}/{month:02d}/{jday:02d}"
	text = (
		f"لحظهٔ تحویل سال {target_year} هجری شمسی به ساعت رسمی "
		f"جمهوری اسلامی ایران: ساعت {hour} و {minute} دقیقه و {second} ثانیه "
		f"روز {weekday} {jday} {jmonth} {jyear}، "
		f"مطابق {hday_text} {HIJRI_MONTH_DISPLAY.get(hmonth, hmonth)} {hyear_text} "
		f"و {gday_text} {gmonth} {gyear_text}"
	).translate(PERSIAN_DIGITS)
	return {key: text}


def dump_data(
	output_path: Path,
	source_pdf: str,
	hijri_months: dict[str, int],
	table: list[TableRow],
	year_moment: dict[str, str],
) -> None:
	"""Write the extracted data as JSON."""
	data = {
		"sourcePdf": source_pdf,
		"hijri_months": hijri_months,
		"year_moment": year_moment,
		"table": [table_row_to_dict(row) for row in table],
	}
	with output_path.open("w", encoding="utf-8") as file:
		json.dump(data, file, ensure_ascii=False, indent="\t")
		file.write("\n")


def default_output_path(pdf_path: Path) -> Path:
	"""Build the default output name from the year in the PDF's folder."""
	match = re.search(r"\d{4}", pdf_path.parent.name)
	name = f"Calendar-{match.group(0)}.json" if match else pdf_path.stem + ".json"
	return Path(__file__).with_name(name)


def parse_args() -> argparse.Namespace:
	"""Parse command-line arguments."""
	parser = argparse.ArgumentParser(
		description="Extract the calendar table and Hijri month lengths from a PDF.",
	)
	parser.add_argument("pdf", type=Path, help="path to the calendar PDF")
	parser.add_argument(
		"-o",
		"--output",
		type=Path,
		help=(
			"output JSON path (default: next to this script, named Calendar-YYYY.json)"
		),
	)
	return parser.parse_args()


def main() -> None:
	"""Extract the table and months and write them as JSON."""
	args = parse_args()
	pdf_path = args.pdf.resolve()
	output_path = args.output or default_output_path(pdf_path)
	layout_text = run_pdftotext(pdf_path, "-layout")
	jalali_year = extract_jalali_year(layout_text)
	table = extract_table(pdf_path, jalali_year)
	hijri_months = build_months(table)
	year_moment = extract_year_moment(layout_text)
	dump_data(output_path, pdf_path.name, hijri_months, table, year_moment)
	print(
		f"Wrote {len(hijri_months)} Hijri months and {len(table)} table rows "
		f"to {output_path}",
	)


if __name__ == "__main__":
	main()
