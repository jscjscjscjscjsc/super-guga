# -*- coding: utf-8 -*-
"""专注计时悬浮卡：跟着咕嘎走的小胶囊，显示倒计时与进度。

单独开一个 Qt.Tool 窗口而不是画在桌宠身上，原因是：
  - 桌宠窗口只有 250px 宽，盖在头上会挡住企鹅；
  - 独立卡片可以放在头顶外侧，拖动/换屏时跟着走，不影响本体点击。
不抢焦点（WindowDoesNotAcceptFocus + ShowWithoutActivating），点它不会打断打字。
"""
from PyQt5.QtCore import Qt, QRectF, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QBrush
from PyQt5.QtWidgets import QApplication, QMenu, QWidget

FOCUS = 'focus'
BREAK = 'break'
FOCUS_COLOR = QColor('#e05a4f')     # 番茄红
BREAK_COLOR = QColor('#2f9e79')     # 休息绿


class FocusHud(QWidget):
    pause_toggled = pyqtSignal()
    skip_requested = pyqtSignal()
    stop_requested = pyqtSignal()

    W = 152
    H = 60

    def __init__(self, pet, session):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint |
                         Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.pet = pet
        self.session = session
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(self.W, self.H)
        self.setCursor(Qt.PointingHandCursor)
        self._last_key = None
        self._last_pos = None
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()

    # ==================== 刷新 ====================

    def refresh(self):
        st = self.session.status()
        if not st.get('active'):
            if self.isVisible():
                self.hide()
            return
        if not self.pet.isVisible() or getattr(self.pet, '_desktop_hidden', False):
            if self.isVisible():
                self.hide()
            return
        if not self.isVisible():
            self.show()
        self._follow_pet()
        key = (st['phase'], int(st['remaining']), st['paused'], st['label'])
        if key != self._last_key:
            self._last_key = key
            self.update()

    def _follow_pet(self):
        try:
            r = self.pet.frameGeometry()
        except RuntimeError:
            return
        screen = QApplication.screenAt(r.center()) or QApplication.primaryScreen()
        area = screen.availableGeometry() if screen is not None else r
        x = r.center().x() - self.W // 2
        y = r.top() - self.H - 4
        x = max(area.left() + 4, min(x, area.right() - self.W - 4))
        y = max(area.top() + 4, y)
        pos = (x, y)
        if pos != self._last_pos:
            self._last_pos = pos
            self.move(x, y)

    # ==================== 绘制 ====================

    def paintEvent(self, _event):
        st = self.session.status()
        if not st.get('active'):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.W - 1, self.H - 1)
        accent = FOCUS_COLOR if st['phase'] == FOCUS else BREAK_COLOR
        if st['paused']:
            accent = QColor('#9aa0aa')

        p.setPen(QPen(QColor(0, 0, 0, 26), 1))
        p.setBrush(QBrush(QColor(255, 255, 255, 242)))
        p.drawRoundedRect(rect, 12, 12)

        # 左侧色条
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(accent))
        p.drawRoundedRect(QRectF(0, 0, 5, self.H), 2.5, 2.5)

        icon = '☕' if st['phase'] == BREAK else '🍅'
        title = {'focus': '专注中', 'break': '休息一下'}.get(st['phase'], '')
        if st['paused']:
            title = '已暂停'

        p.setPen(QColor(38, 44, 52))
        f = QFont('Microsoft YaHei UI', 9)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(12, 6, 78, 16), Qt.AlignLeft | Qt.AlignVCenter, icon + ' ' + title)

        # 倒计时
        remaining = max(0, int(round(st['remaining'])))
        mm, ss = divmod(remaining, 60)
        clock_font = QFont('Consolas', 17)
        clock_font.setBold(True)
        p.setFont(clock_font)
        p.setPen(accent)
        p.drawText(QRectF(10, 20, 100, 26), Qt.AlignLeft | Qt.AlignVCenter,
                   '%02d:%02d' % (mm, ss))

        # 段数
        f2 = QFont('Microsoft YaHei UI', 8)
        p.setFont(f2)
        p.setPen(QColor(120, 128, 140))
        series = st.get('series') or 1
        p.drawText(QRectF(104, 22, 40, 12), Qt.AlignRight | Qt.AlignVCenter, '第%d段' % series)

        label = (st.get('label') or '').strip()
        if label:
            p.setFont(QFont('Microsoft YaHei UI', 7))
            p.setPen(QColor(120, 128, 140))
            p.drawText(QRectF(104, 34, 42, 12), Qt.AlignRight | Qt.AlignVCenter,
                       label[:5] + ('…' if len(label) > 5 else ''))

        # 进度条
        bar = QRectF(12, 50, self.W - 24, 4)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor(0, 0, 0, 18)))
        p.drawRoundedRect(bar, 2, 2)
        prog = max(0.0, min(1.0, float(st.get('progress') or 0)))
        if prog > 0:
            p.setBrush(QBrush(accent))
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), bar.width() * prog, bar.height()), 2, 2)
        p.end()

    # ==================== 交互 ====================

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.pause_toggled.emit()
        elif e.button() == Qt.RightButton:
            self._menu(e.globalPos())
        e.accept()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.stop_requested.emit()
        e.accept()

    def _menu(self, pos):
        st = self.session.status()
        menu = QMenu(None)
        menu.addAction('继续' if st.get('paused') else '暂停',
                       lambda: self.pause_toggled.emit())
        menu.addAction('跳过本段' if st.get('phase') == 'focus' else '结束休息',
                       lambda: self.skip_requested.emit())
        menu.addSeparator()
        menu.addAction('结束专注', lambda: self.stop_requested.emit())
        menu.exec_(pos)
