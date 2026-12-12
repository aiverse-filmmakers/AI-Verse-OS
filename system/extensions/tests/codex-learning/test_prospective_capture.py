"""Prospective native capture with isolated source files, never personal chats."""
import contextlib
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

PACKAGE = Path(__file__).resolve().parents[2] / 'packages' / 'ai-verse-codex-learning'
sys.path.insert(0, str(PACKAGE))
capture = importlib.import_module('prospective_capture')

class Host:
    def __init__(self, root, harness):
        self.root = root
        self.harness = harness
        self.config = {'chat_history': 'prospective'}
        self.saved = {'scope': 'operator'}
        self.allowed = True
        self.runtime = root / 'runtime' / 'codex-learning'
    def state(self, session): return json.loads(json.dumps(self.saved))
    def save(self, state): self.saved = json.loads(json.dumps(state))
    def scope(self, cwd, prompt): return 'operator'
    def owner(self, operation, payload):
        return {'scope': 'operator', 'decision': 'allow' if self.allowed else 'deny'}
    @contextlib.contextmanager
    def lock(self, session): yield

class ProspectiveCaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / "AI-VERSE.yaml").write_text("architecture: unified-workspace\n", encoding="utf-8")
        self.source = self.root / 'session.jsonl'
        self.host = Host(self.root, 'claude')
        self.event = {'session_id': 'session', 'cwd': str(self.root),
                      'transcript_path': str(self.source), 'hook_event_name': 'SessionStart',
                      'source': 'startup'}
        self.source.write_bytes(b'')
    def append(self, role, text, **more):
        row = {'type': role, 'version': '2.1.316', 'sessionId': 'session', 'message': {'role': role, 'content': text}, **more}
        with self.source.open('ab') as f: f.write(json.dumps(row, ensure_ascii=False).encode() + b'\n')
    def files(self): return list((self.root / 'archives').rglob('*.jsonl'))
    def messages(self):
        return [json.loads(x) for x in self.files()[0].read_text(encoding="utf-8").splitlines()][1:]
    def test_new_boundary_exact_capture_and_replay(self):
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'recording')
        text = '  café 中文\n\t  '
        self.append('user', text, timestamp='2026-11-11T10:00:00Z')
        self.append('assistant', 'reply')
        self.event['hook_event_name'] = 'Stop'
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 2)
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 0)
        self.assertEqual([m['text'] for m in self.messages()], [text, 'reply'])
        self.assertEqual(self.messages()[0]['timestamp'], '2026-11-11T10:00:00Z')
    def test_late_start_and_resumed_history_never_endorsed(self):
        self.append('user', 'old private message')
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'blocked')
        self.assertEqual(self.files(), [])
        self.source.write_bytes(b'')
        self.event['source'] = 'resume'
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'blocked')
    def test_scope_revocation_and_source_edit_preserve_archive(self):
        capture.capture(self.host, self.event)
        self.append('user', 'original')
        self.event['hook_event_name'] = 'Stop'
        capture.capture(self.host, self.event)
        self.host.allowed = False
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'blocked')
        self.host.allowed = True
        self.source.write_bytes(self.source.read_bytes().replace(b'original', b'modified'))
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'blocked')
        self.assertEqual(self.messages()[0]['text'], 'original')
    def test_partial_tail_is_retried_without_duplicates(self):
        capture.capture(self.host, self.event)
        self.append('user', 'complete')
        data = json.dumps({'type': 'assistant', 'version': '2.1.316', 'sessionId': 'session', 'message': {'role': 'assistant', 'content': 'later'}}).encode()
        with self.source.open('ab') as f: f.write(data[:15])
        self.event['hook_event_name'] = 'Stop'
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'pending')
        with self.source.open('ab') as f: f.write(data[15:] + b'\n')
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 1)
        self.assertEqual(len(self.messages()), 2)
    def test_startup_before_file_then_exact_first_prompt(self):
        self.source.unlink()
        self.assertEqual(capture.capture(self.host, self.event)["status"], "recording")
        self.append("user", "first prompt")
        self.event.update(hook_event_name="UserPromptSubmit", prompt="first prompt", turn_id="first-turn")
        self.assertEqual(capture.capture(self.host, self.event)["saved"], 1)
        self.append("assistant", "reply")
        self.event["hook_event_name"] = "Stop"
        self.assertEqual(capture.capture(self.host, self.event)["saved"], 1)
        self.assertEqual(len(self.messages()), 2)

    def pending(self):
        from chat_archive import pending_prompts
        listing = pending_prompts(self.root, 'operator', lambda scope: self.host.allowed)
        return listing, [pending_prompts(self.root, 'operator', lambda scope: self.host.allowed,
            journal_id=item['journal_id']) for item in listing['items']]

    def test_prompt_is_durable_before_native_file_exists_and_reconciles(self):
        self.source.unlink()
        capture.capture(self.host, self.event)
        self.event.update(hook_event_name='UserPromptSubmit', prompt='  exact café 🧪\n ', turn_id='turn-1')
        capture.capture(self.host, self.event)
        listing, pages = self.pending()
        self.assertEqual(pages[0]['messages'][0]['text'], self.event['prompt'])
        capture.capture(self.host, self.event)
        self.assertEqual(self.pending()[1][0]['pending_count'], 1)
        self.append('user', self.event['prompt'])
        self.append('assistant', 'reply')
        self.event['hook_event_name'] = 'Stop'
        self.assertEqual(capture.capture(self.host, self.event)['pending_prompts'], 0)
        self.assertEqual(self.pending()[1][0]['messages'], [])
        self.assertNotIn(self.event['prompt'], Path(self.root / listing['items'][0]['source']).read_text(encoding="utf-8"))
        self.assertEqual([m['text'] for m in self.messages()], [self.event['prompt'], 'reply'])

    def test_repeated_prompt_not_reconciled_against_an_old_identical_message(self):
        capture.capture(self.host, self.event)
        self.append('user', 'same')
        self.append('assistant', 'first reply')
        self.event['hook_event_name'] = 'Stop'
        capture.capture(self.host, self.event)
        self.event.update(hook_event_name='UserPromptSubmit', prompt='same', turn_id='turn-2')
        self.assertEqual(capture.capture(self.host, self.event)['pending_prompts'], 1)
        self.assertEqual(self.pending()[1][0]['messages'][0]['after_sequence'], 2)
        self.event['turn_id'] = 'turn-3'
        self.assertEqual(capture.capture(self.host, self.event)['pending_prompts'], 2)
        self.append('user', 'same')
        self.event['hook_event_name'] = 'Stop'
        self.assertEqual(capture.capture(self.host, self.event)['pending_prompts'], 1)
        self.append('assistant', 'second reply')
        self.append('user', 'same')
        self.assertEqual(capture.capture(self.host, self.event)['pending_prompts'], 0)
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 0)

    def test_pending_survives_copy_without_source_or_runtime_and_read_is_scoped(self):
        import shutil
        from chat_archive import pending_prompts, ArchiveBlocked
        capture.capture(self.host, self.event)
        self.event.update(hook_event_name='UserPromptSubmit', prompt='crash before reply', turn_id='turn-crash')
        capture.capture(self.host, self.event)
        copy = self.root.parent / (self.root.name + '-copy')
        self.addCleanup(shutil.rmtree, copy, True)
        shutil.copytree(self.root, copy)
        self.source.unlink()
        shutil.rmtree(self.root / 'archives')
        listing = pending_prompts(copy, 'operator', lambda scope: True)
        page = pending_prompts(copy, 'operator', lambda scope: True, journal_id=listing['items'][0]['journal_id'])
        self.assertEqual(page['messages'][0]['text'], 'crash before reply')
        with self.assertRaises(ArchiveBlocked):
            pending_prompts(copy, 'operator', lambda scope: False, journal_id=page['journal_id'])
        path = copy / page['source']
        path.write_bytes(path.read_bytes().replace(b'crash before reply', b'changed saved text'))
        with self.assertRaises(ArchiveBlocked):
            pending_prompts(copy, 'operator', lambda scope: True, journal_id=page['journal_id'])

    def test_pending_is_not_written_when_private_disabled_or_stale_consent(self):
        capture.capture(self.host, self.event)
        self.event.update(hook_event_name='UserPromptSubmit', prompt='public', turn_id='turn-1')
        for mode in ('private', 'off', 'epoch'):
            with self.subTest(mode=mode):
                self.host.config = {'chat_history': 'prospective'}
                self.host.saved.pop('chat_history_private', None)
                self.event.pop('capture_opt_out', None)
                self.event['prompt'] = 'public'
                if mode == 'private': self.event['capture_opt_out'] = True
                if mode == 'off': self.host.config['chat_history'] = 'off'
                if mode == 'epoch': self.host.config['chat_history_epoch'] = 'changed'
                capture.capture(self.host, self.event)
                self.assertEqual(self.pending()[0]['items'], [])

    def test_a_pasted_password_is_hidden_and_the_chat_keeps_saving(self):
        from bridge import HIDDEN
        capture.capture(self.host, self.event)
        first = 'log in, the password is hunter22, then open the report'
        self.event.update(hook_event_name='UserPromptSubmit', prompt=first, turn_id='turn-1')
        capture.capture(self.host, self.event)
        self.assertNotIn('hunter22', json.dumps(self.pending()))
        def everything():
            return b''.join(p.read_bytes() for p in (self.root / 'archives').rglob('*') if p.is_file())
        self.assertNotIn(b'hunter22', everything())
        self.append('user', first)
        self.append('assistant', 'I used hunter22 and it worked')
        self.event.update(hook_event_name='Stop')
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'saved')
        # The same password again, without its label: hidden in the archive, and not left waiting.
        second = 'try hunter22 on the other site'
        self.event.update(hook_event_name='UserPromptSubmit', prompt=second, turn_id='turn-2')
        capture.capture(self.host, self.event)
        self.append('user', second)
        self.append('assistant', 'done')
        self.event.update(hook_event_name='Stop')
        receipt = capture.capture(self.host, self.event)
        self.assertEqual((receipt['status'], receipt['pending_prompts']), ('saved', 0))
        self.assertEqual([m['text'] for m in self.messages()], [
            f'log in, the password is {HIDDEN} then open the report', f'I used {HIDDEN} and it worked',
            f'try {HIDDEN} on the other site', 'done'])
        self.assertNotIn(b'hunter22', everything())
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 0)

    def test_a_better_filter_never_stops_a_chat_that_is_already_being_saved(self):
        import bridge
        capture.capture(self.host, self.event)
        self.append('user', 'the code word is tulip')
        self.event['hook_event_name'] = 'Stop'
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 1)
        self.append('user', 'tulip again')
        stricter = lambda text, known=None: text.replace('tulip', bridge.HIDDEN)
        with mock.patch.object(bridge, 'hide_secrets', stricter):
            self.assertEqual(capture.capture(self.host, self.event)['saved'], 1)
        self.assertEqual([m['text'] for m in self.messages()], ['the code word is tulip', bridge.HIDDEN + ' again'])

    def test_pending_reconciliation_retries_after_commit_without_duplicate_text(self):
        import chat_archive
        capture.capture(self.host, self.event)
        self.event.update(hook_event_name='UserPromptSubmit', prompt='recover me', turn_id='turn-retry')
        capture.capture(self.host, self.event)
        self.append('user', 'recover me')
        self.event['hook_event_name'] = 'Stop'
        with mock.patch.object(chat_archive, '_pending_write', side_effect=OSError('simulated journal checkpoint interruption')):
            self.assertEqual(capture.capture(self.host, self.event)['status'], 'blocked')
        self.assertEqual(len(self.messages()), 1)
        self.assertEqual(self.pending()[1][0]['pending_count'], 1)
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 0)
        self.assertEqual(self.pending()[1][0]['pending_count'], 0)

    def test_reused_prompt_identity_conflicts_and_changed_scope_never_stages(self):
        capture.capture(self.host, self.event)
        self.event.update(hook_event_name='UserPromptSubmit', prompt='first', turn_id='same-turn')
        capture.capture(self.host, self.event)
        self.event['prompt'] = 'changed'
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'blocked')
        self.assertEqual(self.pending()[1][0]['messages'][0]['text'], 'first')
        self.host.saved['scope'] = 'workspace:other'
        self.event.update(prompt='other project', turn_id='other-turn')
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'blocked')
        self.assertEqual(self.pending()[1][0]['pending_count'], 1)

    def test_private_session_never_backfilled(self):
        capture.capture(self.host, self.event)
        self.append('user', 'public first')
        self.event['hook_event_name'] = 'Stop'
        capture.capture(self.host, self.event)
        self.event['capture_opt_out'] = True
        self.append('user', 'private interval')
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'blocked')
        del self.event['capture_opt_out']
        self.append('assistant', 'still private')
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'blocked')
        self.assertEqual([m['text'] for m in self.messages()], ['public first'])

    def test_reenabled_capture_requires_new_chat(self):
        self.host.config['chat_history_epoch'] = 'first'
        capture.capture(self.host, self.event)
        self.append('user', 'public first')
        self.event['hook_event_name'] = 'Stop'
        capture.capture(self.host, self.event)
        self.host.config['chat_history'] = 'off'
        self.append('user', 'disabled interval')
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'disabled')
        self.host.config.update(chat_history='prospective', chat_history_epoch='second')
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'blocked')
        self.assertEqual([m['text'] for m in self.messages()], ['public first'])

    def test_long_hidden_source_streams_without_expanding_record_budget(self):
        hidden = json.dumps({'type': 'tool_result', 'payload': 'hidden trace ' * 90000}).encode() + b'\n'
        self.source.write_bytes(hidden * 10)
        self.assertGreater(self.source.stat().st_size, capture.MAX_SOURCE_BYTES)
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'recording')
        text = '  exact late café 🧪\n  '
        self.append('user', text)
        self.append('assistant', 'visible reply')
        self.event['hook_event_name'] = 'Stop'
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 2)
        self.assertEqual([m['text'] for m in self.messages()], [text, 'visible reply'])
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 0)
        with self.source.open('r+b') as stream:
            stream.seek(60)
            stream.write(b'changed')
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'blocked')
        self.assertEqual([m['text'] for m in self.messages()], [text, 'visible reply'])

    def test_stream_visitor_rechecks_source_identity_after_consumption(self):
        capture.capture(self.host, self.event)
        self.append('user', 'must not save raced snapshot')
        self.event['hook_event_name'] = 'Stop'
        original = capture._snapshot
        def race(*args):
            result = original(*args)
            self.append('assistant', 'concurrent provider write')
            return result
        with mock.patch.object(capture, '_snapshot', side_effect=race):
            self.assertEqual(capture.capture(self.host, self.event)['status'], 'blocked')
        self.assertEqual(self.files(), [])
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 2)

    def test_oversized_native_record_still_fails_closed(self):
        capture.capture(self.host, self.event)
        self.source.write_bytes(b'x' * 1001 + b'\n')
        self.event['hook_event_name'] = 'Stop'
        with mock.patch.object(capture, 'MAX_RECORD_BYTES', 1000):
            receipt = capture.capture(self.host, self.event)
        self.assertEqual((receipt['status'], receipt['reason']), ('blocked', 'native source record exceeds read budget'))
        self.assertEqual(self.files(), [])

    def test_interruption_status_is_partial_with_durable_message_checkpoint(self):
        capture.capture(self.host, self.event)
        self.append('user', 'question', uuid='source-message-1', parentUuid='parent-message-0')
        self.event['hook_event_name'] = 'Interrupt'
        receipt = capture.capture(self.host, self.event)
        self.assertEqual(receipt['status'], 'partial')
        self.assertTrue(receipt['interrupted'])
        self.assertEqual(receipt['checkpoint_sequence'], 1)
        self.assertEqual(self.host.saved['chat_history_last']['status'], 'partial')
        self.assertEqual(self.messages()[0]['revision'], 'source-message-1')
        self.assertEqual(self.messages()[0]['branch'], 'parent-message-0')

    def test_real_config_mode_and_helper_toggles_rotate_consent(self):
        import io
        import bridge
        extension = self.root / '.aiverse/extensions/ai-verse-codex-learning'
        extension.mkdir(parents=True)
        config = extension / 'config.json'
        config.write_text(json.dumps({'enabled': True, 'review_mode': 'off', 'chat_history': 'prospective'}), encoding="utf-8")
        previous = 'initial'
        for args in (['--chat-history', 'off'], ['--chat-history', 'prospective'],
                     ['--enabled', 'false'], ['--enabled', 'true']):
            with mock.patch.object(sys, 'argv', ['bridge', '--root', str(self.root), 'set', *args]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(bridge.main(), 0)
            # Constructor must accept the saved configuration on the next hook.
            current = bridge.Bridge(self.root).config['chat_history_epoch']
            self.assertNotEqual(current, previous)
            previous = current

    def test_bridge_dispatch_survives_learning_early_return(self):
        from bridge import Bridge
        fake = mock.Mock()
        fake.config = {"chat_history": "prospective"}
        fake.root = self.root
        fake.registered.return_value = True
        fake._learning_hook.return_value = {"original": "result"}
        collector = mock.Mock()
        collector.capture.return_value = {"status": "saved", "saved": 1}
        with mock.patch("bridge.safe", return_value=PACKAGE / "prospective_capture.py"), mock.patch("bridge.load_module", return_value=collector):
            self.assertEqual(Bridge.hook(fake, self.event), {"original": "result"})
        collector.capture.assert_called_once_with(fake, self.event)

    def test_claude_learning_and_capture_receive_the_same_observation_identity(self):
        from bridge import Bridge
        fake = mock.Mock()
        fake.harness = 'claude'
        fake.config = {'chat_history': 'prospective'}
        fake.root = self.root
        fake.registered.return_value = True
        fake._learning_hook.return_value = {}
        collector = mock.Mock()
        collector.capture.return_value = {'status': 'saved', 'saved': 1}
        original = {**self.event, 'hook_event_name': 'UserPromptSubmit', 'prompt': 'native words'}
        with mock.patch('bridge.safe', return_value=PACKAGE / 'prospective_capture.py'), mock.patch('bridge.load_module', return_value=collector):
            Bridge.hook(fake, original)
        learning_event = fake._learning_hook.call_args.args[0]
        archive_event = collector.capture.call_args.args[1]
        self.assertEqual(learning_event['turn_id'], archive_event['turn_id'])
        self.assertTrue(archive_event['turn_id'].startswith('claude-'))
        self.assertNotIn('turn_id', original)

    def test_native_codex_excludes_harness_context_and_analysis(self):
        self.host.harness = 'codex'
        self.source = self.root / 'rollout-session.jsonl'
        self.event['transcript_path'] = str(self.source)
        self.source.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': 'session', 'cli_version': '0.167.0', 'cwd': str(self.root)}}) + '\n', encoding="utf-8")
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'recording')
        rows = [
          {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'injected context'}]}},
          {'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'real user'}], 'internal_chat_message_metadata_passthrough': {'content_item_kinds': ['user.text'], 'content_item_metadata': [{'provenance': {'type': 'user'}}]}}},
          {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'channel': 'analysis', 'content': [{'type': 'output_text', 'text': 'private reasoning'}]}},
          {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': 'real reply'}]}},
        ]
        with self.source.open('ab') as f:
            for row in rows: f.write(json.dumps(row).encode() + b'\n')
        self.event['hook_event_name'] = 'Stop'
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 2)
        self.assertEqual([m['text'] for m in self.messages()], ['real user', 'real reply'])


    def codex_reply(self, phase, text):
        return {'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'phase': phase,
                                                     'content': [{'type': 'output_text', 'text': text}]}}

    def start_codex(self):
        self.host.harness = 'codex'
        self.source = self.root / 'rollout-session.jsonl'
        self.event['transcript_path'] = str(self.source)
        self.source.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': 'session', 'cli_version': '0.176.0', 'cwd': str(self.root)}}) + '\n', encoding="utf-8")
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'recording')
        self.event['hook_event_name'] = 'Stop'
        self.more({'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'question'}], 'internal_chat_message_metadata_passthrough': {'content_item_kinds': ['user.text'], 'content_item_metadata': [{'provenance': {'type': 'user'}}]}}})

    def more(self, row):
        with self.source.open('ab') as f: f.write(json.dumps(row).encode() + b'\n')

    def test_the_finished_codex_reply_is_saved(self):
        self.start_codex()
        self.more(self.codex_reply('commentary', 'looking'))
        self.more(self.codex_reply('final_answer', 'the answer'))
        capture.capture(self.host, self.event)
        self.assertEqual([m['text'] for m in self.messages()], ['question', 'looking', 'the answer'])

    def test_newer_codex_without_the_sender_list_is_saved(self):
        self.start_codex()
        def said(text, kind, **extra):
            self.more({'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': text}], 'internal_chat_message_metadata_passthrough': {'content_item_kinds': [kind], 'turn_id': 't', **extra}}})
        said('newer question', 'user.text')
        said('app context', 'environments.environment_context')
        said('not the user', 'user.text', content_item_metadata=[{'provenance': {'type': 'harness'}}])
        self.more(self.codex_reply('final_answer', 'newer answer'))
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'saved')
        texts = [m['text'] for m in self.messages()]
        self.assertEqual(texts[-2:], ['newer question', 'newer answer'])
        self.assertNotIn('app context', texts)
        self.assertNotIn('not the user', texts)
    def test_an_empty_line_in_the_chat_file_does_not_stop_saving(self):
        capture.capture(self.host, self.event)
        self.append('user', 'before')
        with self.source.open('ab') as f: f.write(b'\n')
        self.event['hook_event_name'] = 'Stop'
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 1)
        with self.source.open('ab') as f: f.write(b'\n')
        self.append('assistant', 'after')
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 1)
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 0)
        self.assertEqual([m['text'] for m in self.messages()], ['before', 'after'])
    def test_a_new_kind_of_codex_reply_pauses_instead_of_vanishing(self):
        self.start_codex()
        self.more(self.codex_reply('closing_words', 'the answer'))
        receipt = capture.capture(self.host, self.event)
        self.assertEqual((receipt['status'], receipt['reason']), ('paused', 'message has an unknown kind'))

    def test_a_large_pasted_picture_does_not_stop_the_chat(self):
        capture.capture(self.host, self.event)
        self.append('user', [{'type': 'text', 'text': 'look at this'}, {'type': 'image', 'source': {'data': 'A' * 9_500_000}}])
        self.append('assistant', 'a nice picture')
        self.event['hook_event_name'] = 'Stop'
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 2)
        self.assertLess(sum(f.stat().st_size for f in self.files()), 10_000)

    def test_other_files_changing_next_to_the_chat_do_not_block_it(self):
        capture.capture(self.host, self.event)
        self.append('user', 'hello')
        self.event['hook_event_name'] = 'Stop'
        real = capture._snapshot
        def busy(*args):
            (self.root / 'another-chat.jsonl').write_bytes(b'x')
            return real(*args)
        with mock.patch.object(capture, '_snapshot', busy):
            self.assertEqual(capture.capture(self.host, self.event)['saved'], 1)


