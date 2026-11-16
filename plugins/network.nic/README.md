# network.nic 网卡配置检查插件

面向 Linux 主机的只读网卡巡检插件，提供：

- `network.nic.inspect`：接口状态、IPv4/IPv6、MAC、MTU、路由、DNS、链路及 RX/TX 错误统计。
- `network.nic.connectivity`：先输出同样的网卡报告，再对可选 `host` / `port` 执行一次限时 TCP 连接检查；不发送应用数据。

两个工具都只读取系统状态，**不会修改 IP、路由、DNS、网卡状态，也不会调用 `ip addr add`、`ip route replace`、`ip link set` 等变更命令**。`confirm.required=false` 不表示可以执行配置变更；TCP 检查只会在显式提供 `host` 时发起网络连接。

## 真实环境范围与依赖

| 项目 | 要求与降级行为 |
|------|----------------|
| 操作系统 | 真实运行目标是 Linux，使用 iproute2 的 `ip` 输出格式；不是 Windows 网卡或 macOS `ifconfig` 工具 |
| Shell | Bash 4+；使用数组传递参数，不依赖 `eval` |
| 必需命令 | `ip`（通常由 `iproute2` / `iproute` 软件包提供）；缺失时输出中文错误与 JSON，退出码 2 |
| DNS | 只读 `/etc/resolv.conf`；文件不可读时降级。不会查询 NetworkManager、systemd-resolved 的完整运行时状态 |
| TCP 首选 | `nc`，使用 `-z` 和 `-w`；推荐 netcat-openbsd。强制 `family=ipv4/ipv6` 时使用 `nc -4/-6` |
| TCP 降级 | 无 `nc` 且 `family=auto` 时，使用 `timeout` + Bash `/dev/tcp`；`timeout` 通常由 coreutils 提供 |
| 无 TCP 客户端 | 同时缺少 `nc` / `timeout`，或强制地址族但没有 `nc`，不执行无超时连接，报告 `unavailable`，退出码 4 |
| 权限 | 普通用户通常可读取；具体接口、路由和统计可见性受宿主权限、网络命名空间与容器隔离影响 |

`ip -statistics link show` 在某些精简系统上不可用时会保留其他报告并标记 `degraded`。统计中的 `link_errors` 是报告范围内接口 RX `errors` 与 TX `errors` 之和，不包含 dropped、carrier、collisions。接口的 `interface` 参数只过滤报告，**不会绑定 TCP 源接口或更改路由**。

## 参数

### network.nic.inspect

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `interface` | 空 | 可选接口名，1-15 位，仅允许字母、数字、`_`、`.`、`:`、`-`；留空检查全部 |
| `route_family` | `all` | 报告显示 `all`、`ipv4` 或 `ipv6` 路由；JSON 始终同时采集两种默认路由状态 |

### network.nic.connectivity

除上述两个参数外，还支持：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `host` | 空 | DNS 主机名、IPv4 或不带 `[]` 的 IPv6；空值跳过 TCP 检查。拒绝空白、shell 特殊字符与不合法地址 |
| `port` | `443` | 1-65535 的整数 |
| `connect_timeout` | `3` | 1-30 秒 |
| `family` | `auto` | `auto`、`ipv4`、`ipv6`；强制地址族需要 `nc` |

主机名和端口始终作为数组中的独立参数传给 `nc`。`/dev/tcp` 降级使用固定脚本与位置参数，host 不会被拼接成可自由执行的 shell 程序。

## 使用示例

```bash
# 全部接口的只读报告
./bin/opsctl.exe run tool network.nic.inspect --no-prompt

# 只看 eth0 与 IPv4 路由
./bin/opsctl.exe run tool network.nic.inspect \
  --set interface=eth0 --set route_family=ipv4 --no-prompt

# 只做网卡报告，不发起 TCP 连接
./bin/opsctl.exe run tool network.nic.connectivity --no-prompt

# 检查 example.com:443，超时 3 秒
./bin/opsctl.exe run tool network.nic.connectivity \
  --set host=example.com --set port=443 --set connect_timeout=3 --no-prompt

# IPv6 字面量不需要方括号
./bin/opsctl.exe run tool network.nic.connectivity \
  --set host=2001:db8::1 --set port=443 --set family=ipv6 --no-prompt
```

