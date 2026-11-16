#!/usr/bin/env python3
"""Elasticsearch 7.14.2 REST client using only the Python standard library."""

import argparse
import base64
import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request


TOOL_PREFIX = "elasticsearch.ops"
SUMMARY_KEYS = ("action", "error", "method", "ok", "path", "status", "tool")


class UserInputError(Exception):
    """Invalid command-line input or client configuration."""


class ResponseError(Exception):
    """A successful HTTP response did not contain valid JSON."""


class HTTPFailure(Exception):
    def __init__(self, status, reason, body):
        super().__init__(reason)
        self.status = status
        self.reason = reason
        self.body = body


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UserInputError(message)


def reject_json_constant(value):
    raise ValueError("不允许非标准 JSON 常量 %s" % value)


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("存在重复字段 %r" % key)
        result[key] = value
    return result


def parse_json(raw, label, require_object=True):
    if raw is None or not raw.strip():
        raise UserInputError("%s 不能为空" % label)
    try:
        value = json.loads(
            raw,
            parse_constant=reject_json_constant,
            object_pairs_hook=reject_duplicate_keys,
        )
    except (json.JSONDecodeError, ValueError) as exc:
        raise UserInputError("%s 不是合法 JSON: %s" % (label, exc)) from exc
    if require_object and not isinstance(value, dict):
        raise UserInputError("%s 必须是 JSON 对象" % label)
    return value


def non_negative_int(value):
    try:
        number = int(value, 10)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("必须是非负整数") from exc
    if number < 0 or str(value).strip() != str(value):
        raise argparse.ArgumentTypeError("必须是非负整数")
    return number


def positive_timeout(value):
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("必须是正数秒数") from exc
    if number <= 0 or number == float("inf") or number != number:
        raise argparse.ArgumentTypeError("必须是正数秒数")
    return number


def add_common_arguments(parser):
    parser.add_argument("--url", default="http://127.0.0.1:9200", help="ES 基础 URL")
    parser.add_argument("--timeout", type=positive_timeout, default=30.0, help="请求超时秒数")
    parser.add_argument("--username", default="", help="Basic 用户名；密码仅从 ES_PASSWORD 读取")
    parser.add_argument("--ca-cert", default="", help="PEM CA 证书路径")
    parser.add_argument("--insecure", choices=("yes", "no"), default="no", help="显式关闭 TLS 验证")


def build_parser():
    parser = Parser(description="Elasticsearch 7.14.2 REST 运维工具")
    subparsers = parser.add_subparsers(dest="command", required=True)

    cluster = subparsers.add_parser("cluster", help="集群只读信息")
    cluster.add_argument("action", choices=("root", "version", "health", "cat_indices"))
    add_common_arguments(cluster)

    index = subparsers.add_parser("index", help="索引管理")
    index.add_argument("action", choices=("get", "create", "update", "delete"))
    index.add_argument("--index", required=True)
    index.add_argument("--body", default="", help="create/update 的 JSON 对象")
    add_common_arguments(index)

    document = subparsers.add_parser("document", help="文档管理")
    document.add_argument("action", choices=("get", "index", "update", "delete"))
    document.add_argument("--index", required=True)
    document.add_argument("--id", required=True, dest="document_id")
    document.add_argument("--body", default="", help="index/update 的 JSON 对象")
    add_common_arguments(document)

    search = subparsers.add_parser("search", help="JSON DSL 搜索")
    search.add_argument("--index", default="", help="索引；留空搜索全部索引")
    search.add_argument("--query", required=True, help="query 字段的 JSON 对象")
    search.add_argument("--from", dest="from_", type=non_negative_int, default=0)
    search.add_argument("--size", type=non_negative_int, default=10)
    add_common_arguments(search)
    return parser


def validate_base_url(raw_url):
    try:
        parts = urllib.parse.urlsplit(raw_url)
        parts.port
    except ValueError as exc:
        raise UserInputError("url 无效: %s" % exc) from exc
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise UserInputError("url 必须是有效的 http:// 或 https:// 地址")
    if parts.username is not None or parts.password is not None:
        raise UserInputError("url 不得包含用户名或密码；请使用 --username 与环境变量")
    if parts.query or parts.fragment:
        raise UserInputError("url 不得包含 query 或 fragment")
    return raw_url.rstrip("/")


def segment(value, label):
    if value is None or value == "":
        raise UserInputError("%s 不能为空" % label)
    return urllib.parse.quote(value, safe="")


def build_request(args):
    if args.command == "cluster":
        paths = {
            "root": "/",
            "version": "/",
            "health": "/_cluster/health",
            "cat_indices": "/_cat/indices?format=json",
        }
        return "GET", paths[args.action], None

    if args.command == "index":
        index = segment(args.index, "index")
        if args.action == "get":
            return "GET", "/" + index, None
        if args.action == "create":
            payload = parse_json(args.body, "body") if args.body.strip() else None
            return "PUT", "/" + index, payload
        if args.action == "update":
            return "PUT", "/" + index + "/_settings", parse_json(args.body, "body")
        return "DELETE", "/" + index, None

    if args.command == "document":
        path = "/%s/_doc/%s" % (
            segment(args.index, "index"),
            segment(args.document_id, "id"),
        )
        if args.action == "get":
            return "GET", path, None
        if args.action == "index":
            return "PUT", path, parse_json(args.body, "body")
        if args.action == "update":
            update_path = "/%s/_update/%s" % (
                segment(args.index, "index"),
                segment(args.document_id, "id"),
            )
            return "POST", update_path, parse_json(args.body, "body")
        return "DELETE", path, None

    query = parse_json(args.query, "query")
    payload = {"from": args.from_, "query": query, "size": args.size}
    path = "/_search" if not args.index else "/" + segment(args.index, "index") + "/_search"
    return "POST", path, payload


