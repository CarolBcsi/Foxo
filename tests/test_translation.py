"""翻译模块单元测试"""

import unittest
from unittest.mock import patch, MagicMock

from foxo.config import config, AI_PRESETS
from foxo.translation import (
    split_sentences,
    is_target_language,
    is_valid_email,
    translate_mymemory,
    lookup_glossary_exact,
    build_ai_system_prompt,
    _parse_batch_response,
    _apply_ai_speed_options,
    _build_models_endpoint,
    fetch_ai_models,
    split_ai_batches,
    plan_ai_chunks,
    warmup_ai_connection,
    translate_ai_chunk,
    translate_pool,
    _adapter,
    get_last_ai_latency,
    estimate_token_count,
    compute_token_speed,
)


class TestSplitSentences(unittest.TestCase):
    def test_short_text(self):
        self.assertEqual(split_sentences('Hello'), ['Hello'])

    def test_no_split_under_limit(self):
        text = 'Hello world. How are you?'
        self.assertEqual(split_sentences(text), [text])

    def test_long_text_split(self):
        text = 'Hello world. ' * 100
        result = split_sentences(text, max_len=480)
        self.assertTrue(len(result) > 1)
        for part in result:
            self.assertTrue(len(part) <= 480)

    def test_chinese_punctuation(self):
        text = '你好世界。 ' * 100
        result = split_sentences(text, max_len=480)
        self.assertTrue(len(result) > 1)


class TestIsTargetLanguage(unittest.TestCase):
    def test_english(self):
        self.assertTrue(is_target_language('Hello', 'en'))

    def test_chinese(self):
        self.assertTrue(is_target_language('你好', 'zh-CN'))

    def test_japanese_kana(self):
        self.assertTrue(is_target_language('こんにちは', 'ja'))

    def test_japanese_kanji_only(self):
        self.assertTrue(is_target_language('攻撃力', 'ja'))
        self.assertTrue(is_target_language('装備編成', 'ja'))

    def test_korean(self):
        self.assertTrue(is_target_language('안녕하세요', 'ko'))

    def test_non_target(self):
        self.assertFalse(is_target_language('你好', 'en'))

    def test_unknown_lang(self):
        self.assertTrue(is_target_language('text', 'xx'))


