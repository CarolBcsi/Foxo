"""翻译状态封装 — 将 worker 的模块级全局变量封装为类

替代：_prev_frame, _prev_ocr_results, _ocr, _last_texts_hash, _last_texts
通过实例化 TranslationState 来管理状态，避免 global 关键字，
支持多实例和更好的测试性。
"""

import numpy as np


class TranslationState:
    """翻译流程状态容器
    
    封装 worker.py 中所有跨帧状态，替代原来的模块级全局变量。
    使用方法：
        state = TranslationState()
        state.reset()  # 重置
        state.prev_frame = img  # 访问/设置
    """

    def __init__(self):
        self._ocr_sig = None
        self.reset()

    def reset(self):
        """重置所有状态（停止翻译时调用）"""
        self._prev_frame = None
        self._prev_ocr_results = None
        self._ocr = None
        self._ocr_sig = None
        self._last_texts_hash = None
        self._last_texts = []
        self._last_anchored_items = []
        self._stable_text_frames = 0
        self._empty_ocr_streak = 0
        self._last_frame_hash = None

    # ---- 帧状态 ----
    @property
    def prev_frame(self):
        return self._prev_frame

    @prev_frame.setter
    def prev_frame(self, value):
        self._prev_frame = value

    @property
    def prev_ocr_results(self):
        return self._prev_ocr_results

    @prev_ocr_results.setter
    def prev_ocr_results(self, value):
        self._prev_ocr_results = value

    # ---- OCR 模型缓存 ----
    @property
    def ocr_model(self):
        return self._ocr

    @ocr_model.setter
    def ocr_model(self, value):
        self._ocr = value

    @property
    def ocr_model_sig(self):
        return self._ocr_sig

    @ocr_model_sig.setter
    def ocr_model_sig(self, value):
        self._ocr_sig = value

    # ---- 文本去重状态 ----
    @property
    def last_texts_hash(self):
        return self._last_texts_hash

    @last_texts_hash.setter
    def last_texts_hash(self, value):
        self._last_texts_hash = value

    @property
    def last_texts(self):
        return self._last_texts

    @last_texts.setter
    def last_texts(self, value):
        self._last_texts = value

    @property
    def last_anchored_items(self):
        return self._last_anchored_items

    @last_anchored_items.setter
    def last_anchored_items(self, value):
        self._last_anchored_items = value

    @property
    def stable_text_frames(self):
        return self._stable_text_frames

    @stable_text_frames.setter
    def stable_text_frames(self, value):
        self._stable_text_frames = int(value or 0)

    @property
    def empty_ocr_streak(self):
        return self._empty_ocr_streak

    @empty_ocr_streak.setter
    def empty_ocr_streak(self, value):
        self._empty_ocr_streak = int(value or 0)

    @property
    def last_frame_hash(self):
        return self._last_frame_hash

    @last_frame_hash.setter
    def last_frame_hash(self, value):
        self._last_frame_hash = value

    def clear_dedup(self):
        """仅重置去重状态（不影响帧状态）"""
        self._last_texts_hash = None
        self._last_texts = []
        self._last_anchored_items = []
        self._stable_text_frames = 0
        self._empty_ocr_streak = 0
