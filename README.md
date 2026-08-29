# pdf2text

![Status](https://img.shields.io/badge/status-100%25-brightgreen)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Mac%20%7C%20Linux-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Extract text from PDFs. Native extraction when possible, OCR fallback for scanned/image PDFs.

## Features

- **Smart extraction** - tries native text first (fast), falls back to OCR if needed
- **OCR support** - handles scanned documents and "Print to PDF" files
- **Watermark cleanup** - optionally detects and removes repeated diagonal text layers
- **Output formats** - save as .txt or .md
- **Progress tracking** - see which page is being processed

## Requirements

- Python 3.10+
- Tesseract OCR (for image-based PDFs): https://github.com/UB-Mannheim/tesseract/wiki

## Quick Start

```bash
pip install -r requirements.txt
python main.py
```

## How It Works

1. Click to select a PDF
2. Choose output format (.txt or .md)
3. Hit "Extract Text"
4. Tool checks for native text — if found, extracts instantly
5. If no text found, runs OCR page by page
6. Output saved next to original file

## Why This Exists

PDFs eat more context than plain text when shared with AI. This tool lets you convert PDFs to clean text files that are lighter and easier to work with.
