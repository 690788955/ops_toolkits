# elasticsearch.ops

面向 **Elasticsearch 7.14.2 REST API** 的轻量运维插件。Shell 入口仅负责定位脚本并调用 Python 3；HTTP、JSON、TLS 和参数解析全部使用 Python 标准库 `urllib` / `json` / `argparse` / `ssl`，无需 pip、第三方包或外网。

## 工具与 7.14.2 路径

| 工具 | action | Method 与路径 | 说明 |
| --- | --- | --- | --- |
| `elasticsearch.ops.cluster` | `root` | `GET /` | 集群根信息 |
| 同上 | `version` | `GET /` | 根信息中的版本等内容 |
| 同上 | `health` | `GET /_cluster/health` | 集群健康状态 |
| 同上 | `cat_indices` | `GET /_cat/indices?format=json` | JSON 格式索引清单 |
| `elasticsearch.ops.index` | `get` | `GET /{index}` | 索引信息 |
| 同上 | `create` | `PUT /{index}` | 创建索引；body 可省略 |
| 同上 | `update` | `PUT /{index}/_settings` | 更新索引 settings |
| 同上 | `delete` | `DELETE /{index}` | 删除索引 |
| `elasticsearch.ops.document` | `get` | `GET /{index}/_doc/{id}` | 获取文档 |
| 同上 | `index` | `PUT /{index}/_doc/{id}` | 创建或覆盖同 ID 文档 |
| 同上 | `update` | `POST /{index}/_update/{id}` | 局部更新或脚本更新 |
| 同上 | `delete` | `DELETE /{index}/_doc/{id}` | 删除文档 |
| `elasticsearch.ops.search` | 固定搜索动作 | `POST /{index}/_search` | 指定索引搜索 |
| 同上 | index 留空 | `POST /_search` | 全部索引搜索 |

索引名和文档 ID 都作为独立路径段进行 UTF-8 百分号编码，包括 `/`、空格、中文、`?`、`#`、`%` 等字符。因此通配符、逗号多索引表达式也会被编码；需要多索引或通配搜索时请直接调用 ES，不要把本插件的单个 `index` 参数当作表达式。

搜索的 `query` 是 **query 字段本身的 JSON 对象**，不是完整搜索 body。客户端生成的请求体为：

```json
{
  "from": 0,
  "query": {"match_all": {}},
  "size": 10
}
```

`from`、`size` 必须是非负整数。所有写入 body 和 query 都必须是 JSON 对象；空值、数组、尾随内容、重复字段以及 `NaN` / `Infinity` 等非标准 JSON 会在发请求前被拒绝。`document update` 的 body 可依据 7.14.2 API 使用 `doc`、`script`、`upsert` 等字段。

## 通用参数

四个工具均支持：

- `url`：默认 `http://127.0.0.1:9200`，可带反向代理路径前缀；只允许 HTTP/HTTPS，不允许 query、fragment 或 URL 内嵌凭据。
- `timeout`：单次请求超时秒数，默认 `30`，必须为正数。
- `username`：可选 Basic 用户名。
- `ca_cert`：可选 PEM CA 证书路径。
- `insecure`：`yes` / `no`，默认 `no`；只有显式设为 `yes` 才关闭 TLS 验证。

各动作专用参数可用以下命令查看：

```bash
./bin/opsctl.exe help-auto tool elasticsearch.ops.cluster
./bin/opsctl.exe help-auto tool elasticsearch.ops.index
./bin/opsctl.exe help-auto tool elasticsearch.ops.document
./bin/opsctl.exe help-auto tool elasticsearch.ops.search
```

## 认证与 TLS

### 无认证

不设置认证环境变量且 `username` 留空时，不发送 `Authorization` 头。

### Basic

密码只从 `ES_PASSWORD` 读取，没有密码 CLI 参数。可用隐藏输入避免进入 Shell 历史：

```bash
read -s -p "Elasticsearch password: " ES_PASSWORD; echo
export ES_PASSWORD
./bin/opsctl.exe run tool elasticsearch.ops.cluster \
  --set action=version --set username=elastic \
  --set url=https://es.example.internal:9200 --no-prompt
```

`username` 与 `ES_PASSWORD` 必须成对出现。使用完毕后清除环境变量：

```bash
unset ES_PASSWORD
```

### API Key

API Key 只从 `ES_API_KEY` 读取，发送 `Authorization: ApiKey <环境变量值>`。环境变量应填写 Elasticsearch 创建 API Key 时返回的 Base64 编码凭据：

```bash
read -s -p "Elasticsearch API key: " ES_API_KEY; echo
export ES_API_KEY
./bin/opsctl.exe run tool elasticsearch.ops.cluster \
  --set action=health --set url=https://es.example.internal:9200 --no-prompt
unset ES_API_KEY
```

