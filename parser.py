import time
import json
import re
import os
from urllib.parse import urljoin
from io import BytesIO

import requests
from bs4 import BeautifulSoup

# === НАСТРОЙКИ ===
TELEGRAM_BOT_TOKEN = "" # you token
TELEGRAM_CHAT_ID   = "" # you chat id

URL = "https://www.olx.pl/elektronika/q-%C5%82adowarka-do-2CR5/"  # Целевой URL
BASE_URL = "https://www.olx.pl"                 # Базовый домен для относительных ссылок

# CSS-селекторы под ваш сайт:
ITEM_SELECTOR  = ".css-1r93q13"
TITLE_SELECTOR = ".css-1g61gc2"
LINK_SELECTOR  = ".css-1tqlkj0"
PRICE_SELECTOR = ".css-uj7mm0"
IMAGE_SELECTOR = ".css-1bmvjcs"

# Правила фильтрации:
KEYWORDS   = ["ładowarka", "2CR5","minolta dynax 300si","bateria 2CR5"]  # Совпадение по названию (любое из)
MIN_PRICE  = 0
MAX_PRICE  = 100

CHECK_EVERY_SECONDS = 300  # интервал проверки (5 минут)
STATE_PATH = "seen.json"

HEADERS = {
	"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
	"Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
	"Cache-Control": "no-cache",
}

# === ВСПОМОГАТЕЛЬНОЕ ===
def load_seen(path=STATE_PATH):
	if os.path.exists(path):
		try:
			with open(path, "r", encoding="utf-8") as f:
				return set(json.load(f))
		except Exception:
			return set()
	return set()

def save_seen(seen, path=STATE_PATH):
	try:
		with open(path, "w", encoding="utf-8") as f:
			json.dump(sorted(list(seen)), f, ensure_ascii=False, indent=2)
	except Exception:
		pass

def parse_price(text):
	if not text:
		return None
	# извлекаем все цифры (учитываем пробелы/разделители)
	digits = re.findall(r"\d+", text)
	if not digits:
		return None
	try:
		return int("".join(digits))
	except ValueError:
		return None

def send_telegram(text):
	if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
		print("Telegram token/chat_id не заданы")
		return
	api = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
	data = {
		"chat_id": TELEGRAM_CHAT_ID,
		"text": text,
		"parse_mode": "HTML",
		"disable_web_page_preview": True,
	}
	try:
		r = requests.post(api, data=data, timeout=15)
		if r.status_code != 200:
			print("Telegram error:", r.text)
	except Exception as e:
		print("Telegram exception:", e)

def send_telegram_photo(photo_url, caption):
	if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
		print("Telegram token/chat_id не заданы")
		return
	api = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
	data = {
		"chat_id": TELEGRAM_CHAT_ID,
		"photo": photo_url,
		"caption": caption,
		"parse_mode": "HTML",
	}
	try:
		r = requests.post(api, data=data, timeout=20)
		if r.status_code != 200:
			print("Telegram photo error:", r.text)
	except Exception as e:
		print("Telegram photo exception:", e)


