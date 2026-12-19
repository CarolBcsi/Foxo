"""翻译状态封装 — 将 worker 的模块级全局变量封装为类

替代：_prev_frame, _prev_ocr_results, _ocr, _last_texts_hash, _last_texts
通过实例化 TranslationState 来管理状态，避免 global 关键字，
支持多实例和更好的测试性。
"""

import threading


class TranslationState:
    """翻译流程状态容器

    封装 worker.py 中所有跨帧状态，并通过可重入锁与代数计数器防止退场线程污染最新状态。
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._epoch = 0
        self._ocr = None
        self._ocr_sig = None
        self.reset_frame_state()

    @property
    def lock(self):
        return self._lock

    @property
    def epoch(self):
        with self._lock:
            return self._epoch

    def reset_frame_state(self):
        """仅重置跨帧、去重与锚定状态并递增代数（保留已加载的 OCR 引擎会话）"""
        with self._lock:
            self._epoch += 1
            self._prev_frame = None
            self._prev_ocr_results = None
            self._last_texts_hash = None
            self._last_texts = []
            self._last_anchored_items = []
            self._stable_text_frames = 0
            self._empty_ocr_streak = 0
            self._last_frame_hash = None

    def reset(self):
        """重置所有状态（含 OCR 会话引用；仅在显式完整重置时调用）"""
        with self._lock:
            self.reset_frame_state()
            self._ocr = None
            self._ocr_sig = None

    # ---- 帧状态 ----
    @property
    def prev_frame(self):
        with self._lock:
            return self._prev_frame

    @prev_frame.setter
    def prev_frame(self, value):
        with self._lock:
            self._prev_frame = value

    @property
    def prev_ocr_results(self):
        with self._lock:
            return self._prev_ocr_results

    @prev_ocr_results.setter
    def prev_ocr_results(self, value):
        with self._lock:
            self._prev_ocr_results = value

    # ---- OCR 模型缓存 ----
    @property
    def ocr_model(self):
        with self._lock:
            return self._ocr

    @ocr_model.setter
    def ocr_model(self, value):
        with self._lock:
            self._ocr = value

    @property
    def ocr_model_sig(self):
        with self._lock:
            return self._ocr_sig

    @ocr_model_sig.setter
    def ocr_model_sig(self, value):
        with self._lock:
            self._ocr_sig = value

    # ---- 文本去重状态 ----
    @property
    def last_texts_hash(self):
        with self._lock:
            return self._last_texts_hash

    @last_texts_hash.setter
    def last_texts_hash(self, value):
        with self._lock:
            self._last_texts_hash = value

    @property
    def last_texts(self):
        with self._lock:
            return self._last_texts

    @last_texts.setter
    def last_texts(self, value):
        with self._lock:
            self._last_texts = value

    @property
    def last_anchored_items(self):
        with self._lock:
            return self._last_anchored_items

    @last_anchored_items.setter
    def last_anchored_items(self, value):
        with self._lock:
            self._last_anchored_items = value

    @property
    def stable_text_frames(self):
        with self._lock:
            return self._stable_text_frames

    @stable_text_frames.setter
    def stable_text_frames(self, value):
        with self._lock:
            self._stable_text_frames = int(value or 0)

    @property
    def empty_ocr_streak(self):
        with self._lock:
            return self._empty_ocr_streak

    @empty_ocr_streak.setter
    def empty_ocr_streak(self, value):
        with self._lock:
            self._empty_ocr_streak = int(value or 0)

    @property
    def last_frame_hash(self):
        with self._lock:
            return self._last_frame_hash

    @last_frame_hash.setter
    def last_frame_hash(self, value):
        with self._lock:
            self._last_frame_hash = value
