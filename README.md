# PDF Background Cleaner

This project removes background, watermark, OSYM-related, and similar optional-content layers from PDF files. It is designed for exam PDFs where unwanted marks are stored as PDF layers, annotations, XObjects, or marked-content blocks.

The original PDF files are not overwritten. Put source PDFs in `input/`; cleaned copies are written to `output/`.

## Features

- Removes matching PDF catalog layers such as `Background`, `Watermark`, `katman`, and OSYM-related names.
- Removes optional-content blocks inside page streams and Form XObjects.
- Removes matching annotations.
- Keeps the original file names in the output folder.
- Prints a per-file cleanup summary.

## Requirements

- Python 3.10+
- `pikepdf`

## Setup

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
python -m pip install --upgrade pip
python -m pip install pikepdf
```

## Usage

Create the input and output folders if they do not already exist:

```bash
mkdir -p input output
```

Put the PDF files you want to clean in `input/`, then run:

```bash
python pdfeditor.py
```

Cleaned PDFs will be saved in:

```text
output/
```

Example output:

```text
Isleniyor: sample.pdf
   Temizlendi: 1 katalog katmani, 3 cizim katmani, 0 anotasyon
   Kaydedildi: /path/to/project/output/sample.pdf
```

## How It Works

`pdfeditor.py` looks for removable content using normalized keyword matching. This allows names like `OSYM`, `olcme`, `secme`, `degerlendirme`, `background`, `watermark`, and `katman` to be detected even when the source PDF uses Turkish characters.

The cleaner handles several PDF structures:

- Optional content groups in the PDF catalog.
- Marked-content blocks in page streams.
- Form XObjects and nested XObjects.
- Optional-content annotations.

## Project Files

- `pdfeditor.py` - main cleaner script.
- `input/` - place source PDF files here.
- `output/` - generated cleaned PDF files.
- `.venv/` - local virtual environment, ignored by git.

## Notes

- The script only processes `.pdf` files directly inside `input/`.
- Existing output files with the same name are replaced.
- If a PDF does not contain matching layers or annotations, it is still copied/saved to the output folder.