def send_telegram_photo_upload(photo_url, caption, referer_url: str | None = None):
	if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
		print("Telegram token/chat_id не заданы")
		return False
	def _download_prefer_jpeg_png(url: str):
		img_headers = dict(HEADERS)
		img_headers["Referer"] = referer_url or BASE_URL
		# Prefer JPEG/PNG to avoid WEBP/AVIF which Telegram may reject for photos
		img_headers["Accept"] = "image/jpeg,image/png,image/*;q=0.8,*/*;q=0.5"
		resp = requests.get(url, headers=img_headers, timeout=30)
		resp.raise_for_status()
		return resp

	def _convert_to_jpeg_bytes(raw_bytes: bytes) -> bytes | None:
		try:
			from PIL import Image  # type: ignore
		except Exception:
			return None
		try:
			img = Image.open(BytesIO(raw_bytes)).convert("RGB")
			buf = BytesIO()
			img.save(buf, format="JPEG", quality=90, optimize=True)
			return buf.getvalue()
		except Exception:
			return None

	def _convert_to_png_bytes(raw_bytes: bytes) -> bytes | None:
		try:
			from PIL import Image  # type: ignore
		except Exception:
			return None
		try:
			img = Image.open(BytesIO(raw_bytes))
			if img.mode not in ("RGB", "RGBA", "L"):
				img = img.convert("RGB")
			buf = BytesIO()
			img.save(buf, format="PNG", optimize=True)
			return buf.getvalue()
		except Exception:
			return None

	try:
		resp = _download_prefer_jpeg_png(photo_url)
		content_type = (resp.headers.get("Content-Type") or "").lower()
		raw = resp.content
		ext = ".jpg"
		if not content_type.startswith("image/"):
			return False
		# Skip tiny/broken payloads
		try:
			content_length = int(resp.headers.get("Content-Length", "0"))
		except Exception:
			content_length = 0
		if content_length and content_length < 5000:
			return False
		if len(raw) < 5000:
			return False
		# Normalize to safe JPEG under Telegram limits
		# Use Pillow when available to ensure decodable JPEG and reduce size if needed
		normalized = None
		try:
			from PIL import Image  # type: ignore
			# Verify decodability first
			_ver = Image.open(BytesIO(raw))
			_ver.verify()
			# Re-open for processing
			img = Image.open(BytesIO(raw))
			if img.mode not in ("RGB", "L"):
				img = img.convert("RGB")
			# Downscale if very large to keep file size modest
			max_side = 2000
			w, h = img.size
			if max(w, h) > max_side:
				ratio = max_side / float(max(w, h))
				new_size = (int(w * ratio), int(h * ratio))
				img = img.resize(new_size)
			# Save as JPEG with quality ladder until < 9.5MB
			for quality in (88, 82, 75):
				buf = BytesIO()
				img.save(buf, format="JPEG", quality=quality, optimize=True)
				data = buf.getvalue()
				if len(data) < 9_500_000:
					normalized = data
					break
		except Exception:
			pass
		if normalized is not None:
			raw = normalized
			ext = ".jpg"
		else:
			# If Pillow path failed and type isn't clearly JPEG/PNG, try conversion once
			if not ("jpeg" in content_type or "jpg" in content_type or "png" in content_type):
				converted = _convert_to_jpeg_bytes(raw)
				if converted:
					raw = converted
					ext = ".jpg"
				else:
					# Last resort: retry forcing JPEG via Accept
					try:
						img_headers = dict(HEADERS)
						img_headers["Referer"] = referer_url or BASE_URL
						img_headers["Accept"] = "image/jpeg,image/png;q=0.9,*/*;q=0.1"
						r2 = requests.get(photo_url, headers=img_headers, timeout=30)
						r2.raise_for_status()
						ct2 = (r2.headers.get("Content-Type") or "").lower()
						if not ct2.startswith("image/"):
							return False
						raw = r2.content
						ext = ".jpg"
					except Exception:
						pass

		api = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
		files = {"photo": (f"photo{ext}", raw)}
		data = {"chat_id": TELEGRAM_CHAT_ID, "caption": caption, "parse_mode": "HTML"}
		r = requests.post(api, data=data, files=files, timeout=30)
		if r.status_code == 200:
			return True
		print("Telegram photo upload error:", r.text)
		# Try PNG re-encode and resend as photo
		png_bytes = _convert_to_png_bytes(raw)
		if png_bytes:
			files_png = {"photo": ("photo.png", png_bytes)}
			r_png = requests.post(api, data=data, files=files_png, timeout=30)
			if r_png.status_code == 200:
				return True
			print("Telegram photo upload (PNG) error:", r_png.text)
		# Fallback: try sending as document to bypass photo processing
		api_doc = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendDocument"
		files_doc = {"document": (f"photo{ext}", raw)}
		data_doc = {"chat_id": TELEGRAM_CHAT_ID, "caption": caption, "parse_mode": "HTML"}
		r2 = requests.post(api_doc, data=data_doc, files=files_doc, timeout=30)
		if r2.status_code == 200:
			return True
		print("Telegram document upload error:", r2.text)
		return False
	except Exception as e:
		print("Telegram photo upload exception:", e)
		return False

