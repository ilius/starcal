#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_DIR = SCRIPT_DIR.parents[1]
PLUGIN_DIR = REPO_DIR / "plugins"

OFFICIAL_PLUGINS = {
	"jalali": ["iran-jalali-data.txt"],
	"hijri": ["iran-hijri-data.txt"],
	"gregorian": ["iran-gregorian-data.txt"],
}

RecurringMap = dict[tuple[int, int], list[str]]
SpecificMap = dict[tuple[int, int, int], list[str]]
PluginMaps = dict[tuple[str, str], tuple[RecurringMap, SpecificMap]]

HONORIFICS = [
	r"صلوات\s*الله\s*علیه\s*و\s*آله",
	r"صلی\s*الله\s*علیه\s*و\s*آله(?:\s*وسلم)?",
	r"صلی\s*الله\s*علیه\s*و\s*اله(?:\s*وسلم)?",
	r"سلام\s*الله\s*علیها?",
	r"سلام\s*الله\s*علیه",
	r"علیه\s*السلام",
	r"علیها\s*السلام",
	r"علیهما\s*السلام",
	r"علیهم\s*السلام",
	r"رحمة\s*الله\s*علیه",
	r"رحمة\s*الله\s*علیها",
	r"رحمه\s*الله\s*علیه",
	r"رحمه\s*الله\s*علیها",
	r"رضوان\s*الله\s*تعالی\s*علیه",
	r"قدس\s*الله\s*نفسه\s*الزکیه",
	r"قدس\s*سره",
	r"مدظله\s*العالی",
	r"عجل\s*الله\s*تعالی\s*فرجه",
	r"روحی\s*فداه",
	r"روحنا\s*فداه",
	r"\(ره\)",
	r"\(ع\)",
	r"\(س\)",
	r"\(ص\)",
	r"\(عج\)",
]
HONORIFIC_RE = re.compile("|".join(HONORIFICS))
ABBR_SH = re.compile(r"ه[\u0640\u200c\u200d]*\s*\.?\s*[\u0640\u200c\u200d]*\s*ش")
ABBR_Q = re.compile(r"ه[\u0640\u200c\u200d]*\s*\.?\s*[\u0640\u200c\u200d]*\s*ق")


def normalize_digits(text: str) -> str:
	"""Convert Arabic and Persian digits to ASCII digits."""
	return text.translate(
		str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"),
	)


def normalize(text: str) -> str:
	"""Normalize event text for comparison."""
	text = unicodedata.normalize("NFKC", text)
	text = normalize_digits(text)
	text = text.replace("ي", "ی").replace("ك", "ک").replace("ة", "ه")
	text = HONORIFIC_RE.sub(" ", text)
	text = ABBR_SH.sub("هجری شمسی", text)
	text = ABBR_Q.sub("هجری قمری", text)
	text = re.sub(r"\(?\s*تعطیل\s*\)?", " ", text)
	text = "".join(
		char
		for char in text
		if not unicodedata.combining(char)
		and char not in "\u200c\u200d\u0640\u0654\u0655"
	)
	text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ٱ", "ا")
	text = re.sub(r"\bحضرت\b", " ", text)
	text = re.sub(r"[\(\)\[\]\{\}«»\"'\-–—_/\\:;,.،؛!?؟]+", " ", text)
	return re.sub(r"\s+", "", text)


def similarity(first: str, second: str) -> float:
	"""Return a character-multiset similarity score."""
	count_first = Counter(first)
	count_second = Counter(second)
	common = sum((count_first & count_second).values())
	total = sum((count_first | count_second).values())
	return common / total if total else 1.0


def parse_date(text: str) -> tuple[int, int, int]:
	"""Parse a YYYY/MM/DD string."""
	year, month, day = text.split("/")
	return int(year), int(month), int(day)


def load_plugin(path: Path) -> tuple[RecurringMap, SpecificMap]:
	"""Load a yearly text plugin file."""
	recurring: RecurringMap = defaultdict(list)
	specific: SpecificMap = defaultdict(list)
	for line in path.read_text(encoding="utf-8").splitlines():
		stripped = line.strip()
		if not stripped or stripped.startswith("#") or "\t" not in stripped:
			continue
		key, value = stripped.split("\t", 1)
		parts = normalize_digits(key).split("/")
		events = [event.strip() for event in re.split(r"–", value) if event.strip()]
		if len(parts) == 2:
			month, day = (int(part) for part in parts)
			recurring[month, day].extend(events)
		elif len(parts) == 3:
			year, month, day = (int(part) for part in parts)
			specific[year, month, day].extend(events)
	return recurring, specific


