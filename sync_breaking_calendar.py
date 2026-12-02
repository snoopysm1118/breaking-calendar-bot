from datetime import datetime, timedelta
import json
import os
import re
from urllib.parse import quote
import xml.etree.ElementTree as ET
from google.oauth2 import service_account
from googleapiclient.discovery import build
import requests

TARGET_REGIONS = {
    "台灣": ["台灣 霹靂舞 比賽", "台灣 街舞 錦標賽 報名", "中華舞總 霹靂舞"],
    "日本": ["Japan Breaking Battle", "ブレイキン 大会 エントリー"],
    "韓國": ["Korea Breaking Battle", "한국 브레이킹 대회"],
    "中國大陸": ["中国 霹雳舞 比赛", "街舞 Breaking 报名"],
    "越南": ["Vietnam Breaking Battle", "Giải đấu Breaking Việt Nam"],
}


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
  # 統一標註在本週六（2026-12-05）方便集中檢視
  days_ahead = (5 - today.weekday() + 7) % 7 or 7
  return (today + timedelta(days=days_ahead)).strftime("%Y-%m-%d")


def fetch_events():
  events = []
  print("開始抓取台灣、日本、韓國、大陸、越南最新霹靂舞賽事...")

  for region, queries in TARGET_REGIONS.items():
    for q in queries:
      url = f"https://google.com{quote(q)}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
      try:
        res = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
        root = ET.fromstring(res.text)
        items = root.findall(".//item")[:4]
        for item in items:
          title = item.findtext("title", "").strip()
          link = item.findtext("link", "").strip()
          pub_date = item.findtext("pubDate", "").strip()
          if title:
            events.append({
                "title": f"【{region}】{title}",
                "date": parse_event_date(title),
                "description": (
                    f"發布時間：{pub_date}\n\n賽事資訊與報名連結：\n{link}"
                ),
            })
      except Exception as e:
        print(f"略過 ({q}): {e}")

  print(f"抓取完成！共取得 {len(events)} 筆賽事資料")
  return events


def sync_to_google_calendar(events, calendar_id):
  calendar_id = calendar_id.strip()
  print(f"準備寫入日曆 ID: {calendar_id[:15]}...")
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
    print(f"成功寫入：{ev['title']}")
  print(f"全部完成！本次共寫入 {added_count} 筆賽事到日曆！")


if __name__ == "__main__":
  CALENDAR_ID = os.environ.get("GOOGLE_CALENDAR_ID", "")
  found_events = fetch_events()
  if CALENDAR_ID and found_events:
    sync_to_google_calendar(found_events, CALENDAR_ID)
  else:
    print("警告：找不到日曆 ID 或未抓到資料")
