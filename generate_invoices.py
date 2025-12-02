#!/usr/bin/env python3
"""
Interactive PDF invoice generator.

Reads CSV/JSON data from ./data, HTML templates from ./templates,
lets a user pick a dataset, template, and invoice id, then renders
the chosen record into PDF using WeasyPrint.
"""
from __future__ import annotations

import json
import platform
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import pandas as pd
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from weasyprint import CSS, HTML


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
TEMPLATE_DIR = BASE_DIR / "templates"
OUTPUT_DIR = BASE_DIR / "output"
FONTS_DIR = BASE_DIR / "fonts"
FONT_FILE = FONTS_DIR / "DejaVuSans.ttf"


@dataclass
class DataFile:
    path: Path
    kind: str  # "csv" or "json"


def ensure_directories() -> None:
    for directory in (DATA_DIR, TEMPLATE_DIR, OUTPUT_DIR, FONTS_DIR):
        directory.mkdir(parents=True, exist_ok=True)


def list_data_files() -> List[DataFile]:
    files: List[DataFile] = []
    if DATA_DIR.exists():
        for path in sorted(DATA_DIR.iterdir()):
            if path.suffix.lower() == ".csv":
                files.append(DataFile(path=path, kind="csv"))
            elif path.suffix.lower() == ".json":
                files.append(DataFile(path=path, kind="json"))
    return files


def list_templates() -> List[Path]:
    if not TEMPLATE_DIR.exists():
        return []
    return sorted(p for p in TEMPLATE_DIR.iterdir() if p.suffix.lower() in {".html", ".htm"})


def prompt_choice(options: Sequence[str], heading: str) -> int:
    if not options:
        print(f"Нет доступных вариантов для: {heading}")
        sys.exit(1)

    print(f"\n{heading}")
    for idx, text in enumerate(options, start=1):
        print(f"{idx}. {text}")

    while True:
        choice = input("Введите номер: ").strip()
        if not choice.isdigit():
            print("Введите число из списка.")
            continue
        choice_idx = int(choice)
        if 1 <= choice_idx <= len(options):
            return choice_idx - 1
        print("Номер вне диапазона.")


def load_records(data_file: DataFile) -> List[Dict]:
    if data_file.kind == "csv":
        frame = pd.read_csv(data_file.path)
        return frame.fillna("").to_dict(orient="records")

    with data_file.path.open(encoding="utf-8") as source:
        payload = json.load(source)

    if isinstance(payload, dict):
        # assume objects stored under key like "invoices"
        for value in payload.values():
            if isinstance(value, list):
                payload = value
                break

    if not isinstance(payload, list):
        raise ValueError("JSON файл должен содержать массив объектов.")
    return [record for record in payload if isinstance(record, dict)]


def detect_invoice_key(record: Dict) -> str | None:
    lowered = {key.lower(): key for key in record}
    preferred = ["invoice_id", "invoiceid", "id"]
    for candidate in preferred:
        if candidate in lowered:
            return lowered[candidate]
    for lower, original in lowered.items():
        if "invoice" in lower and "id" in lower:
            return original
    return None


def extract_invoice_records(records: List[Dict]) -> List[Tuple[str, Dict]]:
    collected: List[Tuple[str, Dict]] = []
    for record in records:
        key = detect_invoice_key(record)
        if key is None:
            continue
        invoice_id = str(record.get(key, "")).strip()
        if invoice_id:
            collected.append((invoice_id, record))
    return collected


def render_template(template_path: Path, context: Dict) -> str:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=True,
        undefined=StrictUndefined,
    )
    template = env.get_template(template_path.name)
    return template.render(**context)


def build_css() -> CSS:
    if FONT_FILE.exists():
        font_url = FONT_FILE.resolve().as_uri()
        css_body = f"""
        @font-face {{
            font-family: 'InvoiceFont';
            src: url('{font_url}');
        }}
        body {{
            font-family: 'InvoiceFont', 'DejaVu Sans', 'Roboto', sans-serif;
        }}
        """
    else:
        css_body = """
        body {
            font-family: 'DejaVu Sans', 'Roboto', sans-serif;
        }
        """
    return CSS(string=css_body)


def generate_pdf(html_body: str, invoice_id: str) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = OUTPUT_DIR / f"invoice_{invoice_id}.pdf"
    HTML(string=html_body, base_url=str(BASE_DIR)).write_pdf(
        target=str(pdf_path),
        stylesheets=[build_css()],
    )
    return pdf_path


def open_pdf(pdf_path: Path) -> None:
    system_name = platform.system().lower()
    if "windows" in system_name:
        subprocess.run(["start", str(pdf_path)], shell=True, check=False)
    elif "darwin" in system_name:
        subprocess.run(["open", str(pdf_path)], check=False)
    else:
        subprocess.run(["xdg-open", str(pdf_path)], check=False)


def main() -> None:
    ensure_directories()
    data_files = list_data_files()
    template_files = list_templates()

    data_descriptions = [
        f"{data.kind.upper()} – {data.path.name}" for data in data_files
    ]
    template_descriptions = [path.name for path in template_files]

    print("\nДоступные файлы данных:")
    if data_descriptions:
        for idx, item in enumerate(data_descriptions, start=1):
            print(f"{idx}. {item}")
    else:
        print("Файлы не найдены в каталоге data.")
        sys.exit(1)

    print("\nДоступные шаблоны:")
    if template_descriptions:
        for idx, item in enumerate(template_descriptions, start=1):
            print(f"{idx}. {item}")
    else:
        print("HTML-шаблоны не найдены в каталоге templates.")
        sys.exit(1)

    data_idx = prompt_choice(data_descriptions, "Выберите файл данных")
    template_idx = prompt_choice(template_descriptions, "Выберите HTML-шаблон")

    records = load_records(data_files[data_idx])
    invoice_records = extract_invoice_records(records)
    if not invoice_records:
        print("Не удалось найти invoice_id в выбранном файле.")
        sys.exit(1)

    invoice_options = [invoice_id for invoice_id, _ in invoice_records]
    selected_invoice_idx = prompt_choice(invoice_options, "Выберите invoice id")
    selected_invoice_id, invoice_data = invoice_records[selected_invoice_idx]

    html_output = render_template(template_files[template_idx], invoice_data)
    pdf_path = generate_pdf(html_output, selected_invoice_id)
    print(f"\nPDF сохранен: {pdf_path}")

    try:
        open_pdf(pdf_path)
        print("Открываю PDF в системном просмотрщике...")
    except Exception as error:  # pragma: no cover - OS specific
        print(f"Не удалось открыть PDF автоматически: {error}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nОперация прервана пользователем.")

