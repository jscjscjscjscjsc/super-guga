# -*- coding: utf-8 -*-
"""专注模式对话框：选时长 / 备注 / 休息，看今天与本周的专注量。"""
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout,
                             QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout,
                             QWidget)


def _fmt_minutes(minutes):
    minutes = int(round(minutes or 0))
    if minutes < 60:
        return '%d 分钟' % minutes
    return '%d 小时 %d 分' % (minutes // 60, minutes % 60)


class FocusDialog(QDialog):
    PRESETS = ((25, '番茄 25'), (45, '45 分钟'), (60, '1 小时'), (90, '90 分钟'))

    def __init__(self, pet, session):
        super().__init__(pet)
        self.pet = pet
        self.session = session
        self.started = None
        self._action = ''
        self.setWindowTitle('咕嘎 · 专注模式')
        self.setMinimumWidth(430)

        root = QVBoxLayout(self)
        self.title = QLabel()
        self.title.setWordWrap(True)
        root.addWidget(self.title)

        # ---- 正在进行的会话 ----
        self.active_box = QVBoxLayout()
        self.active_info = QLabel()
        self.active_info.setStyleSheet('font-size:20px; font-weight:600; color:#e05a4f;')
        self.active_box.addWidget(self.active_info)
        row = QHBoxLayout()
        self.pause_btn = QPushButton('暂停')
        self.pause_btn.clicked.connect(self._toggle_pause)
        self.skip_btn = QPushButton('跳过本段')
        self.skip_btn.clicked.connect(self._skip)
        self.end_btn = QPushButton('结束专注')
        self.end_btn.clicked.connect(self._end)
        for b in (self.pause_btn, self.skip_btn, self.end_btn):
            row.addWidget(b)
        self.active_box.addLayout(row)
        root.addLayout(self.active_box)

        # ---- 新会话 ----
        self.new_box = QWidget()
        new_box = QVBoxLayout(self.new_box)
        new_box.setContentsMargins(0, 4, 0, 0)
        self.new_label = QLabel('开始新的专注')
        self.new_label.setStyleSheet('font-weight:600; color:#202124;')
        new_box.addWidget(self.new_label)

        presets = QHBoxLayout()
        for minutes, text in self.PRESETS:
            btn = QPushButton(text)
            btn.clicked.connect(lambda _checked=False, m=minutes: self.minutes.setValue(m))
            presets.addWidget(btn)
        new_box.addLayout(presets)

        form = QHBoxLayout()
        form.addWidget(QLabel('时长'))
        settings = getattr(getattr(pet, '_config', None), '_s', None)
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 300)
        self.minutes.setSuffix(' 分钟')
        self.minutes.setValue(max(1, min(300, settings.value('focus/minutes', 25, type=int)))
                              if settings is not None else 25)
        form.addWidget(self.minutes)
        form.addSpacing(8)
        form.addWidget(QLabel('做什么'))
        self.label_edit = QLineEdit()
        self.label_edit.setPlaceholderText('可选，如：写方案 / 改代码')
        self.label_edit.setMaxLength(40)
        form.addWidget(self.label_edit, 1)
        new_box.addLayout(form)

        rest = QHBoxLayout()
        self.auto_break = QCheckBox('结束后自动休息')
        self.auto_break.setChecked(bool(settings.value('focus/auto_break', True, type=bool))
                                   if settings is not None else True)
        self.break_minutes = QSpinBox()
        self.break_minutes.setRange(1, 60)
        self.break_minutes.setSuffix(' 分钟')
        self.break_minutes.setValue(max(1, min(60, settings.value('focus/break_minutes', 5, type=int)))
                                    if settings is not None else 5)
        self.auto_break.toggled.connect(self.break_minutes.setEnabled)
        self.break_minutes.setEnabled(self.auto_break.isChecked())
        rest.addWidget(self.auto_break)
        rest.addWidget(self.break_minutes)
        rest.addStretch(1)
        new_box.addLayout(rest)
        root.addWidget(self.new_box)

        self.stats = QLabel()
        self.stats.setWordWrap(True)
        self.stats.setStyleSheet('color:#5f6673;')
        root.addWidget(self.stats)

        hint = QLabel('专注期间咕嘎不散步、不主动搭话；到点会提醒你休息。计时按真实时间走，'
                      '合盖/切走都不影响倒计时。')
        hint.setWordWrap(True)
        hint.setStyleSheet('color:#9298a4; font-size:11px;')
        root.addWidget(hint)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText('开始专注')
        self.buttons.button(QDialogButtonBox.Cancel).setText('关闭')
        self.buttons.accepted.connect(self._start)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)

        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._refresh()

    # ==================== 刷新 ====================

    def _refresh(self):
        st = self.session.status()
        active = bool(st.get('active'))
        self.active_info.setVisible(active)
        for i in range(self.active_box.count()):
            item = self.active_box.itemAt(i)
            if item.widget():
                item.widget().setVisible(active)
            elif item.layout():
                for j in range(item.layout().count()):
                    w = item.layout().itemAt(j).widget()
                    if w:
                        w.setVisible(active)
        self.new_box.setVisible(not active)

        if active:
            remain = max(0, int(round(st['remaining'])))
            mm, ss = divmod(remain, 60)
            phase = '专注中' if st['phase'] == 'focus' else '休息中'
            if st['paused']:
                phase = '已暂停'
            label = (' · ' + st['label']) if st.get('label') else ''
            self.active_info.setText('%s %02d:%02d%s' % (phase, mm, ss, label))
            self.pause_btn.setText('继续' if st['paused'] else '暂停')
            self.skip_btn.setText('跳过本段' if st['phase'] == 'focus' else '结束休息')
            self.buttons.button(QDialogButtonBox.Ok).setVisible(False)
            self.title.setText('已经有一段专注在跑；先结束它，或者直接关掉这个窗口让它继续。')
        else:
            self.buttons.button(QDialogButtonBox.Ok).setVisible(True)
            self.buttons.button(QDialogButtonBox.Ok).setEnabled(True)
            self.title.setText('选一段时间，咕嘎会安静陪着你，到点提醒休息。')

        today = self.session.summary(1)
        week = self.session.summary(7)
        parts = ['今天已完成 %d 段 · %s' % (today['count'], _fmt_minutes(today['minutes'])),
                 '近 7 天 %d 段 · %s' % (week['count'], _fmt_minutes(week['minutes']))]
        if self.session.restored_expired:
            info = self.session.restored_expired
            parts.append('上次关着时%s已到点（%s 分钟）' % (
                '专注' if info['phase'] == 'focus' else '休息', info['minutes']))
        self.stats.setText('　'.join(parts))

    # ==================== 操作 ====================

    def _toggle_pause(self):
        if not self.session.resume():
            self.session.pause()
        self._refresh()

    def _skip(self):
        result = self.session.skip()
        self._action = 'skip'
        if result.get('phase') == 'break' and not result.get('ended'):
            self.started = {'phase': 'break', 'minutes': result.get('break_minutes', 0)}
        self._refresh()

    def _end(self):
        info = self.session.stop()
        self._action = 'stop'
        self.started = {'phase': 'stopped', 'minutes': info.get('minutes', 0)}
        self._refresh()

    def _start(self):
        minutes = self.minutes.value()
        label = self.label_edit.text().strip()
        break_minutes = self.break_minutes.value() if self.auto_break.isChecked() else 0
        settings = getattr(getattr(self.pet, '_config', None), '_s', None)
        if settings is not None:
            settings.setValue('focus/minutes', minutes)
            settings.setValue('focus/break_minutes', self.break_minutes.value())
            settings.setValue('focus/auto_break', self.auto_break.isChecked())
        self.session.start(minutes, label,
                           break_minutes=break_minutes,
                           auto_break=self.auto_break.isChecked())
        self.started = {'phase': 'focus', 'minutes': minutes, 'label': label,
                        'break_minutes': break_minutes}
        self.accept()

    def closeEvent(self, event):
        self._timer.stop()
        super().closeEvent(event)
