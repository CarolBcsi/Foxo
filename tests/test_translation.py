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
    resolve_ai_chunk_strategy,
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

    def test_relevant_glossary_filtering_and_deterministic_order(self):
        g1 = {'キボ': '奇波', '无关词条': '不应出现', '星響スキル': '星鸣技'}
        g2 = {'无关词条': '不应出现', '星響スキル': '星鸣技', 'キボ': '奇波'}
        p1 = build_ai_system_prompt(
            'ja', 'zh-CN', is_batch=True, glossary=g1, source_texts=['キボの鞍を製作する']
        )
        p2 = build_ai_system_prompt(
            'ja', 'zh-CN', is_batch=True, glossary=g2, source_texts=['キボの鞍を製作する']
        )
        self.assertEqual(p1, p2)
        self.assertIn('- キボ => 奇波', p1)
        self.assertNotIn('无关词条', p1)
        self.assertNotIn('星響スキル', p1)

        p_empty = build_ai_system_prompt(
            'ja', 'zh-CN', is_batch=True, glossary=g1, source_texts=[]
        )
        self.assertNotIn('Glossary:', p_empty)

    def test_resolve_ai_chunk_strategy_and_coalesced_char_limit(self):
        eff_turbo, eff_cs, eff_long, eff_conc = resolve_ai_chunk_strategy(
            'https://amr-link.open-design.ai/v1', 'deepseek-v4.1-flash',
            turbo_mode=True, batch_limit=12, turbo_chunk_size=6, max_concurrency=8,
        )
        self.assertTrue(eff_turbo)
        self.assertGreaterEqual(eff_cs, 16)
        self.assertEqual(eff_long, 90)
        self.assertLessEqual(eff_conc, 2)

        eff_t2, eff_cs2, eff_long2, eff_conc2 = resolve_ai_chunk_strategy(
            'https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen-flash',
            turbo_mode=True, batch_limit=12, turbo_chunk_size=4, max_concurrency=10, last_ttft_ms=2200,
        )
        self.assertGreaterEqual(eff_cs2, 16)
        self.assertLessEqual(eff_conc2, 2)

        eff_t3, eff_cs3, eff_long3, eff_conc3 = resolve_ai_chunk_strategy(
            'https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen-flash',
            turbo_mode=True, batch_limit=12, turbo_chunk_size=4, max_concurrency=10, last_ttft_ms=350,
        )
        self.assertEqual((eff_t3, eff_cs3, eff_long3, eff_conc3), (True, 4, 45, 10))

        # 12 条中等长度短词与 17 条任务屏在合并批模式下均应保留在同一个分片内
        med_texts = ['あ' * 50 for _ in range(12)]
        merged_chunks = plan_ai_chunks(
            med_texts, turbo_mode=True, turbo_chunk_size=eff_cs, long_text_len=eff_long
        )
        self.assertEqual(len(merged_chunks), 1)
        self.assertEqual(len(merged_chunks[0]), 12)

        med17 = ['あ' * 25 for _ in range(17)]
        chunks_17 = plan_ai_chunks(
            med17, turbo_mode=True, turbo_chunk_size=eff_cs, long_text_len=eff_long
        )
        self.assertEqual(len(chunks_17), 1)
        self.assertEqual(len(chunks_17[0]), 17)

    def test_translate_ai_chunk_bounds_max_tokens(self):
        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.headers = {'content-type': 'application/json'}
        ok_resp.json.return_value = {'choices': [{'message': {'content': '{"0": "确定"}'}}]}
        with patch('foxo.translation._session.post', return_value=ok_resp) as mock_post:
            translate_ai_chunk(
                [(0, '決定')], 'sys', api_key='sk-ok',
                base_url='https://api.openai.com/v1', model='gpt-4o-mini',
            )
        max_tok = mock_post.call_args.kwargs['json'].get('max_tokens')
        self.assertGreaterEqual(max_tok, 256)
        self.assertLessEqual(max_tok, 2048)