class ElasticsearchClient:
    def __init__(self, args, environ=None):
        env = os.environ if environ is None else environ
        self.base_url = validate_base_url(args.url)
        self.timeout = args.timeout
        self.secrets = []

        username = args.username
        password = env.get("ES_PASSWORD") or None
        api_key = env.get("ES_API_KEY") or None
        if api_key and (username or password):
            raise UserInputError("ES_API_KEY 与 Basic 认证不能同时使用")
        if username and not password:
            raise UserInputError("使用 --username 时必须设置 ES_PASSWORD 环境变量")
        if password and not username:
            raise UserInputError("设置 ES_PASSWORD 时必须同时提供 --username")

        self.authorization = None
        if api_key:
            self.authorization = "ApiKey " + api_key
            self.secrets.append(api_key)
        elif username:
            token = base64.b64encode((username + ":" + password).encode("utf-8")).decode("ascii")
            self.authorization = "Basic " + token
            self.secrets.append(password)

        insecure = args.insecure == "yes"
        if insecure and args.ca_cert:
            raise UserInputError("--ca-cert 与 --insecure=yes 不能同时使用")
        self.ssl_context = None
        if urllib.parse.urlsplit(self.base_url).scheme == "https":
            try:
                self.ssl_context = self.make_ssl_context(insecure, args.ca_cert)
            except (OSError, ssl.SSLError) as exc:
                raise UserInputError("TLS 配置失败: %s" % exc) from exc

    @staticmethod
    def make_ssl_context(insecure, ca_cert):
        if insecure:
            return ssl._create_unverified_context()
        if ca_cert:
            return ssl.create_default_context(cafile=ca_cert)
        return ssl.create_default_context()

    def redact(self, text):
        result = str(text)
        for secret in self.secrets:
            if secret:
                result = result.replace(secret, "***")
        return result

    def request(self, method, path, payload):
        headers = {"Accept": "application/json", "User-Agent": "opsctl-elasticsearch.ops/1.0"}
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.authorization:
            headers["Authorization"] = self.authorization
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(
                request,
                timeout=self.timeout,
                context=self.ssl_context,
            ) as response:
                status = response.getcode()
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            body = raw.decode("utf-8", errors="replace")
            reason = http_reason(exc.code, body)
            raise HTTPFailure(exc.code, reason, body) from exc
        except urllib.error.URLError as exc:
            raise ResponseError("请求失败: %s" % exc.reason) from exc
        except (TimeoutError, OSError) as exc:
            raise ResponseError("网络或 TLS 请求失败: %s" % exc) from exc
        except ValueError as exc:
            raise ResponseError("请求 URL 或 HTTP 数据无效: %s" % exc) from exc

        text = raw.decode("utf-8", errors="replace")
        if not text.strip():
            return status, None
        try:
            return status, json.loads(text, parse_constant=reject_json_constant)
        except (json.JSONDecodeError, ValueError) as exc:
            snippet = text[:200]
            raise ResponseError("HTTP %s 返回了非标准 JSON: %s；响应片段: %s" % (status, exc, snippet)) from exc


def http_reason(status, body):
    try:
        value = json.loads(body, parse_constant=reject_json_constant)
    except (json.JSONDecodeError, ValueError):
        return "HTTP %s" % status
    if isinstance(value, dict):
        error = value.get("error")
        if isinstance(error, dict) and isinstance(error.get("reason"), str):
            return "HTTP %s: %s" % (status, error["reason"])
        if isinstance(error, str):
            return "HTTP %s: %s" % (status, error)
    return "HTTP %s" % status


def summary(tool=TOOL_PREFIX, action=None, method=None, path=None):
    return {
        "action": action,
        "error": None,
        "method": method,
        "ok": False,
        "path": path,
        "status": None,
        "tool": tool,
    }


def print_json(value, redact=lambda text: text):
    print(redact(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    result = summary()
    exit_code = 0
    client = None
    try:
        args = build_parser().parse_args(argv)
        result["tool"] = TOOL_PREFIX + "." + args.command
        result["action"] = args.action if args.command != "search" else "search"
        method, path, payload = build_request(args)
        result.update(method=method, path=path)
        client = ElasticsearchClient(args)
        status, response = client.request(method, path, payload)
        result["status"] = status
        result["ok"] = True
        if response is not None:
            print("ES 响应:")
            print_json(response, client.redact)
    except HTTPFailure as exc:
        exit_code = 1
        result["status"] = exc.status
        result["error"] = exc.reason
        redact = client.redact if client else (lambda text: text)
        print(redact("Elasticsearch 请求失败: %s" % exc.reason), file=sys.stderr)
        if exc.body:
            print("ES 错误响应:")
            try:
                body = json.loads(exc.body)
                print_json(body, redact)
            except (json.JSONDecodeError, ValueError):
                print(redact(exc.body))
    except (UserInputError, ResponseError) as exc:
        exit_code = 2 if isinstance(exc, UserInputError) else 1
        result["error"] = str(exc)
        redact = client.redact if client else (lambda text: text)
        print(redact("错误: %s" % exc), file=sys.stderr)

    if client:
        result["error"] = client.redact(result["error"]) if result["error"] else None
    sys.stdout.flush()
    sys.stderr.flush()
    print(json.dumps({key: result[key] for key in SUMMARY_KEYS}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