def fetch_items():
	r = requests.get(URL, headers=HEADERS, timeout=30)
	r.raise_for_status()
	soup = BeautifulSoup(r.text, "lxml")
	items = []
	for el in soup.select(ITEM_SELECTOR):
		title_el = el.select_one(TITLE_SELECTOR)
		link_el  = el.select_one(LINK_SELECTOR)
		price_el = el.select_one(PRICE_SELECTOR)
		img_el   = el.select_one(IMAGE_SELECTOR)
		# If selector matched a wrapper (div, a, picture), dive into descendant img
		if img_el and getattr(img_el, "name", "") != "img":
			desc = img_el.select_one("img") or img_el.select_one("picture img")
			if desc:
				img_el = desc
		if not img_el:
			img_el = el.select_one("picture img") or el.select_one("img")

		title = title_el.get_text(strip=True) if title_el else None
		link  = link_el.get("href").strip() if link_el and link_el.has_attr("href") else None
		price = parse_price(price_el.get_text(" ", strip=True) if price_el else None)
		image = None
		image_candidates = []
		if img_el:
			# Try common lazy-load attributes in order of most reliable
			candidates = [
				img_el.get("src"),
				img_el.get("data-src"),
				img_el.get("data-original"),
				img_el.get("data-lazy"),
				img_el.get("data-url"),
			]
			for cand in candidates:
				if cand and isinstance(cand, str) and cand.strip():
					image = cand.strip()
					break
			# Fallback to srcset parsing (prefer highest resolution: last entry)
			if not image:
				srcset = img_el.get("srcset") or img_el.get("data-srcset")
				if srcset and isinstance(srcset, str):
					parts = [p.strip() for p in srcset.strip().split(",") if p.strip()]
					urls = []
					for part in parts:
						url_only = part.split(" ")[0]
						if url_only:
							urls.append(url_only)
					# Prefer largest first
					urls = list(dict.fromkeys(urls[::-1]))
					if urls:
						image = urls[0]
						image_candidates.extend(urls)
		# Fallback: background-image in inline style on wrappers
		if not image:
			bg_el = el.select_one('[style*="background-image"]')
			if bg_el and bg_el.has_attr("style"):
				m = re.search(r'background-image\s*:\s*url\(["\']?(.*?)["\']?\)', bg_el["style"])
				if m:
					image = m.group(1).strip()
		# Build candidates list: add src as fallback if not already present
		base_src = img_el.get("src") if img_el else None
		if base_src and isinstance(base_src, str) and base_src.strip():
			if base_src.strip() not in image_candidates:
				image_candidates.append(base_src.strip())

		if not title or not link:
			continue

		link = urljoin(BASE_URL, link)
		if image:
			image = urljoin(BASE_URL, image)
		if image_candidates:
			image_candidates = [urljoin(BASE_URL, u) for u in image_candidates]
		item_id = link  # можно хеш по title+price, но ссылка чаще уникальна

		items.append({
			"id": item_id,
			"title": title,
			"link": link,
			"price": price,
			"image": image,
			"image_candidates": image_candidates,
		})
	return items

def fetch_detail_image_candidates(detail_url: str) -> list[str]:
	try:
		resp = requests.get(detail_url, headers=HEADERS, timeout=30)
		resp.raise_for_status()
		soup = BeautifulSoup(resp.text, "lxml")
		candidates: list[str] = []
		# Try explicit swiper image and known class
		img_nodes = soup.select('img[data-testid="swiper-image"]') or soup.select('.css-1bmvjcs')
		if not img_nodes:
			img_nodes = soup.select('picture img') or soup.select('img')
		for node in img_nodes:
			urls: list[str] = []
			# srcset first (largest to smallest)
			srcset = node.get("srcset") or node.get("data-srcset")
			if srcset and isinstance(srcset, str):
				parts = [p.strip() for p in srcset.split(',') if p.strip()]
				urls.extend([p.split(' ')[0] for p in parts if p])
			# then src
			src = node.get("src")
			if src and isinstance(src, str):
				urls.append(src)
			# de-duplicate and normalize, prefer largest first
			urls = list(dict.fromkeys(urls[::-1]))
			for u in urls:
				candidates.append(urljoin(BASE_URL, u))
		return list(dict.fromkeys(candidates))
	except Exception:
		return []

def is_match(item):
	title = (item.get("title") or "").lower()
	price = item.get("price")

	if KEYWORDS:
		if not any(k.lower() in title for k in KEYWORDS):
			return False

	if price is not None:
		if price < MIN_PRICE or price > MAX_PRICE:
			return False

	return True

def format_message(item):
	price_part = f"\nЦена: {item['price']}" if item.get("price") is not None else ""
	return f"<b>{item['title']}</b>{price_part}\n{item['link']}"

def main():
	seen = load_seen()
	print(f"Загружено объектов в seen: {len(seen)}")
	send_telegram("✅ Бот запущен: тестовое сообщение")  # тест отправки
	while True:
		try:
			print("— Цикл проверки…")
			items = fetch_items()
			print(f"Получено карточек: {len(items)}")
			new_matches = []
			for it in items:
				if it["id"] in seen:
					continue
				if is_match(it):
					new_matches.append(it)
				seen.add(it["id"])

			print(f"Новых совпадений по фильтрам: {len(new_matches)}")
			for it in new_matches:
				caption = format_message(it)
				referer = it.get("link") or BASE_URL
				uploaded = False
				if it.get("image"):
					# Try list-page images first
					candidates = [it["image"]] + [u for u in (it.get("image_candidates") or []) if u != it["image"]]
					for img_url in candidates:
						if send_telegram_photo_upload(img_url, caption, referer):
							uploaded = True
							break
					# If failed, try detail-page images
					if not uploaded:
						detail_candidates = fetch_detail_image_candidates(referer)
						for img_url in detail_candidates:
							if send_telegram_photo_upload(img_url, caption, referer):
								uploaded = True
								break
				if not uploaded:
					send_telegram(caption)
				time.sleep(0.6)  # небольшая пауза между отправками

			if new_matches:
				print(f"Отправлено: {len(new_matches)}")
			save_seen(seen)

		except Exception as e:
			print("Ошибка цикла:", e)

		time.sleep(CHECK_EVERY_SECONDS)

if __name__ == "__main__":
	main()