class TestTranslationLayerOptimizations(unittest.TestCase):
    def test_relevant_glossary_ascii_word_boundary(self):
        from foxo.translation import _get_relevant_glossary

        g = {'at': '在', 'atk': '攻击力'}
        matched = _get_relevant_glossary(['attack button ATK +15%'], glossary=g)
        self.assertEqual(matched, [('atk', '攻击力')])

    def test_relevant_glossary_tolerates_kana_dakuten_and_lookalike_typos(self):
        from foxo.translation import _get_relevant_glossary

        g = {'キボ': '奇波', 'アニマ': '灵子', '星源の庭': '星源之庭'}
        matched = _get_relevant_glossary(
            ['キポを呼び戻す', '報酬として選る★5ア二マ'], glossary=g
        )
        self.assertEqual(matched, [('アニマ', '灵子'), ('キボ', '奇波')])

    def test_static_system_prompt_and_per_chunk_user_glossary(self):
        from foxo.translation import build_ai_static_system_prompt

        sys_p = build_ai_static_system_prompt('ja', 'zh-CN', is_batch=True)
        self.assertNotIn('Glossary:', sys_p)
        self.assertIn('JSON', sys_p)
        self.assertIn('leading OCR icon noise', sys_p)
        self.assertIn('省イベント', sys_p)

        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.headers = {'content-type': 'application/json'}
        ok_resp.json.return_value = {'choices': [{'message': {'content': '{"0": "攻击力提升"}'}}]}

        with patch('foxo.translation._get_relevant_glossary', return_value=[('攻撃力', '攻击力')]), \
             patch('foxo.translation._session.post', return_value=ok_resp) as mock_post:
            out, err = translate_ai_chunk(
                [(0, '攻撃力アップ')], sys_p, api_key='sk-ok',
                base_url='https://api.openai.com/v1', model='gpt-4o-mini',
            )
        self.assertEqual(err, '')
        self.assertEqual(out, {0: '攻击力提升'})
        sent_payload = mock_post.call_args.kwargs['json']
        self.assertEqual(sent_payload['messages'][0]['content'], sys_p)
        self.assertIn('Glossary:\n- 攻撃力 => 攻击力', sent_payload['messages'][1]['content'])
        self.assertEqual(sent_payload.get('response_format'), {'type': 'json_object'})

    def test_abort_cancel_event_force_closes_active_response(self):
        import threading
        from foxo.translation import (
            _register_active_response, _unregister_active_response, abort_cancel_event,
        )

        ev = threading.Event()
        mock_resp = MagicMock()
        _register_active_response(ev, mock_resp)
        try:
            abort_cancel_event(ev)
            self.assertTrue(ev.is_set())
            mock_resp.close.assert_called_once()
        finally:
            _unregister_active_response(ev, mock_resp)

    def test_translate_batch_non_ai_batches_and_falls_back(self):
        from foxo.translation import translate_batch_non_ai, _translate_cache, _mem_cache_lock

        with _mem_cache_lock:
            _translate_cache.clear()

        with patch('foxo.translation.lookup_glossary_exact', return_value=None), \
             patch('foxo.translation._translate_single_sentence', return_value='攻击力\n防御力\n体力') as mock_single:
            res = translate_batch_non_ai(['攻撃力', '防御力', '体力'], 'ja', 'zh-CN', provider='baidu')
        self.assertEqual(res, ['攻击力', '防御力', '体力'])
        self.assertEqual(mock_single.call_count, 1)

        with _mem_cache_lock:
            _translate_cache.clear()

        with patch('foxo.translation.lookup_glossary_exact', return_value=None), \
             patch('foxo.translation._translate_single_sentence', side_effect=['行数不匹配', '单条1', '单条2']) as mock_fb:
            res2 = translate_batch_non_ai(['未命中一', '未命中二'], 'ja', 'zh-CN', provider='baidu')
        self.assertEqual(res2, ['单条1', '单条2'])
        self.assertEqual(mock_fb.call_count, 3)

    def test_relevant_glossary_compiled_ascii_regex_cache_and_updates(self):
        import foxo.translation as trans_mod
        from foxo.translation import _get_relevant_glossary

        with trans_mod._ASCII_GLOSSARY_RE_LOCK:
            trans_mod._ASCII_GLOSSARY_RE_CACHE.clear()

        g1 = {'at': '在', 'atk': '攻击力', 'hp regen': '生命恢复'}
        with patch('foxo.translation.re.compile', wraps=trans_mod.re.compile) as mock_comp:
            m1 = _get_relevant_glossary(['atk +10% and hp regen'], glossary=g1)
            m2 = _get_relevant_glossary(['ATK only'], glossary=g1)
            self.assertEqual(m1, [('atk', '攻击力'), ('hp regen', '生命恢复')])
            self.assertEqual(m2, [('atk', '攻击力')])
            # 相同术语集合复用编译正则
            self.assertEqual(mock_comp.call_count, 1)

            # 词典增补新词后立即命中，不得返回陈旧正则结果
            g2 = dict(g1)
            g2['crit'] = '暴击'
            m3 = _get_relevant_glossary(['crit damage up'], glossary=g2)
            self.assertEqual(m3, [('crit', '暴击')])
            self.assertEqual(mock_comp.call_count, 2)

    def test_deepseek_disable_thinking_option(self):
        with patch.dict(config, {'ai_disable_thinking': True}):
            p_flash = {'model': 'deepseek-flash'}
            _apply_ai_speed_options(p_flash, 'https://api.deepseek.com/v1', 'deepseek-flash')
            self.assertEqual(p_flash.get('thinking'), {'type': 'disabled'})

            p_chat = {'model': 'deepseek-chat'}
            _apply_ai_speed_options(p_chat, 'https://api.deepseek.com/v1', 'deepseek-chat')
            self.assertEqual(p_chat.get('thinking'), {'type': 'disabled'})

            p_reasoner = {'model': 'deepseek-reasoner'}
            _apply_ai_speed_options(p_reasoner, 'https://api.deepseek.com/v1', 'deepseek-reasoner')
            self.assertNotIn('thinking', p_reasoner)

    def test_chunk_empty_content_due_to_reasoning_length_retries_with_higher_max_tokens(self):
        resp_len = MagicMock()
        resp_len.status_code = 200
        resp_len.headers = {'content-type': 'text/event-stream; charset=utf-8'}
        resp_len.iter_lines.return_value = [
            b'data: {"choices":[{"delta":{"reasoning_content":"step 1"},"finish_reason":null}]}',
            b'data: {"choices":[{"delta":{},"finish_reason":"length"}]}',
            b'data: [DONE]',
        ]

        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.headers = {'content-type': 'text/event-stream; charset=utf-8'}
        resp_ok.iter_lines.return_value = [
            b'data: {"choices":[{"delta":{"content":"{\\"0\\": \\"\xe6\x94\xbb\xe5\x87\xbb\xe5\x8a\x9b\xe6\x8f\x90\xe5\x8d\x87\\"}"},"finish_reason":"stop"}]}',
            b'data: [DONE]',
        ]

        with patch('foxo.translation._session.post', side_effect=[resp_len, resp_ok]) as mock_post:
            out, err = translate_ai_chunk(
                [(0, '攻撃力アップ')],
                'Translate to JSON',
                api_key='sk-ok',
                base_url='https://mock-reason-len.example.com/v1',
                model='mock-reasoner',
            )
        self.assertEqual(err, '')
        self.assertEqual(out, {0: '攻击力提升'})
        self.assertEqual(mock_post.call_count, 2)
        retry_payload = mock_post.call_args_list[1].kwargs['json']
        self.assertGreaterEqual(retry_payload['max_tokens'], 2048)

    def test_chunk_empty_content_under_json_mode_retries_without_response_format(self):
        import foxo.translation as trans_mod

        endpoint = 'https://mock-json-empty.example.com/v1/chat/completions'
        with trans_mod._json_mode_lock:
            trans_mod._json_mode_unsupported.discard(endpoint)

        resp_empty = MagicMock()
        resp_empty.status_code = 200
        resp_empty.headers = {'content-type': 'text/event-stream; charset=utf-8'}
        resp_empty.iter_lines.return_value = [
            b'data: {"choices":[{"delta":{"content":""},"finish_reason":"stop"}]}',
            b'data: [DONE]',
        ]

        resp_ok = MagicMock()
        resp_ok.status_code = 200
        resp_ok.headers = {'content-type': 'text/event-stream; charset=utf-8'}
        resp_ok.iter_lines.return_value = [
            b'data: {"choices":[{"delta":{"content":"{\\"0\\": \\"\xe7\xa1\xae\xe8\xae\xa4\xe7\x9b\xae\xe6\xa0\x87\\"}"},"finish_reason":"stop"}]}',
            b'data: [DONE]',
        ]

        with patch('foxo.translation._session.post', side_effect=[resp_empty, resp_ok]) as mock_post:
            out, err = translate_ai_chunk(
                [(0, 'ターゲット確認')],
                'Translate to JSON',
                api_key='sk-ok',
                base_url='https://mock-json-empty.example.com/v1',
                model='mock-chat',
            )
        self.assertEqual(err, '')
        self.assertEqual(out, {0: '确认目标'})
        self.assertEqual(mock_post.call_count, 2)
        first_payload = mock_post.call_args_list[0].kwargs['json']
        retry_payload = mock_post.call_args_list[1].kwargs['json']
        self.assertEqual(first_payload.get('response_format'), {'type': 'json_object'})
        self.assertNotIn('response_format', retry_payload)

    def test_chunk_400_unsupported_thinking_param_strips_and_retries(self):
        bad_resp = MagicMock()
        bad_resp.status_code = 400
        bad_resp.json.return_value = {'error': {'message': 'Unknown parameter: thinking'}}

        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.headers = {'content-type': 'application/json'}
        ok_resp.json.return_value = {
            'choices': [{'message': {'content': '{"0": "完成"}'}}]
        }

        with patch.dict(config, {'ai_disable_thinking': True}), \
             patch('foxo.translation._session.post', side_effect=[bad_resp, ok_resp]) as mock_post:
            out, err = translate_ai_chunk(
                [(0, '完了')],
                'Translate to JSON',
                api_key='sk-ok',
                base_url='https://api.deepseek.com/v1',
                model='deepseek-flash',
            )
        self.assertEqual(err, '')
        self.assertEqual(out, {0: '完成'})
        self.assertEqual(mock_post.call_count, 2)
        first_payload = mock_post.call_args_list[0].kwargs['json']
        retry_payload = mock_post.call_args_list[1].kwargs['json']
        self.assertEqual(first_payload.get('thinking'), {'type': 'disabled'})
        self.assertNotIn('thinking', retry_payload)


if __name__ == '__main__':
    unittest.main()