报告主体为中文可读文本，**stdout 最后一个非空行始终是单行 JSON 对象**。工作流可从最后一个 JSON 行提取 `outputs`，例如 `{{ .steps.nic.outputs.default_route }}` 或 `{{ .steps.tcp.outputs.connected }}`。

## JSON 摘要字段

| 字段 | 类型 | 含义 |
|------|------|------|
| `tool` | string | 实际工具 ID |
| `status` | string | `ok`、`degraded`、`error`、`failed`、`unavailable` 或 `invalid_arguments` |
| `inspection_ok` | bool | 是否至少成功取得接口和一种地址族的信息 |
| `ip_available` | bool | 是否找到 `ip` 命令 |
| `interface` | string | 报告过滤接口，空字符串代表全部 |
| `interfaces_total` / `interfaces_up` | number | 接口总数 / 带 UP 标志数量；`lo` 也按 flags 判断 |
| `default_route` | bool | IPv4 或 IPv6 是否存在默认路由 |
| `default_route_v4` / `default_route_v6` | bool | 分地址族的默认路由状态；没有默认路由本身不会令检查失败 |
| `dns_servers` | number | resolv.conf 中 `nameserver` 条数 |
| `link_stats_available` | bool | `ip -statistics link show` 是否成功 |
| `link_errors` | number | RX/TX errors 之和；统计不可用时为 0，应结合上一字段判断 |
| `host` / `port` | string / number | connectivity 工具的目标；inspect 不包含这两个字段 |
| `connectivity_checked` | bool | 是否实际调用了 TCP 客户端；跳过或无可用客户端时为 false |
| `connectivity_method` | string | `nc`、`bash-devtcp` 或空字符串 |
| `check_status` | string | `skipped`、`connected`、`failed`、`unavailable` |
| `connected` | bool | 仅 TCP 成功时为 true；跳过、失败、不可用均为 false |

示例（单行输出）：

```json
{"tool":"network.nic.connectivity","status":"ok","inspection_ok":true,"ip_available":true,"interface":"","interfaces_total":2,"interfaces_up":2,"default_route":true,"default_route_v4":true,"default_route_v6":false,"dns_servers":2,"link_stats_available":true,"link_errors":0,"host":"example.com","port":443,"connectivity_checked":true,"connected":true,"connectivity_method":"nc","check_status":"connected"}
```

## 退出码

| 退出码 | 含义 |
|--------|------|
| 0 | 报告生成成功；允许可选采集项降级、无默认路由或主动跳过 TCP 检查 |
| 1 | 参数错误，包括非法 host、端口、超时、接口名或未知参数 |
| 2 | 必需 `ip` 缺失、未找到指定接口或无法取得任何接口基础信息 |
| 3 | 已执行 TCP 检查，但连接失败或超时；JSON 仍正常输出 |
| 4 | 没有可安全限时的 TCP 检查方式，未发起连接 |

opsctl 自身的 30 秒 / 45 秒工具超时是额外保护；`connect_timeout` 是 TCP 客户端级超时。

## 离线测试

测试通过 Python `unittest` 创建临时 fake `ip`、`nc`、`timeout` 和 resolv.conf，并用 `NETWORK_NIC_NC_PATH` / `NETWORK_NIC_TIMEOUT_PATH` 显式注入 fake 路径或空值，避免 Git Bash 误发现宿主命令。测试不访问真实网络，也不修改系统配置：

```bash
bash -n plugins/network.nic/scripts/*.sh
python3 -m unittest discover -s plugins/network.nic/tests -v
```

覆盖正常采集、缺少 `ip`、缺少 TCP 客户端、无默认路由、TCP 成功/失败、安全降级与非法参数。Windows 若没有 `python3`，可使用可用 Python 解释器的绝对路径；测试可用 `BASH_EXE` 环境变量指定 Git Bash。离线 fake 测试验证参数与输出契约，不等同于在所有 Linux 发行版上做过真机连通性验证。