class TestGlossaryAndAIBatch(unittest.TestCase):
    def test_glossary_exact_lookup(self):
        g = {'攻撃力': '攻击力', 'Inventory': '背包'}
        self.assertEqual(lookup_glossary_exact('攻撃力', glossary=g), '攻击力')
        self.assertEqual(lookup_glossary_exact('inventory', glossary=g), '背包')
        self.assertIsNone(lookup_glossary_exact('未收录', glossary=g))

    def test_deterministic_system_prompt(self):
        g1 = {'B': '乙', 'A': '甲'}
        g2 = {'A': '甲', 'B': '乙'}
        p1 = build_ai_system_prompt('ja', 'zh-CN', is_batch=True, glossary=g1)
        p2 = build_ai_system_prompt('ja', 'zh-CN', is_batch=True, glossary=g2)
        self.assertEqual(p1, p2)
        self.assertIn('- A => 甲', p1)
        self.assertIn('- B => 乙', p1)

    def test_parse_json_batch_response(self):
        raw = '```json\n{"0": "攻击力+15%", "1": "第一行\\n第二行"}\n```'
        parsed = _parse_batch_response(raw, 2)
        self.assertEqual(parsed, ['攻击力+15%', '第一行\n第二行'])

    def test_parse_numbered_fallback(self):
        raw = '1. 攻击力\n2. 防御力'
        parsed = _parse_batch_response(raw, 2)
        self.assertEqual(parsed, ['攻击力', '防御力'])

    def test_dashscope_disable_thinking(self):
        payload = {'model': 'qwen-flash'}
        _apply_ai_speed_options(
            payload, 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen-flash'
        )
        self.assertIs(payload.get('enable_thinking'), False)

        payload_mt = {'model': 'qwen-mt-flash'}
        _apply_ai_speed_options(
            payload_mt, 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen-mt-flash'
        )
        self.assertNotIn('enable_thinking', payload_mt)

    def test_openrouter_and_gemini_disable_thinking(self):
        p_or = {'model': 'deepseek/deepseek-chat'}
        _apply_ai_speed_options(p_or, 'https://openrouter.ai/api/v1', 'deepseek/deepseek-chat')
        self.assertEqual(p_or.get('reasoning'), {'enabled': False})

        p_gem = {'model': 'gemini-2.5-flash'}
        _apply_ai_speed_options(
            p_gem, 'https://generativelanguage.googleapis.com/v1beta/openai', 'gemini-2.5-flash'
        )
        self.assertEqual(p_gem.get('reasoning_effort'), 'none')

    def test_opendesign_and_doubao_disable_thinking(self):
        p_od = {'model': 'deepseek-v4.1-flash-eco'}
        _apply_ai_speed_options(p_od, 'https://amr-link.open-design.ai/v1', 'deepseek-v4.1-flash-eco')
        self.assertEqual(p_od.get('reasoning_effort'), 'none')

        p_db = {'model': 'doubao-1-5-lite-32k'}
        _apply_ai_speed_options(p_db, 'https://ark.cn-beijing.volces.com/api/v3', 'doubao-1-5-lite-32k')
        self.assertEqual(p_db.get('thinking'), {'type': 'disabled'})

    def test_split_ai_batches_and_chunk_error_propagation(self):
        texts = [f'テキスト{i}' for i in range(15)]
        chunks = split_ai_batches(texts, max_items=12, max_chars=1600)
        self.assertEqual(len(chunks), 2)
        self.assertEqual(len(chunks[0]), 12)
        self.assertEqual(len(chunks[1]), 3)

        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_resp.json.return_value = {'error': {'message': 'Invalid API key'}}
        with patch('foxo.translation._session.post', return_value=mock_resp):
            out, err = translate_ai_chunk(
                chunks[1], 'sys', api_key='bad', base_url='https://openrouter.ai/api/v1', model='m'
            )
            self.assertEqual(out, {})
            self.assertIn('HTTP 401', err)
            self.assertIn('Invalid API key', err)

        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.json.return_value = {
            'choices': [{'message': {'content': '{"0": "文本12", "1": "文本13", "2": "文本14"}'}}]
        }
        with patch('foxo.translation._session.post', return_value=ok_resp):
            out, err = translate_ai_chunk(
                chunks[1], 'sys', api_key='sk-or-ok', base_url='https://openrouter.ai/api/v1', model='m'
            )
            self.assertEqual(err, '')
            self.assertEqual(out, {12: '文本12', 13: '文本13', 14: '文本14'})

    def test_translate_ai_chunk_sse_stream_ttft_and_400_fallback(self):
        """SSE 流式应按 UTF-8 正确拼接中文并记录 TTFT，流式报 400 时自动回退非流式"""
        sse_resp = MagicMock()
        sse_resp.status_code = 200
        sse_resp.headers = {'content-type': 'text/event-stream; charset=utf-8'}
        sse_resp.iter_lines.return_value = [
            b'data: {"choices":[{"delta":{"content":"{\\"0\\": \\"\xe4\xb8\xad"}}]}',
            b'data: {"choices":[{"delta":{"content":"\xe6\x96\x87\xe6\xb5\x8b\xe8\xaf\x95\\"}"}}]}',
            b'data: [DONE]',
        ]
        metrics = {}
        with patch('foxo.translation._session.post', return_value=sse_resp):
            out, err = translate_ai_chunk(
                [(0, 'テスト')], 'sys', api_key='sk-ok',
                base_url='https://amr-link.open-design.ai/v1', model='deepseek-v4.1-flash-eco',
                metrics_out=metrics,
            )
        self.assertEqual(err, '')
        self.assertEqual(out, {0: '中文测试'})
        self.assertIn('ttft_ms', metrics)
        self.assertGreaterEqual(metrics['ttft_ms'], 0)
        latest = get_last_ai_latency()
        self.assertEqual(latest.get('model'), 'deepseek-v4.1-flash-eco')
        self.assertIsNotNone(latest.get('ttft_ms'))

        # 流式被网关拒绝 (HTTP 400 stream unsupported) 时自动降级非流式
        bad_stream_resp = MagicMock()
        bad_stream_resp.status_code = 400
        bad_stream_resp.json.return_value = {'error': {'message': 'stream is not supported'}}
        fallback_ok_resp = MagicMock()
        fallback_ok_resp.status_code = 200
        fallback_ok_resp.headers = {'content-type': 'application/json'}
        fallback_ok_resp.json.return_value = {
            'choices': [{'message': {'content': '{"0": "非流式回退"}'}}]
        }
        with patch('foxo.translation._session.post', side_effect=[bad_stream_resp, fallback_ok_resp]) as mock_post:
            out2, err2 = translate_ai_chunk(
                [(0, 'テスト')], 'sys', api_key='sk-ok',
                base_url='https://openrouter.ai/api/v1', model='m-fallback',
            )
        self.assertEqual(err2, '')
        self.assertEqual(out2, {0: '非流式回退'})
        self.assertEqual(mock_post.call_count, 2)
        self.assertNotIn('stream', mock_post.call_args_list[1].kwargs['json'])

    def test_translate_ai_chunk_streams_items_incrementally_before_done(self):
        """SSE 流式应按 JSON 键值对完成顺序在 [DONE] 前逐条回调 on_item"""
        import threading

        raw_lines = [
            b'data: {"choices":[{"delta":{"content":"```json\\n{\\"0\\": \\"\xe4\xbd\xa0\xe5\xa5\xbd"}}]}',
            b'data: {"choices":[{"delta":{"content":"\\\\\\"\xe4\xb8\x96\xe7\x95\x8c\\\\\\"\\", \\"1\\": \\"\xe7\xac\xac\xe4\xba\x8c"}}]}',
            b'data: {"choices":[{"delta":{"content":"\xe6\x9d\xa1\\"}\\n```"}}]}',
            b'data: [DONE]',
        ]
        streamed_events = []
        done_seen_before_first_item = []

        def _line_gen():
            for idx_line, ln in enumerate(raw_lines):
                yield ln
                if idx_line == 1:
                    done_seen_before_first_item.append(('after_line_1', list(streamed_events)))

        sse_resp = MagicMock()
        sse_resp.status_code = 200
        sse_resp.headers = {'content-type': 'text/event-stream; charset=utf-8'}
        sse_resp.iter_lines.side_effect = lambda decode_unicode=False: _line_gen()

        cancel_ev = threading.Event()
        with patch('foxo.translation._session.post', return_value=sse_resp):
            out, err = translate_ai_chunk(
                [(10, '原文一'), (11, '原文二')],
                'sys',
                api_key='sk-ok',
                base_url='https://api.openai.com/v1',
                model='gpt-4o-mini',
                on_item=lambda orig_idx, val: streamed_events.append((orig_idx, val)),
                cancel_event=cancel_ev,
            )

        self.assertEqual(err, '')
        self.assertEqual(out, {10: '你好"世界"', 11: '第二条'})
        self.assertEqual(streamed_events, [(10, '你好"世界"'), (11, '第二条')])
        self.assertEqual(done_seen_before_first_item, [('after_line_1', [(10, '你好"世界"')])])

    def test_translate_ai_chunk_aborts_mid_stream_on_cancel_event(self):
        """cancel_event 置位后应立即中止 SSE 迭代并关闭 HTTP 连接"""
        import threading

        raw_lines = [
            b'data: {"choices":[{"delta":{"content":"{\\"0\\": \\"\xe7\xac\xac\xe4\xb8\x80\xe6\x9d\xa1\\""}}]}',
            b'data: {"choices":[{"delta":{"content":", \\"1\\": \\"\xe7\xac\xac\xe4\xba\x8c\xe6\x9d\xa1\\"}"}}]}',
            b'data: [DONE]',
        ]
        consumed = []
        cancel_ev = threading.Event()

        def _line_gen():
            for ln in raw_lines:
                consumed.append(ln)
                yield ln

        sse_resp = MagicMock()
        sse_resp.status_code = 200
        sse_resp.headers = {'content-type': 'text/event-stream; charset=utf-8'}
        sse_resp.iter_lines.side_effect = lambda decode_unicode=False: _line_gen()

        def _on_item(_idx, _val):
            cancel_ev.set()

        with patch('foxo.translation._session.post', return_value=sse_resp):
            out, err = translate_ai_chunk(
                [(0, '原文一'), (1, '原文二')],
                'sys',
                api_key='sk-ok',
                base_url='https://api.openai.com/v1',
                model='gpt-4o-mini',
                on_item=_on_item,
                cancel_event=cancel_ev,
            )

        self.assertEqual(out, {})
        self.assertEqual(err, '')
        self.assertEqual(len(consumed), 1)
        sse_resp.close.assert_called()


