"""
Cron 调度：4 个 cron 节点（5min / daily 02:00 / weekly Mon 03:00 / monthly 1st 04:00）
v1.0.0 简化版：threading 定时器（生产用 APScheduler / Celery beat）
"""
import threading
import time
import schedule
from agent.self_summary import (
    summary_5min, summary_daily, summary_weekly, summary_monthly, save_summary,
)


def _job(name: str):
    print(f"[cron] tick: {name}")
    fn_map = {
        "5min": summary_5min,
        "daily": summary_daily,
        "weekly": summary_weekly,
        "monthly": summary_monthly,
    }
    s = fn_map[name]()
    save_summary(s)


def start_cron():
    """启动 cron 守护线程"""
    schedule.every(5).minutes.do(_job, "5min")
    schedule.every().day.at("02:00").do(_job, "daily")
    schedule.every().monday.at("03:00").do(_job, "weekly")
    schedule.every(30).days.at("04:00").do(_job, "monthly")  # 简化：30 天

    def _loop():
        while True:
            schedule.run_pending()
            time.sleep(30)

    t = threading.Thread(target=_loop, daemon=True, name="skillbuddy-cron")
    t.start()
    print("[cron] SkillBuddy cron started.")


if __name__ == "__main__":
    start_cron()
    # 主线程不退出
    while True:
        time.sleep(3600)