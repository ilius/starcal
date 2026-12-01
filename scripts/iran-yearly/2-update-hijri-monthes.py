#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def find_repo_root(start: Path) -> Path:
	"""Find the repository root by walking up to pyproject.toml."""
	for path in (start, *start.parents):
		if (path / "pyproject.toml").is_file():
			return path
	raise FileNotFoundError(f"Could not find repository root from {start}")


def load_months(path: Path) -> dict[str, int]:
	"""Load the extracted YYYY/MM to month-length mapping."""
	data = json.loads(path.read_text(encoding="utf-8"))
	hijri_months = data["hijri_months"]
	if not isinstance(hijri_months, dict):
		raise TypeError(f"{path}: hijri_months must be a mapping")
	months: dict[str, int] = {}
	for key, value in hijri_months.items():
		if not isinstance(key, str) or not isinstance(value, int):
			raise TypeError(f"{path}: invalid hijri_months item {key!r}")
		months[key] = value
	return months


def merge_months(data: dict[str, Any], months: dict[str, int]) -> bool:
	"""Merge extracted months into the monthLen table, returning whether it changed."""
	month_len = data["monthLen"]
	rows_by_year = {row[0]: row for row in month_len}
	changed = False
	for key, length in months.items():
		year_text, month_text = key.split("/")
		year = int(year_text)
		month = int(month_text)
		row = rows_by_year.get(year)
		if row is None:
			if month != 1:
				raise ValueError(f"Missing row for {year}-{month}")
			row = [year]
			month_len.append(row)
			rows_by_year[year] = row
		current_months = len(row) - 1
		if month <= current_months:
			if row[month] != length:
				raise ValueError(
					f"Conflicting length for {year}-{month}: {row[month]} != {length}",
				)
			continue
		if month != current_months + 1:
			raise ValueError(
				f"Cannot append {year}-{month} after {current_months} months",
			)
		row.append(length)
		changed = True
	return changed


def dump_data(data: dict[str, Any]) -> str:
	"""Serialize the data in the repository's existing JSON style."""
	items = list(data.items())
	lines = ["{"]
	for index, (key, value) in enumerate(items):
		comma = "," if index + 1 < len(items) else ""
		if key == "monthLen":
			lines.append(f'\t"{key}": [')
			for row_index, row in enumerate(value):
				row_comma = "," if row_index + 1 < len(value) else ""
				row_text = ", ".join(str(item) for item in row)
				lines.append(f"\t\t[{row_text}]{row_comma}")
			lines.append(f"\t]{comma}")
		else:
			lines.append(f'\t"{key}": {json.dumps(value)}{comma}')
	lines.append("}")
	return "\n".join(lines) + "\n"


def parse_args() -> argparse.Namespace:
	"""Parse command-line arguments."""
	script_dir = Path(__file__).resolve().parent
	repo_root = find_repo_root(script_dir)
	parser = argparse.ArgumentParser(
		description="Update hijri-monthes.json from extracted Hijri month lengths.",
	)
	parser.add_argument(
		"json",
		type=Path,
		nargs="?",
		default=script_dir / "Calendar-1406.json",
		help="extracted months JSON",
	)
	parser.add_argument(
		"target",
		type=Path,
		nargs="?",
		default=repo_root / "scal3" / "cal_types" / "hijri-monthes.json",
		help="hijri-monthes.json to update",
	)
	return parser.parse_args()


def main() -> None:
	"""Apply extracted month lengths to the target JSON file."""
	args = parse_args()
	months = load_months(args.json)
	data = json.loads(args.target.read_text(encoding="utf-8"))
	changed = merge_months(data, months)
	if not changed:
		print(f"No changes needed for {args.target}")
		return
	args.target.write_text(dump_data(data), encoding="utf-8")
	print(f"Updated {args.target}")


if __name__ == "__main__":
	main()