class TestMyMemoryEmail(unittest.TestCase):
    def test_is_valid_email(self):
        self.assertTrue(is_valid_email('user@example.com'))
        self.assertTrue(is_valid_email('  foo.bar+1@sub.domain.org  '))
        self.assertFalse(is_valid_email(''))
        self.assertFalse(is_valid_email('invalid'))
        self.assertFalse(is_valid_email('user@localhost'))
        self.assertFalse(is_valid_email('user @example.com'))

    @patch('foxo.translation._session.get')
    def test_mymemory_uses_config_email(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            'responseStatus': 200,
            'quotaFinished': False,
            'responseData': {'translatedText': '魔法攻击力提升'},
        }
        mock_get.return_value = mock_resp

        orig_mm = config.get('mymemory')
        try:
            config['mymemory'] = {'email': '  player@example.com  '}
            res = translate_mymemory('魔法攻撃力上昇', src='ja', dest='zh-CN')
            self.assertEqual(res, '魔法攻击力提升')
            params = mock_get.call_args.kwargs['params']
            self.assertEqual(params.get('de'), 'player@example.com')

            config['mymemory'] = {'email': 'not-an-email'}
            translate_mymemory('魔法攻撃力上昇', src='ja', dest='zh-CN')
            params_invalid = mock_get.call_args.kwargs['params']
            self.assertNotIn('de', params_invalid)

            config['mymemory'] = {'email': ''}
            translate_mymemory('魔法攻撃力上昇', src='ja', dest='zh-CN')
            params_empty = mock_get.call_args.kwargs['params']
            self.assertNotIn('de', params_empty)
        finally:
            config['mymemory'] = orig_mm if orig_mm is not None else {'email': ''}

    @patch('foxo.translation._session.get')
    def test_mymemory_quota_warning_returns_none(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            'responseStatus': 429,
            'quotaFinished': True,
            'responseData': {
                'translatedText': 'MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY.'
            },
        }
        mock_get.return_value = mock_resp
        self.assertIsNone(translate_mymemory('テスト', src='ja', dest='zh-CN', email=''))


