# @LAYER: 도구(관리) | @PORT: 없음(서버 PC 안 docker exec 로만) | @ROLE: UP-Desk 새 PC 승인 관리 — 기사 PC 등록·빼기·목록 · 승인 목록 보기 · 기존 PC 한 번 승인(3개월) · 인터넷 입구 없음 | @KEY: docker exec uhdpro_updesk_approval python approval_admin.py <명령>
"""서버 PC 에서만 쓴다: docker exec uhdpro_updesk_approval python approval_admin.py tech-list

기사 PC 등록 = 그 PC 가 중계 서버에 한 번이라도 붙어 있어야 한다(그때 기억된 PC 고유 열쇠를 같이 적는다).
"""
import argparse
import os
import sys
import time
from datetime import datetime, timedelta, timezone

from approval_repo import Repo
from approval_service import ID_RE, ORG_RE, add_months

KST = timezone(timedelta(hours=9))


def _day(ts):
    return datetime.fromtimestamp(ts, KST).strftime("%Y-%m-%d %H:%M") if ts else "-"


def _id(v):
    if not ID_RE.match(v):
        raise argparse.ArgumentTypeError("ID 는 영문·숫자 6~30자")
    return v


def _memo(v):
    if len(v) > 40 or any(ord(c) < 32 for c in v):
        raise argparse.ArgumentTypeError("메모는 40자 안, 줄바꿈 없이")
    return v


def main(argv=None, repo=None):
    p = argparse.ArgumentParser(prog="approval_admin.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("tech-add", help="기사 PC 등록")
    a.add_argument("id", type=_id)
    a.add_argument("--memo", type=_memo, default="")
    a.add_argument("--org", default="본사", help="소속(본사·총판 A …)")
    sub.add_parser("tech-remove", help="기사 PC 빼기").add_argument("id", type=_id)
    sub.add_parser("tech-list", help="기사 PC 목록")
    sub.add_parser("list", help="승인 목록").add_argument("filter", choices=["pending", "approved", "expired"])
    sub.add_parser("status", help="PC 하나 상태").add_argument("id", type=_id)
    g = sub.add_parser("grandfather", help="지금 중계 서버에 있는 PC 전부 한 번 승인")
    g.add_argument("--months", type=int, choices=[1, 3, 6, 12], required=True)
    args = p.parse_args(argv)

    repo = repo or Repo(os.environ.get("APPROVAL_DB", "/data/updesk_approval.sqlite3"),
                        os.environ.get("HBBS_DB", "/data/db_v2.sqlite3"))
    repo.init()
    now = int(time.time())

    if args.cmd == "tech-add":
        pk = repo.hbbs_pk(args.id)
        if pk is None:
            print(f"❌ {args.id} 는 중계 서버에 없습니다 — 그 PC 에서 UP-Desk 를 한 번 켠 뒤 다시 하세요.")
            return 1
        if not ORG_RE.match(args.org):
            print("❌ 소속은 20자 안(한글·영문·숫자·공백·._()-)")
            return 1
        repo.tech_add(args.id, pk.hex(), args.memo, now, org=args.org, by="server-cli")
        print(f"✅ 기사 PC 등록: {args.id} [{args.org}] {args.memo}")
    elif args.cmd == "tech-remove":
        print("✅ 뺐습니다" if repo.tech_remove(args.id) else "목록에 없는 PC 입니다")
    elif args.cmd == "tech-list":
        rows = repo.tech_list()
        for r in rows:
            print(f"{r['id']:>12}  [{r['org']}] {r['state']:<6} {r['memo']:<12} 등록 {_day(r['added_at'])}")
        print(f"(기사 PC {len(rows)}대)")
    elif args.cmd == "list":
        rows = repo.list(args.filter, now, 1000)
        for r in rows:
            print(f"{r['id']:>12}  {r['period_months']}개월  요청 {_day(r['requested_at'])}  "
                  f"끝 {_day(r['expires_at'])}  승인 {r['decided_by'] or '-'}")
        print(f"({args.filter} {len(rows)}건)")
    elif args.cmd == "status":
        r = repo.get(args.id)
        print(r if r else "줄 없음(요청 전)")
    elif args.cmd == "grandfather":
        ids = [i for i in repo.hbbs_ids() if isinstance(i, str) and ID_RE.match(i)]
        n = repo.grandfather(ids, args.months, add_months(now, args.months), now)
        if n < 0:
            print("이미 한 번 했습니다 — 다시 하지 않습니다.")
            return 1
        print(f"✅ 기존 PC {n}대 승인 {args.months}개월 (끝 {_day(add_months(now, args.months))}) · 기기 목록 {len(ids)}대")
    return 0


if __name__ == "__main__":
    sys.exit(main())