class FormatCheckTests(unittest.TestCase):
    """FL-29: no app version is pinned. The shape of the records decides."""
    setUp = ProspectiveCaptureTests.setUp
    append = ProspectiveCaptureTests.append
    files = ProspectiveCaptureTests.files
    messages = ProspectiveCaptureTests.messages

    def start(self):
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'recording')
        self.event['hook_event_name'] = 'Stop'

    def raw(self, row):
        with self.source.open('ab') as f: f.write(json.dumps(row, ensure_ascii=False).encode() + b'\n')

    def test_current_real_claude_format_is_saved_on_any_app_version(self):
        self.start()
        for version in ('2.1.316', '2.9.1', '10.0.0'):
            self.raw({'type': 'user', 'version': version, 'sessionId': 'session', 'uuid': 'u-' + version, 'parentUuid': None,
                      'timestamp': '2026-11-11T10:00:00Z', 'cwd': str(self.root), 'gitBranch': 'main', 'userType': 'external',
                      'message': {'role': 'user', 'content': 'question ' + version}})
            self.raw({'type': 'assistant', 'version': version, 'sessionId': 'session', 'uuid': 'a-' + version, 'parentUuid': 'u-' + version,
                      'message': {'role': 'assistant', 'model': 'x', 'content': [
                          {'type': 'thinking', 'thinking': 'hidden', 'signature': 'sig'},
                          {'type': 'text', 'text': 'answer ' + version},
                          {'type': 'tool_use', 'id': 't1', 'name': 'Read', 'input': {}}]}})
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 6)
        self.assertEqual([m['text'] for m in self.messages()][:2], ['question 2.1.316', 'answer 2.1.316'])
        self.assertIsNone(capture.active_pause(self.host))

    def test_unknown_codex_version_with_known_shape_is_saved(self):
        self.host.harness = 'codex'
        self.source = self.root / 'rollout-session.jsonl'
        self.event['transcript_path'] = str(self.source)
        self.source.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': 'session', 'cli_version': '9.9.9', 'cwd': str(self.root)}}) + '\n', encoding='utf-8')
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'recording')
        self.raw({'type': 'response_item', 'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': 'hi'}], 'internal_chat_message_metadata_passthrough': {'content_item_kinds': ['user.text'], 'content_item_metadata': [{'provenance': {'type': 'user'}}]}}})
        self.raw({'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': 'hello'}]}})
        self.event['hook_event_name'] = 'Stop'
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 2)

    def test_changed_shape_pauses_saving_and_says_so_once(self):
        self.start()
        self.append('user', 'before')
        self.assertEqual(capture.capture(self.host, self.event)['saved'], 1)
        self.raw({'type': 'user', 'version': '3.0.0', 'sessionId': 'session', 'body': {'text': 'moved'}})
        receipt = capture.capture(self.host, self.event)
        self.assertEqual(receipt['status'], 'paused')
        note = capture.active_pause(self.host)
        self.assertEqual(note['app_version'], '3.0.0')
        # Later events do not even read the file, and the earlier saved message is untouched.
        self.append('assistant', 'reply')
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'paused')
        self.assertEqual([m['text'] for m in self.messages()], ['before'])
        text = capture.pause_notice(self.host)
        self.assertIn('Claude Code', text)
        self.assertIn('next AI-Verse OS update', text)
        self.assertIsNone(capture.pause_notice(self.host))

    def test_pause_ends_when_the_reader_is_updated(self):
        self.start()
        self.raw({'type': 'assistant', 'version': '3.0.0', 'sessionId': 'session', 'message': {'role': 'assistant', 'content': {'odd': 1}}})
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'paused')
        with mock.patch.object(capture, '_current_build', return_value='a-newer-reader'):
            self.assertIsNone(capture.active_pause(self.host))
        self.assertEqual(capture._read_pauses(self.host), {})

    def test_replies_without_a_recognised_user_message_pause_saving(self):
        self.start()
        self.append('assistant', 'reply with no question in sight')
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'paused')

    def test_codex_shape_change_pauses(self):
        self.host.harness = 'codex'
        self.source = self.root / 'rollout-session.jsonl'
        self.event['transcript_path'] = str(self.source)
        self.source.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': 'session', 'cli_version': '0.200.0', 'cwd': str(self.root)}}) + '\n', encoding='utf-8')
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'recording')
        self.raw({'type': 'response_item', 'payload': {'type': 'message', 'role': 'assistant', 'content': 'plain string now'}})
        self.event['hook_event_name'] = 'Stop'
        self.assertEqual(capture.capture(self.host, self.event)['status'], 'paused')
        self.assertIn('Codex', capture.pause_message(self.host))


if __name__ == '__main__': unittest.main()