class TestFetchAiModelsAndPresets(unittest.TestCase):
    def test_overseas_presets_registered(self):
        preset_map = {name: (url, model) for name, url, model in AI_PRESETS}
        self.assertEqual(preset_map['OpenRouter'][0], 'https://openrouter.ai/api/v1')
        self.assertEqual(preset_map['OpenCode Zen'][0], 'https://opencode.ai/zen/v1')
        self.assertEqual(
            preset_map['Google Gemini'][0],
            'https://generativelanguage.googleapis.com/v1beta/openai',
        )
        self.assertEqual(preset_map['xAI Grok'][0], 'https://api.x.ai/v1')
        self.assertEqual(
            preset_map['OpenDesign Go'],
            ('https://amr-link.open-design.ai/v1', 'deepseek-v4.1-flash-eco'),
        )
        # 保留原有国内与本地预设
        for existing in ('百炼 Qwen-Flash', '百炼 Qwen-MT', 'DeepSeek Flash', 'OpenAI', '豆包', '本地 Ollama'):
            self.assertIn(existing, preset_map)

    def test_build_models_endpoint(self):
        self.assertEqual(
            _build_models_endpoint('https://openrouter.ai/api/v1/'),
            'https://openrouter.ai/api/v1/models',
        )
        self.assertEqual(
            _build_models_endpoint('https://opencode.ai/zen/v1/chat/completions'),
            'https://opencode.ai/zen/v1/models',
        )
        self.assertEqual(
            _build_models_endpoint('https://api.x.ai/v1/models'),
            'https://api.x.ai/v1/models',
        )
        self.assertEqual(_build_models_endpoint('  '), '')

    @patch('foxo.translation._session.get')
    def test_fetch_openai_and_gemini_models(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            'data': [
                {'id': 'openai/gpt-4o-mini'},
                {'id': 'anthropic/claude-3.5-haiku'},
                {'id': 'openai/gpt-4o-mini'},
            ]
        }
        mock_get.return_value = mock_resp

        models, err = fetch_ai_models('https://openrouter.ai/api/v1', api_key='sk-or-test')
        self.assertEqual(err, '')
        self.assertEqual(models, ['anthropic/claude-3.5-haiku', 'openai/gpt-4o-mini'])
        headers = mock_get.call_args.kwargs['headers']
        self.assertEqual(headers.get('Authorization'), 'Bearer sk-or-test')

        # Gemini OpenAI 兼容端点应去除 models/ 前缀
        mock_resp.json.return_value = {
            'data': [{'id': 'models/gemini-2.5-flash'}, {'id': 'models/gemini-2.5-pro'}]
        }
        g_models, g_err = fetch_ai_models(
            'https://generativelanguage.googleapis.com/v1beta/openai', api_key=''
        )
        self.assertEqual(g_err, '')
        self.assertEqual(g_models, ['gemini-2.5-flash', 'gemini-2.5-pro'])
        self.assertNotIn('Authorization', mock_get.call_args.kwargs['headers'])

    @patch('foxo.translation._session.get')
    def test_fetch_models_error_handling(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_get.return_value = mock_resp
        models, err = fetch_ai_models('https://api.x.ai/v1', api_key='bad-key')
        self.assertEqual(models, [])
        self.assertIn('认证失败', err)

        mock_resp.status_code = 400
        mock_resp.json.return_value = {'error': {'message': 'invalid endpoint'}}
        models2, err2 = fetch_ai_models('https://api.x.ai/v1', api_key='bad-key')
        self.assertEqual(models2, [])
        self.assertIn('invalid endpoint', err2)


class TestTokenSpeedMetrics(unittest.TestCase):
    def test_estimate_token_count_and_compute_speed(self):
        self.assertEqual(estimate_token_count(''), 0)
        self.assertEqual(estimate_token_count('   \n '), 0)
        self.assertEqual(estimate_token_count('中文测试'), 4)
        self.assertEqual(estimate_token_count('abcd1234'), 2)

        # 流式扣除首字延迟：21 tokens, ttft=500ms, total=1000ms -> (21 - 1) / 0.5s = 40.0 tok/s
        self.assertEqual(compute_token_speed(21, 500, 1000, is_stream=True), 40.0)
        # 解码区间过短 (<20ms) 时退化为按总耗时估算
        self.assertEqual(compute_token_speed(10, 495, 500, is_stream=True), 20.0)
        # 非流式按总耗时计算
        self.assertEqual(compute_token_speed(10, 500, 500, is_stream=False), 20.0)
        self.assertEqual(compute_token_speed(0, 100, 200, is_stream=True), 0.0)

    def test_translate_ai_chunk_usage_tokens_per_sec_and_stream_options_fallback(self):
        import time as _t

        def _timed_lines(lines):
            for ln in lines:
                _t.sleep(0.015)
                yield ln

        # 1) 带 usage 尾包与实时首字回调
        sse_with_usage = MagicMock()
        sse_with_usage.status_code = 200
        sse_with_usage.headers = {'content-type': 'text/event-stream; charset=utf-8'}
        sse_with_usage.iter_lines.side_effect = lambda decode_unicode=False: _timed_lines([
            b'data: {"choices":[{"delta":{"content":"{\\"0\\": \\"\xe9\xad\x94\xe6\xb3\x95"}}]}',
            b'data: {"choices":[{"delta":{"content":"\xe6\x94\xbb\xe5\x87\xbb\xe5\x8a\x9b\xe6\x8f\x90\xe5\x8d\x87\\"}"}}]}',
            b'data: {"choices":[],"usage":{"prompt_tokens":50,"completion_tokens":24}}',
            b'data: [DONE]',
        ])
        metrics = {}
        first_tokens = []
        with patch('foxo.translation._session.post', return_value=sse_with_usage) as mock_post:
            out, err = translate_ai_chunk(
                [(0, '魔法攻撃力が上昇')],
                'sys',
                api_key='sk-ok',
                base_url='https://api.openai.com/v1',
                model='gpt-4o-mini',
                metrics_out=metrics,
                include_usage=True,
                on_first_token=lambda ms: first_tokens.append(ms),
            )
        self.assertEqual(err, '')
        self.assertEqual(out, {0: '魔法攻击力提升'})
        self.assertEqual(len(first_tokens), 1)
        self.assertEqual(mock_post.call_args.kwargs['json'].get('stream_options'), {'include_usage': True})
        self.assertEqual(metrics.get('output_tokens'), 24)
        self.assertFalse(metrics.get('tokens_estimated'))
        self.assertTrue(metrics.get('is_stream'))
        self.assertGreater(metrics.get('tokens_per_sec', 0.0), 0.0)
        self.assertEqual(get_last_ai_latency().get('tokens_per_sec'), metrics.get('tokens_per_sec'))

        # 2) 不带 usage 时自动估算 Token 数
        sse_no_usage = MagicMock()
        sse_no_usage.status_code = 200
        sse_no_usage.headers = {'content-type': 'text/event-stream; charset=utf-8'}
        sse_no_usage.iter_lines.side_effect = lambda decode_unicode=False: _timed_lines([
            b'data: {"choices":[{"delta":{"content":"{\\"0\\": \\"\xe6\x94\xbb\xe5\x87\xbb\xe5\x8a\x9b\xe6\x8f\x90\xe5\x8d\x87\\"}"}}]}',
            b'data: [DONE]',
        ])
        metrics_est = {}
        with patch('foxo.translation._session.post', return_value=sse_no_usage):
            out_est, err_est = translate_ai_chunk(
                [(0, '攻撃力上昇')],
                'sys',
                api_key='sk-ok',
                base_url='https://api.openai.com/v1',
                model='gpt-4o-mini',
                metrics_out=metrics_est,
                include_usage=True,
            )
        self.assertEqual(err_est, '')
        self.assertEqual(out_est, {0: '攻击力提升'})
        self.assertTrue(metrics_est.get('tokens_estimated'))
        self.assertGreater(metrics_est.get('output_tokens', 0), 0)
        self.assertGreater(metrics_est.get('tokens_per_sec', 0.0), 0.0)

        # 3) 兼容网关拒绝 stream_options 返回 HTTP 400 时自动去掉该字段重试
        bad_opt_resp = MagicMock()
        bad_opt_resp.status_code = 400
        bad_opt_resp.json.return_value = {'error': {'message': 'Unknown parameter: stream_options'}}
        ok_retry_resp = MagicMock()
        ok_retry_resp.status_code = 200
        ok_retry_resp.headers = {'content-type': 'text/event-stream; charset=utf-8'}
        ok_retry_resp.iter_lines.side_effect = lambda decode_unicode=False: iter([
            b'data: {"choices":[{"delta":{"content":"{\\"0\\": \\"\xe9\x87\x8d\xe8\xaf\x95\xe6\x88\x90\xe5\x8a\x9f\\"}"}}]}',
            b'data: [DONE]',
        ])
        with patch('foxo.translation._session.post', side_effect=[bad_opt_resp, ok_retry_resp]) as mock_post2:
            out_retry, err_retry = translate_ai_chunk(
                [(0, 'テスト')],
                'sys',
                api_key='sk-ok',
                base_url='https://api.openai.com/v1',
                model='gpt-4o-mini',
                include_usage=True,
            )
        self.assertEqual(err_retry, '')
        self.assertEqual(out_retry, {0: '重试成功'})
        self.assertEqual(mock_post2.call_count, 2)
        self.assertNotIn('stream_options', mock_post2.call_args_list[1].kwargs['json'])
        self.assertIs(mock_post2.call_args_list[1].kwargs['json'].get('stream'), True)


class TestAiTurboConcurrencyAndWarmup(unittest.TestCase):
    def test_pool_capacities_expanded_for_high_concurrency(self):
        self.assertGreaterEqual(_adapter._pool_maxsize, 32)
        self.assertGreaterEqual(translate_pool._max_workers, 24)

    def test_plan_ai_chunks_turbo_and_legacy(self):
        self.assertEqual(plan_ai_chunks([]), [])

        short_texts = ['攻撃力', '防御力', '体力', '魔力', '速度']
        chunks_turbo = plan_ai_chunks(short_texts, turbo_mode=True, turbo_chunk_size=2)
        self.assertEqual([len(c) for c in chunks_turbo], [2, 2, 1])
        self.assertEqual(
            [idx for ch in chunks_turbo for idx, _ in ch],
            [0, 1, 2, 3, 4],
        )

        chunks_single = plan_ai_chunks(short_texts[:4], turbo_mode=True, turbo_chunk_size=1)
        self.assertEqual(len(chunks_single), 4)

        long_mid = 'あ' * 50
        long_max = 'い' * 80
        mixed = ['短い', long_mid, 'も一つ', long_max, 'ボタン']
        chunks_mixed = plan_ai_chunks(mixed, turbo_mode=True, turbo_chunk_size=2, long_text_len=45)
        self.assertEqual(chunks_mixed[0], [(3, long_max)])
        self.assertEqual(chunks_mixed[1], [(1, long_mid)])
        self.assertEqual(chunks_mixed[2], [(0, '短い'), (2, 'も一つ')])
        self.assertEqual(chunks_mixed[3], [(4, 'ボタン')])

        # 非极速模式保持老分片契约
        legacy_small = plan_ai_chunks(short_texts, turbo_mode=False, max_items=12)
        self.assertEqual(len(legacy_small), 1)
        legacy_large = plan_ai_chunks([f'文{i}' for i in range(12)], turbo_mode=False, max_items=12)
        self.assertEqual([len(c) for c in legacy_large], [6, 6])

    def test_translate_ai_chunk_429_jittered_retry_and_cancel_abort(self):
        import threading

        rate_resp = MagicMock()
        rate_resp.status_code = 429
        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.headers = {'content-type': 'text/event-stream; charset=utf-8'}
        ok_resp.iter_lines.side_effect = lambda decode_unicode=False: iter([
            b'data: {"choices":[{"delta":{"content":"{\\"0\\": \\"\xe9\x99\x90\xe6\xb5\x81\xe6\x81\xa2\xe5\xa4\x8d\\"}"}}]}',
            b'data: [DONE]',
        ])

        with patch('foxo.translation._session.post', side_effect=[rate_resp, ok_resp]) as mock_post, \
             patch('foxo.translation.time.sleep') as mock_sleep:
            out, err = translate_ai_chunk(
                [(0, 'テスト')],
                'sys',
                api_key='sk-ok',
                base_url='https://api.deepseek.com/v1',
                model='deepseek-flash',
            )
        self.assertEqual(err, '')
        self.assertEqual(out, {0: '限流恢复'})
        self.assertEqual(mock_post.call_count, 2)
        self.assertEqual(mock_sleep.call_count, 1)

        cancel_ev = threading.Event()
        rate_resp2 = MagicMock()
        rate_resp2.status_code = 429

        def _post_then_cancel(*_a, **_kw):
            cancel_ev.set()
            return rate_resp2

        with patch('foxo.translation._session.post', side_effect=_post_then_cancel) as mock_post2:
            out2, err2 = translate_ai_chunk(
                [(0, 'テスト')],
                'sys',
                api_key='sk-ok',
                base_url='https://api.deepseek.com/v1',
                model='deepseek-flash',
                cancel_event=cancel_ev,
            )
        self.assertEqual(out2, {})
        self.assertEqual(err2, '')
        self.assertEqual(mock_post2.call_count, 1)

    def test_warmup_ai_connection_skips_local_and_warms_remote(self):
        import time as _t
        from foxo import translation as tr_mod

        with tr_mod._warmup_lock:
            tr_mod._warmed_origins.clear()

        with patch('foxo.translation._session.head') as mock_head:
            warmup_ai_connection('')
            warmup_ai_connection('http://localhost:11434/v1')
            warmup_ai_connection('http://127.0.0.1:8080/v1')
            _t.sleep(0.05)
            self.assertEqual(mock_head.call_count, 0)

            warmup_ai_connection('https://api.deepseek.com/v1')
            for _ in range(30):
                if mock_head.call_count >= 1:
                    break
                _t.sleep(0.01)
            self.assertEqual(mock_head.call_count, 1)
            self.assertEqual(mock_head.call_args.args[0], 'https://api.deepseek.com/')
            # 60 秒内重复预热应去重
            warmup_ai_connection('https://api.deepseek.com/v1')
            _t.sleep(0.03)
            self.assertEqual(mock_head.call_count, 1)


if __name__ == '__main__':
    unittest.main()
