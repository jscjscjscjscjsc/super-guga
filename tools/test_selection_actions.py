"""划词即办回归：润色提示词、存今日笔记（本地 Markdown，不走模型）。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtWidgets import QApplication

from core import guga_paths
from core.selection_actions import ACTION_LABELS, prompt
from ui.screen_tools import ScreenTools

app = QApplication.instance() or QApplication([])


class BubblePet:
    def __init__(self):
        self.lines = []

    def _show_agent_bubble(self, text):
        self.lines.append(text)


class SelectionActionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.notes_dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_labels_cover_new_actions(self):
        self.assertEqual(ACTION_LABELS['polish'], '润色')
        self.assertEqual(ACTION_LABELS['note'], '存进今日笔记')

    def test_polish_prompt_keeps_source_guard(self):
        text = prompt('这个方案我觉得还可以再改改', 'polish')
        self.assertIn('润色', text)
        self.assertIn('不要新增', text)
        self.assertIn('--- 原文开始 ---', text)
        self.assertIn('这个方案我觉得还可以再改改', text)

    def test_note_mode_not_sent_to_model(self):
        with self.assertRaises(ValueError):
            prompt('随便一段', 'note')

    def test_save_note_creates_daily_file_and_appends(self):
        pet = BubblePet()
        obj = SimpleNamespace(pet=pet, last_selection_status='idle')
        with patch.object(guga_paths, 'RUNTIME', self.notes_dir):
            ScreenTools._save_selection_note(obj, '第一条：记得关掉测试服务')
            ScreenTools._save_selection_note(obj, '第二条：周报下午交')
        files = list(self.notes_dir.glob('notes/*.md'))
        self.assertEqual(len(files), 1)
        content = files[0].read_text(encoding='utf-8')
        self.assertTrue(content.startswith('# '))
        self.assertIn('第一条：记得关掉测试服务', content)
        self.assertIn('第二条：周报下午交', content)
        self.assertEqual(content.count('## '), 2)
        self.assertEqual(obj.last_selection_status, 'note_saved')
        self.assertEqual(len(pet.lines), 2)

    def test_empty_selection_not_saved(self):
        pet = BubblePet()
        obj = SimpleNamespace(pet=pet, last_selection_status='idle')
        with patch.object(guga_paths, 'RUNTIME', self.notes_dir):
            ScreenTools._save_selection_note(obj, '   ')
        self.assertEqual(list(self.notes_dir.glob('notes/*.md')), [])
        self.assertIn('没有读到选中文字', pet.lines[-1])


if __name__ == '__main__':
    unittest.main(verbosity=2)