def load_plugins() -> PluginMaps:
	"""Load all official plugin data files."""
	maps: PluginMaps = {}
	for calendar, names in OFFICIAL_PLUGINS.items():
		for name in names:
			maps[calendar, name] = load_plugin(PLUGIN_DIR / name)
	return maps


def plugin_events(row: dict[str, Any], maps: PluginMaps) -> list[tuple[str, str]]:
	"""Return all plugin events for one calendar row."""
	parts = {
		"jalali": parse_date(row["jalali"]),
		"hijri": parse_date(row["hijri"]),
		"gregorian": parse_date(row["gregorian"]),
	}
	found: list[tuple[str, str]] = []
	for (calendar, name), (recurring, specific) in maps.items():
		year, month, day = parts[calendar]
		found.extend((name, event) for event in recurring.get((month, day), []))
		found.extend((name, event) for event in specific.get((year, month, day), []))
	seen = set()
	result = []
	for source, event in found:
		key = normalize(event)
		if not key or key in seen:
			continue
		seen.add(key)
		result.append((source, event))
	return result


def match_events(
	pdf_events: list[str],
	plugin_events: list[tuple[str, str]],
	threshold: float = 0.72,
) -> tuple[int, list[str], list[tuple[str, str]]]:
	"""Match PDF and plugin events, returning count, PDF-only, and plugin-only."""
	pdf_items = [(normalize(event), event) for event in pdf_events if normalize(event)]
	plugin_items = [
		(normalize(event), source, event)
		for source, event in plugin_events
		if normalize(event)
	]
	used_pdf: set[int] = set()
	used_plugin: set[int] = set()
	matched = 0
	for index, (pdf_key, _) in enumerate(pdf_items):
		for plugin_index, (plugin_key, _, _) in enumerate(plugin_items):
			if plugin_index in used_plugin:
				continue
			if pdf_key == plugin_key:
				used_pdf.add(index)
				used_plugin.add(plugin_index)
				matched += 1
				break
	for index, (pdf_key, _) in enumerate(pdf_items):
		if index in used_pdf:
			continue
		best: tuple[float, int] | None = None
		for plugin_index, (plugin_key, _, _) in enumerate(plugin_items):
			if plugin_index in used_plugin:
				continue
			score = similarity(pdf_key, plugin_key)
			if best is None or score > best[0]:
				best = score, plugin_index
		if best is not None and best[0] >= threshold:
			used_pdf.add(index)
			used_plugin.add(best[1])
			matched += 1
	pdf_only = [
		event for index, (_, event) in enumerate(pdf_items) if index not in used_pdf
	]
	plugin_only = [
		(source, event)
		for index, (_, source, event) in enumerate(plugin_items)
		if index not in used_plugin
	]
	return matched, pdf_only, plugin_only


def build_intro(data_dir: Path, target_year: int) -> tuple[dict[str, int], int]:
	"""Map normalized event text to the first year it appears in the JSON files."""
	intro: dict[str, int] = {}
	years: list[int] = []
	for path in sorted(data_dir.glob("Calendar-*.json")):
		match = re.fullmatch(r"Calendar-(\d{4})\.json", path.name)
		if match is None:
			continue
		year = int(match.group(1))
		if year > target_year:
			continue
		years.append(year)
		data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
		for row in data.get("table", []):
			for event in row.get("events", []):
				key = normalize(str(event))
				if key and (key not in intro or year < intro[key]):
					intro[key] = year
	return intro, min(years) if years else target_year


def intro_label(
	event: str,
	intro: dict[str, int],
	oldest_year: int,
	target_year: int,
) -> str:
	"""Return the first-seen year label for an event."""
	key = normalize(event)
	year = intro.get(key)
	if year is None:
		best_score = 0.0
		best_key: str | None = None
		for intro_key in intro:
			score = similarity(key, intro_key)
			if score > best_score:
				best_score = score
				best_key = intro_key
		if best_key is not None and best_score >= 0.9:
			year = intro[best_key]
	if year is None:
		return f"not in {oldest_year}–{target_year}"
	if year == oldest_year:
		return f"{oldest_year} or older"
	return str(year)


