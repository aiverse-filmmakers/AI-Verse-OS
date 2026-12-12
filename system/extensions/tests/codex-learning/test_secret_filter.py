"""The secret filter catches the common real secret shapes, leaves ordinary prose alone, and stays fast."""
from __future__ import annotations

from pathlib import Path
import sys
import time
import unittest

PACKAGE = Path(__file__).resolve().parents[2] / "packages" / "ai-verse-codex-learning"
sys.path.insert(0, str(PACKAGE))
from bridge import HIDDEN, SECRET, Refused, hide_secrets, no_secrets

SECRETS = {
    "password": "password: hunter2",
    "password with is": "my password is hunter2",
    "assignment": "secret = abc12345xyz",
    "client secret": "client_secret: abcdef123456",
    "api key": "api-key=zzzzzz123456",
    "quoted token": 'token = "abcdef123456"',
    "openai key": "sk-" + "a1B2" * 8,
    "bearer": "Authorization: Bearer abc.def-ghi_123",
    "github token": "ghp_" + "a" * 30,
    "github fine grained": "github_pat_" + "A1b2" * 8,
    "aws access key": "AKIAQWERTYUIOPASDFGH",
    "aws temporary key": "ASIAQWERTYUIOPASDFGH",
    "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV",
    "slack token": "xoxb-1234567890-abcdefghij",
    "google key": "AIza" + "Sy" * 20,
    "env var": 'DB_PASSWORD="hunter2secret"',
    "json password": '{"password": "hunter2secret"}',
    "api key long": "api_key=abcdefghijk1",
    "secret long word": "secret = abcdefghijklmnop",
    "database url": "postgres://app:s3cretpw@db.example.com:5432/main",
    "pem": "-----BEGIN RSA PRIVATE KEY-----",
}

PROSE = [
    "Credential: Alex holds an MBA degree.",
    "Use token: abcdefg to see how tokens look.",
    "credentials: stored in the vault",
    "We discussed the secret: pricing strategy for Q3.",
    "We talked about the secret garden at the old house.",
    "The token economy worked well in that classroom.",
    "Meet at https://example.com/path/page tomorrow at ten.",
    "I keep a credential manager for the whole team.",
    "key: value pairs are easy to read.",
    "The sky is the limit, and the key point is timing.",
    "Email me at anna@example.com or open ftp://files.example.com/docs.",
    "Her private life is her own business.",
    "Use the AWS console to review the keys on the team page.",
]