`ES_API_KEY` 与 Basic 配置互斥，不能同时设置。

### CA 与显式 insecure

HTTPS 默认使用系统信任库并验证证书链和主机名。私有 CA 使用：

```bash
./bin/opsctl.exe run tool elasticsearch.ops.cluster \
  --set action=root --set url=https://es.example.internal:9200 \
  --set ca_cert=/etc/opsctl/pki/es-ca.pem --no-prompt
```

`ca_cert` 与 `insecure=yes` 互斥。`insecure=yes` 会同时关闭证书链和主机名验证，仅限隔离的临时排障环境，不应作为生产配置。

## 示例

创建索引：

```bash
./bin/opsctl.exe run tool elasticsearch.ops.index \
  --set action=create --set index=app-logs \
  --set 'body={"settings":{"number_of_shards":1,"number_of_replicas":1}}'
```

更新 settings：

```bash
./bin/opsctl.exe run tool elasticsearch.ops.index \
  --set action=update --set index=app-logs \
  --set 'body={"index":{"refresh_interval":"5s"}}'
```

创建或覆盖文档：

```bash
./bin/opsctl.exe run tool elasticsearch.ops.document \
  --set action=index --set index=app-logs --set document_id=event-001 \
  --set 'body={"level":"info","message":"服务已启动"}'
```

局部更新文档：

```bash
./bin/opsctl.exe run tool elasticsearch.ops.document \
  --set action=update --set index=app-logs --set document_id=event-001 \
  --set 'body={"doc":{"level":"warn"}}'
```

搜索：

```bash
./bin/opsctl.exe run tool elasticsearch.ops.search \
  --set index=app-logs --set 'query={"match":{"level":"warn"}}' \
  --set from=0 --set size=20 --no-prompt
```

删除索引或文档是不可轻易恢复的高风险操作。插件不提供数据备份或回滚能力；变更前应确认快照、备份和业务回滚方案。

## 确认策略与输出

`cluster` 和 `search` 为只读工具，`confirm.required=false`。当前框架的确认配置是工具级而非 action 级；`index`、`document` 同时包含读写动作，因此为防写操作绕过确认，这两个工具整体设置 `confirm.required=true`，其 `get` 动作也会要求确认。

成功时先输出格式化 ES 响应，最后一行始终是固定字段的紧凑 JSON 摘要：

```json
{"action":"health","error":null,"method":"GET","ok":true,"path":"/_cluster/health","status":200,"tool":"elasticsearch.ops.cluster"}
```

固定字段为 `action`、`error`、`method`、`ok`、`path`、`status`、`tool`。HTTP 错误会保留状态码及 ES 错误响应；成功 HTTP 状态但响应不是标准 JSON 时也按失败处理。退出码：`0` 成功，`1` HTTP/网络/TLS/响应 JSON 错误，`2` 参数或输入 JSON 错误。

密码和 API Key 不能作为 CLI 参数，也不会被主动输出；客户端还会替换输出中已配置的两类凭据。请勿把凭据写入 URL、JSON body、查询条件或文档内容。Basic 的 Base64 编码不是加密，生产环境必须使用 HTTPS。

## 离线验证

```bash
bash -n plugins/elasticsearch.ops/scripts/*.sh
python3 -m unittest discover -s plugins/elasticsearch.ops/tests -v
./bin/opsctl.exe validate
```

单元测试仅使用本机临时 HTTP Server 和 mock TLS 上下文，覆盖全部 method/path/body、认证、TLS 配置选择、HTTP 错误、非 JSON 响应、URL 编码、严格 JSON 和搜索分页，不访问真实 Elasticsearch。

## 真实环境待验证项

本实现按 Elasticsearch 7.14.2 REST 路径编写，但离线测试不能替代真实集群验收。上线前需逐项验证：

1. 7.14.2 集群的 root/version、health、cat indices 返回结构与权限。
2. 索引 create/get/settings update/delete 在目标角色权限和现有索引模板下的行为。
3. 文档 get/index/update/delete 的版本冲突、刷新延迟及覆盖语义。
4. 目标查询 DSL、`from + size` 上限及深分页性能；深分页应考虑 `search_after` 或 Scroll，本插件未封装这些接口。
5. Basic 与 API Key 的最小权限、凭据轮换和审计；代理是否安全转发 Authorization。
6. 私有 CA、主机名验证、反向代理路径前缀及 TLS 版本兼容性。
7. 大结果集输出体积、opsctl 日志保留策略和文档敏感数据合规性。
8. Windows 下 opsctl 经 Bash/Python 3 的实际运行路径，以及目标 Linux 节点的 Python 3 可用性。