def build_report(target_year: int) -> str:
	"""Build the mismatch report for a calendar year."""
	data: dict[str, Any] = json.loads(
		(SCRIPT_DIR / f"Calendar-{target_year}.json").read_text(encoding="utf-8"),
	)
	maps = load_plugins()
	intro, oldest_year = build_intro(SCRIPT_DIR, target_year)
	lines = [
		f"# Calendar-{target_year} plugin mismatches",
		"",
		(
			f"Only mismatches between `Calendar-{target_year}.json` and the official "
			"Iranian plugin files are listed here."
		),
		"",
		(
			"Official plugin sources: `iran-jalali-data.txt`, `iran-hijri-data.txt`, "
			"`iran-gregorian-data.txt`."
		),
		"",
		(
			"Matching ignores small author-side corrections: letter variants, ZWNJ, "
			"Tatweel, diacritics, punctuation, spacing, holiday markers, honorifics, "
			"and `هـ.ش` / `هـ.ق` abbreviations."
		),
		"",
		(
			f"Each event is annotated with the first year it appears in "
			f"`Calendar-{oldest_year}.json` to `Calendar-{target_year}.json`."
		),
		"",
		"## Summary",
		"",
		"| Item | Count |",
		"| --- | ---: |",
	]
	total_pdf = 0
	total_plugin = 0
	total_matched = 0
	days_with_mismatch = 0
	pdf_only_count = 0
	plugin_only_count = 0
	sections: list[str] = []
	for row in data.get("table", []):
		pdf_events = list(row.get("events", []))
		plugin_list = plugin_events(row, maps)
		matched, pdf_only, plugin_only = match_events(pdf_events, plugin_list)
		total_pdf += len(pdf_events)
		total_plugin += len(plugin_list)
		total_matched += matched
		if not pdf_only and not plugin_only:
			continue
		days_with_mismatch += 1
		pdf_only_count += len(pdf_only)
		plugin_only_count += len(plugin_only)
		sections.append("")
		sections.append(
			f"### {row['jalali']} — {row['gregorian']} — {row['hijri']} — "
			f"{row['weekday']}",
		)
		if pdf_only:
			sections.append("")
			sections.append("PDF-only:")
			sections.extend(
				f"- {event} — introduced: "
				f"{intro_label(event, intro, oldest_year, target_year)}"
				for event in pdf_only
			)
		if plugin_only:
			sections.append("")
			sections.append("Plugin-only:")
			sections.extend(
				f"- {event}  `{source}` — introduced: "
				f"{intro_label(event, intro, oldest_year, target_year)}"
				for source, event in plugin_only
			)
	lines.extend(
		[
			f"| PDF events | {total_pdf} |",
			f"| Official plugin events | {total_plugin} |",
			f"| Matched | {total_matched} |",
			f"| PDF-only events | {pdf_only_count} |",
			f"| Official-plugin-only events | {plugin_only_count} |",
			f"| Days with mismatches | {days_with_mismatch} |",
			"",
			"## Mismatches",
		],
	)
	lines.extend(sections)
	lines.append("")
	return "\n".join(lines)


def parse_args() -> argparse.Namespace:
	"""Parse command-line arguments."""
	parser = argparse.ArgumentParser(
		description="Compare Calendar-YYYY.json with the official Iranian plugins.",
	)
	parser.add_argument(
		"year",
		type=int,
		nargs="?",
		help="Jalali year (default: newest Calendar-YYYY.json)",
	)
	parser.add_argument(
		"-o",
		"--output",
		type=Path,
		help="write the report to this file instead of stdout",
	)
	return parser.parse_args()


def main() -> None:
	"""Run the comparison and print or write the report."""
	args = parse_args()
	year = args.year
	if year is None:
		years = [
			int(match.group(1))
			for path in SCRIPT_DIR.glob("Calendar-*.json")
			if (match := re.fullmatch(r"Calendar-(\d{4})\.json", path.name)) is not None
		]
		if not years:
			raise FileNotFoundError("No Calendar-YYYY.json files found")
		year = max(years)
	report = build_report(year)
	if args.output is not None:
		args.output.write_text(report, encoding="utf-8")
	else:
		print(report)


if __name__ == "__main__":
	main()