class SecretFilterTests(unittest.TestCase):
    def test_each_secret_shape_is_caught(self):
        for name, sample in SECRETS.items():
            with self.subTest(name):
                self.assertTrue(SECRET.search(sample), name)
                self.assertTrue(SECRET.search(f"before {sample} after"), name)
                with self.assertRaises(Refused):
                    no_secrets({"text": sample})

    def test_secrets_inside_json_text_are_caught(self):
        for sample in ('{"password": "abcdef123456"}', '{"client_secret":"abcdef123456"}',
                       '{"note": "token = abcdef123456"}', '{"url": "mysql://u:pw99@host/db"}'):
            with self.subTest(sample):
                with self.assertRaises(Refused):
                    no_secrets({"text": sample})
                with self.assertRaises(Refused):
                    no_secrets(sample)

    def test_ordinary_sentences_are_not_flagged(self):
        for sentence in PROSE:
            with self.subTest(sentence):
                self.assertIsNone(SECRET.search(sentence))
                no_secrets({"text": sentence})

    def test_hostile_input_stays_fast_for_every_pattern_family(self):
        size = 200_000
        hostile = {
            "assignment": "token" + "-" * size,
            "repeated keyword": "password" * (size // 8),
            "colons": "a:" * (size // 2),
            "scheme": "http://" + "a:" * (size // 2),
            "long scheme": "a" * size + "://",
            "sk": "sk-" + "_" * size,
            "bearer": "Bearer " + " " * size,
            "github": "ghp_" + "a" * 19 + " " * size,
            "aws": "AKIA" + "A" * size,
            "jwt": "eyJ" + "a" * size,
            "jwt dots": "eyJaaaaaaaa." * (size // 12),
            "slack": "xoxb-" + "-" * size,
            "google": "AIza" + "a" * 29 + " " * size,
            "pem": "-----BEGIN " + "A" * size,
        }
        for name, text in hostile.items():
            with self.subTest(name):
                started = time.perf_counter()
                SECRET.search(text)
                self.assertLess(time.perf_counter() - started, 1.0, name)


class HideSecretsTests(unittest.TestCase):
    """Saved chats keep the message and lose only the password."""
    def test_every_known_shape_is_taken_out_and_the_rest_stays(self):
        values = {"password": "hunter2", "password with is": "hunter2", "assignment": "abc12345xyz",
                  "client secret": "abcdef123456", "api key": "zzzzzz123456", "quoted token": "abcdef123456",
                  "bearer": "abc.def-ghi_123", "env var": "hunter2secret", "json password": "hunter2secret",
                  "api key long": "abcdefghijk1", "secret long word": "abcdefghijklmnop", "database url": "s3cretpw"}
        for name, sample in SECRETS.items():
            with self.subTest(name):
                cleaned = hide_secrets(f"please log in, {sample} and then open the report")
                self.assertIn(HIDDEN, cleaned)
                self.assertNotIn(values.get(name, sample), cleaned)
                self.assertTrue(cleaned.startswith("please log in, "))
                if name != "pem":  # an unfinished key block hides everything after it
                    self.assertTrue(cleaned.endswith("and then open the report"), cleaned)

    def test_other_ways_people_paste_a_password(self):
        for sample, secret in {
            "password is : hunter22": "hunter22", "my password hunter22": "hunter22", "parola e hunter22": "hunter22",
            'password: "correct horse battery"': "horse", "Password:\nhunter22": "hunter22", "password: **hunter22**": "hunter22",
            "pass: hunter22": "hunter22", "PIN: 4821": "4821", "ELEVEN_KEY=abc123def456": "abc123def456",
            "sk_" + "a1b2" * 8: "a1b2a1b2", "hf_" + "Ab1c" * 8: "Ab1cAb1c",
            "password: " + "a1" * 3000: "a1a1a1",
        }.items():
            with self.subTest(sample[:30]):
                self.assertNotIn(secret, hide_secrets(sample))

    def test_a_whole_private_key_block_is_hidden(self):
        block = "-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXk\nAAAAB3Nza\n-----END OPENSSH PRIVATE KEY-----"
        self.assertEqual(hide_secrets(f"use this {block} for the server"), f"use this {HIDDEN} for the server")
        self.assertNotIn("b3Blbn", hide_secrets(block[:60]))

    def test_a_password_repeated_without_its_label_is_hidden_later(self):
        known = []
        hide_secrets("the password is hunter22.", known)
        self.assertEqual(hide_secrets("I typed hunter22 and it worked", known), f"I typed {HIDDEN} and it worked")
        known = []
        hide_secrets("the password is incorrect", known)
        hide_secrets("api_key = os.environ['KEY2']", known)
        self.assertEqual(hide_secrets("that answer is incorrect", known), "that answer is incorrect")
        self.assertEqual(known, [])

    def test_ordinary_text_is_untouched_and_hiding_twice_changes_nothing(self):
        for sentence in PROSE + ["The primary_key = id column", "I passed: it was easy", "Spin: the wheel"]:
            with self.subTest(sentence):
                self.assertEqual(hide_secrets(sentence), sentence)
        for sample in SECRETS.values():
            once = hide_secrets(sample)
            self.assertEqual(hide_secrets(once), once)

    def test_hostile_input_stays_fast(self):
        size = 200_000
        for name, text in {"label": "password" * (size // 8), "spaces": "password" + " " * size, "quote": 'password: "' + "a" * size,
                           "upper": "A" * size, "upper parts": "A_" * (size // 2), "pem": "-----BEGIN PRIVATE KEY-----" * (size // 27),
                           "eq": "password" + "=" * size, "scheme": "a" * size + "://"}.items():
            with self.subTest(name):
                started = time.perf_counter()
                hide_secrets(text)
                self.assertLess(time.perf_counter() - started, 3.0, name)


if __name__ == "__main__":
    unittest.main()
