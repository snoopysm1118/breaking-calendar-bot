from datetime import datetime, timedelta
import json
import os
import re
from urllib.parse import quote
import xml.etree.ElementTree as ET
from bs4 import BeautifulSoup
from google.oauth2 import service_account
from googleapiclient.discovery import build
import requests

TARGET_REGIONS = {
    "台灣官方": [
        "中華民國體育運動舞蹈總會 霹靂舞 報名",
        "台灣 街舞 霹靂舞 錦標賽 報名 簡章",
    ],
    "台灣民間": ["台灣 霹靂舞 Breaking Battle 報名 簡章"],
    "日本": [
        "Japan Breaking Battle registration",
        "日本 ブレイキン 大会 エントリー",
    ],
    "韓國": ["Korea Breaking Battle registration", "한국 브레이킹 대회 참가신청"],
    "中國大陸": ["中国 霹雳舞 街舞 比赛 报名", "Breaking 个人赛 报名"],
    "越南": [
        "Vietnam Breaking Battle registration",
        "Giải đấu Breaking Việt Nam đăng ký",
    ],
}

REGISTRATION_KEYWORDS = [
    "報名",
    "簡章",
    "截止",
    "開放",
    "登記",
    "比賽",
    "大賽",
    "錦標賽",
    "registration",
    "register",
    "entry",
    "sign up",
    "battle",
    "championship",
    "エントリー",
    "大会",
    "참가신청",
    "대회",
    "đăng ký",
    "giải đấu",
]


def get_calendar_service():
  creds_json = os.environ.get("GOOGLE_CREDENTIALS_JSON", "").strip()
  if not creds_json:
    raise ValueError("找不到 GOOGLE_CREDENTIALS_JSON 環境變數")
  creds_dict = json.loads(creds_json)
  creds = service_account.Credentials.from_service_account_info(
      creds_dict, scopes=["https://googleapis.com"]
  )
  return build("calendar", "v3", credentials=creds)


def parse_event_date(text):
  today = datetime.now()
  match = re.search(r"(202[6-9])[年/.-](\d{1,2})[月/.-](\d{1,2})", text)
  if match:
    y, m, d = int(match.group(1)), int(match.group(2)), int(match.group(3))
    try:
      dt = datetime(y, m, d)
      if dt >= today - timedelta(days=1):
        return dt.strftime("%Y-%m-%d")
    except ValueError:
      pass
  days_ahead = (5 - today.weekday() + 7) % 7 or 7
  return (today + timedelta(days=days_ahead)).strftime("%Y-%m-%d")


def fetch_via_google_news_rss(query, region):
  """免費免金鑰備援搜尋：透過 Google News RSS 抓取最新跨國賽事"""
  rss_events = []
  url = f"https://google.com{quote(query)}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
  try:
    res = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
    root = ET.fromstring(res.text)
    for item in root.findall(".//item")[:5]:
      title = item.findtext("title", "")
      link = item.findtext("link", "")
      pub_date = item.findtext("pubDate", "")
      if any(kw.lower() in title.lower() for kw in REGISTRATION_KEYWORDS):
        rss_events.append({
            "title": f"【{region}】{title}",
            "date": parse_event_date(title),
            "description": f"發布時間：{pub_date}\n\n賽事新聞與簡章連結：\n{link}",
            "url": link,
        })
  except Exception as e:
    print(f"RSS 備援搜尋異常 ({query}): {e}")
  return rss_events


def fetch_all_events(serper_api_key):
  events = []
  serper_api_key = serper_api_key.strip()

  # 1. 抓取中華舞總官方網站
  try:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        ),
        "Accept-Language": "zh-TW,zh;q=0.9",
    }
    res = requests.get(
        "https://ctdsf.org.tw",
        headers=headers,
        timeout=15,
    )
    res.encoding = "utf-8"
    soup = BeautifulSoup(res.text, "html.parser")
    for a in soup.find_all("a"):
      title = a.get_text(strip=True)
      href = a.get("href", "")
      if any(
          k in title for k in ["霹靂舞", "街舞", "積分賽", "中正盃", "總統盃"]
      ):
        url = (
            href
            if href.startswith("http")
            else f"https://ctdsf.org.tw{href}"
        )
        events.append({
            "title": f"【台灣官方】{title}",
            "date": parse_event_date(title),
            "description": f"中華舞總官方公告，請點擊連結確認報名簡章：\n{url}",
            "url": url,
        })
  except Exception as e:
    print(f"中華舞總讀取訊息: {e}")

  # 2. 掃描台灣及日、韓、陸、越賽事（自動切換 Serper API 或免費 RSS 引擎）
  for region, queries in TARGET_REGIONS.items():
    for q in queries:
      serper_success = False
      if serper_api_key:
        try:
          resp = requests.post(
              "https://serper.dev",
              headers={
                  "X-API-KEY": serper_api_key,
                  "Content-Type": "application/json",
              },
              data=json.dumps({"q": q, "num": 8, "tbs": "qdr:y"}),
              timeout=15,
          )
          if resp.status_code == 200 and resp.text.strip():
            data = resp.json()
            for item in data.get("organic", []):
              title = item.get("title", "")
              snippet = item.get("snippet", "")
              link = item.get("link", "")
              if any(
                  kw.lower() in f"{title} {snippet}".lower()
                  for kw in REGISTRATION_KEYWORDS
              ):
                events.append({
                    "title": f"【{region}】{title}",
                    "date": parse_event_date(f"{title} {snippet}"),
                    "description": f"摘要：{snippet}\n\n報名與簡章網址：\n{link}",
                    "url": link,
                })
            serper_success = True
        except Exception as e:
          print(f"Serper 切換為免費備援模式 ({q}): {e}")

      if not serper_success:
        events.extend(fetch_via_google_news_rss(q, region))

  print(f"總共成功抓取 {len(events)} 筆候選賽事！")
  return events


def sync_to_google_calendar(events, calendar_id):
  calendar_id = calendar_id.strip()
  service = get_calendar_service()
  now_iso = (datetime.utcnow() - timedelta(days=7)).isoformat() + "Z"
  existing = (
      service.events()
      .list(calendarId=calendar_id, timeMin=now_iso, singleEvents=True)
      .execute()
  )
  existing_titles = {
      item.get("summary", "") for item in existing.get("items", [])
  }

  added_count = 0
  for ev in events:
    if ev["title"] in existing_titles:
      continue
    event_body = {
        "summary": ev["title"],
        "description": ev["description"],
        "start": {"date": ev["date"]},
        "end": {"date": ev["date"]},
        "reminders": {
            "useDefault": False,
            "overrides": [{"method": "popup", "minutes": 1440}],
        },
    }
    service.events().insert(calendarId=calendar_id, body=event_body).execute()
    existing_titles.add(ev["title"])
    added_count += 1
    print(f"已寫入日曆：{ev['title']} ({ev['date']})")
  print(f"同步完成！本次共新增 {added_count} 筆新賽事到您的 Google 日曆！")


if __name__ == "__main__":
  SERPER_KEY = os.environ.get("SERPER_API_KEY", "")
  CALENDAR_ID = os.environ.get("GOOGLE_CALENDAR_ID", "")
  found_events = fetch_all_events(SERPER_KEY)
  if CALENDAR_ID and found_events:
    sync_to_google_calendar(found_events, CALENDAR_ID)
