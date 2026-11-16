import base64
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import ssl
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "elasticsearch_ops.py"
SPEC = importlib.util.spec_from_file_location("elasticsearch_ops", SCRIPT)
es = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(es)


class Handler(BaseHTTPRequestHandler):
    def handle_request(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        self.server.requests.append(
            {
                "method": self.command,
                "path": self.path,
                "headers": {key.lower(): value for key, value in self.headers.items()},
                "body": body,
            }
        )
        status, response_body, content_type = self.server.response
        if isinstance(response_body, str):
            response_body = response_body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(response_body)))
        self.end_headers()
        self.wfile.write(response_body)

    do_GET = handle_request
    do_PUT = handle_request
    do_POST = handle_request
    do_DELETE = handle_request

    def log_message(self, format_, *args):
        pass


class FakeResponse:
    def __init__(self, body=b'{"ok":true}', status=200):
        self.body = body
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def getcode(self):
        return self.status

    def read(self):
        return self.body


class ElasticsearchOpsTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.requests = []
        self.server.response = (200, '{"acknowledged":true}', "application/json")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:%s" % self.server.server_port
        self.env_patch = mock.patch.dict(
            os.environ,
            {"ES_PASSWORD": "", "ES_API_KEY": ""},
            clear=False,
        )
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def invoke(self, argv):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = es.main(argv)
        lines = stdout.getvalue().splitlines()
        summary = json.loads(lines[-1]) if lines else None
        return code, summary, stdout.getvalue(), stderr.getvalue()

    def common(self):
        return ["--url", self.url, "--timeout", "2"]

    def last_request(self):
        self.assertEqual(len(self.server.requests), 1)
        return self.server.requests[-1]

    def test_cluster_root_version_health_and_cat_indices(self):
        cases = (
            ("root", "/"),
            ("version", "/"),
            ("health", "/_cluster/health"),
            ("cat_indices", "/_cat/indices?format=json"),
        )
        for action, path in cases:
            with self.subTest(action=action):
                self.server.requests.clear()
                code, summary, stdout, stderr = self.invoke(["cluster", action] + self.common())
                self.assertEqual(code, 0, stderr)
                request = self.last_request()
                self.assertEqual(request["method"], "GET")
                self.assertEqual(request["path"], path)
                self.assertEqual(request["body"], b"")
                self.assertTrue(summary["ok"])
                self.assertEqual(summary["status"], 200)
                self.assertIn("ES 响应:", stdout)

    def test_index_get_create_update_settings_and_delete(self):
        cases = (
            ("get", "GET", "/logs", "", None),
            ("create", "PUT", "/logs", '{"settings":{"number_of_shards":1}}', {"settings": {"number_of_shards": 1}}),
            ("update", "PUT", "/logs/_settings", '{"index":{"refresh_interval":"5s"}}', {"index": {"refresh_interval": "5s"}}),
            ("delete", "DELETE", "/logs", "", None),
        )
        for action, method, path, raw_body, expected_body in cases:
            with self.subTest(action=action):
                self.server.requests.clear()
                code, summary, _, stderr = self.invoke(
                    ["index", action, "--index", "logs", "--body", raw_body] + self.common()
                )
                self.assertEqual(code, 0, stderr)
                request = self.last_request()
                self.assertEqual((request["method"], request["path"]), (method, path))
                if expected_body is None:
                    self.assertEqual(request["body"], b"")
                    self.assertNotIn("content-type", request["headers"])
                else:
                    self.assertEqual(json.loads(request["body"]), expected_body)
                    self.assertEqual(request["headers"]["content-type"], "application/json")
                self.assertEqual(summary["action"], action)

    def test_index_create_allows_empty_body(self):
        code, _, _, stderr = self.invoke(["index", "create", "--index", "empty"] + self.common())
        self.assertEqual(code, 0, stderr)
        request = self.last_request()
        self.assertEqual((request["method"], request["path"], request["body"]), ("PUT", "/empty", b""))

    def test_document_get_index_update_and_delete(self):
        cases = (
            ("get", "GET", "/logs/_doc/42", "", None),
            ("index", "PUT", "/logs/_doc/42", '{"message":"你好"}', {"message": "你好"}),
            ("update", "POST", "/logs/_update/42", '{"doc":{"message":"updated"}}', {"doc": {"message": "updated"}}),
            ("delete", "DELETE", "/logs/_doc/42", "", None),
        )
        for action, method, path, raw_body, expected_body in cases:
            with self.subTest(action=action):
                self.server.requests.clear()
                code, summary, _, stderr = self.invoke(
                    ["document", action, "--index", "logs", "--id", "42", "--body", raw_body]
                    + self.common()
                )
                self.assertEqual(code, 0, stderr)
                request = self.last_request()
                self.assertEqual((request["method"], request["path"]), (method, path))
                if expected_body is None:
                    self.assertEqual(request["body"], b"")
                else:
                    self.assertEqual(json.loads(request["body"]), expected_body)
                self.assertEqual(summary["action"], action)

    def test_url_encoding_for_index_and_document_id(self):
        code, summary, _, stderr = self.invoke(
            [
                "document",
                "get",
                "--index",
                "idx /é",
                "--id",
                "a/b ?#%中文",
            ]
            + self.common()
        )
        self.assertEqual(code, 0, stderr)
        self.assertEqual(
            self.last_request()["path"],
            "/idx%20%2F%C3%A9/_doc/a%2Fb%20%3F%23%25%E4%B8%AD%E6%96%87",
        )
        self.assertEqual(summary["path"], self.last_request()["path"])

    def test_search_query_from_size_and_encoding(self):
        code, summary, _, stderr = self.invoke(
            [
                "search",
                "--index",
                "log /中文",
                "--query",
                '{"match":{"message":"error"}}',
                "--from",
                "5",
                "--size",
                "7",
            ]
            + self.common()
        )
        self.assertEqual(code, 0, stderr)
        request = self.last_request()
        self.assertEqual(request["method"], "POST")
        self.assertEqual(request["path"], "/log%20%2F%E4%B8%AD%E6%96%87/_search")
        self.assertEqual(
            json.loads(request["body"]),
            {"from": 5, "query": {"match": {"message": "error"}}, "size": 7},
        )
        self.assertEqual(summary["action"], "search")

    def test_search_without_index_uses_global_endpoint(self):
        code, _, _, stderr = self.invoke(
            ["search", "--query", '{"match_all":{}}'] + self.common()
        )
        self.assertEqual(code, 0, stderr)
        request = self.last_request()
        self.assertEqual(request["path"], "/_search")
        self.assertEqual(json.loads(request["body"]), {"from": 0, "query": {"match_all": {}}, "size": 10})

    def test_basic_auth_header_and_no_anonymous_header(self):
        os.environ["ES_PASSWORD"] = "unit-test-password"
        code, _, stdout, stderr = self.invoke(
            ["cluster", "root", "--username", "elastic"] + self.common()
        )
        self.assertEqual(code, 0, stderr)
        expected = base64.b64encode(b"elastic:unit-test-password").decode("ascii")
        self.assertEqual(self.last_request()["headers"]["authorization"], "Basic " + expected)
        self.assertNotIn("unit-test-password", stdout + stderr)

        self.server.requests.clear()
        os.environ["ES_PASSWORD"] = ""
        code, _, _, _ = self.invoke(["cluster", "root"] + self.common())
        self.assertEqual(code, 0)
        self.assertNotIn("authorization", self.last_request()["headers"])

    def test_api_key_auth_header_and_no_key_output(self):
        os.environ["ES_API_KEY"] = "unit-test-api-key"
        code, _, stdout, stderr = self.invoke(["cluster", "root"] + self.common())
        self.assertEqual(code, 0, stderr)
        self.assertEqual(self.last_request()["headers"]["authorization"], "ApiKey unit-test-api-key")
        self.assertNotIn("unit-test-api-key", stdout + stderr)

    def test_invalid_auth_combinations_do_not_send_requests_or_leak_secrets(self):
        cases = (
            ({"ES_PASSWORD": "pw-for-unit-test"}, ["cluster", "root"]),
            ({}, ["cluster", "root", "--username", "elastic"]),
            ({"ES_PASSWORD": "pw-for-unit-test", "ES_API_KEY": "api-key-for-unit-test"}, ["cluster", "root", "--username", "elastic"]),
        )
        for env, argv in cases:
            with self.subTest(env=env):
                self.server.requests.clear()
                os.environ["ES_PASSWORD"] = ""
                os.environ["ES_API_KEY"] = ""
                for key, value in env.items():
                    os.environ[key] = value
                if "--url" not in argv:
                    argv = argv + self.common()
                code, summary, stdout, stderr = self.invoke(argv)
                self.assertEqual(code, 2)
                self.assertFalse(summary["ok"])
                self.assertEqual(self.server.requests, [])
                self.assertNotIn("pw-for-unit-test", stdout + stderr)
                self.assertNotIn("api-key-for-unit-test", stdout + stderr)

    def test_http_json_error_is_clear_and_has_summary(self):
        self.server.response = (
            400,
            '{"error":{"type":"illegal_argument_exception","reason":"bad request"},"status":400}',
            "application/json",
        )
        code, summary, stdout, stderr = self.invoke(["cluster", "health"] + self.common())
        self.assertEqual(code, 1)
        self.assertEqual(summary["status"], 400)
        self.assertFalse(summary["ok"])
        self.assertIn("bad request", summary["error"])
        self.assertIn("illegal_argument_exception", stdout)
        self.assertIn("Elasticsearch 请求失败", stderr)

    def test_http_non_json_error_is_preserved(self):
        self.server.response = (502, "upstream unavailable", "text/plain")
        code, summary, stdout, _ = self.invoke(["cluster", "root"] + self.common())
        self.assertEqual(code, 1)
        self.assertEqual(summary["status"], 502)
        self.assertEqual(summary["error"], "HTTP 502")
        self.assertIn("upstream unavailable", stdout)

    def test_success_with_non_json_response_fails_clearly(self):
        self.server.response = (200, "not-json", "text/plain")
        code, summary, _, stderr = self.invoke(["cluster", "root"] + self.common())
        self.assertEqual(code, 1)
        self.assertFalse(summary["ok"])
        self.assertIn("非标准 JSON", summary["error"])
        self.assertIn("not-json", stderr)

    def test_strict_json_body_validation(self):
        invalid = (
            "[1,2]",
            '{"x":1} trailing',
            '{"x":NaN}',
            '{"x":1,"x":2}',
            "",
        )
        for body in invalid:
            with self.subTest(body=body):
                self.server.requests.clear()
                code, summary, _, _ = self.invoke(
                    ["document", "index", "--index", "logs", "--id", "1", "--body", body]
                    + self.common()
                )
                self.assertEqual(code, 2)
                self.assertFalse(summary["ok"])
                self.assertEqual(self.server.requests, [])

    def test_search_rejects_invalid_paging_and_query(self):
        argv_cases = (
            ["search", "--query", '{"match_all":{}}', "--from", "-1"],
            ["search", "--query", '{"match_all":{}}', "--size", "1.5"],
            ["search", "--query", "[]"],
        )
        for argv in argv_cases:
            with self.subTest(argv=argv):
                self.server.requests.clear()
                code, _, _, _ = self.invoke(argv + self.common())
                self.assertEqual(code, 2)
                self.assertEqual(self.server.requests, [])

    def test_url_validation_rejects_credentials_query_and_bad_scheme(self):
        for url in ("https://user:pw@example.test", "http://example.test/?x=1", "ftp://example.test"):
            with self.subTest(url=url):
                code, summary, stdout, stderr = self.invoke(["cluster", "root", "--url", url])
                self.assertEqual(code, 2)
                self.assertFalse(summary["ok"])
                self.assertNotIn("secret", stdout + stderr)

    def test_http_does_not_create_tls_context(self):
        with mock.patch.object(es.ssl, "create_default_context") as make_context:
            code, _, _, _ = self.invoke(["cluster", "root"] + self.common())
        self.assertEqual(code, 0)
        make_context.assert_not_called()

    def test_default_https_context_and_timeout(self):
        default_context = object()
        with mock.patch.object(es.ssl, "create_default_context", return_value=default_context) as make_context:
            with mock.patch.object(es.urllib.request, "urlopen", return_value=FakeResponse()) as urlopen:
                code, _, _, _ = self.invoke(
                    ["cluster", "root", "--url", "https://es.example.test", "--timeout", "12"]
                )
        self.assertEqual(code, 0)
        make_context.assert_called_once_with()
        self.assertIs(urlopen.call_args.kwargs["context"], default_context)
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 12)

    def test_ca_cert_https_context(self):
        default_context = object()
        with mock.patch.object(es.ssl, "create_default_context", return_value=default_context) as make_context:
            with mock.patch.object(es.urllib.request, "urlopen", return_value=FakeResponse()) as urlopen:
                code, _, _, _ = self.invoke(
                    ["cluster", "root", "--url", "https://es.example.test", "--ca-cert", "/tmp/es-ca.pem"]
                )
        self.assertEqual(code, 0)
        make_context.assert_called_once_with(cafile="/tmp/es-ca.pem")
        self.assertIs(urlopen.call_args.kwargs["context"], default_context)

    def test_explicit_insecure_https_context(self):
        with mock.patch.object(es.ssl, "create_default_context") as make_context:
            with mock.patch.object(es.urllib.request, "urlopen", return_value=FakeResponse()) as urlopen:
                code, _, _, _ = self.invoke(
                    ["cluster", "root", "--url", "https://es.example.test", "--insecure", "yes"]
                )
        self.assertEqual(code, 0)
        make_context.assert_not_called()
        context = urlopen.call_args.kwargs["context"]
        self.assertEqual(context.verify_mode, ssl.CERT_NONE)
        self.assertFalse(context.check_hostname)

    def test_ca_cert_and_insecure_are_mutually_exclusive(self):
        with mock.patch.object(es.urllib.request, "urlopen") as urlopen:
            code, summary, _, _ = self.invoke(
                [
                    "cluster",
                    "root",
                    "--url",
                    "https://es.example.test",
                    "--ca-cert",
                    "/tmp/es-ca.pem",
                    "--insecure",
                    "yes",
                ]
            )
        self.assertEqual(code, 2)
        self.assertIn("不能同时使用", summary["error"])
        urlopen.assert_not_called()

    def test_missing_ca_cert_is_a_clear_input_error(self):
        missing = str(Path(__file__).parent / "missing-ca.pem")
        code, summary, _, stderr = self.invoke(
            ["cluster", "root", "--url", "https://es.example.test", "--ca-cert", missing]
        )
        self.assertEqual(code, 2)
        self.assertIn("TLS 配置失败", summary["error"])
        self.assertNotIn("Traceback", stderr)

    def test_summary_has_stable_schema_on_success_and_error(self):
        expected = {"action", "error", "method", "ok", "path", "status", "tool"}
        code, success, _, _ = self.invoke(["cluster", "root"] + self.common())
        self.assertEqual(code, 0)
        self.assertEqual(set(success), expected)
        code, failure, _, _ = self.invoke(["index", "update", "--index", "logs", "--body", "bad"] + self.common())
        self.assertEqual(code, 2)
        self.assertEqual(set(failure), expected)


if __name__ == "__main__":
    unittest.main()
