# 🕵️ OLX Search Parser & Telegram Notifier

This script monitors a specified OLX search page, filters listings based on keywords and price range, and sends matching results to Telegram with images when available.

## 🔧 Features

- **Page Monitoring**: Fetches and parses OLX search results using CSS selectors.
- **Smart Filtering**: Filters listings by keywords and price range.
- **Duplicate Detection**: Avoids reposting by storing seen links in `seen.json`.
- **Telegram Integration**:
  - Sends messages with title, price, and link.
  - Attempts to attach images using multiple strategies (`src`, `srcset`, `background-image`).
  - Normalizes images (resizing, format conversion via Pillow) to avoid Telegram errors.
  - Falls back to sending as document or plain text if image fails.
  - If list images are insufficient, fetches additional images from the listing page.
- **Looped Execution**: Runs continuously with a pause defined by `CHECK_EVERY_SECONDS`.
- **Console Logging**: Outputs brief logs for each cycle.

## 📦 Requirements

- Python 3.8+
- `requests`, `beautifulsoup4`, `Pillow`, `python-telegram-bot`, etc.

Install dependencies:

```bash
pip install -r requirements.txt
