# -*- coding: utf-8 -*-
"""专注模式（番茄钟）核心逻辑 —— 不依赖 Qt，可单独单测。

设计要点：
  - 用墙钟（time.time）计时，不按帧步长累加：主线程被语音合成/网页卡住、
    甚至电脑合盖睡眠，都不会把专注时间"吃掉"。
  - 阶段只有 focus / break 两种；专注结束可自动接一段休息。
  - 状态与统计落在 runtime/focus_stats.json：重启后能接着倒计时，
    退出期间已经到点的会话会被补记为已完成。
  - 事件由 tick() 一次性返回，UI 层决定怎么播报，核心层不碰任何界面/语音。
"""
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

from core import guga_paths

DEFAULT_PATH = guga_paths.RUNTIME / 'focus_stats.json'
KEEP_DAYS = 120          # 统计只留最近 120 天，文件不会无限长大
MAX_SESSIONS = 800


class FocusSession:
    FOCUS = 'focus'
    BREAK = 'break'

    def __init__(self, path=None, clock=time.time):
        self.path = Path(path or DEFAULT_PATH)
        self._clock = clock
        self.sessions = []       # [{'date','minutes','label','done_at','completed'}]
        self._active = None
        self.save_error = ''
        self.restored_expired = None
        self._load()
        self._restore()

    # ==================== 持久化 ====================

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            data = {}
        raw = data.get('sessions') if isinstance(data, dict) else None
        self.sessions = [s for s in (raw or [])
                         if isinstance(s, dict) and s.get('date')]
        active = data.get('active') if isinstance(data, dict) else None
        self._active = active if isinstance(active, dict) else None
        self._prune()

    def _prune(self):
        cutoff = (datetime.now() - timedelta(days=KEEP_DAYS)).strftime('%Y-%m-%d')
        self.sessions = [s for s in self.sessions
                         if str(s.get('date', '')) >= cutoff][-MAX_SESSIONS:]

    def _save(self):
        """写盘失败只降级：本次会话照常计时，界面由调用方提示。"""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps({
                'sessions': self.sessions,
                'active': self._active,
                'updated': self._clock(),
            }, ensure_ascii=False, indent=1), encoding='utf-8')
            self.save_error = ''
            return True
        except OSError as exc:
            self.save_error = str(exc)[:160]
            return False

    def _restore(self):
        """重启恢复：还在倒计时就接着走；已过点则补记并清掉。"""
        a = self._active
        if not a:
            return
        if a.get('paused'):
            return
        deadline = float(a.get('deadline') or 0)
        if deadline and deadline <= self._clock():
            if a.get('phase') == self.FOCUS:
                self._record(float(a.get('total') or 0) / 60.0, a.get('label', ''),
                             completed=True, at=deadline)
            self.restored_expired = {
                'phase': a.get('phase'),
                'label': a.get('label', ''),
                'minutes': round(float(a.get('total') or 0) / 60.0),
            }
            self._active = None
            self._save()

    # ==================== 开始 / 控制 ====================

    def start(self, minutes=25, label='', break_minutes=5, auto_break=True):
        minutes = max(1.0, min(300.0, float(minutes or 25)))
        now = self._clock()
        self._active = {
            'phase': self.FOCUS,
            'label': str(label or '').strip()[:40],
            'total': minutes * 60.0,
            'deadline': now + minutes * 60.0,
            'remaining': minutes * 60.0,
            'paused': False,
            'break_minutes': max(0, min(60, int(break_minutes or 0))),
            'auto_break': bool(auto_break),
            'started': now,
            'series': 1,
        }
        self._save()
        return self.status()

    def _switch_phase(self, phase, seconds, template, now):
        self._active = dict(template)
        self._active.update({
            'phase': phase,
            'total': float(seconds),
            'deadline': now + float(seconds),
            'remaining': float(seconds),
            'paused': False,
        })
        self._active.pop('focus_started', None)
        self._save()

    def pause(self):
        a = self._active
        if not a or a.get('paused'):
            return False
        remaining = max(0.0, float(a.get('deadline') or 0) - self._clock())
        a['remaining'] = remaining
        a['paused'] = True
        a['deadline'] = 0
        self._save()
        return True

    def resume(self):
        a = self._active
        if not a or not a.get('paused'):
            return False
        remaining = max(0.0, float(a.get('remaining') or 0))
        a['deadline'] = self._clock() + remaining
        a['paused'] = False
        self._save()
        return True

    def stop(self, count_partial=True):
        """结束整段专注（含休息）；专注已过 1 分钟才计入统计。"""
        a = self._active
        if not a:
            return {'stopped': False}
        info = {'stopped': True, 'phase': a.get('phase'),
                'label': a.get('label', ''), 'minutes': 0}
        if a.get('phase') == self.FOCUS and count_partial:
            done = float(a.get('total') or 0) - self._remaining_of(a)
            minutes = done / 60.0
            if minutes >= 1.0:
                self._record(minutes, a.get('label', ''), completed=False)
                info['minutes'] = round(minutes)
        self._active = None
        self._save()
        return info

    def skip(self):
        """跳过当前阶段：专注→直接休息；休息→直接结束。"""
        a = self._active
        if not a:
            return {'skipped': False}
        now = self._clock()
        if a.get('phase') == self.FOCUS:
            minutes = (float(a.get('total') or 0) - self._remaining_of(a)) / 60.0
            if minutes >= 1.0:
                self._record(minutes, a.get('label', ''), completed=False)
            if a.get('auto_break') and int(a.get('break_minutes') or 0) > 0:
                template = dict(a, series=int(a.get('series') or 1) + 1)
                self._switch_phase(self.BREAK, int(a['break_minutes']) * 60, template, now)
                return {'skipped': True, 'phase': self.BREAK,
                        'break_minutes': int(a['break_minutes']), 'minutes': round(minutes)}
            self._active = None
            self._save()
            return {'skipped': True, 'phase': self.FOCUS, 'ended': True, 'minutes': round(minutes)}
        self._active = None
        self._save()
        return {'skipped': True, 'phase': self.BREAK, 'ended': True}

    # ==================== 时间推进 ====================

    def tick(self, now=None):
        """由外部定时器周期调用；返回本拍到期的阶段事件列表。"""
        a = self._active
        if not a or a.get('paused'):
            return []
        now = self._clock() if now is None else now
        deadline = float(a.get('deadline') or 0)
        if deadline and now < deadline:
            return []
        events = []
        if a.get('phase') == self.FOCUS:
            minutes = float(a.get('total') or 0) / 60.0
            self._record(minutes, a.get('label', ''), completed=True,
                         at=deadline or now)
            events.append({
                'type': 'focus_done',
                'minutes': round(minutes),
                'label': a.get('label', ''),
                'series': int(a.get('series') or 1),
            })
            if a.get('auto_break') and int(a.get('break_minutes') or 0) > 0:
                template = dict(a, series=int(a.get('series') or 1) + 1)
                self._switch_phase(self.BREAK, int(a['break_minutes']) * 60,
                                   template, now)
            else:
                self._active = None
                self._save()
        else:
            events.append({'type': 'break_done'})
            self._active = None
            self._save()
        return events

    # ==================== 查询 ====================

    def _remaining_of(self, a):
        if a.get('paused'):
            return max(0.0, float(a.get('remaining') or 0))
        return max(0.0, float(a.get('deadline') or 0) - self._clock())

    def status(self):
        a = self._active
        if not a:
            return {'active': False, 'phase': None, 'remaining': 0.0,
                    'total': 0.0, 'paused': False, 'progress': 0.0,
                    'label': '', 'series': 0, 'break_minutes': 0}
        remaining = (max(0.0, float(a.get('remaining') or 0)) if a.get('paused')
                     else max(0.0, float(a.get('deadline') or 0) - self._clock()))
        total = max(1e-6, float(a.get('total') or 0))
        return {
            'active': True,
            'phase': a.get('phase'),
            'label': a.get('label', ''),
            'remaining': remaining,
            'total': total,
            'paused': bool(a.get('paused')),
            'progress': max(0.0, min(1.0, 1.0 - remaining / total)),
            'series': int(a.get('series') or 1),
            'break_minutes': int(a.get('break_minutes') or 0),
        }

    def summary(self, days=1, now=None):
        """按自然日聚合最近 N 天（含今天）。返回分钟数/段数/每日明细。"""
        now_ts = self._clock() if now is None else now
        today = datetime.fromtimestamp(now_ts).date()
        start = today - timedelta(days=max(1, int(days)) - 1)
        per_day = {}
        for s in self.sessions:
            try:
                day = datetime.strptime(str(s.get('date')), '%Y-%m-%d').date()
            except ValueError:
                continue
            if day < start or day > today:
                continue
            item = per_day.setdefault(day.isoformat(), {'minutes': 0.0, 'count': 0})
            item['minutes'] += float(s.get('minutes') or 0)
            item['count'] += 1
        ordered = [dict(date=d, **per_day.get(d, {'minutes': 0.0, 'count': 0})) for d in
                   ((start + timedelta(days=i)).isoformat() for i in range((today - start).days + 1))]
        return {
            'days': int(days),
            'minutes': round(sum(v['minutes'] for v in per_day.values())),
            'count': sum(v['count'] for v in per_day.values()),
            'per_day': ordered,
        }

    def history(self, limit=20):
        return list(reversed(self.sessions[-int(limit):]))

    # ==================== 记录 ====================

    def _record(self, minutes, label, completed=True, at=None):
        if minutes < 0.5:
            return
        ts = float(at if at is not None else self._clock())
        self.sessions.append({
            'date': datetime.fromtimestamp(ts).strftime('%Y-%m-%d'),
            'minutes': round(float(minutes), 1),
            'label': str(label or '')[:40],
            'done_at': ts,
            'completed': bool(completed),
        })
        self._prune()
